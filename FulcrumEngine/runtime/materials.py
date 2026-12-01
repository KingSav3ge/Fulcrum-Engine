"""Fulcrum material model: real units, food energy, recipes, gathering and crops.

All quantities are whole numbers in base units (grams, pieces, millilitres), so
the Core's exact stock conservation holds. Each material declares its precision,
the smallest amount tracked; amounts are shown as exact decimals of a display
unit ("0.715 kg", "0.5 l") and never rounded away. Values come from data/materials.json
(adopted authored approximations; see docs/engine/LIVING_WORLD_DESIGN.md).
This module only computes; it never changes a world.
"""
import copy
import json
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / 'data' / 'materials.json'
KINDS = {'mass', 'count', 'volume'}
# precision -> (kind, display unit, base units per display unit)
PRECISIONS = {'mg': ('mass', 'kg', 1_000_000), 'g': ('mass', 'kg', 1000),
              'ml': ('volume', 'l', 1000), 'piece': ('count', 'piece', 1)}
# Precisions the engine's recipes and rates can use today. Every recipe, rate and
# carry limit is written in grams, so a finer precision (mg) needs those fields
# converted before a material may adopt it.
ADOPTABLE = {'g', 'ml', 'piece'}


@lru_cache(maxsize=1)
def _load():
    data = json.loads(DATA.read_text(encoding='utf-8'))
    validate(data)
    return data


def model():
    """A copy of the validated material model."""
    return copy.deepcopy(_load())


def data():
    """The validated material model, shared and read-only: never modify it."""
    return _load()


def _int(value, name, *, allow_none=False):
    if value is None and allow_none:
        return
    assert type(value) is int and value >= 0, f'{name} must be a whole number of base units'


def validate(data):
    assert data['schema_version'] == 1 and data['base_units'] == {'mass': 'g', 'count': 'piece', 'volume': 'ml'}
    materials = data['materials']
    for key, m in materials.items():
        assert m['kind'] in KINDS, key
        assert m.get('precision') in PRECISIONS and PRECISIONS[m['precision']][0] == m['kind'], key + ' precision'
        assert m['precision'] in ADOPTABLE, f'{key}: precision {m["precision"]} is not supported by grams-based recipes yet'
        if 'food' in m:
            assert m['kind'] in ('mass', 'volume'), key
            _int(m['food']['kcal_per_kg'], key + ' kcal')
            _int(m['food']['shelf_life_days'], key + ' shelf life')
            assert m['food']['group'], key
        if m.get('item'):
            assert m['kind'] == 'count' and key in data['items'], key
    for key, value in data['daily_need_kcal'].items():
        _int(value, key)
        assert value > 0
    assert data['meals_per_day'] >= 1
    h = data['hunger']
    assert 0 < h['weak_below'] < h['hungry_below'] < h['fed_at_least'] <= 100
    for key, value in data['starvation'].items():
        _int(value, key)
    for key, s in data['structures'].items():
        for material, grams in s['materials_g'].items():
            assert material in materials and materials[material]['kind'] == 'mass', (key, material)
            _int(grams, key + ' ' + material)
        _int(s['labour_seconds'], key + ' labour')
        assert all(tool in data['items'] for tool in s['tools']), key
    for key, g in data['gathering'].items():
        assert g['output'] in materials and (g.get('input') is None or g['input'] in materials), key
        _int(g['real_g_per_hour'], key)
        _int(g['play_g_per_hour'], key)
        assert all(tool in data['items'] for tool in g['tools']), key
    for key, item in data['items'].items():
        assert key in materials and materials[key].get('item'), key
        for material, grams in item['materials_g'].items():
            assert material in materials, (key, material)
            _int(grams, key + ' ' + material)
        _int(item['wear_hours'], key + ' wear', allow_none=True)
    for key, c in data['crops'].items():
        food = c.get('food', c['seed'])
        assert c['seed'] in materials and food in materials and 'food' in materials[food], key
        for field in ('seed_g_per_100m2', 'real_days', 'play_days'):
            _int(c[field], key + ' ' + field)
        if 'food' in c:
            for field in ('real_yield_g_per_100m2', 'play_yield_g_per_100m2', 'seed_yield_g_per_100m2'):
                _int(c[field], key + ' ' + field)
        else:
            _int(c['real_yield_x'], key)
            _int(c['play_yield_x'], key)
        for value in c['labour_seconds_per_100m2'].values():
            _int(value, key + ' labour')
    _int(data['carry_limit_g_per_person'], 'carry limit')


