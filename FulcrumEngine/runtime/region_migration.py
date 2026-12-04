"""People moving between a region's settlements (user rule, 2 December 2026: "Both").

Young adults leave home for marriage or service, and hungry households move to where there is food or work.
The rule's numbers are in region_settlement.json, profile 'region-settle-2', 'migration' (Claude's, for review).
Under region-settle-3 newcomers get help first (user, 2 December 2026): a household that has just moved in is not
counted toward moving on again for its first 'newcomers' 'grace_days' there.

Each settlement keeps its own books. What movers carry leaves one settlement's ledger as consumed and enters
the other's as produced, both recorded as migration, so each world still conserves every stock and the
region's totals are kept in rw['migration']['carried'].

A mover is taken out of the old settlement's life (marked alive=False, health 'dead', with moved_to naming
where they went: count deaths as `not alive and not moved_to`) and becomes a new person in the new one, with
the same name, age, stats, skills and traits. Kin within a household that moves together stay kin; ties to
those left behind are not carried across (one settlement cannot see another's people).
"""
import copy
import math

import chance
import demography
import animals
import materials
import people as P

DAY = 86400


def spec(rw):
    import region_settlement as RS
    sid = next(iter(sorted(rw['places'])), None)
    profile = rw['places'][sid]['profile'] if sid else None
    return RS.data()['profiles'].get(profile, {}).get('migration') if profile else None


def start(rw):
    """Turn migration on for a region run whose settlements' profile has the rule."""
    if spec(rw) and 'migration' not in rw:
        rw['migration'] = {'short_run': {}, 'moves': [], 'carried': {}, 'feeds': {}}
        import region_support as S
        r = rw['region']
        for sid, rs in sorted(rw['places'].items()):
            supply = [S.cell_supply(r, i, r['cells'][i]['cover']) for i in rs['reach']]
            rw['migration']['feeds'][sid] = S._people(sum(c['food_kcal'] for c in supply),
                                                      sum(c['fuel_g'] for c in supply))['people']


