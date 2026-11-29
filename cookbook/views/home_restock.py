"""
home fork: what to buy again, where to buy it, and "I have it".

  GET  /api/home/restock/       foods that are due again by how often they're bought, not in stock and not on
                                the shopping list; fresh ones are held back when the meal plan shows you away
                                soon. A purchase is a date from past store orders (product_info.orders) or a
                                day something was added to the pantry (receipt import, Add groceries, restock
                                scans; days with more than BULK_DAY adds are imports or counts and don't count).
                                Foods overdue by far more than their usual gap are "lapsed" (probably bought
                                elsewhere now, or not at all), listed apart from what's due.
  GET  /api/home/store-links/   {food id: {name, url, image}} the store product usually bought, for each
                                food on the shopping list (Loblaws links built from the order's product code)
  POST /api/home/have/          {food_id} "I have it": books a sensible amount into the pantry (enough for
                                any recipe that uses it) and takes the food off the shopping list
"""
import datetime
import math
import re
import statistics

from django.db import transaction
from django.db.models import Q
from django.db.models.functions import TruncDate
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from cookbook.helper import home_aisles
from cookbook.models import Food, Ingredient, InventoryEntry, InventoryLocation, InventoryLog, MealPlan, ShoppingListEntry, Unit
from cookbook.views import home_pantry
from cookbook.views.home_pantry import PERMS, get_obj, num

AWAY = re.compile(r'travel|away|trip|vacation|holiday|cottage|out of town', re.I)
AWAY_SOON_DAYS = 4      # fresh food bought now would sit through an absence starting this soon
FRESH_DAYS = 21         # keeps this many days or fewer: fresh
BULK_DAY = 40           # more pantry adds than this in one day: an import or a stock count, not a shop
LAPSED_FACTOR = 2       # gone more than 2 usual gaps (and at least LAPSED_MIN_DAYS past due): lapsed. Online orders
LAPSED_MIN_DAYS = 21    # stopped in Sept 2026 (in-person shopping since), so old order dates alone go stale fast


def _orders(food):
    return (food.product_info or {}).get('orders') or []


def _top(path):
    return path[:Food.steplen]


def away_soon(space):
    """the next meal plan entry that looks like being away, if it starts within a few days"""
    now = timezone.now()
    plans = MealPlan.objects.filter(space=space, to_date__gte=now, from_date__lte=now + datetime.timedelta(days=AWAY_SOON_DAYS)) \
        .select_related('recipe', 'meal_type').order_by('from_date')
    for m in plans:
        # the "Away" meal type (Meal Plan: I'm away…), or an older entry titled like a trip
        if (m.meal_type and m.meal_type.name.lower() == 'away') or AWAY.search(m.title or '') or (m.recipe and AWAY.search(m.recipe.name)):
            return {'title': m.title or m.recipe.name, 'from': m.from_date.date().isoformat(), 'to': m.to_date.date().isoformat()}
    return None


def best_order(foods):
    """
    (food, order) for the product usually bought among foods: the one bought most often in the past
    year (most recent on a tie), preferring orders with a store link
    """
    year_ago = (timezone.localdate() - datetime.timedelta(days=365)).isoformat()
    best = None
    for f in foods:
        for o in _orders(f):
            dates = o.get('dates') or [o.get('last') or '']
            key = (bool(o.get('url')), sum(1 for d in dates if d >= year_ago), o.get('last') or '')
            if best is None or key > best[0]:
                best = (key, f, o)
    return (best[1], best[2]) if best else (None, None)


def link_json(food, order):
    return {'name': order.get('name') or food.name, 'url': order.get('url') or '', 'store': order.get('store') or '',
            'image': order.get('image') or (food.product_info or {}).get('image') or ''}


def pantry_purchases(space):
    """top food path -> set of dates something in that group was added to the pantry (bulk days left out)"""
    # portions split off a batch and leftovers aren't purchases (cookbook/views/home_portions.py)
    adds = InventoryLog.objects.filter(space=space, booking_type=InventoryLog.B_ADD, old_amount=0) \
        .exclude(note__startswith='split from').exclude(note__startswith='leftovers') \
        .annotate(day=TruncDate('created_at')).values_list('day', 'entry__food__path')
    rows = [(d, p) for d, p in adds if d and p]
    per_day = {}
    for d, _ in rows:
        per_day[d] = per_day.get(d, 0) + 1
    out = {}
    for d, p in rows:
        if per_day[d] <= BULK_DAY:
            out.setdefault(_top(p), set()).add(d)
    return out


def costco_link(foods):
    """a remembered Costco product (receipt import) when there are no store orders"""
    for f in foods:
        info = f.product_info or {}
        for no in reversed(info.get('costco_items') or []):
            c = (info.get('costco') or {}).get(str(no))
            if c and c.get('name'):
                return f, {'name': c['name'], 'url': c.get('url') or '', 'image': c.get('image') or info.get('image') or '', 'store': 'Costco'}
    return None, None


