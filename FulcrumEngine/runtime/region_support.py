"""What a region can support (profile region-1, stage R2, 2 December 2026).

From an empty region's land and resources (region.py), a whole-year estimate of how
many people it can feed and warm, what limits them, and where settlements could
stand and how large each could grow. These figures feed the user's decisions on
settlement caps and size levels (U7). Nothing here changes a region or any world.

Food comes from grain on land fit for the plough (real yields from
data/materials.json, one harvest a year, a share left fallow), from animals on
grazing land, and from wild food, game and fish taken at a rate the land renews.
Fuel comes from managed woodland (fallen wood plus timber's best yearly growth) and
peat spread over many years. People's needs are the engine's daily needs averaged
over a generated settlement. Numbers: data/region.json, section "support".
"""
import math
from functools import lru_cache

import materials
import region

YEAR_DAYS = 365


def spec():
    return region.data()['support']


@lru_cache(maxsize=1)
def mean_need_kcal():
    """Average daily need per person over a generated settlement's ages and jobs."""
    import settlement_gen
    need = materials.data()['daily_need_kcal']
    cast = settlement_gen.generate('region-support-mix', spec()['need_mix_households'])
    people = list(cast['people'].values())
    return sum(need[p['need']] for p in people) // len(people)


@lru_cache(maxsize=1)
def grain_kcal_per_m2():
    """Net food from a square metre of land fit for the plough, in an ordinary year, after seed, fallow and loss."""
    import settlement_gen
    s = spec()
    crops = materials.data()['crops']
    mats = materials.data()['materials']
    total = weight = 0
    for crop, w in settlement_gen.CROPS:
        c = crops[crop]
        net_g_per_100m2 = c['seed_g_per_100m2'] * (c['real_yield_x'] - 1)
        total += w * net_g_per_100m2 * mats[c.get('food', crop)]['food']['kcal_per_kg'] // 1000
        weight += w
    per_100m2 = total // weight
    return per_100m2 * s['cropped_permille_of_arable'] * (1000 - s['grain_lost_permille']) // 100_000_000


def _wood_g_per_m2():
    ren = region.data()['renewables']
    best_growth = ren['timber']['max_g_per_m2'] * ren['timber']['growth_rate_permille_per_year'] // 4000
    return best_growth + ren['deadwood']['fall_g_per_m2_of_woodland_per_year']