def _km(rw, a, b):
    r = rw['region']
    n = r['side_cells']
    side = math.isqrt(r['cell_m2'])
    sa, sb = rw['places'][a]['site'], rw['places'][b]['site']
    return math.isqrt(((sa % n - sb % n) ** 2 + (sa // n - sb // n) ** 2) * side * side) // 1000


def _alive(w):
    return sum(1 for p in w['people'].values() if p['alive'])


def _short_permille(w):
    hs = [h for h, v in w['households'].items() if v['auto'] and P.living(w, h)]
    return 1000 * sum(P.food_days_x10(w, h) < 50 for h in hs) // max(1, len(hs))


def _work_room(w, d):
    """region-settle-4: people the place's unfilled day-labour demand could take (see 'work' in the data)."""
    spec = d.get('work')
    if not spec or not w.get('labour'):
        return 0
    day = w['seconds'] // DAY
    unfilled = w['labour'].get('unfilled', {})
    wanted = sum(n for k, n in unfilled.items() if day - int(k) < spec['unfilled_days'])
    return wanted * spec['people_per_worker'] // spec['unfilled_days']


def _destinations(rw, sid, s, incoming=None):
    """Settlements within a day's walk with spare land or work, nearest first. incoming: {settlement: people}
    already moving there today (region-settle-4 counts them together)."""
    out = []
    d = s['destination']
    for other in sorted(rw['places']):
        if other == sid:
            continue
        km = _km(rw, sid, other)
        w = rw['places'][other]['world']
        coming = (incoming or {}).get(other, 0) if d.get('count_same_day') else 0
        room = rw['migration']['feeds'][other] + _work_room(w, d)
        if d.get('new_settlement_closed_days') and _founded_within(rw, other, d['new_settlement_closed_days']):
            continue  # region-settle-4: a new settlement has harvested nothing yet
        cap = d.get('max_newcomers_percent_per_year')
        if cap is not None and not _can_absorb(rw, other, w, coming, cap):
            continue  # region-settle-5 (proposed): a place can carry only so many newcomers in a year
        if (km <= s['day_walk_km'] and _short_permille(w) <= d['max_short_permille']
                and _alive(w) + coming < room):
            out.append((km, other))
    return [o for _, o in sorted(out)]


def _arrivals(rw, sid):
    """People who moved into sid over the last 365 days (region-settle-5 keeps this count)."""
    day = rw['region']['day']
    log = rw['migration'].setdefault('arrivals', {}).setdefault(sid, [])
    log[:] = [(d, n) for d, n in log if day - d < 365]
    return sum(n for _, n in log)


def _arrived(rw, sid, n):
    if (spec(rw) or {}).get('destination', {}).get('max_newcomers_percent_per_year') is not None:
        rw['migration'].setdefault('arrivals', {}).setdefault(sid, []).append((rw['region']['day'], n))


def _can_absorb(rw, sid, w, coming, cap):
    recent = _arrivals(rw, sid) + coming
    return recent == 0 or recent * 100 < _alive(w) * cap


def _founded_within(rw, sid, days):
    meta = next((m for m in rw['region']['settlements'] if m['id'] == sid), {})
    return 'founded_day' in meta and rw['region']['day'] - meta['founded_day'] < days


def _tied(w):
    """People who stay put: officers, servants, farm workers, players and anyone away."""
    g = w.get('governance', {})
    tied = {g.get('leader'), *g.get('council', [])}
    tied |= set((w.get('labour') or {}).get('servants', {}))
    farm = (w.get('plots') or {}).get('farm') or {}
    tied |= set(farm.get('workers', {}))
    tied |= set(w['away'])
    tied |= {pid for pid, p in w['people'].items() if p['player']}
    return tied


def advance(rw):
    """Once a day, after every settlement's day."""
    if 'migration' not in rw:
        return
    s = spec(rw)
    day = rw['region']['day']
    grace = (s.get('newcomers') or {}).get('grace_days', 0)  # region-settle-3 on; 0 before it
    incoming = {}  # region-settle-4: people moving to each place today
    for sid in sorted(rw['places']):
        w = rw['places'][sid]['world']
        tied = _tied(w)
        run = rw['migration']['short_run'].setdefault(sid, {})
        # hungry households
        arrived = rw['migration'].get('arrived', {}).get(sid, {})
        for hid in sorted(w['households']):
            h = w['households'][hid]
            members = P.living(w, hid)
            if not h['auto'] or not members:
                run.pop(hid, None)
                continue
            if grace and day - arrived.get(hid, -grace) < grace:
                run.pop(hid, None)  # newcomers get help first (user, 2 December 2026): these days count as fed
                continue
            if P.food_days_x10(w, hid) < s['hungry']['short_below_food_days'] * 10:
                run[hid] = run.get(hid, 0) + 1
            else:
                run.pop(hid, None)
            if run.get(hid, 0) >= s['hungry']['short_days'] and not tied & set(members):
                where = _destinations(rw, sid, s, incoming)
                if where:
                    incoming[where[0]] = incoming.get(where[0], 0) + len(members)
                    _move_household(rw, sid, where[0], hid,
                                    f'migration (user, 2 December 2026): short of food for {run[hid]} days running; '
                                    f'{where[0]} is the nearest place within a day\'s walk '
                                    f'with spare land or work')
                    run.pop(hid, None)
        # young adults, on their birthday
        lo, hi = s['young']['ages']
        for pid in sorted(w['people']):
            p = w['people'][pid]
            if (not p['alive'] or not lo <= p['age'] <= hi or pid in tied or demography._spouse(w, pid)
                    or demography._birthday(pid) != day % 365 or len(P.living(w, p['household'])) < 2
                    or not w['households'][p['household']]['auto']):
                continue
            odds = s['young']['odds_permille_per_year'] * 10
            if not chance.succeeds(odds, chance.draw(w['cast'], f'leave-home:{pid}:{day}', 'leave home')):
                continue
            where = _destinations(rw, sid, s, incoming)
            if not where:
                continue
            to = chance.pick([(o, max(1, _alive(rw['places'][o]['world']))) for o in where],
                             chance.draw(w['cast'], f'leave-home-to:{pid}:{day}', 'leave home to'))
            incoming[to] = incoming.get(to, 0) + 1
            _move_young(rw, sid, to, pid, s)


# ---------------------------------------------------------------- moving people and goods

def _carry(rw, ws, wd, src, dst, goods, why):
    """Goods leave one settlement's books and enter the other's."""
    for m, q in sorted(goods.items()):
        if q:
            P._consume(ws, src, m, q)
            P._produce(wd, dst, m, q)
            rw['migration']['carried'][m] = rw['migration']['carried'].get(m, 0) + q


def _new_id(wd, pid, sid):
    base = f'{sid}.{pid}'
    new, n = base, 1
    while new in wd['people']:
        n += 1
        new = f'{base}.{n}'
    return new


def _arrive(wd, pid, p, hid):
    q = copy.deepcopy(p)
    q.update(household=hid, alive=True, location=wd['households'][hid]['home'], player=False)
    q.pop('moved_to', None)
    wd['people'][pid] = q
    wd['kin'][pid] = {}
    wd['affinity'][pid] = {}
    wd['households'][hid]['members'].append(pid)


def _leave(ws, pid, to_sid, why):
    p = ws['people'][pid]
    hid = p['household']
    ws['households'][hid]['members'].remove(pid)
    gone = ws['households'].setdefault('moved-away', {'name': 'people who moved away', 'home': 'away', 'members': [],
                                                      'auto': False, 'meal_policy': 'equal'})
    ws['stocks'].setdefault('moved-away', {})
    gone['members'].append(pid)
    p.update(household='moved-away', alive=False, health='dead', moved_to=to_sid, location='away')
    P._record(ws, pid, f'moved to {to_sid}', why, kind='moved_away')
    return hid


def _new_household(wd, surname):
    n = len(wd['households']) + 1
    hid = f'h{n}'
    while hid in wd['households']:
        n += 1
        hid = f'h{n}'
    wd['households'][hid] = {'name': f'the {surname} household', 'home': 'village', 'members': [], 'auto': True,
                             'meal_policy': 'equal', 'founded_at': wd['seconds'], 'wealth_class': 'poor'}
    wd['stocks'][hid] = {}
    wd['stocks']['seed:' + hid] = {}
    return hid


def _move_household(rw, sid, to, hid, why):
    ws, wd = rw['places'][sid]['world'], rw['places'][to]['world']
    members = P.living(ws, hid)
    beasts = set(animals.data()['species']) | set(ws.get('herds', {}).get(hid, {}))
    goods = {m: q for m, q in ws['stocks'][hid].items() if q and m not in beasts}
    seed = {m: q for m, q in ws['stocks'].get('seed:' + hid, {}).items() if q}
    surname = ws['households'][hid]['name'].replace('the ', '').replace(' household', '')
    new = _new_household(wd, surname)
    ids = {pid: _new_id(wd, pid, sid) for pid in members}
    for pid in members:
        _arrive(wd, ids[pid], ws['people'][pid], new)
    for pid in members:
        for other, rel in ws['kin'][pid].items():
            if other in ids:
                wd['kin'][ids[pid]][ids[other]] = rel
    _carry(rw, ws, wd, hid, new, goods, why)
    _carry(rw, ws, wd, 'seed:' + hid, 'seed:' + new, seed, why)
    movers = (spec(rw) or {}).get('movers') or {}
    if movers.get('take_animals'):  # region-settle-4 (card, recommended option): the herd walks with them
        carry_herds(rw, ws, wd, hid, new, why)
    if movers.get('take_home'):
        _take_empty_home(wd, new)
    for pid in members:
        _leave(ws, pid, to, why)
    demography._settle_estate(ws, hid)  # animals and anything left go to kin; the home falls vacant
    demography._new_field(wd, new, '')  # a fresh field; its seed is what they carried
    P._set_meal_policy(wd, new)
    P._record(wd, ids[members[0]], f'arrived from {sid} with {len(members) - 1} others',
              why, kind='moved_in', household=new)
    if (s := spec(rw)) and s.get('newcomers'):
        rw['migration'].setdefault('arrived', {}).setdefault(to, {})[new] = rw['region']['day']
    _arrived(rw, to, len(members))
    rw['migration']['moves'].append({'day': rw['region']['day'], 'kind': 'hungry household', 'from': sid, 'to': to,
                                     'people': len(members), 'why': why})
    del rw['migration']['moves'][:-500]


def carry_herds(rw, ws, wd, src, dst, why):
    """A household's animals go with it: the beasts leave one settlement's books and enter the other's, with
    each animal's age kept (its birth time moved onto the new settlement's clock)."""
    shift = wd['seconds'] - ws['seconds']
    for kind, herd in sorted(ws.get('herds', {}).get(src, {}).items()):
        n = ws['stocks'][src].get(kind, 0)
        if not n:
            continue
        _carry(rw, ws, wd, src, dst, {kind: n}, why)
        moved = wd.setdefault('herds', {}).setdefault(dst, {}).setdefault(
            kind, {'born': [], 'births_milli': 0, 'milk_until': 0, 'underfed_days': 0})
        moved['born'] = sorted(moved['born'] + [b + shift for b in herd['born']])
        herd['born'] = []
    ws.get('herds', {}).pop(src, None)


def _take_empty_home(wd, hid):
    import buildings
    vacant = next((k for k, b in sorted(wd['layout']['buildings'].items()) if b['owner'] == 'vacant'
                   and buildings.building(b['type'])['category'] == 'home'), None)
    if vacant:
        wd['layout']['buildings'][vacant]['owner'] = hid
        wd['households'][hid]['home_building'] = vacant


def _move_young(rw, sid, to, pid, s):
    ws, wd = rw['places'][sid]['world'], rw['places'][to]['world']
    p = ws['people'][pid]
    origin = p['household']
    why = (f'migration (user, 2 December 2026): aged {p["age"]} and unmarried, left home for marriage or service '
           f'(1 in {1000 // s["young"]["odds_permille_per_year"]} a year); {to} has work within a day\'s walk')
    portion = s['young_portion']
    goods, share = {}, portion['food_days'] * materials.daily_need(p['need'])
    for m in materials.foods(ws['stocks'][origin]):
        if share <= 0:
            break
        g = min(ws['stocks'][origin][m], materials.grams_for_kcal(m, share))
        if g:
            goods[m] = g
            share -= materials.kcal(m, g)
    coins = ws['stocks'][origin].get('money', 0) * portion['money_share_permille'] // 1000
    if coins:
        goods['money'] = coins
    hosts = [h for h, v in wd['households'].items() if v['auto'] and P.living(wd, h)]
    if not hosts:
        return
    host = max(hosts, key=lambda h: (P.food_days_x10(wd, h), h))
    new = _new_id(wd, pid, sid)
    _arrive(wd, new, p, host)
    _carry(rw, ws, wd, origin, host, goods, why)
    _leave(ws, pid, to, why)
    P._record(wd, new, f'arrived from {sid} and joined {wd["households"][host]["name"]}', why, kind='moved_in')
    _arrived(rw, to, 1)
    rw['migration']['moves'].append({'day': rw['region']['day'], 'kind': 'young adult', 'from': sid, 'to': to,
                                     'people': 1, 'why': why})
    del rw['migration']['moves'][:-500]
