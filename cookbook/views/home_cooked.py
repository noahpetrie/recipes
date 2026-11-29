"""
home fork: "Cooked it": cooking takes what was used out of the pantry.

  POST /api/home/cooked/preview/   {plan_id} or {recipe_id, servings}: what to take from the pantry.
                                   A recipe: each ingredient with stock (the food itself, the products grouped
                                   under it, or a substitute), the amount scaled to the servings and converted
                                   to the batch's unit when possible (unit conversions, a food's package size).
                                   A plan without a recipe named after a pantry food (a store-bought kit): one
                                   of it. Staples (salt, oil...) are listed but not ticked.
  POST /api/home/cooked/           {items: [{entry_id, amount}], plan_id?, recipe_id?, servings?, request_id}
                                   takes each amount out through the pantry's own "remove" booking (reason
                                   consumed, logged, undoable); a recipe also gets a cook log entry ("Made").
"""
import datetime
import re
from decimal import Decimal, InvalidOperation

from django.core.cache import caches
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from cookbook.helper.permission_helper import get_household_user_ids
from cookbook.helper.unit_conversion_helper import UnitConversionHelper
from cookbook.models import CookLog, Food, Ingredient, InventoryEntry, MealPlan, Recipe, Unit
from cookbook.views import home_pantry, home_portions
from cookbook.views.home_pantry import PERMS, num, unit_json

IDEMPOTENCY_SECONDS = 15 * 60


def batches_for(space, food):
    """pantry batches that can stand in for a food: itself, products grouped under it, its substitutes; soonest to expire first"""
    q = Q(food=food) | Q(food__path__startswith=food.path, food__depth__gt=food.depth)
    subs = list(food.substitute.all()) if hasattr(food, 'substitute') else []
    for s in subs:
        q |= Q(food=s)
    qs = InventoryEntry.objects.filter(q, space=space, amount__gt=0).select_related('food', 'unit', 'inventory_location')
    return sorted(qs, key=lambda e: (e.expires is None, e.expires or timezone.localdate(), e.id))


def batch_json(e):
    return {'entry_id': e.id, 'food': e.food.name, 'amount': num(e.amount), 'unit': unit_json(e.unit),
            'location': e.inventory_location.name if e.inventory_location_id else '', 'expires': e.expires.isoformat() if e.expires else None,
            'image': (e.food.product_info or {}).get('image') or '', 'package': e.package or '', 'portion': e.portion or ''}


def convert(helper, amount, unit, food, to_unit):
    """amount of unit (for food) expressed in to_unit, or None when there's no known conversion"""
    if amount is None:
        return None
    if (unit.id if unit else None) == (to_unit.id if to_unit else None):
        return Decimal(amount)
    if unit is None or to_unit is None:
        return None
    try:
        for c in helper.get_conversions(Ingredient(amount=Decimal(amount), unit=unit, food=food, space=food.space)):
            if c.unit and c.unit.id == to_unit.id:
                return Decimal(c.amount)
    except Exception:
        return None
    return None


def portion_of(entry):
    """(amount, Unit) in each package of a packed batch ("500 g" each), or None"""
    m = re.match(r'^\s*(\d+(?:\.\d+)?)\s*([A-Za-z][\w ]*?)\s*(?:each)?\s*$', entry.portion or '')
    if not m:
        return None
    unit = Unit.objects.filter(space=entry.space, name__iexact=m.group(2)).first() or \
        Unit.objects.filter(space=entry.space, plural_name__iexact=m.group(2)).first()
    return (Decimal(m.group(1)), unit) if unit else None


def convert_packed(helper, amount, unit, food, entry):
    """what a recipe needs, in packages of a packed batch (500 g needed, bags of 468 g -> 1 bag); whole packages"""
    p = portion_of(entry)
    if not p or not p[0]:
        return None
    c = convert(helper, amount, unit, food, p[1])
    if c is None:
        c = home_portions.convert_measure(amount, unit, p[1]) if unit else None
    if c is None:
        return None
    return Decimal(max(1, round(c / p[0])))


def tidy(x):
    """a sensible amount to take: whole units for counts, 2 decimals otherwise"""
    x = Decimal(x)
    return float(round(x, 2)) if x < 10 else float(round(x))


def recipe_items(request, recipe, servings):
    space = request.space
    helper = UnitConversionHelper(space)
    staples = set(Food.objects.filter(space=space, onhand_users__id__in=get_household_user_ids(request.user_space)).values_list('id', flat=True))
    factor = Decimal(servings or recipe.servings or 1) / Decimal(recipe.servings or 1)
    needs = {}
    for ing in Ingredient.objects.filter(step__recipe=recipe, food__isnull=False, is_header=False).select_related('food', 'unit'):
        if ing.food.ignore_shopping:
            continue
        n = needs.setdefault(ing.food.id, {'food': ing.food, 'parts': []})
        n['parts'].append((Decimal(ing.amount or 0) * factor, ing.unit, ing.note or ''))
    items = []
    for n in needs.values():
        food = n['food']
        batches = batches_for(space, food)
        if not batches:
            continue
        needed_text = ' + '.join(f'{num(a):g} {(u.name if a == 1 else (u.plural_name or u.name)) if u else ""}'.strip() for a, u, _ in n['parts'] if a) or 'some'
        take, pick = None, batches[0]
        # convert what the recipe needs into the batch's unit (first batch that converts wins)
        for b in batches:
            total = Decimal(0)
            ok = True
            for a, u, _ in n['parts']:
                c = convert(helper, a, u, b.food, b.unit)
                if c is None:
                    c = convert(helper, a, u, food, b.unit)
                if c is None and b.portion:
                    c = convert_packed(helper, a, u, food, b)
                if c is None:
                    ok = False
                    break
                total += c
            if ok and total > 0:
                pick, take = b, min(total, b.amount)
                break
        staple = food.id in staples
        items.append({
            'food': {'id': food.id, 'name': food.name, 'image': (food.product_info or {}).get('image') or ''},
            'needed': needed_text, 'batches': [batch_json(b) for b in batches[:6]], 'entry_id': pick.id,
            'amount': tidy(take) if take is not None else None, 'unit': unit_json(pick.unit),
            # tick what we're sure of; staples and unconvertible amounts are left for the person
            'on': take is not None and not staple, 'staple': staple,
        })
    items.sort(key=lambda i: (not i['on'], i['food']['name'].lower()))
    return items


