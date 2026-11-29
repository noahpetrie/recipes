"""
home fork: "Add groceries" — put a whole shop into the pantry at once.

  GET  /api/home/groceries/          foods to pick from (what the recipes use, what was bought before),
                                     each with where it usually goes and how long it keeps
  POST /api/home/groceries/match/    {text} a pasted receipt or online order -> one suggestion per line
  POST /api/home/groceries/receipt/  a receipt PDF (multipart "file") or {text}: one row per item with the
                                     product behind it (Costco item numbers are looked up on the public
                                     product pages, cookbook/helper/home_receipt.py), the suggested food,
                                     amount, place and how long it keeps
  GET  /api/home/groceries/review/   pantry batches added from a receipt that still need a best-before date
                                     or an amount/weight ("To check"); ?count=1 -> {count} for the reminders
  POST /api/home/food-image/         {food_id, url} or multipart {food_id, file} [, cut=false]: makes the food's
                                     pantry picture (a clean cut-out in /media/pantry, like the others) and sets it
  POST /api/home/groceries/review/   {entry_id, amount, unit_id, location_id, expires} saves the details and
                                     takes the batch off the list; {reopen: ['date', ...]} puts it back (Undo)
  POST /api/home/groceries/          {items: [{food_id | food_name, amount, unit_id, location_id, expires}],
                                     request_id} adds every item through the pantry's own "add" booking
                                     (cookbook/views/home_pantry.py), so each one is logged and can be undone.
                                     Receipt items may also carry costco_item (remembered on the food, so the
                                     next receipt knows it), product {name, image, url}, note and
                                     review ['date', 'amount'] (what to check later on the To check list)

Where things go and how long they keep come from cookbook/helper/home_aisles.py.
"""
import datetime
import re
from collections import Counter

from django.core.cache import caches
from django.db import transaction
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from cookbook.helper import home_aisles, home_nutrition, home_receipt
from cookbook.helper.home_nutrition import words
from cookbook.helper.permission_helper import get_household_user_ids
from cookbook.models import Food, Ingredient, InventoryEntry, InventoryLocation, InventoryLog, Unit
from cookbook.views import home_pantry
from cookbook.views.home_pantry import PERMS, unit_json
from decimal import Decimal, InvalidOperation

IDEMPOTENCY_SECONDS = 15 * 60
# receipt words that never name a food
NOISE = {'pc', 'org', 'organic', 'ns', 'nf', 'kg', 'lb', 'ea', 'each', 'pk', 'pack', 'x', 'g', 'ml', 'l', 'oz', 'ct', 'count',
         'hst', 'gst', 'tax', 'item', 'large', 'medium', 'small', 'fresh', 'whole', 'brand', 'the', 'of', 'and', 'with', 'no',
         'name', 'select', 'blue', 'menu', 'president', 'choice', 'compliment', 'great', 'value', 'kirkland', 'signature'}
NOT_FOOD = re.compile(r'^\s*(sub ?total|total|tax|hst|gst|change|cash|visa|mastercard|debit|balance|points|savings|you saved|'
                      r'thank|store|tel|phone|date|time|cashier|order|delivery|tip|fee|bag fee|deposit|eco)', re.I)


def defaults(food, locations, units):
    place, days = home_aisles.storage(food)
    loc = locations.get(place.lower()) or next(iter(locations.values()), None)
    # produce is counted (3 onions); everything else comes in a package
    counted = food.supermarket_category_id and food.supermarket_category.name == 'Produce'
    unit = food.preferred_unit or units.get('pcs' if counted else 'package') or units.get('package')
    return {'location_id': loc.id if loc else None, 'days': days, 'unit': unit_json(unit)}


def context(space, user_space):
    locations = {l.name.lower(): l for l in InventoryLocation.objects.filter(space=space).order_by('id')}
    units = {u.name.lower(): u for u in Unit.objects.filter(space=space)}
    staples = set(Food.objects.filter(space=space, onhand_users__id__in=get_household_user_ids(user_space)).values_list('id', flat=True))
    stock = set(InventoryEntry.objects.filter(space=space, amount__gt=0).values_list('food_id', flat=True))
    return locations, units, staples, stock


def food_row(food, locations, units, staples, stock, recipes=0, bought=0):
    return {'id': food.id, 'name': food.name, 'aisle': food.supermarket_category.name if food.supermarket_category_id else None,
            'recipes': recipes, 'bought': bought, 'staple': food.id in staples, 'in_stock': food.id in stock,
            **defaults(food, locations, units)}


