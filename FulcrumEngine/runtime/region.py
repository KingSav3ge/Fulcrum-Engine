"""Regions (profile region-1, needs C1.6, C1.7, C1.8 and C5.4; stage R1, 2 December 2026).

A region is the land settlements will live in. Stage R1 builds it on its own, with
no settlements: a square of land cells (1 km2 each) with real areas of land cover,
rivers and meres, finite deposits (stone, clay, iron ore, peat), resources that
regrow (standing timber, fallen wood, wild food, fish, a brine spring's salt),
wild animal populations that breed, die, hunt and are limited by the land, and a
calendar with daily weather and good and bad years.

Everything comes from a seed and replays exactly:
- generation uses its own seeded random source, as settlement_gen does;
- the running world's uncertainty (each day's weather and each year's kind) uses
  chance.py, one draw per question, so nothing is rerolled.
Stocks are whole base units (square metres, grams, heads). Fractional births and
deaths build up in thousandths and become whole animals. Every year each species
gets a record with the reason for its births and deaths. Numbers: data/region.json.

Nothing in current play calls this module, so existing worlds and saves are
unchanged; a region exists only when generate(..., profile='region-1') is called.
"""
import json
import math
import random
from functools import lru_cache
from math import isqrt
from pathlib import Path

import chance

DATA = Path(__file__).resolve().parents[1] / 'data' / 'region.json'
SCHEMA = 1


@lru_cache(maxsize=1)
def data():
    d = json.loads(DATA.read_text(encoding='utf-8'))
    assert d['schema_version'] == SCHEMA
    covers = d['cover_types']
    for size in d['sizes'].values():
        assert isqrt(size['km2']) ** 2 == size['km2'], size
    for opt in d['size_options'].values():
        assert all(s in d['sizes'] for s in opt['sizes'])
    for kind in d['kinds'].values():
        assert set(kind['cover_weight']) <= set(covers) and 'water' not in kind['cover_weight']
    sp = d['wildlife']['species']
    for key, s in sp.items():
        assert set(s['per_100km2']) <= set(covers), key
        assert len(s['birth_months']) == len(s['young_per_female_x100']), key
        assert all(type(v) is int and v >= 0 for v in s['per_100km2'].values()), key
        for prey in s.get('prey', {}):
            assert prey in sp and sp[prey]['kind'] == 'grazer' and sp[prey]['carcass_g'] > 0, (key, prey)
    assert len(d['calendar']['month_start_day']) == 12 == len(d['weather']['mean_temp_dc_by_month'])
    assert sum(d['renewables']['wild_food']['month_share_permille']) == 1000
    return d


def profiles():
    return sorted(data()['profiles'])


def _pick(rng, weighted):
    total = sum(w for _, w in weighted)
    point = rng.randrange(total)
    for value, weight in weighted:
        if point < weight:
            return value
        point -= weight
    return weighted[-1][0]


def _noise(rng, n, octaves):
    """Smooth value noise over an n x n grid, 0..1."""
    grid = [[0.0] * n for _ in range(n)]
    total = sum(w for _, w in octaves)
    for spacing, weight in octaves:
        m = n // spacing + 2
        lattice = [[rng.random() for _ in range(m)] for _ in range(m)]
        for y in range(n):
            gy, fy = divmod(y, spacing)
            ty = fy / spacing
            for x in range(n):
                gx, fx = divmod(x, spacing)
                tx = fx / spacing
                a = lattice[gy][gx] * (1 - tx) + lattice[gy][gx + 1] * tx
                b = lattice[gy + 1][gx] * (1 - tx) + lattice[gy + 1][gx + 1] * tx
                grid[y][x] += (a * (1 - ty) + b * ty) * weight / total
    lo = min(min(r) for r in grid)
    hi = max(max(r) for r in grid)
    return [[(v - lo) / (hi - lo) if hi > lo else 0.5 for v in row] for row in grid]


def _allocate(total, scores):
    """Split a whole number of square metres by score, exactly (largest remainder)."""
    keys = [k for k, s in scores.items() if s > 0]
    if not keys:
        return {}
    weight = sum(scores[k] for k in keys)
    raw = {k: total * scores[k] / weight for k in keys}
    out = {k: int(raw[k]) for k in keys}
    for k in sorted(keys, key=lambda k: (raw[k] - out[k], k), reverse=True)[:total - sum(out.values())]:
        out[k] += 1
    return {k: v for k, v in out.items() if v}