def plan_food(space, plan):
    title = (plan.title or '').strip()
    return Food.objects.filter(space=space, name__iexact=title).first() if title else None


@api_view(['POST'])
@permission_classes(PERMS)
def preview(request):
    space = request.space
    d = request.data
    plan = MealPlan.objects.filter(space=space, pk=d.get('plan_id')).select_related('recipe').first() if d.get('plan_id') else None
    recipe = plan.recipe if plan and plan.recipe_id else Recipe.objects.filter(space=space, pk=d.get('recipe_id')).first() if d.get('recipe_id') else None
    if recipe:
        servings = d.get('servings') or (plan.servings if plan else None) or recipe.servings
        return Response({'title': recipe.name, 'recipe_id': recipe.id, 'servings': num(Decimal(str(servings))),
                         'items': recipe_items(request, recipe, Decimal(str(servings)))})
    if plan:
        food = plan_food(space, plan)
        items = []
        if food:
            batches = batches_for(space, food)
            if batches:
                b = batches[0]
                items.append({'food': {'id': food.id, 'name': food.name, 'image': (food.product_info or {}).get('image') or ''},
                              'needed': '1', 'batches': [batch_json(x) for x in batches[:6]], 'entry_id': b.id,
                              'amount': float(min(Decimal(1), b.amount)), 'unit': unit_json(b.unit), 'on': True, 'staple': False})
        return Response({'title': plan.title, 'recipe_id': None, 'servings': None, 'items': items})
    return Response({'error': 'Nothing to cook.'}, status=400)


@api_view(['POST'])
@permission_classes(PERMS)
def cooked(request):
    space = request.space
    d = request.data
    rid = str(d.get('request_id') or '')[:64]
    cache = caches['default']
    key = f'home_cooked_req_{space.id}_{request.user.id}_{rid}'
    if rid and (hit := cache.get(key)):
        return Response(hit['body'], status=hit['status'])
    recipe = Recipe.objects.filter(space=space, pk=d.get('recipe_id')).first() if d.get('recipe_id') else None
    name = recipe.name if recipe else str(d.get('title') or '')[:64]
    taken = []
    try:
        with transaction.atomic():
            for it in (d.get('items') or [])[:100]:
                entry = InventoryEntry.objects.filter(space=space, pk=it.get('entry_id')).select_related('unit').first()
                if entry is None:
                    continue
                try:
                    amount = Decimal(str(it.get('amount')))
                except (InvalidOperation, TypeError):
                    raise ValueError('Enter amounts as numbers.')
                if amount <= 0:
                    continue
                amount = min(amount, entry.amount)
                body, status = home_pantry._adjust(request, {'action': 'remove', 'entry_id': entry.id, 'amount': str(amount),
                                                             'reason': 'consumed', 'note': f'cooked {name}'.strip()})
                if status >= 400:
                    raise ValueError(body.get('error') or 'Couldn’t take it from the pantry.')
                taken.append({'message': body.get('message'), 'log_id': body.get('log_id')})
            if recipe and d.get('log_cook', True):
                CookLog.objects.create(space=space, recipe=recipe, created_by=request.user, servings=Decimal(str(d.get('servings') or recipe.servings or 1)))
            left = None
            lo = d.get('leftovers') or {}
            if lo and Decimal(str(lo.get('portions') or 0)) > 0:
                left = home_portions.add_leftovers(request, {**lo, 'recipe_id': recipe.id if recipe else None, 'plan_id': d.get('plan_id'),
                                                             'title': lo.get('title') or (None if recipe else name)})
    except ValueError as e:
        body, status = {'error': str(e)}, 400
    else:
        body, status = {'taken': len(taken), 'items': taken, 'leftovers': left}, 200
    if rid:
        cache.set(key, {'body': body, 'status': status}, IDEMPOTENCY_SECONDS)
    return Response(body, status=status)


@api_view(['GET'])
@permission_classes(PERMS)
def expiring(request):
    """
    GET /api/home/expiring/?days=2  pantry batches best before within `days` (today included), and ones already past;
    used by the morning notification (home-site/kitchen/expiring.py)
    """
    space = request.space
    today = timezone.localdate()
    try:
        days = max(0, min(14, int(request.query_params.get('days', 2))))
    except ValueError:
        days = 2
    qs = InventoryEntry.objects.filter(space=space, amount__gt=0, expires__isnull=False, expires__lte=today + datetime.timedelta(days=days)) \
        .select_related('food', 'inventory_location').order_by('expires', 'food__name')

    def row(e):
        return {'entry_id': e.id, 'name': e.food.name, 'expires': e.expires.isoformat(), 'days': (e.expires - today).days,
                'location': e.inventory_location.name if e.inventory_location_id else ''}
    rows = [row(e) for e in qs]
    return Response({'today': today.isoformat(), 'soon': [r for r in rows if r['days'] >= 0], 'past': [r for r in rows if r['days'] < 0]})
