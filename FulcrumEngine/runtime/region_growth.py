"""How a region's settlements change over the years (profile region-settle-4, 2 December 2026, PROVISIONAL).

Built after the 25-year run of the First Duchy. Three parts, each switched on by the settlements' profile in
data/region_settlement.json; every number is Claude's, for review:

- **Levels are re-read** ('relevel'): at each year's start a settlement's size level follows its people
  (region_support.level_of). A place that reaches a carrier hub's level gets a carrier of its own, and the
  circuits are drawn again. Levels never fall back.
- **The hamlet due** ('hamlet_due', a card's recommended option): on the first day of each month every household
  of a place with no market pays 1 farthing into the treasury, if it has it.
- **Founding** ('founding', a card's recommended option): at a year's start, a place that holds more people than
  its land feeds and has 5 or more hungry households sends its 5 hungriest households to found a hamlet on the
  best lawful site within a day's walk. They take everything they own; their people keep their names, ages,
  stats, skills and traits; kin among them stay kin.

What leaves one settlement's books enters the new one's opening stock, and the region's totals of what moved are
kept in rw['migration']['carried'], as for any move.
"""
import copy
import random

import buildings
import materials
import people as P
import region
import region_support as S

DAY = 86400


def _profile(rw):
    import region_settlement as RS
    sid = next(iter(sorted(rw['places'])), None)
    return RS.data()['profiles'].get(rw['places'][sid]['profile'], {}) if sid else {}


def _record(rw, kind, reason, **extra):
    rec = rw.setdefault('growth', {}).setdefault('records', [])
    rec.append({'day': rw['region']['day'], 'kind': kind, 'reason': reason, **extra})
    del rec[:-500]


def _alive(w):
    return sum(1 for p in w['people'].values() if p['alive'])


def end_of_day(rw):
    """Called once a day after every settlement's day (region_settlement.advance_all, region_trade.advance)."""
    prof = _profile(rw)
    if not prof:
        return
    cal = region.data()['calendar']
    doy = rw['region']['day'] % cal['year_days']
    if prof.get('hamlet_due') and doy in cal['month_start_day']:
        _hamlet_due(rw, prof['hamlet_due'])
    if (prof.get('sponsorship') or {}).get('enabled') and doy in cal['month_start_day'] and rw['region']['day']:
        _monthly_help(rw, prof['sponsorship'])
    if doy == 0 and rw['region']['day']:
        if prof.get('founding', {}).get('enabled'):
            _founding(rw, prof)
        if prof.get('relevel', {}).get('enabled'):
            relevel(rw)


# ---------------------------------------------------------------- the hamlet due

def _hamlet_due(rw, spec):
    import money
    for sid in sorted(rw['places']):
        w = rw['places'][sid]['world']
        if any(b['type'] == spec['applies_without'] for b in w['layout']['buildings'].values()):
            continue
        coins = spec['farthings_per_month'] * dict((d[0], d[2]) for d in money.currency(w['currency'])['denominations'])['farthing']
        paid = 0
        for hid in sorted(w['households']):
            if not w['households'][hid]['auto'] or not P.living(w, hid):
                continue
            pay = min(coins, w['stocks'][hid].get('money', 0))
            if pay:
                P._pay(w, hid, 'treasury', pay, 'the hamlet due for community upkeep')
                paid += pay
        if paid:
            P._record(w, None, 'hamlet due collected', f'region-settle-4 (card, recommended option): no market here, so '
                      f'each household pays {spec["farthings_per_month"]} farthing a month toward community upkeep; '
                      f'{P._display_money(w, paid)} in all', kind='hamlet_due')


# ---------------------------------------------------------------- levels

def relevel(rw):
    """Each settlement's level follows its people; a new hub gets a carrier and the circuits are drawn again."""
    r = rw['region']
    order = [name for name, _ in S.levels()]
    changed = []
    for s in r['settlements']:
        if s['id'] not in rw['places']:
            continue
        n = _alive(rw['places'][s['id']]['world'])
        now = S.level_of(n)
        if s['level'] in order and order.index(now) > order.index(s['level']):
            changed.append((s['id'], s['level'], now))
            s['level'] = now
        s['people_now'] = n
    for sid, old, new in changed:
        _record(rw, 'level changed', f'{_name(r, sid)} now has {rw["places"][sid]["world"] and _alive(rw["places"][sid]["world"])} '
                f'people: {old} to {new}', settlement=sid, old=old, new=new)
    if changed and 'trade' in rw:
        import region_trade
        region_trade.redraw(rw)


