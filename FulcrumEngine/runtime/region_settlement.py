"""A settlement placed in its region (profile region-settle-1, stage R3, 2 December 2026, PROVISIONAL).

Until now a settlement lived on its own: its woods, reedbeds and fields offered wild
food by fixed numbers, and timber, brushwood, thatch, hay and stone could be taken
without limit. Here a settlement stands on one cell of a region and lives on the
land within its reach (reach_km in region.json 'support', 'sites'):

- What people cut, dig and gather from the land (timber, wattle, bark, brushwood,
  stone, reed for thatch, hay) comes from the region's own stocks within reach,
  nearest cell first, and is drawn down from them. When nothing is left within reach,
  nobody can take it (people.land_take). Timber and fallen wood grow back by the
  region's rules.
- The gathering grounds' wild food is what the land within reach offers that month,
  so it follows the seasons and the year's growth.
- Common pasture is limited to the grazing within reach.
- The harvest follows the region's weather (harvest_rule, waiting for the user's
  choice; the recommended one is built).

Each day the region runs one day first, then the settlement. The settlement's own
stocks are conserved by its ledger as before; what comes from the land enters it as
produced and leaves the region's cells, in whole grams. Numbers:
data/region_settlement.json. Every decision is recorded with its reason.
"""
import json
import math
from functools import lru_cache
from pathlib import Path

import people
import region
import region_support as S

DATA = Path(__file__).resolve().parents[1] / 'data' / 'region_settlement.json'
DAY = 86400


@lru_cache(maxsize=1)
def data():
    d = json.loads(DATA.read_text(encoding='utf-8'))
    assert d['schema_version'] == 1
    return d


def _reach(r, index):
    """The cells within reach of a site, nearest first."""
    n = r['side_cells']
    side = math.isqrt(r['cell_m2'])
    x, y = index % n, index // n
    return [(y + dy) * n + x + dx for dx, dy in S._ring(r, S.spec()['sites']['reach_km'] * 1000)
            if 0 <= x + dx < n and 0 <= y + dy < n]


def _cover(r, cells):
    out = {}
    for i in cells:
        for k, m2 in r['cells'][i]['cover'].items():
            out[k] = out.get(k, 0) + m2
    return out


def choose_site(r, people_count, settlements=()):
    """Where a new settlement of this many people would stand: water in or beside the cell, the founding rule
    against the settlements already there, and the most food and fuel from the land within reach (R2's
    figures), best first; ties go to the lower cell. Returns (cell, reason)."""
    sp = S.spec()['sites']
    cells = r['cells']
    n = r['side_cells']
    supply = [S.cell_supply(r, i, c['cover']) for i, c in enumerate(cells)]
    per_person = S._land_per_person(r, supply)
    wet = {i for i, c in enumerate(cells) if c.get('river_m') or c.get('mere')}
    w = sp['needs_water_within_cells']
    best = None
    for i in range(len(cells)):
        x, y = i % n, i // n
        if not any(0 <= x + dx < n and 0 <= y + dy < n and (y + dy) * n + x + dx in wet
                   for dx in range(-w, w + 1) for dy in range(-w, w + 1)):
            continue
        if not S.may_found(r, list(settlements), i, per_person, people_count):
            continue
        reach = _reach(r, i)
        fed = S._people(sum(supply[j]['food_kcal'] for j in reach), sum(supply[j]['fuel_g'] for j in reach))['people']
        if best is None or fed > best[0]:
            best = (fed, i)
    assert best, 'no site in the region obeys the founding rule'
    fed, i = best
    return i, (f'cell ({i % n}, {i // n}): water at hand, and the land within {sp["reach_km"]} km feeds about {fed} '
               f'people, the most of any site the founding rule allows')


