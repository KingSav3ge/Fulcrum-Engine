"""Cooking: hearth meals at mealtime, fuel and the cook's hour, and weekly treats.

Numbers and rule profiles are in data/cooking.json. A world's profile is chosen in its
cast's rules (`rules: {"cooking": "cook-split-1"}`); a world or save without one keeps raw-1, the rule from
before cooking existed, so old saves keep their meaning.

At each meal, if the household has fuel and someone able to cook is at home, the
staples that the meal uses (grain, flour, pulses, meat, fish, eggs, and any vegetables
that go in the pot) are cooked into one dish, named by what is in the pot. The raw
ingredients are consumed in exact grams, water is drawn from the well, and the dish is
made and eaten at once, so nothing is left over. Without fuel or a cook, staples count
at the profile's uncooked value (0% under cook-required-1: they cannot be eaten).
"""
import json
from functools import lru_cache
from pathlib import Path

import materials

DATA = Path(__file__).resolve().parents[1] / 'data' / 'cooking.json'
HOUR, DAY = 3600, 86400


@lru_cache(maxsize=1)
def data():
    d = json.loads(DATA.read_text(encoding='utf-8'))
    validate(d)
    return d


def validate(d):
    mats = materials.data()['materials']
    assert d['schema_version'] == 1 and d['default_profile'] in d['profiles']
    for key, p in d['profiles'].items():
        if p['cook']:
            v = p['uncooked_value_percent']
            assert type(v) is int and 0 <= v <= 100, key
            for m, v in p.get('basic_value_percent', {}).items():
                assert m in d['needs_cooking'] and type(v) is int and 0 <= v <= 100, (key, m)
            if 'basic_dish' in p:
                assert mats[p['basic_dish']['id']].get('dish'), key
    for m in d['needs_cooking'] + d['into_the_pot']:
        assert 'food' in mats[m], m
    assert d['fuel']['material'] in mats and type(d['fuel']['g_per_meal']) is int
    for dish in d['hearth_dishes']:
        assert dish['id'] in mats and mats[dish['id']].get('dish'), dish['id']
        assert all(m in mats for m in dish['any_of'] + dish.get('also_any_of', []))
        assert type(dish['water_ml_per_kg']) is int
    for m in d['treats']['prefer']:
        assert 'food' in mats[m], m


def _p():
    import people
    return people


def profile(w):
    """The world's cooking profile: (name, settings)."""
    name = w.get('rules', {}).get('cooking') or data()['default_profile']
    return name, data()['profiles'][name]


def enabled(w):
    return profile(w)[1]['cook']


def _works_now(w, person, hour):
    P = _p()
    job = P.jobs()['jobs'][w['people'][person]['job']]
    return P._in_hours(hour, job['hours'])


def choose_cook(w, present, hour):
    """Someone at home able to cook: first those not at work this hour, oldest first."""
    spec = data()['cook']
    able = [p for p in present if w['people'][p]['health'] in ('well', 'weak')
            and w['people'][p]['age'] >= spec['min_age']]
    if not able:
        return None
    return min(able, key=lambda p: (_works_now(w, p, hour), -w['people'][p]['age'], p))


def plan(w, household, present, hour):
    """Before a meal: (value_percent for serve_meal, cook or None). None, None if cooking is off."""
    name, prof = profile(w)
    if not prof['cook']:
        return None, None
    fuel = data()['fuel']
    cook = None
    if w['stocks'][household].get(fuel['material'], 0) >= fuel['g_per_meal']:
        cook = choose_cook(w, present, hour)
        wanted = w['households'][household].pop('cook_next', None)  # a player said they would cook (everyday.py)
        if wanted in present and wanted in (choose_cook(w, [wanted], hour),):
            cook = wanted
    if cook:
        return {}, cook
    basic = prof.get('basic_value_percent', {})
    return {m: basic.get(m, prof['uncooked_value_percent']) for m in data()['needs_cooking']}, None


def dish_for(ingredients):
    """The hearth dish named by what is in the pot."""
    for dish in data()['hearth_dishes']:
        if any(m in ingredients for m in dish['any_of']) and (
                'also_any_of' not in dish or any(m in ingredients for m in dish['also_any_of'])):
            return dish
    return None


