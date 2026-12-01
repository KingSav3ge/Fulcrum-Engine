"""Fulcrum building catalogue: homes, workplaces, shops, community buildings and roads.

Each building has a real recipe (materials in grams, labour, tools, fittings), a
footprint, capacity, what it provides, and yearly upkeep. Homes have a wealth tier.
Roads come in tiers with a cost and upkeep per 100 m and a travel speed. Settlement
tiers (hamlet, village, town) say which buildings and roads a place of that size has.
Data: data/buildings.json (authored approximations). This module only computes.
"""
import json
from functools import lru_cache
from pathlib import Path

import materials

DATA = Path(__file__).resolve().parents[1] / 'data' / 'buildings.json'
CATEGORIES = {'home', 'workplace', 'shop', 'community'}
TIER_ORDER = ['poor', 'modest', 'comfortable', 'wealthy']
# Which building a job works in, where one exists.
WORKPLACES = {'steward': 'stewards_house', 'farmer': 'barn', 'smith': 'smithy', 'carpenter': 'carpentry',
              'potter': 'pottery', 'baker': 'bakehouse', 'brewer': 'brewhouse', 'miller': 'watermill',
              'tanner': 'tannery', 'weaver': 'weaving_shed', 'butcher': 'butchers_shop', 'innkeeper': 'inn',
              'chandler': 'general_shop', 'priest': 'chapel', 'handyman': 'handyman_yard', 'dairymaid': 'dairy',
              'healer': 'healers_cottage', 'teacher': 'schoolroom', 'constable': 'watch_house', 'herder': 'shepherds_hut',
              'collier': 'charcoal_clamp', 'quarryman': 'quarry', 'mason': 'quarry'}


@lru_cache(maxsize=1)
def data():
    """The validated catalogue, shared and read-only."""
    catalogue = json.loads(DATA.read_text(encoding='utf-8'))
    validate(catalogue)
    return catalogue


def validate(catalogue):
    mats = materials.data()['materials']
    items = materials.data()['items']
    assert catalogue['schema_version'] == 1
    tiers = catalogue['affluence_tiers']
    assert [tiers[t] for t in TIER_ORDER] == sorted(tiers[t] for t in TIER_ORDER)
    for key, b in catalogue['buildings'].items():
        assert b['category'] in CATEGORIES, key
        assert type(b['footprint_m2']) is int and b['footprint_m2'] > 0, key
        for material, grams in {**b['materials_g'], **b['upkeep_per_year']['materials_g']}.items():
            assert material in mats and mats[material]['kind'] == 'mass', (key, material)
            assert type(grams) is int and grams >= 0, (key, material)
        assert type(b['labour_seconds']) is int and b['labour_seconds'] > 0, key
        assert all(tool in items for tool in b['tools']), key
        assert all(item in items and type(n) is int and n > 0 for item, n in b.get('fittings', {}).items()), key
        if b['category'] == 'home':
            assert b.get('affluence') in TIER_ORDER and b.get('dwelling_capacity', 0) > 0, key
    for key, r in catalogue['roads'].items():
        for material, grams in {**r['per_100m']['materials_g'], **r['upkeep_per_100m_per_year']['materials_g']}.items():
            assert material in mats and type(grams) is int and grams >= 0, (key, material)
        assert type(r['per_100m']['labour_seconds']) is int and r['speed_percent'] > 0, key
    for key, tier in catalogue['settlement_tiers'].items():
        for building in tier['requires'] + tier['common']:
            assert building in catalogue['buildings'], (key, building)
        assert all(road in catalogue['roads'] and type(m) is int for road, m in tier['roads'].items()), key


def building(key):
    return data()['buildings'][key]


def cost(key):
    """Everything needed to build one: materials, fittings, labour and tools."""
    b = building(key)
    return {'materials_g': dict(b['materials_g']), 'fittings': dict(b.get('fittings', {})),
            'labour_seconds': b['labour_seconds'], 'tools': list(b['tools'])}