@api_view(['GET', 'POST'])
@permission_classes(PERMS)
def groceries(request):
    if request.method == 'POST':
        return add(request)
    space = request.space
    locations, units, staples, stock = context(space, request.user_space)
    recipes = Counter(Ingredient.objects.filter(space=space, step__recipe__isnull=False, food__isnull=False, is_header=False)
                      .values_list('food_id', flat=True))
    bought = Counter(InventoryEntry.objects.filter(space=space).values_list('food_id', flat=True))
    foods = Food.objects.filter(space=space, id__in=set(recipes) | set(bought), ignore_shopping=False).select_related('supermarket_category', 'preferred_unit')
    rows = [food_row(f, locations, units, staples, stock, recipes[f.id], bought[f.id]) for f in foods]
    rows.sort(key=lambda r: (home_aisles.STORE_ORDER.index(r['aisle']) if r['aisle'] in home_aisles.STORE_ORDER else 99, r['name'].lower()))
    return Response({
        'foods': rows,
        'locations': [{'id': l.id, 'name': l.name} for l in locations.values()],
        'units': [unit_json(u) for u in sorted(units.values(), key=lambda u: u.name.lower())],
        'today': datetime.date.today().isoformat(),
    })


def line_amount(line):
    """'2 x Bananas', 'Bananas x2', 'Eggs (12) 2 @ 3.99' -> (2, rest) ; default 1"""
    m = re.match(r'^\s*(\d{1,2})\s*(?:x|×|@)?\s+(.*)$', line, re.I) or re.match(r'^(.*?)\s*(?:x|×|qty:?)\s*(\d{1,2})\b.*$', line, re.I)
    if not m:
        return 1, line
    a, b = m.groups()
    return (int(a), b) if a.isdigit() else (int(b), a)


def clean(line):
    line = re.sub(r'\$?\d+[.,]\d{2}\b.*$', '', line)          # prices and whatever follows
    line = re.sub(r'\b\d{5,}\b', '', line)                     # product codes
    line = re.sub(r'\b\d+(\.\d+)?\s*(kg|g|lb|ml|l|oz|ct)\b', '', line, flags=re.I)  # sizes
    return re.sub(r'\s+', ' ', line).strip(' -*:,')


def best_food(text, foods, used):
    """
    the food whose name's words all appear in the line (most words wins, then foods the recipes or
    pantry already use), else a short name sharing the line's main noun
    """
    ws = set(words(text)) - NOISE
    if not ws:
        return None
    best, score = None, (0, 0)
    for f, fw in foods:
        if fw and fw <= ws and (len(fw), f.id in used) > score:
            best, score = f, (len(fw), f.id in used)
    if best:
        return best
    for f, fw in sorted(foods, key=lambda x: x[0].id not in used):  # "Bananas, organic" vs food "Banana"
        head = list(fw)[-1:] if fw else []
        if head and head[0] in ws and len(fw) <= 2:
            return f
    return None


@api_view(['POST'])
@permission_classes(PERMS)
def match(request):
    space = request.space
    text = str(request.data.get('text') or '')[:20000]
    locations, units, staples, stock = context(space, request.user_space)
    foods = [(f, set(words(f.name)) - NOISE) for f in Food.objects.filter(space=space).select_related('supermarket_category', 'preferred_unit')]
    used = set(Ingredient.objects.filter(space=space, food__isnull=False).values_list('food_id', flat=True)) | \
        set(InventoryEntry.objects.filter(space=space).values_list('food_id', flat=True))
    out = []
    for raw in text.splitlines():
        if not raw.strip() or NOT_FOOD.match(raw):
            continue
        amount, rest = line_amount(raw)
        name = clean(rest)
        if len(name) < 2 or not re.search(r'[a-zA-Z]{2}', name):
            continue
        food = best_food(name, foods, used)
        row = {'line': raw.strip()[:120], 'amount': amount, 'name': name[:128]}
        if food:
            row['food'] = food_row(food, locations, units, staples, stock)
        out.append(row)
    return Response({'lines': out})