def _name(r, sid):
    return next((s['name'] or sid) for s in r['settlements'] if s['id'] == sid)


# ---------------------------------------------------------------- founding

def _hungry(w):
    out = []
    for hid, h in w['households'].items():
        members = P.living(w, hid)
        if h['auto'] and members and P.food_days_x10(w, hid) < 50:
            out.append((P.food_days_x10(w, hid), hid))
    return [hid for _, hid in sorted(out)]


def _founding(rw, prof):
    import region_migration as M
    spec = prof['founding']
    feeds = rw.get('migration', {}).get('feeds', {})
    tied_cache = {}
    for sid in sorted(rw['places']):
        w = rw['places'][sid]['world']
        if _alive(w) <= feeds.get(sid, 10 ** 9):
            continue
        tied = tied_cache.setdefault(sid, M._tied(w))
        hungry = [h for h in _hungry(w) if not tied & set(P.living(w, h))]
        if len(hungry) < spec['hungry_households']:
            continue
        if spec.get('founders_from') == 'best_fed':
            # the households best able to make a start go; the hungry stay where care can reach them
            fed = sorted(((P.food_days_x10(w, h), h) for h, v in w['households'].items()
                          if v['auto'] and P.living(w, h) and not tied & set(P.living(w, h))
                          and P.food_days_x10(w, h) >= spec['founders_min_food_days'] * 10), key=lambda x: (-x[0], x[1]))
            founders = [h for _, h in fed[:spec['founders']]]
            if len(founders) < spec['founders']:
                _record(rw, 'founding refused', f'{_name(rw["region"], sid)}: fewer than {spec["founders"]} households '
                        f'have {spec["founders_min_food_days"]} days of food to make a start', settlement=sid)
                continue
        else:
            founders = hungry[:spec['founders']]
        if not permitted(rw, sid, len(founders)):
            continue
        found_from(rw, sid, founders, prof)


def _largest(rw):
    return max(sorted(rw['places']), key=lambda s: _alive(rw['places'][s]['world']))


def _vote(w, why, plenty, about):
    """A council's vote: each member yes if more generous than cautious, or if the place has plenty; most votes
    win and the leader breaks a tie (a hamlet's headman decides alone). Minuted. Returns (passed, votes)."""
    g = w.get('governance') or {}
    members = g.get('council') or ([g['leader']] if g.get('leader') else [])
    members = [m for m in members if w['people'].get(m, {}).get('alive')]
    if not members:
        return False, {}
    votes = {m: bool(w['people'][m]['traits']['generosity'] > w['people'][m]['traits']['caution'] or plenty)
             for m in members}
    yes = sum(votes.values())
    passed = yes > len(votes) - yes or (yes * 2 == len(votes) and votes.get(g.get('leader'), False))
    names = ', '.join(f'{w["people"][m]["name"]} {"yes" if x else "no"}' for m, x in sorted(votes.items()))
    P._record(w, g.get('leader'), f'the council voted on {about}: {"yes" if passed else "no"} ({names})',
              f'{why}; each votes yes if more generous than cautious, or if the place has plenty '
              f'({"it does" if plenty else "it does not"})', kind='council_decided')
    return passed, votes


def permitted(rw, origin, households):
    """The largest settlement's council votes on a founding (user, 2 December 2026: "Its council votes")."""
    spec = _sponsor_spec(rw)
    if not spec or (spec.get('permission') or {}).get('by') != 'largest_settlement_council':
        return True
    big = _largest(rw)
    w = rw['places'][big]['world']
    v = spec['vote']
    plenty = _store_days(w) >= v['plenty_store_days']
    passed, votes = _vote(w, 'founding permission (user rule): the largest settlement grants it', plenty,
                          f'letting {households} households of {_name(rw["region"], origin)} found a new settlement')
    rw.setdefault('growth', {}).setdefault('permissions', []).append(
        {'day': rw['region']['day'], 'by': big, 'origin': origin, 'passed': passed, 'votes': votes})
    del rw['growth']['permissions'][:-200]
    if not passed:
        _record(rw, 'founding refused', f'{_name(rw["region"], origin)}: the council of {_name(rw["region"], big)} '
                f'voted against it', settlement=origin)
    return passed


