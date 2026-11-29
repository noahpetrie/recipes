"""
home fork: what's in each package: splitting a batch into portions (split & freeze), and leftovers.

  POST /api/home/split/      {entry_id, count, each?, each_unit_id?, package?, location_id?, sub_location?, expires?,
                              preview?, request_id}
                             Packs part or all of a batch into `count` packages ("vacuum-sealed bag") of `each`
                             (default: the batch shared out evenly, when it's weighed or measured). The packages
                             become their own batch, counted in packages (5 bags, 468 g each, packed today), in the
                             freezer unless told otherwise, with a frozen best-before (`expires` overrides it).
                             What isn't packed stays where it was. preview=true says what would happen, changes
                             nothing. Undo: the pantry's own undo on both log ids in the answer.
  POST /api/home/leftovers/  {title | recipe_id | plan_id | food_id, portions, location_id?, package?, expires?, note?}
                             Leftovers go in as "Leftover <dish>" (each dish its own food, marked
                             product_info.leftovers, never on the shopping list), counted in servings, with the dish's picture. Fridge: 4 days by default.
  GET  /api/home/portions/   the package choices and locations for the screens

Split and leftover bookings are noted "split from ..." / "leftovers ..." so restock doesn't take them for purchases.
"""
import datetime
import re
from decimal import Decimal, ROUND_HALF_UP

from django.core.cache import caches
from django.db import transaction
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from cookbook.helper.home_nutrition import words
from cookbook.models import Food, InventoryEntry, InventoryLocation, InventoryLog, MealPlan, Recipe, Unit
from cookbook.views.home_pantry import (PERMS, book, date_or_none, dec, entry_json, get_obj, location_json, new_entry, num, qty,
                                        stock_json)

IDEMPOTENCY_SECONDS = 15 * 60
# package -> the unit the packages are counted in
PACKAGES = [('vacuum-sealed bag', 'bag'), ('freezer bag', 'bag'), ('container', 'container'), ('wrapped', 'package'), ('jar', 'jar')]
# weights and volumes that can be shared out and compared (to grams / millilitres)
MEASURE = {'g': ('g', 1), 'gram': ('g', 1), 'kg': ('g', 1000), 'kilogram': ('g', 1000), 'lb': ('g', Decimal('453.592')),
           'pound': ('g', Decimal('453.592')), 'oz': ('g', Decimal('28.3495')), 'ounce': ('g', Decimal('28.3495')),
           'ml': ('ml', 1), 'millilitre': ('ml', 1), 'milliliter': ('ml', 1), 'l': ('ml', 1000), 'litre': ('ml', 1000), 'liter': ('ml', 1000)}
LEFTOVER_FRIDGE_DAYS = 4


def measure(unit):
    return MEASURE.get((unit.name if unit else '').strip().lower().rstrip('.')) if unit else None


def convert_measure(amount, from_unit, to_unit):
    """amount of from_unit in to_unit when both are weights or both volumes, else None"""
    a, b = measure(from_unit), measure(to_unit)
    if not a or not b or a[0] != b[0]:
        return None
    return Decimal(amount) * Decimal(a[1]) / Decimal(b[1])


def unit_named(space, name):
    u = Unit.objects.filter(space=space, name__iexact=name).first() or Unit.objects.filter(space=space, plural_name__iexact=name).first()
    if u is None:
        u = Unit.objects.create(space=space, name=name, plural_name=name + 's')
    return u


def package_unit(space, package):
    p = (package or '').strip().lower()
    for name, unit in PACKAGES:
        if p == name:
            return unit_named(space, unit)
    return unit_named(space, (p.split() or ['package'])[-1][:32])


def frozen_days(food_name, package='', cooked=False):
    """how long it keeps well in the freezer; vacuum sealing roughly doubles it (capped at a year)"""
    w = set(words(food_name or ''))
    if cooked:
        base = 90
    elif w & {'ground', 'mince', 'minced', 'burger', 'patty', 'sausage'}:
        base = 120
    elif w & {'fish', 'salmon', 'tuna', 'cod', 'shrimp', 'prawn', 'tilapia', 'haddock', 'seafood', 'scallop'}:
        base = 90
    elif w & {'chicken', 'turkey', 'beef', 'pork', 'steak', 'lamb', 'breast', 'thigh', 'drumstick', 'wing', 'roast', 'chop', 'meat', 'veal'}:
        base = 270
    elif w & {'bread', 'bagel', 'tortilla', 'bun', 'muffin', 'croissant'}:
        base = 90
    else:
        base = 180
    return min(365, base * 2) if 'vacuum' in (package or '').lower() else base


def nice(amount, unit):
    """a portion size people would write: 468 g, 1.2 kg, 0.5 lb"""
    a = Decimal(amount)
    if unit is not None and (unit.name or '').lower() == 'kg' and a < 1:
        return nice(a * 1000, Unit(name='g'))
    a = a.quantize(Decimal('1'), ROUND_HALF_UP) if a >= 20 else a.quantize(Decimal('0.01'), ROUND_HALF_UP).normalize()
    return f'{a:f} {unit.name}' if unit else f'{a:f}'