def add(request):
    d = request.data
    rid = str(d.get('request_id') or '')[:64]
    cache = caches['default']
    key = f'home_groceries_req_{request.space.id}_{request.user.id}_{rid}'
    if rid and (hit := cache.get(key)):
        return Response(hit['body'], status=hit['status'])
    items = d.get('items') or []
    if not isinstance(items, list) or not items:
        return Response({'error': 'Choose at least one item.'}, status=400)
    added = []
    try:
        with transaction.atomic():
            for n, it in enumerate(items[:200], 1):
                food_id = it.get('food_id')
                if not food_id:
                    name = str(it.get('food_name') or '').strip()[:128]
                    if not name:
                        raise ValueError(f'Item {n} has no food.')
                    food = Food.objects.filter(space=request.space, name__iexact=name).first()
                    if food is None:
                        food = Food.objects.create(space=request.space, name=name[0].upper() + name[1:])
                        home_nutrition.fill_new_food(food)
                    food_id = food.id
                review = ','.join(x for x in (it.get('review') or []) if x in ('date', 'amount'))
                from_receipt = bool(it.get('costco_item') or it.get('note') or review)
                body, status = home_pantry._adjust(request, {
                    'action': 'add', 'food_id': food_id, 'unit_id': it.get('unit_id'), 'amount': it.get('amount') or 1,
                    'location_id': it.get('location_id'), 'expires': it.get('expires'),
                    # a receipt item is its own batch, so its best-before and amount can be checked on their own
                    'new_batch': from_receipt, 'note': str(it.get('note') or '')[:256] or None})
                if status >= 400:
                    raise ValueError(body.get('error') or f'Item {n} could not be added.')
                if review and body.get('entry'):
                    InventoryEntry.objects.filter(space=request.space, pk=body['entry']['id']).update(review=review)
                if it.get('costco_item'):
                    remember_costco(request.space, food_id, it['costco_item'], it.get('product') or {})
                added.append(body.get('message') or '')
    except ValueError as e:
        body, status = {'error': str(e)}, 400
    else:
        body, status = {'added': len(added), 'messages': added}, 200
    if rid:
        cache.set(key, {'body': body, 'status': status}, IDEMPOTENCY_SECONDS)
    return Response(body, status=status)



# ---- receipts -----------------------------------------------------------------------------------

# Costco receipt shorthand -> words (only used to name and match items; the product page wins when found)
ABBREV = {'chkn': 'chicken', 'ckn': 'chicken', 'gr': 'ground', 'grnd': 'ground', 'b/s': 'boneless skinless', 'bnls': 'boneless',
          'sklss': 'skinless', 'rav': 'ravioli', 'tort': 'tortillas', 'kd': 'kraft dinner', 'kd24': 'kraft dinner',
          'mlns': 'maple leaf natural selections', '4che': 'four cheese', 'org': 'organic', 'veg': 'vegetables',
          'bf': 'beef', 'pk': 'pork', 'sm': 'smoked', 'shrmp': 'shrimp', 'brst': 'breast', 'breasts': 'breasts'}
MATCH_NOISE = NOISE | home_receipt.PACK_WORDS


def expand(receipt_name):
    """'CLASSICO4CHE' -> 'Classico Four Cheese', 'LEAN GR BEEF' -> 'Lean Ground Beef'"""
    n = re.sub(r'(?<=[A-Za-z])(?=\d)', ' ', receipt_name or '')
    out = [ABBREV.get(w.lower(), w.lower()) for w in n.split()]
    return ' '.join(out).title().replace(' And ', ' and ')


def _similar(a, b):
    return a == b or (min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a)))


def suggest_foods(receipt_name, product_name, foods, used, limit=4):
    """
    the foods a receipt item most likely is, best first. A food must be mostly covered by the item's
    words (its product name if found, else the expanded receipt name; "in olive oil" tails ignored),
    and a one-word food must be the item's main noun ("Onion" isn't French Onion Ravioli).
    """
    rname = re.split(r'\s+(?:in|with)\s+', expand(receipt_name), maxsplit=1, flags=re.I)[0]
    rw = set(words(rname)) - MATCH_NOISE
    pw = home_receipt.product_words(product_name) if product_name else set()
    ws = rw | pw
    base = pw or rw
    heads = {x for x in [_last(home_receipt.clean_name(product_name)) if product_name else '', _last(rname)] if x}
    scored = []
    for f, fw in foods:
        fw = fw - home_receipt.PACK_WORDS
        if not fw or not ws:
            continue
        hit = sum(1 for w in fw if any(_similar(w, x) for x in ws))
        if not hit:
            continue
        fcov = hit / len(fw)
        if not (fcov >= .75 or (hit >= 2 and fcov >= .5)):
            continue
        if len(fw) == 1 and not any(_similar(next(iter(fw)), h) for h in heads):
            continue
        score = .6 * fcov + .4 * min(1, hit / max(1, len(base))) + (.03 if f.id in used else 0)
        if score >= .55:
            scored.append((score, f))
    scored.sort(key=lambda x: -x[0])
    return [f for _, f in scored[:limit]]