def _slopes(r):
    n = r['side_cells']
    elev = {(c['x'], c['y']): c['elevation_m'] for c in r['cells']}
    side_km_x1000 = math.isqrt(r['cell_m2'])
    out = []
    for c in r['cells']:
        x, y = c['x'], c['y']
        near = [elev[x + dx, y + dy] for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                if (dx or dy) and 0 <= x + dx < n and 0 <= y + dy < n]
        out.append(max(abs(c['elevation_m'] - e) for e in near) * 1000 // side_km_x1000)
    return out


def land(r, scenario='as_found'):
    """Each cell's cover for a scenario: as found, or cleared (good woodland made into fields)."""
    covers = [dict(c['cover']) for c in r['cells']]
    if scenario == 'as_found':
        return covers
    assert scenario == 'cleared', scenario
    cl = spec()['cleared']
    slopes = _slopes(r)
    area = len(r['cells']) * r['cell_m2']
    wood = sum(c.get('woodland', 0) for c in covers)
    keep = area * cl['keep_woodland_permille'] // 1000
    order = sorted((i for i, c in enumerate(r['cells'])
                    if c['soil'] >= cl['min_soil'] and slopes[i] <= cl['max_slope_m_per_km'] and covers[i].get('woodland')),
                   key=lambda i: (-r['cells'][i]['soil'], i))
    for i in order:
        if wood <= keep:
            break
        take = min(covers[i]['woodland'], wood - keep)
        covers[i]['woodland'] -= take
        covers[i]['arable'] = covers[i].get('arable', 0) + take
        if not covers[i]['woodland']:
            del covers[i]['woodland']
        wood -= take
    return covers


def cell_supply(r, index, cover, growth_index=100):
    """A year's food (kcal) and fuel (grams) a cell gives, by source."""
    s = spec()
    cell = r['cells'][index]
    rd = region.data()
    arable = cover.get('arable', 0)
    grain = arable * grain_kcal_per_m2() * growth_index // 100
    graze_m2 = dict(cover)
    draught = arable * s['draught_pasture_m2_per_m2_arable_permille'] // 1000
    graze_m2['pasture'] = max(0, graze_m2.get('pasture', 0) - draught)
    grazing = sum(m2 * s['grazing_kcal_per_m2_per_year'].get(k, 0) for k, m2 in graze_m2.items()) * growth_index // 100
    if draught > cover.get('pasture', 0):  # oxen graze the rough land when pasture runs short
        grazing = max(0, grazing - (draught - cover.get('pasture', 0)) * s['grazing_kcal_per_m2_per_year']['pasture'] * growth_index // 100)
    wf = rd['renewables']['wild_food']
    wild_g = sum(m2 * wf['g_per_m2_per_year'].get(k, 0) for k, m2 in cover.items()) * growth_index // 100
    wild = wild_g * s['wild_food_gathered_permille'] // 1000 * s['wild_food_kcal_per_kg'] // 1000
    game = 0
    for key, sp in rd['wildlife']['species'].items():
        if sp['kind'] != 'grazer':
            continue
        heads_milli = sum(m2 * sp['per_100km2'].get(k, 0) for k, m2 in cover.items()) * 1000 // 100_000_000
        game += heads_milli * s['game_taken_permille_of_capacity'] // 1000 * sp['carcass_g'] // 1000 * s['game_kcal_per_kg'] // 1000
    game = game * growth_index // 100
    fish = cover.get('water', 0) * rd['renewables']['fish']['max_g_per_m2_of_water'] * s['fish_taken_permille_of_max_per_year'] // 1000 \
        * s['fish_kcal_per_kg'] // 1000
    wood = cover.get('woodland', 0) * _wood_g_per_m2()
    peat = cell.get('deposits', {}).get('peat', 0) * s['peat_fuel_permille'] // 1000 // s['peat_years']
    return {'grain': grain, 'grazing': grazing, 'wild_food': wild, 'game': game, 'fish': fish,
            'food_kcal': grain + grazing + wild + game + fish, 'wood_g': wood, 'peat_g': peat, 'fuel_g': wood + peat}


def _people(food_kcal, fuel_g):
    s = spec()
    by_food = food_kcal // (mean_need_kcal() * YEAR_DAYS)
    by_fuel = fuel_g // s['fuel_g_per_person_per_year']
    return {'by_food': by_food, 'by_fuel': by_fuel, 'people': min(by_food, by_fuel),
            'limit': 'food' if by_food <= by_fuel else 'fuel'}


def support(r, scenario='as_found', growth_index=100):
    """How many people the whole region feeds and warms, and the sources of its food and fuel."""
    covers = land(r, scenario)
    total = {}
    for i, cover in enumerate(covers):
        for k, v in cell_supply(r, i, cover, growth_index).items():
            total[k] = total.get(k, 0) + v
    out = _people(total['food_kcal'], total['fuel_g'])
    km2 = len(r['cells']) * r['cell_m2'] // 1_000_000
    out.update({'scenario': scenario, 'growth_index': growth_index, 'km2': km2,
                'people_per_km2': out['people'] // km2,
                'food_share_permille': {k: total[k] * 1000 // max(1, total['food_kcal'])
                                        for k in ('grain', 'grazing', 'wild_food', 'game', 'fish')},
                'arable_m2': sum(c.get('arable', 0) for c in covers),
                'woodland_m2': sum(c.get('woodland', 0) for c in covers)})
    return out


def levels():
    """The settlement size levels: [(name, most people), ...]."""
    return spec()['levels']['levels']


def level_of(people):
    return next(name for name, top in levels() if people <= top)


def _grid(r):
    n = r['side_cells']
    side = math.isqrt(r['cell_m2'])
    return n, side


def _ring(r, reach):
    """Cell offsets within reach metres of a cell's centre, nearest first."""
    n, side = _grid(r)
    k = reach // side
    out = [(dx * dx + dy * dy, dx, dy) for dx in range(-k, k + 1) for dy in range(-k, k + 1)
           if (dx * dx + dy * dy) * side * side <= reach * reach]
    return [(dx, dy) for _, dx, dy in sorted(out)]


def claim_radius_m(r, people, land_m2_per_person):
    """The radius of the land a settlement of this many people claims around its centre."""
    s = spec()['sites']
    area = people * land_m2_per_person * s['claim_permille_of_need'] // 1000
    return math.isqrt(area * 1000 // 3142)


def _land_per_person(r, supply):
    """Square metres of this region's land it takes to feed and warm one person, on average."""
    food = sum(c['food_kcal'] for c in supply)
    fuel = sum(c['fuel_g'] for c in supply)
    people = max(1, _people(food, fuel)['people'])
    return len(r['cells']) * r['cell_m2'] // people


def may_found(r, settlements, index, land_m2_per_person, people=None):
    """The founding rule (user, 2 December 2026): at least min_spacing_km from every settlement's centre,
    and outside the land each one claims, which grows with its size, so a new settlement must stand
    further from a larger one. The new settlement's own claim must fit too."""
    s = spec()['sites']
    people = s['founded_people'] if people is None else people
    cell = r['cells'][index]
    _, side = _grid(r)
    mine = claim_radius_m(r, people, land_m2_per_person)
    for other in settlements:
        o = r['cells'][other['cell']]
        dist = math.isqrt(((cell['x'] - o['x']) ** 2 + (cell['y'] - o['y']) ** 2) * side * side)
        theirs = claim_radius_m(r, other['people'], land_m2_per_person)
        if dist < max(s['min_spacing_km'] * 1000, theirs + mine):
            return False
    return True


def sites(r, scenario='as_found', grown=False, existing=()):
    """Where settlements could be founded under the founding rule, best sites first.

    Candidates need water in or beside their cell, and are judged by the land within
    half the minimum spacing. With grown=False every settlement is newly founded
    (founded_people each), which gives the most settlements the rule allows: the cap.
    With grown=True each settlement grows, before the next is founded, to what the
    unclaimed land within reach feeds, and claims land in proportion; later
    settlements must then stand further off. existing: settlements already there
    ({'cell', 'people'}), which new ones must keep clear of; they are not returned."""
    s = spec()['sites']
    covers = land(r, scenario)
    supply = [cell_supply(r, i, c) for i, c in enumerate(covers)]
    per_person = _land_per_person(r, supply)
    cells = r['cells']
    n, side = _grid(r)
    at = {(c['x'], c['y']): i for i, c in enumerate(cells)}
    wet = {(c['x'], c['y']) for c in cells if c.get('river_m') or c.get('mere')}
    w = s['needs_water_within_cells']
    near = _ring(r, max(side, s['min_spacing_km'] * 500))
    reach = _ring(r, s['reach_km'] * 1000)
    candidates = []
    for i, c in enumerate(cells):
        if not any((c['x'] + dx, c['y'] + dy) in wet for dx in range(-w, w + 1) for dy in range(-w, w + 1)):
            continue
        js = [at[c['x'] + dx, c['y'] + dy] for dx, dy in near if (c['x'] + dx, c['y'] + dy) in at]
        score = _people(sum(supply[j]['food_kcal'] for j in js), sum(supply[j]['fuel_g'] for j in js))['people']
        candidates.append((score, i))
    claimed = set()
    out = []
    there = [{'cell': e['cell'], 'people': e['people']} for e in existing]
    for _, i in sorted(candidates, key=lambda t: (-t[0], t[1])):
        if not may_found(r, there + out, i, per_person):
            continue
        c = cells[i]
        if grown:
            js = [at[c['x'] + dx, c['y'] + dy] for dx, dy in reach
                  if (c['x'] + dx, c['y'] + dy) in at and at[c['x'] + dx, c['y'] + dy] not in claimed]
            people = _people(sum(supply[j]['food_kcal'] for j in js), sum(supply[j]['fuel_g'] for j in js))['people']
            if people < s['min_people'] or not may_found(r, there + out, i, per_person, people):
                # grow only as far as the neighbours' land allows
                while people > s['founded_people'] and not may_found(r, there + out, i, per_person, people):
                    people = people * 9 // 10
                if people < s['min_people']:
                    continue
            radius = claim_radius_m(r, people, per_person)
            for dx, dy in _ring(r, max(side // 2, radius)):
                j = at.get((c['x'] + dx, c['y'] + dy))
                if j is not None:
                    claimed.add(j)
        else:
            people = s['founded_people']
        out.append({'cell': i, 'x': c['x'], 'y': c['y'], 'people': people, 'level': level_of(people),
                    'claim_radius_m': claim_radius_m(r, people, per_person)})
    return out


def report(r):
    """The R2 figures for one region: people supported (as found, cleared, drought) and settlements under the founding rule."""
    out = {'as_found': support(r), 'cleared': support(r, 'cleared'), 'drought_year': support(r, growth_index=60)}
    cap = sites(r)
    grown = sites(r, grown=True)
    out['cap'] = len(cap)
    out['grown'] = {'count': len(grown), 'people': sum(g['people'] for g in grown), 'levels': _count_levels(grown)}
    return out


def _count_levels(found):
    counts = {name: 0 for name, _ in levels()}
    for f in found:
        counts[f['level']] += 1
    return counts