def freezer(space):
    return InventoryLocation.objects.filter(space=space, is_freezer=True).order_by('id').first()


def fridge(space):
    return InventoryLocation.objects.filter(space=space, name__iexact='fridge').first() or \
        InventoryLocation.objects.filter(space=space, is_freezer=False).exclude(name__iexact='pantry').order_by('id').first()


def _idempotent(request, name, d, fn):
    rid = str(d.get('request_id') or '')[:64]
    cache = caches['default']
    key = f'home_{name}_req_{request.space.id}_{request.user.id}_{rid}'
    if rid and (hit := cache.get(key)):
        return Response(hit['body'], status=hit['status'])
    try:
        with transaction.atomic():
            body, status = fn()
    except ValueError as e:
        body, status = {'error': str(e)}, 400
    if rid and not d.get('preview'):
        cache.set(key, {'body': body, 'status': status}, IDEMPOTENCY_SECONDS)
    return Response(body, status=status)


# ---- split & freeze ---------------------------------------------------------------------------

def split_plan(space, src, d):
    """what a split would do, without doing it"""
    try:
        count = int(d.get('count') or 0)
    except (TypeError, ValueError):
        raise ValueError('How many packages?')
    if not 1 <= count <= 60:
        raise ValueError('Split into 1 to 60 packages.')
    package = (d.get('package') or 'vacuum-sealed bag').strip()[:48]
    location = get_obj(InventoryLocation, space, d.get('location_id'), 'Location') or freezer(space) or src.inventory_location
    each_unit = get_obj(Unit, space, d.get('each_unit_id'), 'Unit') if d.get('each_unit_id') else src.unit
    each = dec(d['each'], 'Each') if d.get('each') not in (None, '') else None
    if each is None and measure(src.unit):
        # shared out evenly; kg/l portions read better in g/ml
        each, each_unit = src.amount / count, src.unit
        if (src.unit.name or '').lower() in ('kg', 'l') and each < 1:
            each_unit = Unit.objects.filter(space=space, name__iexact='g' if src.unit.name.lower() == 'kg' else 'ml').first() or src.unit
            each = convert_measure(src.amount / count, src.unit, each_unit) or each
    take = None
    if each is not None:
        same = (each_unit.id if each_unit else None) == (src.unit.id if src.unit else None)
        total = each * count if same else convert_measure(each * count, each_unit, src.unit)
        if total is not None:
            if total > src.amount * Decimal('1.02'):
                raise ValueError(f'{count} × {nice(each, each_unit)} is more than the {qty(src.amount, src.unit)} there is.')
            take = min(total, src.amount)
    if take is None or src.amount - take < src.amount * Decimal('0.02'):
        take = src.amount  # the whole batch (sizes that can't be compared, or rounding)
    if d.get('expires') not in (None, ''):
        expires = date_or_none(d.get('expires'))
    elif location.is_freezer:
        expires = timezone.localdate() + datetime.timedelta(days=frozen_days(src.food.name, package))
    else:
        expires = src.expires
    return {'count': count, 'package': package, 'location': location, 'unit': package_unit(space, package) if not d.get('preview') else None,
            'unit_name': next((u for n, u in PACKAGES if n == package.lower()), (package.split() or ['package'])[-1]),
            'portion': nice(each, each_unit) if each is not None else '', 'take': take, 'left': src.amount - take, 'expires': expires,
            'sub_location': (d.get('sub_location') or '').strip()[:64]}


def perform_split(request, src, p):
    """take the packed amount off the source batch and book the packages as their own batch; p from split_plan"""
    word = p['unit_name'] if p['count'] == 1 else p['unit_name'] + 's'
    text = f'{p["count"]} {word}' + (f' of {p["portion"]}' if p['portion'] else '')
    old = src.amount
    src.amount -= p['take']
    src.save()
    out_log = book(request, src, InventoryLog.B_REMOVE, old, src.inventory_location, f'split into {text}')
    new = new_entry(request, src.food, p['unit'], Decimal(p['count']), p['location'], p['sub_location'], p['expires'], None, src.note,
                    p['package'], p['portion'], timezone.localdate())
    in_log = book(request, new, InventoryLog.B_ADD, Decimal(0), p['location'], f'split from #{src.code}')
    return {'message': f'Packed {src.food.name} into {text} in the {p["location"].name}', 'entry': entry_json(new), 'log_ids': [in_log.id, out_log.id]}