def cook(w, household, consumed, cook_person, hour):
    """After the meal's food is taken from store: cook the staples it used, if any.

    Spends fuel and the cook's hour, draws water, makes the dish and eats it, and
    records the decision. Returns the dish id, or None if nothing needed cooking."""
    P = _p()
    d = data()
    pot = {m: g for m, g in consumed.items() if m in d['needs_cooking'] or m in d['into_the_pot']}
    if not cook_person:
        return _basic(w, household, pot)
    if not any(m in d['needs_cooking'] for m in pot):
        return None
    dish = dish_for(pot)
    staples_g = sum(g for m, g in pot.items() if m in d['needs_cooking'])
    water = staples_g * dish['water_ml_per_kg'] // 1000
    fuel = d['fuel']
    P._consume(w, household, fuel['material'], fuel['g_per_meal'])
    draw_water(w, household, water)
    made = sum(pot.values()) + water  # 1 ml of water weighs 1 g
    P._produce(w, household, dish['id'], made)
    P._consume(w, household, dish['id'], made)
    cooked = w.setdefault('cooked', {})
    cooked[dish['id']] = cooked.get(dish['id'], 0) + made
    c = w['people'][cook_person]
    if _works_now(w, cook_person, hour):
        c['cooking_at'] = w['seconds']  # loses this working hour
    P._record(w, cook_person, f'cooked {dish["label"]}',
              f'{profile(w)[0]}: {", ".join(materials.display(m, g) for m, g in sorted(pot.items()))} '
              f'with {water} ml of water over {materials.display(fuel["material"], fuel["g_per_meal"])} of fuel',
              household=household, dish=dish['id'], grams=made, kind='cooked')
    return dish['id']


def _basic(w, household, pot):
    """No fuel or no cook: staples eaten as the profile's basic dish (grain soaked in water), at part value."""
    P = _p()
    name, prof = profile(w)
    basic = {m: g for m, g in pot.items() if m in prof.get('basic_value_percent', {})}
    if not basic or 'basic_dish' not in prof:
        return None
    dish = prof['basic_dish']
    water = sum(basic.values()) * dish['water_ml_per_kg'] // 1000
    draw_water(w, household, water)
    made = sum(basic.values()) + water
    P._produce(w, household, dish['id'], made)
    P._consume(w, household, dish['id'], made)
    cooked = w.setdefault('cooked', {})
    cooked[dish['id']] = cooked.get(dish['id'], 0) + made
    w['uncooked_meals'] = w.get('uncooked_meals', 0) + 1
    P._record(w, P.living(w, household)[0], f'ate {dish["label"]}',
              f'{name}: no fuel or nobody able to cook; {", ".join(materials.display(m, g) for m, g in sorted(basic.items()))} '
              f'soaked in {water} ml of water, at part value', household=household, dish=dish['id'], grams=made, kind='ate')
    return dish['id']


# ---------------------------------------------------------------- water (water-1)

def water_rule(w):
    """The world's stored-water profile (water-1), or None: water is then drawn when it is used, as before."""
    name = w.get('rules', {}).get('water')
    return data()['water']['profiles'][name] if name else None


def water_per_hour_ml(rule):
    return 60 // rule['trip_minutes'] * rule['litres_per_trip'] * 1000


def draw_water(w, household, ml):
    """Water for the pot: from the household's store first under water-1, the rest drawn from the well."""
    P = _p()
    if ml <= 0:
        return
    if water_rule(w):
        take = min(ml, w['stocks'][household].get('water', 0))
        if take:
            P._consume(w, household, 'water', take)
        ml -= take
        if ml:
            w['water_drawn_short_ml'] = w.get('water_drawn_short_ml', 0) + ml
    if ml:
        P._produce(w, household, 'water', ml)  # drawn from the well
        P._consume(w, household, 'water', ml)


def fetch_water(w, person, seconds):
    """Water carried home by `person` in `seconds` (water-1). Returns millilitres."""
    ml = water_per_hour_ml(water_rule(w)) * seconds // 3600
    if ml:
        _p()._produce(w, w['people'][person]['household'], 'water', ml)
    w['people'][person]['location'] = 'stream'
    return ml


def water_hour(w, person, hour):
    """Spend a planned hour fetching water (water-1). Returns True if the hour was spent."""
    rule = water_rule(w)
    p = w['people'][person]
    if not rule or p.get('water_hours', 0) <= 0 or p['health'] != 'well' or not _p()._in_hours(hour, rule['fetch_hours']):
        return False
    p['water_hours'] -= HOUR
    fetch_water(w, person, HOUR)
    return True


