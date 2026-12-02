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


def sites(r, spacing_km, levels, scenario='as_found'):
    """Where settlements could stand, spaced apart, each drawing on the land nearest it within reach.

    Candidates need water in or beside their cell. They are taken best first (most
    people the land within half the spacing could feed and warm), skipping any closer than spacing_km to
    one already taken. Each cell then belongs to the nearest site within reach. A
    site's level is the highest whose upper bound its people fit under."""
    s = spec()['sites']
    covers = land(r, scenario)
    supply = [cell_supply(r, i, c) for i, c in enumerate(covers)]
    cells = r['cells']
    reach2 = (s['reach_km'] * 1000) ** 2
    side = math.isqrt(r['cell_m2'])

    def d2(a, b):
        return ((a['x'] - b['x']) ** 2 + (a['y'] - b['y']) ** 2) * side * side

    near2 = max(side * side, (spacing_km * 500) ** 2)
    wet = {(c['x'], c['y']) for c in cells if c.get('river_m') or c.get('mere')}
    w = s['needs_water_within_cells']
    candidates = []
    for i, c in enumerate(cells):
        if not any((c['x'] + dx, c['y'] + dy) in wet for dx in range(-w, w + 1) for dy in range(-w, w + 1)):
            continue
        # judged on the land close by (within half the spacing), so central cells don't win just for being central
        food = sum(supply[j]['food_kcal'] for j, o in enumerate(cells) if d2(c, o) <= near2)
        fuel = sum(supply[j]['fuel_g'] for j, o in enumerate(cells) if d2(c, o) <= near2)
        candidates.append((_people(food, fuel)['people'], i))
    chosen = []
    gap2 = (spacing_km * 1000) ** 2
    for score, i in sorted(candidates, key=lambda t: (-t[0], t[1])):
        if all(d2(cells[i], cells[j]) >= gap2 for j in chosen):
            chosen.append(i)
    territory = {i: [] for i in chosen}
    for j, o in enumerate(cells):
        near = [(d2(cells[i], o), i) for i in chosen if d2(cells[i], o) <= reach2]
        if near:
            territory[min(near)[1]].append(j)
    out = []
    for i in chosen:
        food = sum(supply[j]['food_kcal'] for j in territory[i])
        fuel = sum(supply[j]['fuel_g'] for j in territory[i])
        p = _people(food, fuel)
        if p['people'] < s['min_people']:
            continue
        level = next(name for name, top in levels if p['people'] <= top)
        out.append({'cell': i, 'x': cells[i]['x'], 'y': cells[i]['y'], 'people': p['people'], 'limit': p['limit'],
                    'level': level, 'territory_km2': len(territory[i]) * r['cell_m2'] // 1_000_000})
    return out


def report(r, spacing_options=None, level_options=None):
    """The R2 figures for one region: people supported (as found, cleared, bad year) and sites under each option."""
    s = spec()
    spacing_options = spacing_options or s['sites']['spacing_options_km']
    level_options = level_options or s['level_options']
    out = {'as_found': support(r), 'cleared': support(r, 'cleared'),
           'drought_year': support(r, growth_index=60), 'sites': {}}
    for key, km in spacing_options.items():
        found = sites(r, km, level_options['A']['levels'])
        out['sites'][key] = {'spacing_km': km, 'count': len(found), 'people': sum(f['people'] for f in found),
                             'levels': {lk: _count_levels(found, lv['levels']) for lk, lv in level_options.items()}}
    return out


def _count_levels(found, levels):
    counts = {name: 0 for name, _ in levels}
    for f in found:
        counts[next(name for name, top in levels if f['people'] <= top)] += 1
    return counts