# ---------------------------------------------------------------- food

def kcal(material, grams):
    """Energy in whole kcal for grams of a food."""
    food = _load()['materials'][material]['food']
    return grams * food['kcal_per_kg'] // 1000


def grams_for_kcal(material, energy):
    """The fewest whole grams of a food that supply at least `energy` kcal."""
    per_kg = _load()['materials'][material]['food']['kcal_per_kg']
    return -(-energy * 1000 // per_kg)


_kcal, _grams_for_kcal = kcal, grams_for_kcal


def daily_need(category):
    return _load()['daily_need_kcal'][category]


def meal_need(category):
    """One meal's share of the day's need, in kcal (rounded up)."""
    data = _load()
    return -(-data['daily_need_kcal'][category] // data['meals_per_day'])


def foods(stock):
    """Food materials present in a stock, shortest shelf life first (eat fresh food before it spoils)."""
    materials = _load()['materials']
    present = [m for m in materials if 'food' in materials[m] and stock.get(m, 0) > 0]
    return sorted(present, key=lambda m: (materials[m]['food']['shelf_life_days'], m))


def food_group(material):
    return _load()['materials'][material]['food']['group']


def spoilage(stock):
    """One day's spoilage: {food: grams lost}, at each food's daily loss rate (hundredths of a percent)."""
    materials = _load()['materials']
    lost = {}
    for m in foods(stock):
        bp = materials[m]['food'].get('spoil_bp_per_day', 0)
        q = stock[m] * bp // 10000
        if q:
            lost[m] = min(q, stock[m])
    return lost


def serve_meal(stock, categories, *, order=None, value_percent=None):
    """Plan one meal from a stock for people of the given need categories.

    Returns {'consumed': {material: grams}, 'received_kcal': [per person],
    'needed_kcal': [per person]}. Eats exactly the grams needed: a small household
    never consumes a whole sack. When food is short, everyone present gets the same
    fraction of their need. Does not change `stock`.

    `value_percent` ({material: percent}) counts some foods at part of their energy,
    such as uncooked staples under a cooking rule; a food at 0% is not eaten.
    """
    vp = value_percent or {}

    def kcal(material, grams):
        return _kcal(material, grams) * vp.get(material, 100) // 100

    def grams_for_kcal(material, energy):
        return _grams_for_kcal(material, -(-energy * 100 // vp.get(material, 100)))
    needed = [meal_need(c) for c in categories]
    total_need = sum(needed)
    available = {m: stock[m] for m in (order or foods(stock)) if stock.get(m, 0) > 0 and vp.get(m, 100) > 0}
    consumed, energy = {}, 0
    if order is None:
        # Mix the meal: an equal share from each food group present, freshest first within a group.
        groups = {}
        for m in available:
            groups.setdefault(food_group(m), []).append(m)
        share = total_need // len(groups) if groups else 0
        for members in groups.values():
            got = 0
            for m in members:
                if got >= share:
                    break
                take = min(available[m], grams_for_kcal(m, share - got))
                if take:
                    consumed[m] = take
                    available[m] -= take
                    got += kcal(m, take)
            energy += got
    for material, grams in available.items():  # top up from whatever remains
        if energy >= total_need:
            break
        take = min(grams, grams_for_kcal(material, total_need - energy))
        if take:
            consumed[material] = consumed.get(material, 0) + take
            energy += kcal(material, take)
    energy = min(energy, total_need)
    received = [energy * n // total_need if total_need else 0 for n in needed]
    return {'consumed': consumed, 'received_kcal': received, 'needed_kcal': needed}


def serve_meal_in_order(stock, categories, groups, *, value_percent=None):
    """Plan a meal where groups of people (lists of indices) eat in order.

    Each group gets its full share before the next group eats; a group that can't
    be fully fed shares what is left by need. Returns the same shape as serve_meal.
    """
    plan = serve_meal(stock, categories, value_percent=value_percent)
    available = sum(plan['received_kcal'])
    needed = plan['needed_kcal']
    received = [0] * len(categories)
    for group in groups:
        want = sum(needed[i] for i in group)
        give = min(want, available)
        for i in group:
            received[i] = give * needed[i] // want if want else 0
        available -= sum(received[i] for i in group)
    return {'consumed': plan['consumed'], 'received_kcal': received, 'needed_kcal': needed}


def day_status(received_kcal, needed_kcal):
    """'fed', 'underfed', 'hungry' or 'starving' for one day's intake."""
    h = _load()['hunger']
    percent = 100 * received_kcal // needed_kcal if needed_kcal else 100
    if percent >= h['fed_at_least']:
        return 'fed'
    if percent >= h['hungry_below']:
        return 'underfed'
    if percent >= h['weak_below']:
        return 'hungry'
    return 'starving'


# ---------------------------------------------------------------- building, gathering, crops

def structure(key):
    return copy.deepcopy(_load()['structures'][key])


def item(key):
    return copy.deepcopy(_load()['items'][key])


def missing_for(key, stock, *, kind='structure'):
    """What a stock lacks to build a structure or make an item: {material: grams or pieces}."""
    recipe = structure(key) if kind == 'structure' else item(key)
    lacking = {m: g - stock.get(m, 0) for m, g in recipe['materials_g'].items() if stock.get(m, 0) < g}
    for tool in recipe.get('tools', []):
        if stock.get(tool, 0) < 1:
            lacking[tool] = 1
    return lacking


def gather_yield(work, seconds, *, play=True):
    """Whole grams produced by `seconds` of a gathering job."""
    g = _load()['gathering'][work]
    rate = g['play_g_per_hour' if play else 'real_g_per_hour']
    return rate * seconds // 3600


def crop_plan(crop, area_m2, *, play=True):
    """Seed, harvest, growing time and labour for a crop on an area."""
    c = _load()['crops'][crop]
    seed = c['seed_g_per_100m2'] * area_m2 // 100
    if 'food' in c:
        harvest = c['play_yield_g_per_100m2' if play else 'real_yield_g_per_100m2'] * area_m2 // 100
        new_seed = c['seed_yield_g_per_100m2'] * area_m2 // 100
    else:
        harvest = seed * c['play_yield_x' if play else 'real_yield_x']
        new_seed = 0
    return {'crop': crop, 'area_m2': area_m2, 'seed': c['seed'], 'seed_g': seed, 'food': c.get('food', c['seed']),
            'harvest_g': harvest, 'seed_harvest_g': new_seed,
            'grow_seconds': c['play_days' if play else 'real_days'] * 86400,
            'labour_seconds': {k: v * area_m2 // 100 for k, v in c['labour_seconds_per_100m2'].items()}}


def precision(material):
    """The smallest amount of a material the engine tracks: 'g', 'ml' or 'piece'."""
    return _load()['materials'][material]['precision']


def amount(material, quantity):
    """An exact decimal amount in the material's display unit: (Decimal('0.715'), 'kg')."""
    assert type(quantity) is int, 'stock is whole base units'
    _, unit, per = PRECISIONS[precision(material)]
    return Decimal(quantity) / per, unit


def _plain(value):
    """A Decimal as plain text without trailing zeros or exponent: '0.715', '2', '1200'."""
    text = format(value, 'f')
    return text.rstrip('0').rstrip('.') if '.' in text else text


def amount_record(material, quantity, settings=None):
    """A JSON-safe amount for views: base units, exact decimal text and unit, and text in the player's units."""
    value, unit = amount(material, quantity)
    return {'base': quantity, 'precision': precision(material), 'amount': _plain(value), 'unit': unit,
            'text': display(material, quantity, settings)}


def display(material, quantity, settings=None):
    """A readable exact amount in the player's units (see measures.py).

    Default (metric): '0.715 kg', '1.4 kg', '2.5 t', '0.5 l', '3 pieces'. Base units
    that convert exactly are never rounded; masses of a tonne or more are in tonnes.
    """
    import measures
    assert type(quantity) is int, 'stock is whole base units'
    return measures.display(_load()['materials'][material]['kind'], quantity, settings)


def display_items(material, whole, worn=0):
    """Pieces with the one in use partly worn: display_items('sickle', 2, Decimal('0.38')) -> '1.62 pieces'."""
    value = Decimal(whole) - Decimal(worn)
    return f'{_plain(value)} piece' + ('' if value == 1 else 's')