def generate(seed, size, *, profile='region-1', kind=None):
    """An empty region (no settlements) of the given size, the same for the same seed."""
    d = data()
    assert profile in d['profiles'], f'unknown region profile {profile!r}'
    prof = d['profiles'][profile]
    km2 = d['sizes'][size]['km2']
    cell_m2 = prof['cell_m2']
    side_m = isqrt(cell_m2)
    n = isqrt(km2 * 1_000_000 // cell_m2)
    rng = random.Random(f'fulcrum-region:{seed}:{size}')
    kind = kind or _pick(rng, [(k, v['weight']) for k, v in sorted(d['kinds'].items())])
    mixed = kind == 'mixed'
    kd = d['mixed_kind'] if mixed else d['kinds'][kind]
    t = d['terrain']
    height = _noise(rng, n, t['noise_octaves'])
    soil = _noise(rng, n, [[t['soil_noise_octave'], 1]])
    if mixed:
        zones = _zones(rng, n, kd)
        broad = _noise(rng, n, kd['broad_height_octaves'])  # big valleys and ridges across a large region
        b = kd['broad_height_permille'] / 1000
        elev = [[_blend_elevation(d, zones[y][x], (1 - b) * height[y][x] + b * broad[y][x]) for x in range(n)]
                for y in range(n)]
    else:
        lo_m, hi_m = kd['elevation_m']
        elev = [[lo_m + int(height[y][x] * (hi_m - lo_m)) for x in range(n)] for y in range(n)]
    cells = [(x, y) for y in range(n) for x in range(n)]

    def neighbours(x, y):
        return [(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                if (dx or dy) and 0 <= x + dx < n and 0 <= y + dy < n]

    # Water runs to the lowest neighbour; at the edge it may leave the region; a hollow holds a mere.
    down, sink = {}, set()
    for x, y in cells:
        low = min(neighbours(x, y), key=lambda c: (elev[c[1]][c[0]], c))
        on_edge = x in (0, n - 1) or y in (0, n - 1)
        if elev[low[1]][low[0]] < elev[y][x]:
            down[x, y] = low
        elif not on_edge:
            sink.add((x, y))
    acc = {c: cell_m2 for c in cells}  # upstream catchment in m2, own cell included
    inflow_km2 = rng.randint(*kd['inflow_catchment_km2'])
    edge = sorted((c for c in cells if c[0] in (0, n - 1) or c[1] in (0, n - 1)),
                  key=lambda c: (-elev[c[1]][c[0]], c))
    entry = edge[rng.randrange(max(1, len(edge) // 2))]
    if mixed:
        down, sink, order = _flood(elev, n, edge, neighbours, kd, soil)
        acc[entry] += inflow_km2 * 1_000_000
        for c in reversed(order):
            if c in down:
                acc[down[c]] += acc[c]
    else:
        for c in sorted(cells, key=lambda c: (-elev[c[1]][c[0]], c)):
            if c == entry:
                acc[c] += inflow_km2 * 1_000_000
            if c in down:
                acc[down[c]] += acc[c]
    span = max(1, max(max(r) for r in elev) - min(min(r) for r in elev))
    low_m = min(min(r) for r in elev)

    def wetness(c):
        km = acc[c] / 1_000_000
        return min(1.0, math.log(1 + km) / math.log(1 + 60)) if km > 0 else 0.0

    rows = []
    for x, y in cells:
        c = (x, y)
        km_up = acc[c] // 1_000_000
        river_m = 0
        if km_up >= t['stream_from_km2']:
            river_m = min(t['river_max_width_m'], isqrt(km_up) * t['river_width_dm_per_sqrt_km2'] // 10)
        water = river_m * side_m
        if c in sink:
            water += min(t['mere_max_m2'], km_up * t['mere_m2_per_upstream_km2'])
        water = min(water, cell_m2 // 2)
        slope = max(abs(elev[y][x] - elev[b][a]) for a, b in neighbours(x, y)) * 1000 // side_m
        st = min(1.0, slope / (2 * t['steep_from_m_per_km']))
        h = (elev[y][x] - low_m) / span
        wt = min(1.0, wetness(c) + (0.3 if c in sink else 0.0))
        so = soil[y][x] * (1 - 0.5 * h) * (1 - 0.5 * st)
        # how well each cover suits this site (terrain alone); the region's kind sets the overall mix below
        suit = {
            'arable': so * (1 - st) * max(0.05, 1 - 0.8 * wt) * (1 - h * h) + 0.01,
            'pasture': (0.5 + 0.5 * wt) * (1 - 0.5 * st) * (0.6 + 0.4 * (1 - so)),
            'woodland': (1 - 0.6 * h) * (1 - 0.4 * wt) * (0.6 + 0.4 * so),
            'heath_moor': (1 - so) * 0.5 + h * h + 0.02,
            'marsh': wt * wt * (1 - h) * (1 - st) + 0.005,
            'rock': st * st * (0.3 + h) + 0.002,
        }
        rows.append((c, km_up, river_m, water, h, wt, suit))
    if mixed:
        return _finish(d, prof, rng, seed, size, kind, kd, n, cell_m2, inflow_km2, rows, elev, soil, sink, down,
                       _mixed_cover(d, prof, rows, zones, rng), profile)
    # fit the region's overall mix to its kind: scale each cover until the land totals match the kind's shares
    # each region varies around its kind's mix (drawn once, before the land is shared out)
    jit = d['terrain']['kind_mix_variation_permille']
    mix = {k: v * (1000 + rng.randint(-jit, jit)) for k, v in sorted(kd['cover_weight'].items())}
    target = {k: v / sum(mix.values()) for k, v in mix.items()}
    factor = dict(target)
    for _ in range(prof['cover_fit_rounds']):
        have = {k: 0.0 for k in target}
        for row in rows:
            sc = {k: row[6][k] * factor[k] for k in target}
            tot = sum(sc.values()) or 1.0
            for k in target:
                have[k] += sc[k] / tot
        for k in target:
            factor[k] *= target[k] * len(rows) / have[k] if have[k] else 1.0
    return _finish(d, prof, rng, seed, size, kind, kd, n, cell_m2, inflow_km2, rows, elev, soil, sink, down,
                   [{k: row[6][k] * factor[k] for k in target} for row in rows], profile)


def _finish(d, prof, rng, seed, size, kind, kd, n, cell_m2, inflow_km2, rows, elev, soil, sink, down, all_scores,
            profile):
    t = d['terrain']
    out = []
    for (c, km_up, river_m, water, h, wt, suit), scores in zip(rows, all_scores):
        x, y = c
        cover = _allocate(cell_m2 - water, scores)
        if water:
            cover['water'] = water
        cell = {'x': x, 'y': y, 'elevation_m': elev[y][x], 'soil': int(soil[y][x] * 1000), 'cover': cover}
        if river_m:
            cell['river_m'] = river_m
            cell['flows_to'] = list(down[c]) if c in down else None  # None: it leaves the region or ends in a mere
        if c in sink:
            cell['mere'] = True
        cell['deposits'] = _deposits(rng, d, cell, high=h * 1000 >= t['high_ground_from_permille'],
                                     low_wet=wt >= 0.5 and h < 0.4, rel_h=h)
        if not cell['deposits']:
            del cell['deposits']
        ren = d['renewables']
        wood = cover.get('woodland', 0)
        if wood:
            cell['timber_g'] = wood * ren['timber']['max_g_per_m2'] * rng.randint(*ren['timber']['start_permille_of_max']) // 1000
            dw = ren['deadwood']
            cell['deadwood_g'] = wood * dw['fall_g_per_m2_of_woodland_per_year'] * 1000 // dw['rot_permille_per_year']
        if cover.get('water'):
            cell['fish_g'] = cover['water'] * ren['fish']['max_g_per_m2_of_water'] * rng.randint(*ren['fish']['start_permille_of_max']) // 1000
        flora = _flora(d, cell)
        if flora:
            cell['flora'] = flora
        out.append(cell)

    region = {'schema_version': SCHEMA, 'profile': profile, 'id': f'region:{seed}:{size}', 'seed': str(seed),
              'size': size, 'kind': kind, 'side_cells': n, 'cell_m2': cell_m2, 'inflow_catchment_km2': inflow_km2,
              'day': 0, 'cells': out, 'settlements': [],
              'weather': {'anomaly_dc': 0, 'soil_water_dmm': d['weather']['soil_water_cap_dmm'] * 6 // 10,
                          'year_kind': None, 'growth_sum': 0, 'last_index': 100, 'today': None, 'months': []},
              'wildlife': {}, 'history': [], 'records': []}
    salt = d['deposits']['salt']
    if rng.randrange(1000) < kd['salt_spring_permille']:
        lows = sorted(range(len(out)), key=lambda i: (out[i]['elevation_m'], i))
        i = lows[rng.randrange(max(1, len(lows) // 3))]
        flow = rng.randint(*salt['flow_g_per_year'])
        region['salt_spring'] = {'cell': i, 'flow_g_per_year': flow, 'stock_g': flow}
    for key, spec in d['wildlife']['species'].items():
        k = carrying_capacity_milli(region, key)
        start = k * rng.randint(600, 1000) // 1000 // 1000
        region['wildlife'][key] = {'count': start, 'capacity_milli': k, 'milli': {}, 'fed_permille': [1000, 1000, 1000],
                                   'year': _blank_year(start)}
    _settle(region, prof['settle_years_before_start'])
    return region


def _settle(region, years):
    """Run the land for some years before the story starts (with its own draws), so day 0 is a settled region."""
    if not years:
        return
    region['settling'] = True
    advance(region, years * data()['calendar']['year_days'])
    del region['settling']
    region['day'] = 0
    region['history'], region['records'] = [], []
    region['weather']['today'] = None


def _flood(elev, n, edge, neighbours, kd, wobble):
    """Water in a large region: it leaves only by the lowest stretches of the border, hollows fill until
    they spill (lakes where the fill is deep), and every cell drains along the way the water actually goes."""
    import heapq
    outlets = sorted(edge, key=lambda c: (elev[c[1]][c[0]], c))[:max(1, len(edge) * kd['outlet_permille'] // 1000)]
    filled = {c: elev[c[1]][c[0]] for c in outlets}

    def bend(c):  # on level ground, water winds by the lie of the soil rather than in straight lines
        return int(wobble[c[1]][c[0]] * 1000)
    heap = [(filled[c], bend(c), k, c) for k, c in enumerate(outlets)]
    heapq.heapify(heap)
    down, order, count = {}, [], len(heap)
    seen = set(outlets)
    while heap:
        f, _, _, c = heapq.heappop(heap)
        order.append(c)
        for nb in sorted(neighbours(*c)):
            if nb in seen:
                continue
            seen.add(nb)
            filled[nb] = max(elev[nb[1]][nb[0]], f)
            down[nb] = c
            count += 1
            heapq.heappush(heap, (filled[nb], bend(nb), count, nb))
    sink = {c for c in filled if filled[c] - elev[c[1]][c[0]] >= kd['lake_min_depth_m']}
    return down, sink, order


def _zones(rng, n, kd):
    """How upland and how wooded each part of a mixed region is (two broad maps, 0..1)."""
    up = _noise(rng, n, kd['zone_noise_octaves'])
    wood = _noise(rng, n, kd['zone_noise_octaves'])

    def squash(grid, share):  # keep about `share` of the land in the zone
        flat = sorted(v for row in grid for v in row)
        cut = flat[max(0, len(flat) - 1 - len(flat) * share // 1000)]
        return [[max(0.0, min(1.0, 0.5 + (v - cut) * 4)) for v in row] for row in grid]
    up, wood = squash(up, kd['upland_share_permille']), squash(wood, kd['wooded_share_permille'])
    return [[(up[y][x], wood[y][x]) for x in range(n)] for y in range(n)]


def _zone_weights(zone):
    u, f = zone
    return {'upland': u, 'forest': (1 - u) * f, 'vale': (1 - u) * (1 - f)}


def _blend_elevation(d, zone, h):
    lo = hi = 0.0
    for k, w in _zone_weights(zone).items():
        lo += w * d['kinds'][k]['elevation_m'][0]
        hi += w * d['kinds'][k]['elevation_m'][1]
    return int(lo + h * (hi - lo))


def _mixed_cover(d, prof, rows, zones, rng):
    """Each cell's cover scores in a mixed region: terrain suitability times its blend of the kinds' mixes."""
    jit = d['terrain']['kind_mix_variation_permille']
    mixes = {}
    for k in sorted(d['kinds']):
        m = {c: v * (1000 + rng.randint(-jit, jit)) for c, v in sorted(d['kinds'][k]['cover_weight'].items())}
        total = sum(m.values())
        mixes[k] = {c: v / total for c, v in m.items()}
    covers = sorted({c for m in mixes.values() for c in m})
    local = []
    for (c, *_rest) in rows:
        x, y = c
        w = _zone_weights(zones[y][x])
        local.append({cv: sum(w[k] * mixes[k].get(cv, 0.0) for k in w) for cv in covers})
    factor = {cv: 1.0 for cv in covers}
    for _ in range(prof['cover_fit_rounds']):
        have = {cv: 0.0 for cv in covers}
        want = {cv: 0.0 for cv in covers}
        for row, loc in zip(rows, local):
            sc = {cv: row[6][cv] * factor[cv] * loc[cv] for cv in covers}
            tot = sum(sc.values()) or 1.0
            for cv in covers:
                have[cv] += sc[cv] / tot
                want[cv] += loc[cv]
        for cv in covers:
            factor[cv] *= want[cv] / have[cv] if have[cv] else 1.0
    return [{cv: row[6][cv] * factor[cv] * loc[cv] for cv in covers} for row, loc in zip(rows, local)]


def _flora(d, cell):
    """The plant community on each kind of land in a cell, by the first rule it meets."""
    wet = bool(cell.get('river_m') or cell.get('mere'))
    out = {}
    for cover in cell['cover']:
        for rule in d['flora']['communities'].get(cover, []):
            if 'wet' in rule and rule['wet'] != wet:
                continue
            if 'high_m' in rule and cell['elevation_m'] < rule['high_m']:
                continue
            if 'low_m' in rule and cell['elevation_m'] >= rule['low_m']:
                continue
            if 'soil_min' in rule and cell['soil'] < rule['soil_min']:
                continue
            if 'soil_max' in rule and cell['soil'] > rule['soil_max']:
                continue
            out[cover] = rule['id']
            break
    return out


def flora_label(community_id):
    for rules in data()['flora']['communities'].values():
        for rule in rules:
            if rule['id'] == community_id:
                return rule['label']
    raise KeyError(community_id)


def _deposits(rng, d, cell, *, high, low_wet, rel_h):
    dep = d['deposits']
    cover = cell['cover']
    out = {}
    stone = cover.get('rock', 0) * dep['stone']['g_per_m2_of_rock']
    if high:
        stone += cover.get('heath_moor', 0) * dep['stone']['g_per_m2_of_steep_heath_moor']
    if stone:
        out['stone'] = stone
    if low_wet and rng.randrange(1000) < dep['clay']['chance_permille_low_wet_cell']:
        out['clay'] = rng.randint(*dep['clay']['pit_m2']) * dep['clay']['g_per_m2']
    iron = 0
    if cover.get('marsh') and rng.randrange(1000) < dep['iron']['bog_chance_permille_per_marsh_cell']:
        iron += cover['marsh'] * dep['iron']['bog_g_per_m2_of_marsh']
    if high and rng.randrange(1000) < dep['iron']['ironstone_chance_permille_per_high_cell']:
        iron += rng.randint(*dep['iron']['ironstone_g'])
    if iron:
        out['iron'] = iron
    peat = cover.get('marsh', 0) * dep['peat']['g_per_m2_of_marsh']
    if rel_h * 1000 >= dep['peat']['moor_from_permille']:
        peat += cover.get('heath_moor', 0) * dep['peat']['g_per_m2_of_moor']
    if peat:
        out['peat'] = peat
    return out


def _blank_year(start):
    return {'start': start, 'births': 0, 'immigrants': 0, 'died_age_illness': 0, 'died_predators': 0,
            'died_winter_hunger': 0, 'died_hungry_hunting': 0, 'kills_g': 0}


def carrying_capacity_milli(region, species):
    """How many of a species the region's land holds in an ordinary year, in thousandths of a head."""
    dens = data()['wildlife']['species'][species]['per_100km2']
    area = {}
    for cell in region['cells']:
        for cover, m2 in cell['cover'].items():
            area[cover] = area.get(cover, 0) + m2
    return sum(area.get(c, 0) * v for c, v in dens.items()) * 1000 // 100_000_000


# ---------------------------------------------------------------- weather

def _digest(region):
    before = ':before' if region.get('settling') else ''
    return f'{region["profile"]}:{region["seed"]}:{region["size"]}{before}'


def _year_kind(digest, year):
    kinds = data()['weather']['year_kinds']
    return chance.pick([(k, v['weight']) for k, v in sorted(kinds.items())], chance.draw(digest, f'year:{year}', 'year-kind'))


def _growth(temp_dc, soil_dmm, waterlogged):
    wd = data()['weather']
    lo, hi = wd['growth_from_dc'], wd['growth_full_at_dc']
    warm = 0 if temp_dc <= lo else 1000 if temp_dc >= hi else (temp_dc - lo) * 1000 // (hi - lo)
    moist_from = wd['soil_water_moist_from_dmm']
    floor = wd['dry_growth_floor_permille']
    moist = 1000 if soil_dmm >= moist_from else floor + (1000 - floor) * soil_dmm // moist_from
    g = warm * moist // 1000
    return g * wd['waterlogged_growth_permille'] // 1000 if waterlogged else g


def weather_day(state, digest, day_index, year_kind):
    """One day's weather from one set of draws; updates the running anomaly and soil water."""
    wd = data()['weather']
    cal = data()['calendar']
    doy = day_index % cal['year_days']
    month = max(i for i, s in enumerate(cal['month_start_day']) if s <= doy)
    yk = wd['year_kinds'][year_kind]
    req = f'day:{day_index}'
    noise = sum(chance.draw(digest, req, f'temp-{i}') for i in range(3)) - 15_000
    fresh = noise * wd['daily_temp_sd_dc'] * 2 // chance.SCALE
    p = wd['temp_persistence_permille']
    state['anomaly_dc'] = (state['anomaly_dc'] * p + fresh * (1000 - p)) // 1000
    temp = wd['mean_temp_dc_by_month'][month] + yk['temp_dc'] + state['anomaly_dc'] * 2
    rain = 0
    rain_odds = min(9500, wd['rain_day_permille_by_month'][month] * 10 * yk['rain_permille'] // 1000)
    if chance.succeeds(rain_odds, chance.draw(digest, req, 'rain')):
        rain = chance.pick(wd['rain_amount_dmm_weights'], chance.draw(digest, req, 'rain-amount'))
        rain = rain * yk['rain_permille'] // 1000
    soil = state['soil_water_dmm'] + rain - max(0, temp) * wd['evaporation_dmm_per_degree'] // 100
    cap = wd['soil_water_cap_dmm']
    waterlogged = soil > cap
    state['soil_water_dmm'] = max(0, min(cap, soil))
    growth = _growth(temp, state['soil_water_dmm'], waterlogged)
    return {'day_of_year': doy, 'month': month, 'temp_dc': temp, 'rain_dmm': rain, 'frost': temp < wd['frost_below_dc'],
            'waterlogged': waterlogged, 'growth_permille': growth}


@lru_cache(maxsize=1)
def reference_growth():
    """Average cumulative growth by day of year over ordinary years (the 100% mark)."""
    wd = data()['weather']
    days = data()['calendar']['year_days']
    years = wd['reference_years']
    cum = [0] * days
    for y in range(years):
        state = {'anomaly_dc': 0, 'soil_water_dmm': wd['soil_water_cap_dmm'] * 6 // 10}
        total = 0
        for doy in range(days):
            total += weather_day(state, 'region-reference', y * days + doy, 'ordinary')['growth_permille']
            cum[doy] += total
    return [max(1, c // years) for c in cum]


def growth_index(region):
    """This year's growth so far against an ordinary year, in percent (clamped)."""
    w = region['weather']
    doy = region['day'] % data()['calendar']['year_days']
    if doy == 0:
        return w['last_index']
    lo, hi = data()['weather']['growth_index_clamp']
    ref = reference_growth()[doy - 1]
    if ref < 1000:  # too early in the year to judge
        return w['last_index']
    return max(lo, min(hi, w['growth_sum'] * 100 // ref))


# ---------------------------------------------------------------- the running region

def advance(region, days):
    """Run the region forward by whole days."""
    assert type(days) is int and days >= 0
    cal = data()['calendar']
    for _ in range(days):
        doy = region['day'] % cal['year_days']
        if doy == 0:
            _start_year(region)
        if doy in cal['month_start_day']:
            _month(region, cal['month_start_day'].index(doy))
        _day(region)
        region['day'] += 1
        if region['day'] % cal['year_days'] == 0:
            _end_year(region)


def _start_year(region):
    year = region['day'] // data()['calendar']['year_days']
    w = region['weather']
    forced = region.get('forced_year_kinds', {}).get(str(year))  # a scenario's test year (R3 bad-year check)
    w['year_kind'] = forced or _year_kind(_digest(region), year)
    w['growth_sum'] = 0
    w['months'] = [{'temp_sum_dc': 0, 'days': 0, 'rain_dmm': 0, 'frost_days': 0, 'growth': 0, 'waterlogged_days': 0}
                   for _ in range(12)]
    if region.get('salt_spring'):
        region['salt_spring']['stock_g'] = region['salt_spring']['flow_g_per_year']
    for s in region['wildlife'].values():
        s['year'] = _blank_year(s['count'])
    _record(region, 'year began', f'{data()["weather"]["year_kinds"][w["year_kind"]]["label"]}: '
            + ('set by the scenario being tested' if forced else 'drawn from the year-kind weights with one replayable draw'),
            year_kind=w['year_kind'])


def _day(region):
    w = region['weather']
    today = weather_day(w, _digest(region), region['day'], w['year_kind'])
    w['today'] = today
    w['growth_sum'] += today['growth_permille']
    m = w['months'][today['month']]
    m['temp_sum_dc'] += today['temp_dc']
    m['days'] += 1
    m['rain_dmm'] += today['rain_dmm']
    m['frost_days'] += today['frost']
    m['growth'] += today['growth_permille']
    m['waterlogged_days'] += today['waterlogged']


def _whole(state, key, milli):
    """Turn thousandths of a head into whole heads, carrying the remainder."""
    total = state['milli'].get(key, 0) + milli
    state['milli'][key] = total % 1000
    return total // 1000


def _month(region, month):
    """The monthly round of wild animal life, and fish."""
    d = data()
    wl = d['wildlife']
    cal = d['calendar']
    starts = cal['month_start_day'] + [cal['year_days']]
    days = starts[month + 1] - starts[month]
    sp = wl['species']
    pop = region['wildlife']
    idx = region['weather']['last_index']
    # deaths of age, illness and accident
    for key, s in pop.items():
        dead = min(s['count'], _whole(s, 'age', s['count'] * sp[key]['mortality_permille_per_year'] * 1000 // 12000))
        s['count'] -= dead
        s['year']['died_age_illness'] += dead
    # predators hunt, larger first; a prey species loses at most a set share a month to all hunters together
    kill_room = {k: s['count'] * wl['max_kill_permille_of_prey_per_month'] // 1000 for k, s in pop.items()}
    for key in sorted((k for k in pop if sp[k]['kind'] == 'predator'), key=lambda k: -sp[k]['eats_g_per_day']):
        spec, s = sp[key], pop[key]
        whole_need = s['count'] * spec['eats_g_per_day'] * days
        own = whole_need * spec['own_forage_permille'] // 1000  # small prey and carrion, not counted
        need = whole_need - own
        got = 0
        weights = {p: w * pop[p]['count'] for p, w in spec['prey'].items() if pop[p]['count']}
        total_w = sum(weights.values())
        for prey, weight in sorted(weights.items()):
            ps = pop[prey]
            carcass = sp[prey]['carcass_g']
            want_milli = need * weight * 1000 // total_w // carcass
            kills = min(kill_room[prey], ps['count'], _whole(ps, f'eaten-by-{key}', want_milli))
            kill_room[prey] -= kills
            ps['count'] -= kills
            ps['year']['died_predators'] += kills
            got += kills * carcass
        s['year']['kills_g'] += got
        fed = 1000 if not whole_need else min(1000, (got + own) * 1000 // whole_need)
        s['fed_permille'] = (s['fed_permille'] + [fed])[-3:]
        if fed < 500 and s['count']:
            starve = min(s['count'], _whole(s, 'hungry', s['count'] * spec['hungry_death_permille_per_month'] * (500 - fed) // 500))
            s['count'] -= starve
            s['year']['died_hungry_hunting'] += starve
    # the lean end of winter: more animals than the land can feed this year starve or leave
    if month == wl['lean_month']:
        for key, s in pop.items():
            cap = _capacity_now(region, key, idx)
            if s['count'] * 1000 > cap:
                excess_milli = s['count'] * 1000 - cap
                dead = min(s['count'], _whole(s, 'lean', excess_milli * wl['lean_starve_permille_of_excess'] // 1000))
                s['count'] -= dead
                s['year']['died_winter_hunger'] += dead
    # births, slowed as the land fills (and for hunters, by how well they have eaten)
    for key, s in pop.items():
        spec = sp[key]
        if month not in spec['birth_months'] or not s['count']:
            continue
        cap = _capacity_now(region, key, idx)
        theta = spec.get('crowding_exponent', wl['crowding_exponent'])
        fill = min(1000, s['count'] * 1_000_000 // cap) if cap else 1000
        room = 1000 - fill ** theta // 1000 ** (theta - 1)
        young = spec['young_per_female_x100'][spec['birth_months'].index(month)]
        milli = s['count'] * spec['female_permille'] * young * room // 100_000
        if spec['kind'] == 'predator':
            milli = milli * (sum(s['fed_permille']) // len(s['fed_permille'])) // 1000
        born = _whole(s, 'births', milli)
        s['count'] += born
        s['year']['births'] += born
    # wanderers from beyond the region's edge into land that has room
    if month == 0:
        for key, s in pop.items():
            cap = _capacity_now(region, key, idx)
            if cap >= 2000 and s['count'] * 4000 < cap:
                n = sp[key]['immigrants']
                s['count'] += n
                s['year']['immigrants'] += n
    # fish grow toward what the water holds, in the warm months
    fish = d['renewables']['fish']
    months = region['weather']['months']
    if month:
        prev = months[month - 1]
        warmth = min(1000, 2 * prev['growth'] // max(1, prev['days']))
        for cell in region['cells']:
            if 'fish_g' in cell:
                k = cell['cover'].get('water', 0) * fish['max_g_per_m2_of_water']
                b = cell['fish_g']
                if k:
                    cell['fish_g'] = max(0, b + b * fish['growth_rate_permille_per_year'] * warmth // 12_000_000 * (k - b) // k)


def _capacity_now(region, key, idx):
    """Carrying capacity this year in thousandths: hunters are held by territory, grazers by the year's growth."""
    s = region['wildlife'][key]
    if data()['wildlife']['species'][key]['kind'] == 'predator':
        return s['capacity_milli']
    effect = data()['wildlife']['weather_effect_permille']
    return s['capacity_milli'] * (100_000 + (idx - 100) * effect) // 100_000


def _end_year(region):
    d = data()
    ren = d['renewables']
    w = region['weather']
    year = region['day'] // d['calendar']['year_days'] - 1
    lo, hi = d['weather']['growth_index_clamp']
    idx = max(lo, min(hi, w['growth_sum'] * 100 // reference_growth()[-1]))
    w['last_index'] = idx
    tim, dw = ren['timber'], ren['deadwood']
    for cell in region['cells']:
        wood = cell['cover'].get('woodland', 0)
        if not wood:
            continue
        cap = wood * tim['max_g_per_m2']
        s = cell['timber_g']
        cell['timber_g'] = min(cap, s + s * tim['growth_rate_permille_per_year'] * idx // 100_000 * (cap - s) // cap)
        cell['deadwood_g'] += (wood * dw['fall_g_per_m2_of_woodland_per_year'] * idx // 100
                               - cell['deadwood_g'] * dw['rot_permille_per_year'] // 1000)
    months = w['months']
    days = sum(m['days'] for m in months)
    entry = {'year': year, 'year_kind': w['year_kind'], 'growth_index': idx,
             'mean_temp_dc': sum(m['temp_sum_dc'] for m in months) // max(1, days),
             'rain_mm': sum(m['rain_dmm'] for m in months) // 10,
             'frost_days': sum(m['frost_days'] for m in months),
             'waterlogged_days': sum(m['waterlogged_days'] for m in months),
             'wildlife': {k: {**s['year'], 'end': s['count'], 'capacity': _capacity_now(region, k, idx) // 1000}
                          for k, s in region['wildlife'].items()},
             'timber_t': totals(region)['timber_g'] // 1_000_000,
             'fish_kg': totals(region)['fish_g'] // 1000}
    region['history'] = (region['history'] + [entry])[-region_profile(region)['history_years_kept']:]
    label = d['weather']['year_kinds'][w['year_kind']]['label']
    _record(region, 'year ended', f'{label}: growth {idx}% of an ordinary year '
            f'({entry["mean_temp_dc"] / 10:.1f} C mean, {entry["rain_mm"]} mm rain, {entry["frost_days"]} frost days)',
            year=year, growth_index=idx)
    for k, y in entry['wildlife'].items():
        label = d['wildlife']['species'][k]['label']
        died = y['died_age_illness'] + y['died_predators'] + y['died_winter_hunger'] + y['died_hungry_hunting']
        why = [f'{y["births"]} born (fewer as the land fills toward about {y["capacity"]})']
        if y['immigrants']:
            why.append(f'{y["immigrants"]} wandered in from beyond the region, finding room')
        why.append(f'{died} died: {y["died_age_illness"]} of age, illness or accident, {y["died_predators"]} taken by '
                   f'hunting animals, {y["died_winter_hunger"]} in the lean late winter (more than the land fed after '
                   f'a {idx}% growing year), {y["died_hungry_hunting"]} of hunger as hunters')
        _record(region, 'wildlife year', f'{label}: {y["start"]} to {y["end"]}; ' + '; '.join(why),
                species=k, year=year, start=y['start'], end=y['end'])


def region_profile(region):
    return data()['profiles'][region['profile']]


def _record(region, kind, reason, **extra):
    """A decision with its reason. The list is bounded; yearly history keeps the totals."""
    region['records'].append({'day': region['day'], 'kind': kind, 'reason': reason, **extra})
    cap = region_profile(region)['records_kept']
    if len(region['records']) > cap:
        del region['records'][:len(region['records']) - cap]


# ---------------------------------------------------------------- views

def totals(region):
    """Land, deposits and living stocks over the whole region, in base units."""
    cover = {c: 0 for c in data()['cover_types']}
    deposits = {}
    timber = deadwood = fish = 0
    for cell in region['cells']:
        for c, m2 in cell['cover'].items():
            cover[c] += m2
        for k, g in cell.get('deposits', {}).items():
            deposits[k] = deposits.get(k, 0) + g
        timber += cell.get('timber_g', 0)
        deadwood += cell.get('deadwood_g', 0)
        fish += cell.get('fish_g', 0)
    return {'cover_m2': cover, 'deposits_g': deposits, 'timber_g': timber, 'deadwood_g': deadwood, 'fish_g': fish,
            'salt_spring_g_per_year': region.get('salt_spring', {}).get('flow_g_per_year', 0),
            'wildlife': {k: s['count'] for k, s in region['wildlife'].items()},
            'river_cells': sum(1 for c in region['cells'] if c.get('river_m')),
            'meres': sum(1 for c in region['cells'] if c.get('mere'))}


def wild_food_g(region, cell, month=None):
    """Wild food a cell offers this month (it spoils if not gathered)."""
    d = data()
    wf = d['renewables']['wild_food']
    if month is None:
        doy = region['day'] % d['calendar']['year_days']
        month = max(i for i, s in enumerate(d['calendar']['month_start_day']) if s <= doy)
    year = sum(m2 * wf['g_per_m2_per_year'].get(c, 0) for c, m2 in cell['cover'].items())
    return year * wf['month_share_permille'][month] * growth_index(region) // 100_000


def site(region, index):
    """What one cell holds: land, water, deposits, wood, fish, this month's wild food and the animals likely there."""
    cell = region['cells'][index]
    sp = data()['wildlife']['species']
    present = {}
    for key, s in region['wildlife'].items():
        cap = region['wildlife'][key]['capacity_milli']
        here = sum(m2 * sp[key]['per_100km2'].get(c, 0) for c, m2 in cell['cover'].items()) * 1000 // 100_000_000
        if cap and s['count']:
            present[key] = s['count'] * here // cap  # whole heads usually found here
    out = {k: cell[k] for k in ('x', 'y', 'elevation_m', 'soil', 'cover') if k in cell}
    out.update({k: cell[k] for k in ('river_m', 'mere', 'deposits', 'timber_g', 'deadwood_g', 'fish_g') if k in cell})
    spring = region.get('salt_spring')
    if spring and spring['cell'] == index:
        out['salt_spring'] = dict(spring)
    out['wild_food_g_this_month'] = wild_food_g(region, cell)
    out['animals_usually_here'] = {k: v for k, v in present.items() if v}
    return out


def calendar_date(region):
    """Year (from 1), month name and day of month."""
    cal = data()['calendar']
    year, doy = divmod(region['day'], cal['year_days'])
    month = max(i for i, s in enumerate(cal['month_start_day']) if s <= doy)
    return {'year': year + 1, 'month': cal['month_names'][month], 'day': doy - cal['month_start_day'][month] + 1,
            'season': next(k for k, (a, b) in cal['seasons'].items() if (a <= doy < b if a < b else doy >= a or doy < b))}