def _last(name):
    ws = [w for w in words(re.split(r'\s+(?:in|with)\s+', name or '', maxsplit=1, flags=re.I)[0]) if w not in MATCH_NOISE]
    return ws[-1] if ws else ''


WEIGHED_AISLES = {'Meat', 'Fish and Seafood', 'Produce', 'Deli'}


def weighed(food, name):
    """things usually bought by weight: their amount is worth checking on the To check list"""
    aisle = (food.supermarket_category.name if food is not None and food.supermarket_category_id else None) or \
        home_aisles.aisle_name(food or Food(name=name))
    return aisle in WEIGHED_AISLES


def remembered_costco(space):
    """Costco item number -> food, from items confirmed on earlier receipts"""
    out = {}
    for f in Food.objects.filter(space=space, product_info__has_key='costco_items').select_related('supermarket_category', 'preferred_unit'):
        for no in (f.product_info or {}).get('costco_items') or []:
            out[str(no)] = f
    return out


def remember_costco(space, food_id, item_no, product):
    food = Food.objects.filter(space=space, pk=food_id).first()
    if food is None:
        return
    info = dict(food.product_info or {})
    items = [str(x) for x in info.get('costco_items') or []]
    no = re.sub(r'\D', '', str(item_no))[:10]
    if no and no not in items:
        items.append(no)
    info['costco_items'] = items
    if product.get('name'):
        old = (info.get('costco') or {}).get(no) or {}
        info.setdefault('costco', {})[no] = {**{k: str(product.get(k) or '')[:500] for k in ('name', 'url', 'image')},
                                             **({'cutout': old['cutout']} if old.get('cutout') else {})}
    # the store's photo stays with the item number only: pantry pictures are clean cut-outs (/media/pantry/*.png)
    food.product_info = info
    food.save(update_fields=['product_info'])
    if product.get('image') and not ((info.get('costco') or {}).get(no) or {}).get('cutout'):
        transaction.on_commit(lambda: _cutout_later(food.id, no, product['image']))


def _cutout_later(food_id, no, url):
    """make the product's cut-out in the background and remember it (and use it as the food's picture if it had none)"""
    import threading

    def run():
        from django.db import close_old_connections
        try:
            media = home_receipt.make_cutout(no, url)
            if not media:
                return
            f = Food.objects.filter(pk=food_id).first()
            if f is None:
                return
            info = dict(f.product_info or {})
            c = dict(info.get('costco') or {})
            c[no] = {**(c.get(no) or {}), 'cutout': media}
            info['costco'] = c
            if not info.get('image'):
                info.update({'image': media, 'image_source': (c[no].get('url') or ''), 'image_credit': 'Costco product photo, cut out'})
            f.product_info = info
            f.save(update_fields=['product_info'])
        finally:
            close_old_connections()
    threading.Thread(target=run, daemon=True).start()