def road_cost(tier, metres):
    r = data()['roads'][tier]
    return {'materials_g': {m: g * metres // 100 for m, g in r['per_100m']['materials_g'].items()},
            'labour_seconds': r['per_100m']['labour_seconds'] * metres // 100}


def value(stock):
    """A stock's worth in grams of barley at the published values."""
    v = materials.data()['value_in_barley']
    total = 0
    for material, q in stock.items():
        if material in v['per_kg']:
            total += q * v['per_kg'][material] // 1000
        elif material in v['per_piece']:
            total += q * v['per_piece'][material]
    return total


def affluence(wealth_g):
    tiers = data()['affluence_tiers']
    return [t for t in TIER_ORDER if wealth_g >= tiers[t]][-1]


def home_for(tier, people):
    """The best home of a wealth tier (or the nearest poorer tier) that fits the household."""
    homes = {k: b for k, b in data()['buildings'].items() if b['category'] == 'home' and k != 'manor_hall'}
    for t in reversed(TIER_ORDER[:TIER_ORDER.index(tier) + 1]):
        fitting = sorted((b['dwelling_capacity'], k) for k, b in homes.items()
                         if b['affluence'] == t and b['dwelling_capacity'] >= min(people, 8))
        if fitting:
            return fitting[0][1]
    return 'hovel'


def settlement_tier(people):
    for name, tier in sorted(data()['settlement_tiers'].items(), key=lambda kv: kv[1]['max_people']):
        if people <= tier['max_people']:
            return name
    return 'town'


def plan(cast, rng):
    """Lay out a cast's buildings and roads: homes by wealth, workplaces for jobs present,
    the community buildings its size requires, and common ones scaled to population."""
    people_n = len(cast['people'])
    tier_name = settlement_tier(people_n)
    tier = data()['settlement_tiers'][tier_name]
    scale = 1 + people_n // 1000  # road networks grow far more slowly than population
    placed, roads = {}, {road: metres * scale for road, metres in tier['roads'].items()}

    def place(kind, owner):
        key = f'b{len(placed) + 1}'
        placed[key] = {'type': kind, 'owner': owner, 'condition': 100}
        return key
    for hid, h in cast['households'].items():
        size = sum(1 for p in cast['people'].values() if p['household'] == hid)
        h['home_building'] = place(home_for(affluence(value(h['stock'])), size), hid)
    for kind in tier['requires']:
        place(kind, 'community')
    jobs_present = {p['job'] for p in cast['people'].values()}
    for job in sorted(jobs_present):
        kind = WORKPLACES.get(job)
        if kind and kind not in {b['type'] for b in placed.values()}:
            place(kind, 'community')
    for kind in tier['common']:
        count = max(1, people_n // 150) if kind in ('granary', 'byre', 'barn') else 1
        existing = sum(1 for b in placed.values() if b['type'] == kind)
        for _ in range(max(0, count - existing)):
            if rng.random() < 0.85:
                place(kind, 'community')
    return {'tier': tier_name, 'buildings': placed, 'roads': roads}


def totals(layout):
    """Material, fitting and labour totals to build a whole layout."""
    out = {'materials_g': {}, 'fittings': {}, 'labour_seconds': 0}
    for b in layout['buildings'].values():
        c = cost(b['type'])
        for m, g in c['materials_g'].items():
            out['materials_g'][m] = out['materials_g'].get(m, 0) + g
        for f, n in c['fittings'].items():
            out['fittings'][f] = out['fittings'].get(f, 0) + n
        out['labour_seconds'] += c['labour_seconds']
    for road, metres in layout['roads'].items():
        c = road_cost(road, metres)
        for m, g in c['materials_g'].items():
            out['materials_g'][m] = out['materials_g'].get(m, 0) + g
        out['labour_seconds'] += c['labour_seconds']
    return out
