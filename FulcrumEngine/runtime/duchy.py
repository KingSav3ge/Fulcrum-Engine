"""A named duchy to use: a region with its landscapes, trails and placed settlements (profile region-1).

The first duchy (user, 2 December 2026) is described by a plan in data/duchies/:
its seed, size and mix of country, and how many settlements of each level stand in
it, with a site near the middle kept for a future city. build() makes the region
(region.py), its animal trails (region_trails.py), and places every settlement
under the founding rule (region_support.py): at least 5 km apart (10 km for the
starting settlements wherever the land allows), outside every
other settlement's land, which grows with its size, and fed by its own land.

Each settlement is a record: where it stands, its level and people, how many
households, and the seed that makes its people with the settlement generator when
it is played (cast()). The same plan always gives the same duchy.
"""
import json
import math
import random
from functools import lru_cache
from pathlib import Path

import region
import region_support as S
import region_roads
import region_trails

DATA = Path(__file__).resolve().parents[1] / 'data' / 'duchies'


@lru_cache(maxsize=None)
def plan(duchy_id):
    p = json.loads((DATA / f'{duchy_id}.json').read_text(encoding='utf-8'))
    assert p['schema_version'] == 1 and p['id'] == duchy_id
    names = [n for n, _ in S.levels()]
    assert all(s['level'] in names for s in p['settlements'])
    return p


@lru_cache(maxsize=1)
def people_per_household_x100():
    """Average household size in the settlement generator, so households match its casts."""
    import settlement_gen
    cast = settlement_gen.generate('region-support-mix', S.spec()['need_mix_households'])
    return len(cast['people']) * 100 // len(cast['households'])


def _names(rng, parts, count):
    out = []
    while len(out) < count:
        name = rng.choice(parts['first']) + rng.choice(parts['last'])
        if name not in out:
            out.append(name)
    return out