@api_view(['POST'])
@permission_classes(PERMS)
def receipt(request):
    space = request.space
    upload = request.FILES.get('file')
    try:
        if upload:
            if upload.size > 5 * 1024 * 1024:
                return Response({'error': 'That file is too big for a receipt (5 MB at most).'}, status=400)
            text = home_receipt.read_pdf(upload) if upload.name.lower().endswith('.pdf') or upload.content_type == 'application/pdf' \
                else upload.read().decode('utf-8', 'ignore')
        else:
            text = str(request.data.get('text') or '')[:20000]
    except Exception:
        return Response({'error': 'Couldn’t read that file. Upload the receipt PDF, or paste its text.'}, status=400)
    parsed = home_receipt.parse(text)
    if not parsed['items']:
        return Response({'error': 'No items found. This works with Costco receipts for now; for others, use Paste a receipt.',
                         'store': parsed['store']}, status=400)

    locations, units, staples, stock = context(space, request.user_space)
    # all of a food's own words count ("Whole chicken" isn't any chicken); only pack words are dropped
    foods = [(f, set(words(f.name)) - home_receipt.PACK_WORDS) for f in Food.objects.filter(space=space).select_related('supermarket_category', 'preferred_unit')]
    used = set(Ingredient.objects.filter(space=space, food__isnull=False).values_list('food_id', flat=True)) | \
        set(InventoryEntry.objects.filter(space=space).values_list('food_id', flat=True))
    known = remembered_costco(space)
    unknown = [it['item_no'] for it in parsed['items'] if it['item_no'] not in known]
    products = home_receipt.costco_products(unknown)
    package = units.get('package')
    note = f'{parsed["store"]} {parsed["date"]}' if parsed['date'] else parsed['store']

    rows = []
    for it in parsed['items']:
        no = it['item_no']
        food = known.get(no)
        product = products.get(no)
        if food and not product:
            product = ((food.product_info or {}).get('costco') or {}).get(no)
        pname = (product or {}).get('name') or ''
        alternatives = suggest_foods(it['name'], pname, foods, used) if not food else []
        if not food and alternatives:
            food = alternatives[0]
        count, size = home_receipt.pack(pname)
        new_name = home_receipt.clean_name(pname) if pname else expand(it['name'])
        if food:
            d = defaults(food, locations, units)
        else:
            place, days = home_aisles.storage(Food(space=space, name=new_name))
            loc = locations.get(place.lower()) or next(iter(locations.values()), None)
            d = {'location_id': loc.id if loc else None, 'days': days, 'unit': unit_json(package)}
        found = bool(product)
        # not on either Costco site and nothing like it in the kitchen: probably not food (a toy, batteries ...)
        skip = not found and not food and it['taxable']
        rows.append({
            **it, 'product': {**product, 'count': count, 'size': size} if product else None,
            'remembered': no in known, 'food': food_row(food, locations, units, staples, stock) if food else None,
            'alternatives': [{'id': f.id, 'name': f.name} for f in alternatives[1:4]],
            'new_name': new_name[:128], 'amount': count, 'unit_id': (d['unit'] or {}).get('id') if count == 1 else (package.id if package else None),
            'location_id': d['location_id'], 'days': d['days'], 'skip': skip,
            # sold by weight and not found online (fresh meat, produce): check the weight once it's put away
            'check_amount': not found and weighed(food, new_name),
        })
    return Response({'store': parsed['store'], 'date': parsed['date'], 'note': note, 'items': rows,
                     'locations': [{'id': l.id, 'name': l.name} for l in locations.values()],
                     'units': [unit_json(u) for u in sorted(units.values(), key=lambda u: u.name.lower())]})


# ---- To check -----------------------------------------------------------------------------------

def bought_product(food):
    """the store product most recently bought as this food (from a receipt): name, pack size, picture"""
    info = food.product_info or {}
    for no in reversed([str(x) for x in info.get('costco_items') or []]):
        c = (info.get('costco') or {}).get(no)
        if c and c.get('name'):
            count, size = home_receipt.pack(c['name'])
            return {'name': home_receipt.clean_name(c['name']), 'size': f'{count} × {size}' if count > 1 and size else (size or (f'{count}-pack' if count > 1 else '')),
                    'image': c.get('cutout') or ''}
    return None


def review_row(e, locations, units):
    place, days = home_aisles.storage(e.food)
    base = {'place': place, 'days': days}
    here = (e.inventory_location.name if e.inventory_location_id else '').lower()
    # the guess follows where it actually is: frozen keeps months; a freezer-food kept in the fridge has no safe guess
    if here == 'freezer' and place != 'Freezer':
        days = 180
    elif here != 'freezer' and place == 'Freezer':
        days = None
    return {'id': e.id, 'food': {'id': e.food_id, 'name': e.food.name, 'image': (e.food.product_info or {}).get('image') or ''},
            'product': bought_product(e.food) if e.note else None, 'weighed': weighed(e.food, e.food.name), 'base': base,
            'amount': float(e.amount), 'unit_id': e.unit_id, 'location_id': e.inventory_location_id, 'expires': e.expires.isoformat() if e.expires else None,
            'review': [x for x in e.review.split(',') if x], 'note': e.note or '', 'days': days,
            'added': e.created_at.date().isoformat()}