def _site_near(rw, sid, people_count):
    """The best lawful site with water within a day's walk of a settlement, or None."""
    import region_grant
    import region_settlement as RS
    r = rw['region']
    n = r['side_cells']
    walk = (_profile(rw).get('migration') or {}).get('day_walk_km', 30)
    origin = rw['places'][sid]['site']
    supply = [S.cell_supply(r, i, c['cover']) for i, c in enumerate(r['cells'])]
    per_person = S._land_per_person(r, supply)
    best = None
    for i in range(len(r['cells'])):
        if (i % n - origin % n) ** 2 + (i // n - origin // n) ** 2 > walk * walk:
            continue
        if not region_grant._wet(r, i) or not S.may_found(r, r['settlements'], i, per_person, people_count):
            continue
        reach = RS._reach(r, i)
        fed = S._people(sum(supply[j]['food_kcal'] for j in reach), sum(supply[j]['fuel_g'] for j in reach))['people']
        if best is None or fed > best[0]:
            best = (fed, i)
    return best


def founding_cast(ws, hids, seed, name):
    """A cast for people.build from households of an existing settlement: their people (whole records), kin and
    friendships among them, their goods and seed, a field each, and a layout planned for them."""
    rng = random.Random(f'fulcrum-founding:{seed}')
    cast = {'schema_version': 1, 'id': f'founded:{seed}', 'name': name, 'status': 'founded during play',
            'households': {}, 'people': {}, 'kin': [], 'affinity': [], 'fields': {}, 'currency': ws['currency'],
            'seed_stock': {}, 'rules': dict(ws.get('rules', {})), 'founded_during_play': True}
    ids = {}
    beasts = set(materials.data()['materials']) & set(__import__('animals').species())
    for n, hid in enumerate(hids):
        new = f'h{n + 1}'
        h = ws['households'][hid]
        stock = {m: q for m, q in ws['stocks'][hid].items() if q}
        cast['households'][new] = {'name': h['name'], 'home': 'village', 'stock': stock,
                                   'wealth_class': h.get('wealth_class', 'poor')}
        cast['seed_stock'][new] = {m: q for m, q in ws['stocks'].get('seed:' + hid, {}).items() if q}
        for pid in P.living(ws, hid):
            ids[pid] = f'p{len(ids) + 1}'
            rec = {k: copy.deepcopy(v) for k, v in ws['people'][pid].items()
                   if k not in ('alive', 'location', 'health', 'days_starving', 'days_ill_starving', 'recovery_days',
                                'today_kcal', 'yesterday', 'player', 'moved_to')}
            rec['household'] = new
            cast['people'][ids[pid]] = rec
        need = sum(materials.daily_need(ws['people'][p]['need']) for p in P.living(ws, hid))
        crop = next((f['crop'] for f in ws['fields'].values() if f['household'] == hid), 'barley')
        plan = materials.crop_plan(crop, 100)
        per_100 = plan['harvest_g'] * materials.data()['materials'][plan['food']]['food']['kcal_per_kg'] // 1000
        area = max(100, -(-need * 30 * 13 // 10 * 100 // per_100 // 50) * 50)
        cast['fields'][new] = [{'area_m2': area, 'crop': crop, 'sown_day': 0}]
    for a, rels in ws['kin'].items():
        for b, rel in rels.items():
            if a in ids and b in ids and a < b:
                cast['kin'].append([ids[a], ids[b], rel])
    for a, rels in ws['affinity'].items():
        for b, v in rels.items():
            if a in ids and b in ids and a < b:
                cast['affinity'].append([ids[a], ids[b], v])
    people_n = len(cast['people'])
    cast['areas'] = {'village': {'forage_g': 0}, 'commons': {'forage_g': 0},
                     'woods': {'forage_g': 6000 * people_n, 'regrow_g_per_day': 300 * people_n},
                     'reedbed': {'forage_g': 1500 * people_n, 'regrow_g_per_day': 80 * people_n},
                     'fields': {'forage_g': 2000 * people_n, 'regrow_g_per_day': 100 * people_n}}
    cast['trader_scale'] = max(1, people_n // 11)
    cast['layout'] = buildings.plan(cast, rng)
    import animals
    demand = sum(h['stock'].get(k, 0) * s['pasture_m2_per_head'] for h in cast['households'].values()
                 for k, s in animals.species().items())
    cast['pasture_m2'] = demand * 13 // 10
    return cast, ids, beasts


def _place_name_parts(r):
    """The name parts of the duchy the region was built for, else the region data's."""
    if r.get('duchy'):
        import duchy
        parts = duchy.plan(r['duchy']['id']).get('place_names')
        if parts:
            return parts
    return region.data().get('place_names') or {}


def _new_place_name(r, sid, new_id):
    """A name for a settlement founded during play: built from the duchy's place-name parts, never one already in
    use. Bug fix (4 December 2026): every founding used to be called "New City" because the parts were looked up in
    the wrong file under the wrong key."""
    parts = _place_name_parts(r)
    taken = {s['name'] for s in r['settlements'] if s.get('name')}
    first, last = parts.get('first') or [], parts.get('last') or parts.get('second') or []
    if first and last:
        rng = random.Random(f'fulcrum-place-name:{new_id}:{r["day"]}')
        choices = [a + b for a in first for b in last]
        rng.shuffle(choices)
        for name in choices:
            if name not in taken:
                return name
    origin = _name(r, sid)
    base = f'New {origin[4:] if origin.startswith("the ") else origin}'
    name, n = base, 2
    while name in taken:
        name, n = f'{base} {n}', n + 1
    return name


def found_from(rw, sid, hids, prof=None):
    """Some households of settlement `sid` found a new hamlet nearby. Returns the new settlement's id or None."""
    import region_migration as M
    import region_settlement as RS
    r = rw['region']
    ws = rw['places'][sid]['world']
    count = sum(len(P.living(ws, h)) for h in hids)
    best = _site_near(rw, sid, count)
    if best is None:
        _record(rw, 'founding refused', f'{_name(r, sid)}: no lawful site with water within a day\'s walk', settlement=sid)
        return None
    fed, cell = best
    new_id = f'f{len(rw.setdefault("growth", {"records": []}).setdefault("founded", [])) + 1}'
    name = _new_place_name(r, sid, new_id)
    cast, ids, beasts = founding_cast(ws, hids, f'{sid}:{r["day"]}:{new_id}', name)
    who = ('these households had the food to make a start' if (prof or _profile(rw)).get('founding', {}).get('founders_from') == 'best_fed'
           else 'these households were among its hungriest')
    why = (f'founding (region-settle-4, card, recommended option): {_name(r, sid)} holds more people than its land '
           f'feeds and has hungry households; {who}; they founded {name}')
    # leave the old settlement's books: everything they own is carried to the new one
    for hid in hids:
        for account in (hid, 'seed:' + hid):
            for m, q in sorted(ws['stocks'].get(account, {}).items()):
                if q:
                    P._consume(ws, account, m, q)
                    rw['migration']['carried'][m] = rw['migration']['carried'].get(m, 0) + q
    old_herds = {hid: ws.get('herds', {}).pop(hid, {}) for hid in hids}
    for pid in ids:
        M._leave(ws, pid, new_id, why)
    for hid in hids:
        ws['households'][hid]['auto'] = False
        home = ws['households'][hid].get('home_building')
        if home in ws['layout']['buildings']:
            ws['layout']['buildings'][home]['owner'] = 'vacant'
    rs = RS.found(r, cast, cell, profile=rw['places'][sid]['profile'])
    wn = rs['world']
    shift = wn['seconds'] - ws['seconds']
    for n, hid in enumerate(hids):  # the animals keep their ages
        for kind, herd in old_herds[hid].items():
            mine = wn['herds'].get(f'h{n + 1}', {}).get(kind)
            if mine and len(mine['born']) == len(herd['born']):
                mine['born'] = sorted(b + shift for b in herd['born'])
    owned = {i for other in rw['places'].values() for i in other['reach']}
    rs['reach'] = [i for i in rs['reach'] if i not in owned]
    rs['id'] = new_id
    rs['clock_offset'] = ws['seconds']  # this settlement's clock started this many seconds after the first ones
    RS._new_year(rs)
    RS._new_month(rs)
    RS._open_day(rs)
    rw['places'][new_id] = rs
    if rw.get('focus') is not None:
        RS.set_focus(rw, rw['focus'])
    x, y = r['cells'][cell]['x'], r['cells'][cell]['y']
    r['settlements'].append({'id': new_id, 'name': name, 'level': S.level_of(count), 'cell': cell, 'people': count,
                             'x': x, 'y': y, 'founded_day': r['day'], 'founded_from': sid})
    supply = [S.cell_supply(r, i, r['cells'][i]['cover']) for i in rs['reach']]
    rw['migration']['feeds'][new_id] = S._people(sum(c['food_kcal'] for c in supply), sum(c['fuel_g'] for c in supply))['people']
    rw['growth']['founded'].append({'id': new_id, 'name': name, 'day': r['day'], 'from': sid, 'people': count,
                                    'households': len(hids), 'cell': cell, 'land_feeds': fed})
    _record(rw, 'settlement founded', why + f', {count} people on cell ({x}, {y}), whose land feeds about {fed}',
            settlement=new_id, origin=sid)
    import region_roads
    region_roads.join_new(r, r['settlements'][-1])
    if 'trade' in rw:
        import region_trade
        region_trade.redraw(rw)
    spec = _sponsor_spec(rw)
    if spec and (spec.get('permission') or {}).get('givers_within_km'):
        # every council within a day's walk votes on what to give, nearest first (user: "each settlement
        # contributing what it can")
        km = spec['permission']['givers_within_km']
        givers = sorted((M._km(rw, new_id, o), o) for o in rw['places'] if o != new_id and M._km(rw, new_id, o) <= km)
        share = max(1, len(givers))
        for _, o in givers:
            sponsor(rw, o, new_id, f'the council of {_name(r, _largest(rw))} allowed the founding', share=share)
    elif spec:  # the founding place's leader ordered it, so its council votes on helping
        sponsor(rw, sid, new_id, f'its {ws.get("governance", {}).get("title", "leader")} ordered the founding')
    P.validate(ws)
    P.validate(wn)
    return new_id


# ---------------------------------------------------------------- sponsorship (user rule, 2 December 2026)

def _sponsor_spec(rw):
    s = _profile(rw).get('sponsorship') or {}
    return s if s.get('enabled') else None


def _penny(w):
    import money
    return dict((d[0], d[2]) for d in money.currency(w['currency'])['denominations'])['penny']


def _store_days(w):
    need = sum(P.daily_need(w, h) for h in w['households'] if P.living(w, h))
    return P.food_kcal(w, 'commons-store') // max(1, need)


def _households(w):
    return [h for h, v in w['households'].items() if v['auto'] and P.living(w, h)]


def council_vote(rw, sponsor, new_sid, spec, why, share=1):
    """The sponsoring settlement's council votes whether to help a new settlement. Returns (yes, votes)."""
    w = rw['places'][sponsor]['world']
    wn = rw['places'][new_sid]['world']
    v = spec['vote']
    monthly = -(-spec['monthly']['pence_per_household'] * _penny(w) * max(1, len(_households(wn))) // share)
    plenty = (_store_days(w) >= v['plenty_store_days']
              and w['stocks'].get('treasury', {}).get('money', 0) >= monthly * v['plenty_treasury_months'])
    return _vote(w, f'sponsorship (user rule): {why}', plenty, f'helping {_name(rw["region"], new_sid)}')


def sponsor(rw, sponsor_sid, new_sid, why, spec=None, share=1):
    """Vote, and if it passes give the start-up help and begin the monthly help. Returns what was given or None.
    share: how many councils are asked to give together (the monthly help is split among them, and the start-up
    food stops once the founders have been given the full amount)."""
    import region_migration as M
    spec = spec or _sponsor_spec(rw)
    if not spec:
        return None
    passed, votes = council_vote(rw, sponsor_sid, new_sid, spec, why, share)
    sp = rw.setdefault('growth', {}).setdefault('sponsors', {})
    rec = {'sponsor': sponsor_sid, 'new': new_sid, 'day': rw['region']['day'], 'votes': votes, 'passed': passed}
    rw['growth'].setdefault('sponsor_votes', []).append(rec)
    del rw['growth']['sponsor_votes'][:-200]
    if not passed:
        return None
    ws, wn = rw['places'][sponsor_sid]['world'], rw['places'][new_sid]['world']
    st = spec['startup']
    homes = _households(wn)
    need = sum(P.daily_need(wn, h) for h in homes)
    own = sum(P.daily_need(ws, h) for h in _households(ws))
    spare = max(0, P.food_kcal(ws, 'commons-store') - own * st['keep_food_days'])
    so_far = rw['growth'].setdefault('startup_kcal', {}).get(new_sid, 0)
    want = min(spare, max(0, need * st['food_days'] - so_far))
    given = {}
    for m in sorted(materials.foods(ws['stocks'].get('commons-store', {}))):
        if want <= 0:
            break
        g = min(ws['stocks']['commons-store'][m], materials.grams_for_kcal(m, want))
        if g:
            given[m] = g
            want -= materials.kcal(m, g)
    rw['growth']['startup_kcal'][new_sid] = so_far + sum(materials.kcal(m, q) for m, q in given.items())
    for m, q in given.items():  # shared among the new households by need
        left = q
        for n, h in enumerate(homes):
            part = left if n == len(homes) - 1 else q * P.daily_need(wn, h) // max(1, need)
            if part:
                M._carry(rw, ws, wn, 'commons-store', h, {m: part}, why)
                left -= part
    coins = ws['stocks'].get('treasury', {}).get('money', 0) * st['money_permille_of_treasury'] // 1000
    if coins:
        M._carry(rw, ws, wn, 'treasury', 'treasury', {'money': coins}, why)
        given['money'] = coins
    sp[f'{sponsor_sid}>{new_sid}'] = {'sponsor': sponsor_sid, 'new': new_sid, 'share': share,
                                     'since_day': rw['region']['day'], 'months_left': spec['monthly']['months']}
    P._record(wn, None, f'help from {_name(rw["region"], sponsor_sid)}',
              f'sponsorship (user rule): its council voted to help; start-up help '
              + ', '.join(f'{m} {q // 1000 if m != "money" else q}{" kg" if m != "money" else ""}' for m, q in sorted(given.items())),
              kind='sponsored')
    return given


def _monthly_help(rw, spec):
    import region_migration as M
    for key, s in sorted(rw.get('growth', {}).get('sponsors', {}).items()):
        new_sid = s.get('new', key)  # saves from 3.5.9.6 keyed the help by the new settlement alone
        if s['months_left'] <= 0 or new_sid not in rw['places'] or s['sponsor'] not in rw['places']:
            continue
        ws, wn = rw['places'][s['sponsor']]['world'], rw['places'][new_sid]['world']
        share = s.get('share', 1)
        passed, _ = council_vote(rw, s['sponsor'], new_sid, spec, 'the monthly help', share)
        coins = -(-spec['monthly']['pence_per_household'] * _penny(ws) * len(_households(wn)) // share)
        if not passed or ws['stocks'].get('treasury', {}).get('money', 0) < coins:
            s['months_left'] = 0
            s['stopped'] = 'the vote failed' if not passed else 'the treasury could not pay'
            continue
        if coins:
            M._carry(rw, ws, wn, 'treasury', 'treasury', {'money': coins}, 'monthly help for a new settlement')
        s['months_left'] -= 1


def ask(rw, sponsor_sid, new_sid, asked_by):
    """A player asks a council to sponsor their new settlement. Played by the engine; at most once in a while."""
    spec = _sponsor_spec(rw)
    if not spec or spec.get('ordered_by') != 'own_leader_and_player_asks':
        return {'asked': False, 'reason': 'councils do not sponsor settlements under these rules'}
    g = rw.setdefault('growth', {})
    last = g.setdefault('asked', {}).get(f'{sponsor_sid}>{new_sid}')
    if last is not None and rw['region']['day'] - last < spec['player_ask_every_days']:
        return {'asked': False, 'reason': f'the council heard you {rw["region"]["day"] - last} days ago'}
    if any(x['months_left'] > 0 and x['sponsor'] == sponsor_sid and x.get('new', k) == new_sid
           for k, x in g.get('sponsors', {}).items()):
        return {'asked': False, 'reason': 'they already help you'}
    g['asked'][f'{sponsor_sid}>{new_sid}'] = rw['region']['day']
    given = sponsor(rw, sponsor_sid, new_sid, f'{asked_by} asked for help')
    return {'asked': True, 'helped': given is not None, 'given': given or {}}