@api_view(['GET'])
@permission_classes(PERMS)
def restock(request):
    space = request.space
    today = timezone.localdate()
    pantry = pantry_purchases(space)
    groups = {}
    for f in Food.objects.filter(space=space).filter(Q(product_info__has_key='orders') | Q(product_info__has_key='costco_items')) \
            .select_related('supermarket_category'):
        groups.setdefault(_top(f.path), []).append(f)
    for path in pantry:
        groups.setdefault(path, [])
    stocked = {_top(p) for p in InventoryEntry.objects.filter(space=space, amount__gt=0).values_list('food__path', flat=True) if p}
    listed = {_top(p) for p in ShoppingListEntry.objects.filter(space=space, checked=False).values_list('food__path', flat=True) if p}
    tops = {f.path: f for f in Food.objects.filter(space=space, path__in=groups.keys()).select_related('supermarket_category')}
    away = away_soon(space)

    items, lapsed = [], []
    for path, foods in groups.items():
        top = tops.get(path)
        if top is None or path in stocked or path in listed:
            continue
        days = {datetime.date.fromisoformat(d) for f in foods for o in _orders(f) for d in (o.get('dates') or [o.get('last')]) if d}
        days |= pantry.get(path, set())
        days = sorted(days)
        if len(days) < 3 or (today - days[-1]).days > 400:
            continue
        every = statistics.median((b - a).days for a, b in zip(days, days[1:]))
        since = (today - days[-1]).days
        if every <= 0 or since < every * .85:
            continue
        keeps = home_aisles.storage(top)[1]
        fresh = keeps is not None and keeps <= FRESH_DAYS
        product, order = best_order(foods)
        if order is None:
            product, order = costco_link(foods)
        product, order = product or top, order or {}
        item = {
            'food': {'id': top.id, 'name': top.name, 'image': order.get('image') or (product.product_info or {}).get('image') or (top.product_info or {}).get('image') or '',
                     'aisle': top.supermarket_category.name if top.supermarket_category_id else None},
            'product': link_json(product, order),
            'every_days': round(every), 'since_days': since, 'overdue_days': max(0, round(since - every)), 'last_bought': days[-1].isoformat(),
            'times': len(days), 'recent': sum(1 for d in days if (today - d).days <= 365),
            'fresh': fresh, 'hold': bool(away and fresh),
        }
        if since > every * LAPSED_FACTOR and since - every >= LAPSED_MIN_DAYS:
            lapsed.append(item)
        elif item['recent']:
            items.append(item)
    # most overdue first (relative to how often it's bought), regulars before occasional buys
    items.sort(key=lambda i: (i['hold'], -min(i['since_days'] / i['every_days'], 4) * (1 + min(i['recent'], 10) / 10)))
    lapsed.sort(key=lambda i: i['since_days'])
    return Response({'away': away, 'items': items[:24], 'lapsed': lapsed[:40]})


@api_view(['GET'])
@permission_classes(PERMS)
def store_links(request):
    space = request.space
    on_list = {e.food_id: e.food for e in ShoppingListEntry.objects.filter(space=space, checked=False).select_related('food')}
    paths = {_top(f.path) for f in on_list.values()}
    q = Q()
    for p in paths:
        q |= Q(path__startswith=p)
    trees = {}
    if paths:
        for f in Food.objects.filter(q, space=space, product_info__has_key='orders'):
            trees.setdefault(_top(f.path), []).append(f)
    out = {}
    for fid, f in on_list.items():
        # the food itself, else its products, else the general food's group
        own = [x for x in trees.get(_top(f.path), []) if x.path.startswith(f.path)]
        product, order = best_order(own or trees.get(_top(f.path), []))
        if order and order.get('url'):
            out[fid] = link_json(product, order)
    return Response({'links': out})


def tidy(x):
    """round up to an amount you'd plausibly have: 7 -> 7, 23 -> 30, 375 -> 400, 1850 -> 1900"""
    if x <= 10:
        return math.ceil(x)
    step = 10 if x < 100 else 50 if x < 1000 else 100
    return math.ceil(x / step) * step


def have_amount(space, food):
    """(unit, amount): twice the most any recipe asks for, in the unit recipes use most sensibly; else 1 package"""
    need = {}
    for i in Ingredient.objects.filter(space=space, food=food, step__recipe__isnull=False, unit__isnull=False, amount__gt=0).select_related('unit'):
        u = need.setdefault(i.unit_id, [i.unit, 0, 0])
        u[1] = max(u[1], float(i.amount))
        u[2] += 1
    if need:
        pick = (need.get(food.preferred_unit_id)
                or next((v for v in need.values() if v[0].name.lower() in ('g', 'ml', 'kg', 'l', 'pcs')), None)
                or max(need.values(), key=lambda v: v[2]))
        return pick[0], tidy(pick[1] * 2)
    unit = food.preferred_unit or Unit.objects.filter(space=space, name__iexact='package').first()
    return unit, 1


@api_view(['POST'])
@permission_classes(PERMS)
def have(request):
    space = request.space
    try:
        food = get_obj(Food, space, request.data.get('food_id'), 'Food')
    except ValueError as e:
        return Response({'error': str(e)}, status=404)
    if food is None:
        return Response({'error': 'Food not found'}, status=404)
    unit, amount = have_amount(space, food)
    place = home_aisles.storage(food)[0]
    location = InventoryLocation.objects.filter(space=space, name__iexact=place).first() or InventoryLocation.objects.filter(space=space).order_by('id').first()
    try:
        with transaction.atomic():
            body, status = home_pantry._adjust(request, {
                'action': 'add', 'food_id': food.id, 'unit_id': unit.id if unit else None, 'amount': str(amount),
                'location_id': location.id if location else None, 'note': 'On hand (I have it)'})
            if status < 400:
                listed = ShoppingListEntry.objects.filter(space=space, food=food, checked=False)
                removed = listed.count()
                listed.delete()
    except ValueError as e:
        return Response({'error': str(e)}, status=400)
    if status >= 400:
        return Response(body, status=status)
    return Response({**body, 'amount': num(amount), 'unit': unit.name if unit else None, 'location': location.name if location else None,
                     'removed': removed, 'message': f"{body.get('message') or 'Added'}. It’s off the shopping list."})