def build(duchy_id):
    """The duchy: its region with trails and settlements in r['settlements']."""
    p = plan(duchy_id)
    r = region.generate(p['seed'], p['size'], profile=p['profile'], kind=p['kind'])
    region_trails.make(r)
    rng = random.Random(f'fulcrum-duchy:{duchy_id}')
    cells = r['cells']
    n = r['side_cells']
    side = math.isqrt(r['cell_m2'])
    supply = [S.cell_supply(r, i, c['cover']) for i, c in enumerate(cells)]
    per_person = S._land_per_person(r, supply)
    sp = S.spec()['sites']
    near = S._ring(r, max(side, sp['min_spacing_km'] * 500))
    reach = S._ring(r, sp['reach_km'] * 1000)
    at = {(c['x'], c['y']): i for i, c in enumerate(cells)}
    wet = {(c['x'], c['y']) for c in cells if c.get('river_m') or c.get('mere')}

    def around(i, offsets):
        c = cells[i]
        return [at[c['x'] + dx, c['y'] + dy] for dx, dy in offsets if (c['x'] + dx, c['y'] + dy) in at]

    def feeds(js):
        return S._people(sum(supply[j]['food_kcal'] for j in js), sum(supply[j]['fuel_g'] for j in js))['people']

    def km(i, j):
        return math.hypot(cells[i]['x'] - cells[j]['x'], cells[i]['y'] - cells[j]['y']) * side / 1000

    watered = [i for i, c in enumerate(cells)
               if any((c['x'] + dx, c['y'] + dy) in wet for dx in (-1, 0, 1) for dy in (-1, 0, 1))]
    local = {i: feeds(around(i, near)) for i in watered}
    claimed = set()

    def claim(i, people):
        radius = S.claim_radius_m(r, people, per_person)
        claimed.update(around(i, S._ring(r, max(side // 2, radius))))

    # the city site: on a good river near the middle, with the most land within reach
    cs = p['city_site']
    mid = (n - 1) / 2
    central = [i for i in watered if cells[i].get('river_m', 0) >= cs['min_river_m']
               and math.hypot(cells[i]['x'] - mid, cells[i]['y'] - mid) * side / 1000 <= cs['within_km_of_centre']]
    assert central, 'no river site near the middle of the duchy'
    city = max(central, key=lambda i: (feeds(around(i, reach)), cells[i]['river_m'], -i))
    placed = [{'id': 'city-site', 'name': None, 'level': 'city site', 'cell': city, 'people': cs['reserved_people'],
               'reserved': True}]
    claim(city, cs['reserved_people'])
    names = _names(rng, p['place_names'], sum(s['count'] for s in p['settlements']))
    count = 0
    for group in p['settlements']:
        for _ in range(group['count']):
            want = rng.randint(*group['people'])
            spot = None
            for i in (i for gap in (sp['start_spacing_km'], 0) for i in sorted(watered, key=lambda i: (-local[i], i))
                      if all(km(i, o['cell']) >= gap for o in placed)):
                c = cells[i]
                if min(c['x'], c['y'], n - 1 - c['x'], n - 1 - c['y']) * side < p['edge_margin_km'] * 1000:
                    continue
                if not S.may_found(r, placed, i, per_person, want):
                    continue
                if group['level'] == 'town' and any(km(i, o['cell']) < p['town_spacing_km'] for o in placed
                                                    if o['level'] in ('town', 'city site')):
                    continue
                if feeds([j for j in around(i, reach) if j not in claimed or j == i]) < want:
                    continue
                spot = i
                break
            assert spot is not None, f'no room for a {group["level"]} of {want}'
            count += 1
            placed.append({'id': f's{count}', 'name': names[count - 1], 'level': group['level'], 'cell': spot,
                           'people': want})
            claim(spot, want)
    out = []
    for s in placed:
        c = cells[s['cell']]
        rec = dict(s)
        rec.update({'x': c['x'], 'y': c['y'], 'elevation_m': c['elevation_m'], 'soil': c['soil'],
                    'river_m': c.get('river_m', 0), 'mere': bool(c.get('mere')),
                    'flora': {k: region.flora_label(v) for k, v in c.get('flora', {}).items()
                              if c['cover'].get(k, 0) * 10 >= r['cell_m2']},
                    'land_feeds_people': feeds(around(s['cell'], reach)),
                    'claim_radius_m': S.claim_radius_m(r, s['people'], per_person),
                    'km_from_city_site': round(km(s['cell'], city), 1)})
        if not s.get('reserved'):
            rec['households'] = max(1, s['people'] * 100 // people_per_household_x100())
            rec['settlement_seed'] = f'{duchy_id}:{s["id"]}'
            assert S.level_of(s['people']) == s['level'], s
        out.append(rec)
    r['settlements'] = out
    r['duchy'] = {'id': duchy_id, 'name': p['name']}
    region_roads.make(r, out)  # R4 (provisional): roads between the settlements
    return r


def cast(r, settlement_id):
    """The people of one settlement, made by the settlement generator from its seed (for play at R3)."""
    import settlement_gen
    s = next(x for x in r['settlements'] if x['id'] == settlement_id)
    assert not s.get('reserved'), 'the city site has nobody yet'
    return settlement_gen.generate(s['settlement_seed'], s['households'], name=s['name'])


def summary(r):
    """A short description of the duchy for people and tools."""
    tot = region.totals(r)
    area = sum(tot['cover_m2'].values())
    return {'name': r['duchy']['name'], 'km2': area // 1_000_000, 'side_km': r['side_cells'] * math.isqrt(r['cell_m2']) // 1000,
            'cover_percent': {k: round(100 * v / area, 1) for k, v in tot['cover_m2'].items()},
            'elevation_m': [min(c['elevation_m'] for c in r['cells']), max(c['elevation_m'] for c in r['cells'])],
            'widest_river_m': max(c.get('river_m', 0) for c in r['cells']),
            'cells_with_streams': tot['river_cells'], 'meres': tot['meres'],
            'deposits_t': {k: v // 1_000_000 for k, v in tot['deposits_g'].items()},
            'salt_spring': bool(r.get('salt_spring')),
            'timber_t': tot['timber_g'] // 1_000_000, 'wildlife': tot['wildlife'],
            'trail_cells': len(r['trails']['cells']), 'trails': len(r['trails']['paths']),
            'people_land_feeds': S.support(r)['people'],
            'roads': len(r.get('roads', [])), 'road_km': round(sum(x['km'] for x in r.get('roads', []))),
            'leader': region_roads.leader(r['settlements'])[1],
            'settlements': [{k: s[k] for k in ('id', 'name', 'level', 'people', 'x', 'y', 'km_from_city_site')}
                            for s in r['settlements']]}