def found(r, cast, index=None, *, profile='region-settle-3', rules=None):
    """A settlement made from a cast (settlement_gen or duchy.cast), standing on cell `index` of region r,
    or, with no index, on the best site it can choose (choose_site)."""
    prof = data()['profiles'][profile]
    chosen = None
    if index is None:
        index, chosen = choose_site(r, len(cast['people']))
    if rules:
        cast = {**cast, 'rules': {**cast.get('rules', {}), **rules}}
    near = _cover(r, _reach(r, index))
    cast = {**cast, 'site': {'woodland_permille': near.get('woodland', 0) * 1000 // max(1, sum(near.values())),
                             'cell': index}}
    assert r['day'] % region.data()['calendar']['year_days'] == 0, 'a settlement joins its region at the start of a year'
    w = people.build(cast)
    cells = _reach(r, index)
    cover = _cover(r, cells)
    rs = {'schema_version': 1, 'profile': profile, 'site': index, 'reach': cells, 'region': r, 'world': w,
          'allowance': {}, 'drawn': {}, 'records': []}
    w['land'] = {'left': {}, 'taken': {}, 'short': {}}
    if prof.get('straw_thatch'):
        w['straw_thatch'] = dict(prof['straw_thatch'])
    if prof.get('wood_trade'):
        w['wood_trade'] = {**prof['wood_trade'], 'sold': {}, 'since_day': 0}
    if prof.get('relief_work'):
        w['relief_work'] = {k: v for k, v in prof['relief_work'].items() if k != 'note'}  # region-settle-5 (proposed)
    if prof.get('classify_new_households', {}).get('enabled'):
        w['classify_new_households'] = True  # region-settle-4: a wedding's household takes the groom's family's class
    if (prof.get('migration') or {}).get('destination', {}).get('work') and w.get('labour'):
        w['labour']['unfilled'] = {}  # region-settle-4: day labour wanted but not found (migration's work test)
    g = data()['grazing_land']
    grazing = (cover.get('pasture', 0) * g['pasture_permille'] + cover.get('heath_moor', 0) * g['heath_moor_permille']) // 1000
    asked = w.get('pasture_m2', 0)
    w['pasture_m2'] = min(asked, grazing)
    _record(rs, 'common pasture set', f'the herds would use {asked // 10_000} ha; the grazing within reach is '
            f'{grazing // 10_000} ha, so the common pasture is {w["pasture_m2"] // 10_000} ha', asked_m2=asked, grazing_m2=grazing)
    fields = sum(f['area_m2'] for f in w['fields'].values())
    _record(rs, 'fields placed', f'{len(w["fields"])} fields of {fields // 10_000} ha in all, on the '
            f'{cover.get("arable", 0) // 10_000} ha of land fit for the plough within reach (play-scale fields, '
            f'several crops a year, so they need less land than real ones)', fields_m2=fields, arable_m2=cover.get('arable', 0))
    if chosen:
        _record(rs, 'site chosen', chosen, cell=index)
    _record(rs, 'settlement founded', f'on cell ({r["cells"][index]["x"]}, {r["cells"][index]["y"]}): {len(cells)} km² within '
            f'{S.spec()["sites"]["reach_km"]} km; harvest rule "{prof["harvest_rule"]}" (adopted by the user)',
            cell=index)
    _new_year(rs)
    _new_month(rs)
    _open_day(rs)
    return rs


def _record(rs, kind, reason, **extra):
    rs['records'].append({'day': rs['region']['day'], 'kind': kind, 'reason': reason, **extra})
    if len(rs['records']) > 500:
        del rs['records'][:len(rs['records']) - 500]


def _stock_of(cell, spec):
    if 'stock' in spec:
        return cell.get(spec['stock'], 0)
    return cell.get('deposits', {}).get(spec['deposit'], 0)


def _take_from(cell, spec, grams):
    if 'stock' in spec:
        cell[spec['stock']] -= grams
    else:
        cell['deposits'][spec['deposit']] -= grams


def _new_year(rs):
    """Yearly allowances (reed, hay) from the land within reach, scaled by last year's growth."""
    r = rs['region']
    cover = _cover(r, rs['reach'])
    idx = r['weather']['last_index']
    for material, spec in data()['land_draws'].items():
        if isinstance(spec, dict) and 'yearly_g_per_m2' in spec:
            rs['allowance'][material] = sum(cover.get(k, 0) * g for k, g in spec['yearly_g_per_m2'].items()) * idx // 100
    _record(rs, 'yearly allowances', 'reed and hay the land within reach gives this year, after a '
            f'{idx}% growing year: ' + ', '.join(f'{m} {v // 1_000_000} t' for m, v in sorted(rs['allowance'].items())),
            allowance=dict(rs['allowance']))