def _morning_water(w):
    rule = water_rule(w)
    if not rule:
        return
    P = _p()
    for household, h in w['households'].items():
        if not h['auto'] or w['stocks'][household].get('water', 0) >= rule['fetch_when_below_ml']:
            continue
        able = [p for p in P.living(w, household) if p not in w['away'] and w['people'][p]['health'] == 'well'
                and w['people'][p]['age'] >= data()['cook']['min_age'] and not w['people'][p].get('player')]
        if not able:
            continue
        fetcher = min(able, key=lambda p: (_works_now(w, p, rule['fetch_hours'][0]), -w['people'][p]['age'], p))
        w['people'][fetcher]['water_hours'] = HOUR
        P._record(w, fetcher, 'fetches water today', f'water-1: under {rule["fetch_when_below_ml"] // 1000} litres '
                  f'stored at home', kind='fetched_water')


# ---------------------------------------------------------------- fuel

def build(w):
    """Check the world's cooking profile; under a cooking profile, a household with no fuel starts with a woodpile."""
    assert profile(w)[0] in data()['profiles'], profile(w)[0]
    if not enabled(w):
        return
    fuel = data()['fuel']
    for household in w['households']:
        if not w['stocks'][household].get(fuel['material']):
            w['stocks'][household][fuel['material']] = fuel['starting_meals'] * fuel['g_per_meal']


def morning(w):
    """A household with fuel for fewer than a few meals sends someone to gather brushwood (and, under water-1,
    one short of water sends someone to fetch it)."""
    _morning_water(w)
    if not enabled(w):
        return
    P = _p()
    fuel = data()['fuel']
    low = fuel['gather_when_below_meals'] * fuel['g_per_meal']
    for household, h in w['households'].items():
        if not h['auto'] or w['stocks'][household].get(fuel['material'], 0) >= low:
            continue
        able = [p for p in P.living(w, household) if p not in w['away']
                and w['people'][p]['health'] == 'well' and w['people'][p]['age'] >= data()['cook']['min_age']]
        if not able:
            continue
        hours = fuel['gather_hours']
        gatherer = min(able, key=lambda p: (_works_now(w, p, hours[0]), -w['people'][p]['age'], p))
        w['people'][gatherer]['fuel_hours'] = HOUR
        P._record(w, gatherer, 'gathers fuel today',
                  f'{profile(w)[0]}: under {fuel["gather_when_below_meals"]} cooked meals of fuel at home', kind='gathered_fuel')


def fuel_hour(w, person, hour):
    """Spend a planned hour gathering brushwood. Returns True if the hour was spent."""
    p = w['people'][person]
    if p.get('fuel_hours', 0) <= 0 or p['health'] != 'well' or not _p()._in_hours(hour, data()['fuel']['gather_hours']):
        return False
    p['fuel_hours'] -= HOUR
    p['location'] = 'woods'
    grams = _p().land_take(w, data()['fuel']['material'], materials.gather_yield('gather_fuel', HOUR))
    if grams:
        _p()._produce(w, p['household'], data()['fuel']['material'], grams)
    return True


# ---------------------------------------------------------------- treats

def treats(w):
    """Comfortable and wealthy households buy a pie or cake each week from whoever has one spare.
    Under a feasts ordering profile (feasts.py), orders to the baker replace this."""
    import feasts
    if not enabled(w) or feasts.orders_on(w):
        return
    import production
    P = _p()
    t = data()['treats']
    if (w['seconds'] // DAY) % t['every_days'] != t['every_days'] - 1:
        return
    for household, h in w['households'].items():
        if h.get('wealth_class') not in t['wealth_classes'] or not h['auto']:
            continue
        want = t['g_per_person'] * len(P.living(w, household))
        for material in t['prefer']:
            if want <= 0:
                break
            got = production.procure(w, household, material, want, why=f'bought {material.replace("_", " ")} as a weekly treat')
            if got:
                want -= got
                label = material.replace('_', ' ')
                P._record(w, P.living(w, household)[0], f'bought {materials.display(material, got)} of {label}',
                          f'treats: {h["wealth_class"]} household, weekly', kind='bought_ingredients')