@api_view(['GET', 'POST'])
@permission_classes(PERMS)
def review(request):
    space = request.space
    if request.method == 'GET':
        locations, units, _, _ = context(space, request.user_space)
        qs = InventoryEntry.objects.filter(space=space, amount__gt=0).exclude(review='').select_related('food', 'food__supermarket_category', 'unit', 'inventory_location').order_by('-created_at', 'id')
        if request.query_params.get('count'):
            return Response({'count': qs.count()})
        return Response({'items': [review_row(e, locations, units) for e in qs[:200]],
                         'locations': [{'id': l.id, 'name': l.name} for l in locations.values()],
                         'units': [unit_json(u) for u in sorted(units.values(), key=lambda u: u.name.lower())],
                         'today': datetime.date.today().isoformat()})
    d = request.data
    try:
        with transaction.atomic():
            entry = InventoryEntry.objects.select_for_update(of=('self',)).filter(space=space, pk=d.get('entry_id')).select_related('food', 'unit').first()
            if entry is None:
                raise ValueError('That item is no longer in the pantry.')
            amount_changed = False
            if 'expires' in d:
                body, status = home_pantry._adjust(request, {'action': 'edit', 'entry_id': entry.id, 'expires': d.get('expires') or None})
                if status >= 400:
                    raise ValueError(body.get('error') or 'Couldn’t save the date.')
            if d.get('amount') not in (None, ''):
                try:
                    amount = Decimal(str(d['amount']))
                except InvalidOperation:
                    raise ValueError('Enter the amount as a number.')
                if amount <= 0:
                    raise ValueError('The amount has to be more than 0.')
                unit = Unit.objects.filter(space=space, pk=d.get('unit_id')).first() if d.get('unit_id') else entry.unit
                entry.refresh_from_db()
                amount_changed = amount != entry.amount or bool(unit and unit.id != entry.unit_id)
                if amount_changed:
                    old = entry.amount
                    entry.amount, entry.unit = amount, unit
                    entry.save(update_fields=['amount', 'unit', 'updated_at'])
                    home_pantry.book(request, entry, InventoryLog.B_COUNT, old, entry.inventory_location, 'checked after receipt')
            if d.get('location_id') and int(d['location_id']) != entry.inventory_location_id:
                body, status = home_pantry._adjust(request, {'action': 'move', 'entry_id': entry.id, 'to_location_id': d['location_id']})
                if status >= 400:
                    raise ValueError(body.get('error') or 'Couldn’t move it.')
            # Undo on the To check list puts it back with what it still needed; a weight still to check stays on
            # the list until an amount is actually entered (tapping a date alone doesn't count)
            reopen = [x for x in (d.get('reopen') or []) if x in ('date', 'amount')]
            if 'amount' in entry.review.split(',') and not d.get('reopen') and not amount_changed:
                reopen.append('amount')
            reopen = ','.join(reopen)
            InventoryEntry.objects.filter(pk=entry.id).update(review=reopen)
    except ValueError as e:
        return Response({'error': str(e)}, status=400)
    return Response({'ok': True})



# ---- food pictures ---------------------------------------------------------------------------------

@api_view(['POST'])
@permission_classes(PERMS)
def food_image(request):
    import secrets
    from django.utils.text import slugify
    food = Food.objects.filter(space=request.space, pk=request.data.get('food_id')).first()
    if food is None:
        return Response({'error': 'Choose a food.'}, status=400)
    upload, url = request.FILES.get('file'), str(request.data.get('url') or '').strip()
    cut = str(request.data.get('cut', 'true')).lower() not in ('false', '0', 'no')
    try:
        if upload:
            if upload.size > 15 * 1024 * 1024:
                raise ValueError('That image is too big (15 MB at most).')
            raw, source = upload.read(), 'uploaded'
        elif url.startswith(('http://', 'https://')):
            raw, source = home_receipt.fetch_image(url), url
        else:
            raise ValueError('Send an image file or an http(s) image URL.')
        media = home_receipt.cutout(raw, f'{slugify(food.name)[:60] or "food"}-{secrets.token_hex(3)}', cut=cut)
    except ValueError as e:
        return Response({'error': str(e)}, status=400)
    info = dict(food.product_info or {})
    info.update({'image': media, 'image_source': source[:500], 'image_credit': 'cut out' if cut else 'as given'})
    food.product_info = info
    food.save(update_fields=['product_info'])
    return Response({'food_id': food.id, 'name': food.name, 'image': media})