def _new_month(rs):
    """The gathering grounds' wild food this month, from the land within reach."""
    r, w = rs['region'], rs['world']
    rd = region.data()
    wf = rd['renewables']['wild_food']
    cal = rd['calendar']
    doy = r['day'] % cal['year_days']
    month = max(i for i, s in enumerate(cal['month_start_day']) if s <= doy)
    ends = (cal['month_start_day'] + [cal['year_days']])[month + 1]
    days = ends - cal['month_start_day'][month]
    cover = _cover(r, rs['reach'])
    share = S.spec()['wild_food_gathered_permille']
    idx = region.growth_index(r)
    offered = {}
    for area, kinds in data()['forage_areas'].items():
        if area == 'note' or area not in w['areas']:
            continue
        g = sum(cover.get(k, 0) * wf['g_per_m2_per_year'].get(k, 0) for k in kinds)
        month_g = g * wf['month_share_permille'][month] // 1000 * idx // 100 * share // 1000
        w['areas'][area] = {'capacity_g': month_g, 'regrow_g_per_day': month_g // days}
        offered[area] = month_g
    _record(rs, 'wild food this month', f'{cal["month_names"][month]}: what the land within reach offers at '
            f'{idx}% growth, of which people find {share // 10}%: '
            + ', '.join(f'{a} {g // 1000} kg' for a, g in offered.items()), offered_g=offered)


def _open_day(rs):
    """What the land within reach offers today, for people.land_take."""
    r, w = rs['region'], rs['world']
    left = {}
    for material, spec in data()['land_draws'].items():
        if not isinstance(spec, dict):
            continue
        if 'yearly_g_per_m2' in spec:
            left[material] = rs['allowance'].get(material, 0)
        else:
            left[material] = sum(_stock_of(r['cells'][i], spec) for i in rs['reach'])
    w['land']['left'] = left
    w['land']['taken'] = {}
    w['land']['short'] = {}
    prof = data()['profiles'][rs['profile']]
    if prof['harvest_rule'] != 'fixed':
        pct = region.growth_index(r)
        if prof['harvest_rule'] == 'softened':
            lo, hi = prof['softened_range']
            pct = max(lo, min(hi, pct))
        w['conditions']['harvest_percent'] = pct * rs.get('harvest_scale_percent', 100) // 100


def _close_day(rs):
    """Draw what was taken today from the region's cells, nearest first."""
    r, w = rs['region'], rs['world']
    for material, grams in w['land']['taken'].items():
        if not grams:
            continue
        rs['drawn'][material] = rs['drawn'].get(material, 0) + grams
        spec = data()['land_draws'][material]
        if 'yearly_g_per_m2' in spec:
            rs['allowance'][material] -= grams
            continue
        for i in rs['reach']:
            cell = r['cells'][i]
            have = _stock_of(cell, spec)
            take = min(have, grams)
            if take:
                _take_from(cell, spec, take)
                grams -= take
            if not grams:
                break
        assert grams == 0, material
    for material, n in w['land']['short'].items():
        if n and not w['land']['left'].get(material):
            _record(rs, 'nothing left within reach', f'{material}: none left on the land within reach today; '
                    f'{n} attempts to take it failed', material=material)


def _settlement_day(rs):
    """One day of a settlement, after its region's day."""
    cal = region.data()['calendar']
    doy = rs['region']['day'] % cal['year_days']
    ahead = rs.pop('ahead_s', 0)  # rise-world-1: hours the player's settlement has already lived today
    if ahead < DAY:
        people.advance(rs['world'], DAY - ahead)
    _close_day(rs)
    if doy == 0:
        _new_year(rs)
    if doy in cal['month_start_day']:
        _new_month(rs)
    _open_day(rs)


def advance(rs, days):
    """Run the region and the settlement forward by whole days, the region first each day."""
    for _ in range(days):
        region.advance(rs['region'], 1)
        _settlement_day(rs)


# ---------------------------------------------------------------- several settlements (R4)

def found_all(r, places, *, rules=None, cast_of=None, simulate=None, profile='region-settle-3'):
    """Several settlements in one region (stage R4). places: {settlement id: (cast, cell)}. Where two reaches
    overlap, each cell belongs to the nearer settlement (the lower id on a tie), so no land is counted twice.
    simulate: only these settlements are made and run here (the others still count when land is shared out)."""
    n = r['side_cells']
    cells = {sid: cell for sid, (_, cell) in places.items()}
    owner = {}
    for sid in sorted(places):
        for i in _reach(r, cells[sid]):
            d = (i % n - cells[sid] % n) ** 2 + (i // n - cells[sid] // n) ** 2
            if i not in owner or d < owner[i][0]:
                owner[i] = (d, sid)
    rw = {'schema_version': 1, 'region': r, 'places': {}}
    for sid in sorted(places):
        if simulate is not None and sid not in simulate:
            continue  # placed (its land is its own) but run in another process
        cast, cell = places[sid]
        rs = found(r, cast, cell, rules=rules, profile=profile)
        rs['reach'] = [i for i in rs['reach'] if owner[i][1] == sid]
        rs['id'] = sid
        _new_year(rs)   # allowances and wild food again, from the land that is its own
        _new_month(rs)
        _open_day(rs)
        rw['places'][sid] = rs
    if simulate is None:  # a run split over several processes cannot move people between them
        import region_migration
        region_migration.start(rw)
    return rw


def set_focus(rw, cell):
    """Where the player is (a cell index, or None for nowhere in this region). Under the 'daily_summary' detail
    rule, settlements further than full_detail_within_km run in daily summary; the rest hour by hour."""
    spec = data()['detail']
    r = rw['region']
    n = r['side_cells']
    rw['focus'] = cell
    for sid in sorted(rw['places']):
        rs = rw['places'][sid]
        far = False
        if spec['rule'] == 'daily_summary' and cell is not None:
            d2_m = ((rs['site'] % n - cell % n) ** 2 + (rs['site'] // n - cell // n) ** 2) * r['cell_m2']
            far = d2_m > (spec['full_detail_within_km'] * 1000) ** 2
        detail = 'daily_summary' if far else 'full'
        if rs['world'].get('detail', 'full') != detail:
            if far:
                rs['world']['detail'] = detail
            else:
                rs['world'].pop('detail', None)
            _record(rs, 'detail set', f"{spec['rule']} rule: the player is {'more' if far else 'no more'} than "
                    f"{spec['full_detail_within_km']} km away, so this settlement runs "
                    f"{'in daily summary' if far else 'hour by hour'}", detail=detail)


def advance_all(rw, days, after_day=None):
    """Run the region once a day, then every settlement in it, in id order. after_day(rw) runs at each day's end."""
    for _ in range(days):
        region.advance(rw['region'], 1)
        for sid in sorted(rw['places']):
            _settlement_day(rw['places'][sid])
        import region_migration
        region_migration.advance(rw)
        import region_growth
        region_growth.end_of_day(rw)
        if after_day:
            after_day(rw)


def report(rs):
    """What the settlement has taken from its land, and what is left within reach."""
    r = rs['region']
    left = {}
    for material, spec in data()['land_draws'].items():
        if isinstance(spec, dict) and 'yearly_g_per_m2' not in spec:
            key = spec.get('stock') or 'deposit:' + spec['deposit']
            left[key] = sum(_stock_of(r['cells'][i], spec) for i in rs['reach'])
    return {'reach_km2': len(rs['reach']) * r['cell_m2'] // 1_000_000,
            'drawn_kg': {k: v // 1000 for k, v in sorted(rs['drawn'].items())},
            'left_within_reach_t': {k: v // 1_000_000 for k, v in sorted(left.items())},
            'allowance_left_t': {k: v // 1_000_000 for k, v in sorted(rs['allowance'].items())},
            'pasture_ha': rs['world'].get('pasture_m2', 0) // 10_000,
            'harvest_percent_now': rs['world']['conditions']['harvest_percent'],
            'growth_last_year': r['weather']['last_index'],
            'year_kinds': [h['year_kind'] for h in r['history']][-3:]}