@api_view(['POST'])
@permission_classes(PERMS)
def split(request):
    d = request.data
    space = request.space

    def run():
        src = InventoryEntry.objects.select_for_update(of=('self',)).filter(space=space, pk=d.get('entry_id'), amount__gt=0) \
            .select_related('food', 'unit', 'inventory_location').first()
        if src is None:
            raise ValueError('That batch is empty or gone.')
        p = split_plan(space, src, d)
        word = p['unit_name'] if p['count'] == 1 else p['unit_name'] + 's'
        amt = (lambda a: nice(a, src.unit)) if measure(src.unit) else (lambda a: qty(a, src.unit))
        summary = {'count': p['count'], 'package': p['package'], 'portion': p['portion'], 'location': location_json(p['location']),
                   'expires': p['expires'].isoformat() if p['expires'] else None, 'takes': amt(p['take']),
                   'leaves': amt(p['left']) if p['left'] > 0 else '', 'from': src.inventory_location.name,
                   'text': f'{p["count"]} {word}' + (f' of {p["portion"]}' if p['portion'] else '')}
        if d.get('preview'):
            return summary, 200
        done = perform_split(request, src, p)
        msg = done['message'] + (f'; {summary["leaves"]} left in the {src.inventory_location.name}' if summary['leaves'] else '')
        return {**summary, **done, 'message': msg, 'stock': stock_json(space, src.food)}, 200

    return _idempotent(request, 'split', d, run)


# ---- leftovers --------------------------------------------------------------------------------

def leftover_food(space, dish, image=''):
    name = re.sub(r'\s+', ' ', dish).strip()[:110]
    if not name:
        raise ValueError('What are the leftovers?')
    if not re.match(r'(?i)leftover', name):
        name = f'Leftover {name}'
    food = Food.objects.filter(space=space, name__iexact=name).first()
    if food is None:
        food = Food.objects.create(space=space, name=name, ignore_shopping=True)
    info = dict(food.product_info or {})
    if image and not info.get('image'):
        info['image'] = image
    info['leftovers'] = True
    changed = info != (food.product_info or {}) or not food.ignore_shopping
    if changed:
        food.product_info, food.ignore_shopping = info, True
        food.save(update_fields=['product_info', 'ignore_shopping'])
    return food


def dish_from(space, d):
    """(dish name, picture) from what was cooked"""
    recipe = Recipe.objects.filter(space=space, pk=d.get('recipe_id')).first() if d.get('recipe_id') else None
    plan = MealPlan.objects.filter(space=space, pk=d.get('plan_id')).select_related('recipe').first() if d.get('plan_id') else None
    if plan and plan.recipe_id and not recipe:
        recipe = plan.recipe
    food = Food.objects.filter(space=space, pk=d.get('food_id')).first() if d.get('food_id') else None
    title = (d.get('title') or '').strip()
    if recipe:
        return title or recipe.name, (recipe.image.url if recipe.image else '')
    if plan and not title:
        title = plan.title or ''
    if food and not title:
        title = food.name
    if not food and title:
        food = Food.objects.filter(space=space, name__iexact=title).first()
    return title, ((food.product_info or {}).get('image') or '') if food else ''


def add_leftovers(request, d):
    space = request.space
    title, image = dish_from(space, d)
    portions = dec(d.get('portions') or d.get('amount') or 1, 'Portions')
    location = get_obj(InventoryLocation, space, d.get('location_id'), 'Location') or fridge(space)
    if location is None:
        raise ValueError('Choose where they go.')
    package = (d.get('package') or 'container').strip()[:48]
    if d.get('expires') not in (None, ''):
        expires = date_or_none(d.get('expires'))
    else:
        days = frozen_days(title, package, cooked=True) if location.is_freezer else LEFTOVER_FRIDGE_DAYS
        expires = timezone.localdate() + datetime.timedelta(days=days)
    food = leftover_food(space, title, image)
    unit = unit_named(space, 'serving')
    entry = new_entry(request, food, unit, portions, location, (d.get('sub_location') or '').strip()[:64], expires, None,
                      (d.get('note') or '').strip()[:256], package, (d.get('portion') or '').strip()[:32], timezone.localdate())
    log = book(request, entry, InventoryLog.B_ADD, Decimal(0), location, f'leftovers {title}'[:256])
    return {'message': f'Saved {qty(portions, unit)} of {food.name} in the {location.name}, good until {expires:%b %-d}',
            'entry': entry_json(entry), 'log_id': log.id, 'food': {'id': food.id, 'name': food.name}}


@api_view(['POST'])
@permission_classes(PERMS)
def leftovers(request):
    d = request.data
    return _idempotent(request, 'leftovers', d, lambda: (add_leftovers(request, d), 200))


@api_view(['GET'])
@permission_classes(PERMS)
def portions(request):
    space = request.space
    return Response({'packages': [{'name': n, 'unit': u} for n, u in PACKAGES],
                     'locations': [location_json(l) for l in InventoryLocation.objects.filter(space=space).order_by('id')],
                     'freezer': location_json(freezer(space)), 'fridge': location_json(fridge(space)),
                     'units': [{'id': u.id, 'name': u.name} for u in Unit.objects.filter(space=space).order_by('name') if measure(u)]})
