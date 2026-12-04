"""Trade between a region's settlements by carriers on the roads (profile carrier-1, stage R4, 2 December 2026,
PROVISIONAL: the rule waits for the user's choice).

Until now each settlement had its own abstract trader, who arrived every week with
goods and a purse made from nothing and left with whatever he bought, so coin piled
up. Here each town is a hub. Every other settlement belongs to the hub nearest to it
by road (region_roads). Each hub's carrier has a lasting stock of goods and coin:

- Each week, at its hub, the carrier first trades beyond the region: it sells what it
  carries that is not food and not an import, and food beyond what the circuit needs
  for keep_food_visits visits, at 80% of the published price (coin comes in); then it
  buys outside goods (salt, iron, lead, preserved food, tools, seed and grain) up to
  one ordinary visit's worth for each settlement it serves, at the published price,
  while it keeps a reserve of coin (coin goes out).
- Then it visits each settlement of its circuit in turn, the hub first and then by
  road distance, as that settlement's trader: what it holds is brought in, the
  settlement trades with it exactly as with the old trader, and it leaves with what
  it holds then. So what one village sells, the next can buy.

Within a week the carrier's time on the road is not counted (a 30 km round takes two
or three days on foot). Every gram and coin is conserved: each settlement's own
ledger shows what the carrier brought and took, and the carrier keeps its own.
Numbers: data/region_trade.json.
"""
import heapq
import json
from functools import lru_cache
from pathlib import Path

import materials
import money
import people
import region
import region_settlement as RS

DATA = Path(__file__).resolve().parents[1] / 'data' / 'region_trade.json'


@lru_cache(maxsize=1)
def data():
    d = json.loads(DATA.read_text(encoding='utf-8'))
    assert d['schema_version'] == 1
    return d


def _road_km(r, start):
    graph = {}
    for road in r.get('roads', []):
        graph.setdefault(road['from'], []).append((road['to'], road['km']))
        graph.setdefault(road['to'], []).append((road['from'], road['km']))
    dist = {start: 0}
    heap = [(0, start)]
    while heap:
        d, a = heapq.heappop(heap)
        if d > dist[a]:
            continue
        for b, km in graph.get(a, []):
            if d + km < dist.get(b, 1e18):
                dist[b] = d + km
                heapq.heappush(heap, (d + km, b))
    return dist


def circuits(r, rw, profile='carrier-1'):
    """{hub id: [settlement ids, hub first, then by road distance]} for the settlements being simulated."""
    spec = data()['profiles'][profile]
    levels = {s['id']: s['level'] for s in r['settlements']}
    hubs = sorted(sid for sid in rw['places'] if levels.get(sid) in spec['hub_levels'])
    assert hubs, 'carriers need at least one town in the region'
    dist = {h: _road_km(r, h) for h in hubs}
    out = {h: [] for h in hubs}
    for sid in sorted(rw['places']):
        if sid in hubs:
            continue
        h = min(hubs, key=lambda h: (dist[h].get(sid, 1e9), h))
        out[h].append(sid)
    for h in hubs:
        out[h] = [h] + sorted(out[h], key=lambda s: (dist[h].get(s, 1e9), s))
    return out


def _brings(scale):
    t = materials.data()['trader']
    goods = {}
    for key in ('brings_g', 'brings_items', 'brings_seed_g'):
        for m, q in t.get(key, {}).items():
            goods[m] = goods.get(m, 0) + q * scale
    return goods


def _add(stock, m, q):
    stock[m] = stock.get(m, 0) + q
    if not stock[m]:
        del stock[m]


def start(rw, profile='carrier-1'):
    """Give the region its carriers, each with one ordinary visit's goods and purse for its circuit."""
    spec = data()['profiles'][profile]
    r = rw['region']
    circ = circuits(r, rw, profile)
    t = materials.data()['trader']
    rw['trade'] = {'profile': profile, 'circuits': circ, 'carriers': {}, 'records': []}
    for hub, members in circ.items():
        scale = sum(rw['places'][s]['world'].get('trader_scale', 1) for s in members)
        stock = {m: q * spec['start_visits_of_goods'] for m, q in _brings(scale).items()}
        stock['money'] = t['purse_coins'] * scale
        rw['trade']['carriers'][hub] = {'scale': scale, 'stock': stock, 'ledger': {
            'opening': dict(stock), 'from_settlements': {}, 'to_settlements': {}, 'imported': {}, 'exported': {}},
            'stats': {'visits': 0, 'coin_in_from_abroad': 0, 'coin_out_abroad': 0}}
        _record(rw, 'carrier set out', f'the carrier of {_name(r, hub)} serves {len(members)} settlements: '
                + ', '.join(_name(r, s) for s in members), hub=hub)


def _name(r, sid):
    return next((s['name'] or 'the city site') for s in r['settlements'] if s['id'] == sid)


def _record(rw, kind, reason, **extra):
    rec = rw['trade']['records']
    rec.append({'day': rw['region']['day'], 'kind': kind, 'reason': reason, **extra})
    if len(rec) > 1000:
        del rec[:len(rec) - 1000]


def _abroad(rw, hub, spec):
    """At the hub: sell beyond the region what isn't needed here, then buy outside goods."""
    c = rw['trade']['carriers'][hub]
    w = rw['places'][hub]['world']
    stock, led = c['stock'], c['ledger']
    imports = set(spec['imports'])
    food_keep = {m: q * spec['keep_food_visits'] for m, q in _brings(c['scale']).items()}
    sold = 0
    t = materials.data()['trader']
    year = rw['region']['day'] // 365
    balance = spec.get('balance_abroad')
    if balance and _balance_lifted(rw, balance):
        balance = None  # carrier-4 (proposed): in a poor or bad year outside buyers take what they are offered
    stay_home = set((spec.get('stay_home') or {}).get('materials', []))
    if balance:  # carrier-4 (proposed): outside buyers take no more than the hub spends abroad, plus a margin
        if c.get('balance_year') != year:
            c['balance_year'], c['balance_sold'], c['balance_spent'] = year, 0, 0
        room = (c['balance_spent'] * (100 + balance['margin_percent']) // 100
                + t['purse_coins'] * c['scale'] * balance['purse_visits'] - c['balance_sold'])
    for m in sorted(stock):
        if m == 'money':
            continue
        is_food = 'food' in materials.data()['materials'][m]
        if m in imports and not is_food:
            continue
        if is_food and spec.get('sell_food_abroad') is False:
            continue  # carrier-2: grain bought in the duchy feeds the duchy
        if m in stay_home:
            continue  # carrier-4b (proposed): cheap, bulky goods are not carried beyond the duchy
        q = stock[m] - (food_keep.get(m, 0) if is_food else 0)
        if q <= 0:
            continue
        drop = spec.get('abroad_price_drop')
        if drop:  # carrier-2 (card, recommended option): the outside market fills up over the year
            if c.get('sold_year') != year:
                c['sold_year'], c['sold_g'] = year, {}

        def paid(g, m=m, drop=drop):
            p = money.price(m, g, w['currency']) * spec['abroad_buys_at_percent'] // 100
            return _dropping_pay(p, g, c['sold_g'].get(m, 0), drop) if drop and g else p
        pay = paid(q)
        if balance and pay > room:
            if room <= 0:
                continue
            lo, hi = 0, q  # the most they will take: the largest amount whose price fits what is left of the room
            while lo < hi:
                mid = (lo + hi + 1) // 2
                lo, hi = (mid, hi) if paid(mid) <= room else (lo, mid - 1)
            q, pay = lo, paid(lo)
            if q <= 0 or pay <= 0:
                continue
        if drop:
            c['sold_g'][m] = c['sold_g'].get(m, 0) + q
        _add(stock, m, -q)
        _add(led['exported'], m, q)
        _add(stock, 'money', pay)
        _add(led['imported'], 'money', pay)
        sold += pay
        if balance:
            room -= pay
    reserve = t['purse_coins'] * c['scale'] * spec['coin_reserve_visits']
    bought = 0
    earned = spec.get('spend_only_earned')
    if earned:  # carrier-3 (user, 3 December 2026): spend abroad only what was earned abroad this year
        if c.get('trade_year') != year:
            c['trade_year'], c['earned_abroad'], c['spent_abroad'] = year, 0, 0
        c['earned_abroad'] += sold
        allowance = c['earned_abroad'] - c['spent_abroad'] + t['purse_coins'] * c['scale'] * earned['purse_visits']
    cap = spec.get('import_food_cap')
    if cap:  # carrier-2 (card, recommended option): food from beyond the region is limited by the people served
        served = sum(sum(1 for p in rw['places'][s]['world']['people'].values() if p['alive'])
                     for s in rw['trade']['circuits'][hub])
        food_visits = -(-served // cap['people_per_visit'])
        kind = rw['region'].get('weather', {}).get('year_kind')
        if kind in cap.get('by_year_kind', {}):  # carrier-3: the cap doubles in a poor year and lifts in a bad one
            factor = cap['by_year_kind'][kind]
            food_visits = None if factor is None else food_visits * factor
    for m, want in sorted(_brings(c['scale']).items()):
        if m not in imports:
            continue
        if cap and 'food' in materials.data()['materials'][m]:
            if food_visits is not None:  # no cap: a full ordinary visit's food for the whole round, as carrier-1
                want = min(want, _brings(1).get(m, 0) * food_visits)
        q = want - stock.get(m, 0)
        if q <= 0:
            continue
        cost = money.price(m, q, w['currency'])
        spare = stock.get('money', 0) - reserve
        if earned:
            spare = min(spare, allowance - bought)
        if cost > spare:
            if spare <= 0:
                continue
            q = q * spare // max(1, cost)
            cost = money.price(m, q, w['currency'])
            if q <= 0 or cost > spare:
                continue
        _add(stock, 'money', -cost)
        _add(led['exported'], 'money', cost)
        _add(stock, m, q)
        _add(led['imported'], m, q)
        bought += cost
    if earned:
        c['spent_abroad'] += bought
    if balance:
        c['balance_sold'] += sold
        c['balance_spent'] += bought
    disc = spec.get('unsold_food_discount')
    if disc:  # carrier-3: food that has not sold for some visits gets cheaper
        ages, sold_since = c.setdefault('unsold_visits', {}), c.setdefault('sold_since', {})
        for m in sorted(stock):
            if m == 'money' or 'food' not in materials.data()['materials'][m] or stock[m] <= 0:
                ages.pop(m, None)
                continue
            ages[m] = 0 if sold_since.get(m, 0) > 0 else ages.get(m, 0) + 1
        c['sold_since'] = {}
    c['stats']['coin_in_from_abroad'] += sold
    c['stats']['coin_out_abroad'] += bought
    _record(rw, 'carrier traded beyond the region', f'at {_name(rw["region"], hub)}: sold goods abroad for '
            f'{sold} and bought outside goods for {bought} (coin {"in" if sold >= bought else "out"} {abs(sold - bought)})',
            hub=hub, sold=sold, bought=bought)


def _dropping_pay(pay, q, sold_before, drop):
    """What outside buyers pay for q grams when sold_before grams of it were sold to them this year: each whole
    per_t tonnes already sold takes percent off, never below floor_percent; a sale that crosses a step is paid
    gram by gram at each step's price."""
    step = drop['per_t'] * 1_000_000
    total, done = 0, 0
    while done < q:
        at = sold_before + done
        k = at // step
        pct = max(drop['floor_percent'], 100 - k * drop['percent'])
        part = min(q - done, (k + 1) * step - at)
        total += pay * part * pct // (q * 100)
        done += part
    return total


def _outside_pays(rw, c, spec):
    """carrier-2: the percent of the published price outside buyers pay this carrier now, for each good whose
    outside price has fallen this year; the carrier offers settlements no more than that."""
    drop = spec.get('abroad_price_drop')
    if not drop or not spec.get('pass_on_outside_price') or c.get('sold_year') != rw['region']['day'] // 365:
        return {}
    step = drop['per_t'] * 1_000_000
    out = {}
    for m, g in c.get('sold_g', {}).items():
        pct = max(drop['floor_percent'], 100 - (g // step) * drop['percent'])
        if pct < 100:
            out[m] = spec['abroad_buys_at_percent'] * pct // 100
    return out


def _unsold_percent(c, spec):
    """carrier-3: the percent of the published price the carrier asks for food that has not sold for a while."""
    disc = spec.get('unsold_food_discount')
    if not disc:
        return {}
    out = {}
    for m, age in c.get('unsold_visits', {}).items():
        if age > disc['after_visits']:
            out[m] = max(disc['floor_percent'], 100 - disc['percent_per_visit'] * (age - disc['after_visits']))
    return out


def _balance_lifted(rw, balance):
    return rw['region'].get('weather', {}).get('year_kind') in balance.get('lifted_in_year_kinds', [])


def _cart_room(rw, c, spec, sid):
    """carrier-4 (proposed): {good: grams} the carrier will still buy at this settlement, for goods other than food
    that a settlement's trader buys: up to cart_keep_visits ordinary visits' worth of the circuit's demand held in
    the cart. None when the profile has no such limit."""
    keep = spec.get('cart_keep_visits')
    if not keep or (spec.get('balance_abroad') and _balance_lifted(rw, spec['balance_abroad'])):
        return None
    t = materials.data()['trader']
    w = rw['places'][sid]['world']
    import economy
    _, wants = economy.trader_terms(w, t['keep_g'], t['buys_up_to_g'], c['scale'])
    out = {}
    for m, q in wants.items():
        if 'food' in materials.data()['materials'][m]:
            continue
        out[m] = max(0, q * keep['visits'] - c['stock'].get(m, 0))
    return out


def redraw(rw):
    """Draw the circuits again after levels change or a settlement is founded (region-settle-4). A settlement
    that has become a hub gets a carrier with an empty cart and purse; every carrier keeps what it holds."""
    spec = data()['profiles'][rw['trade']['profile']]
    r = rw['region']
    rw['trade']['circuits'] = circuits(r, rw, rw['trade']['profile'])
    for hub, members in rw['trade']['circuits'].items():
        scale = sum(rw['places'][s]['world'].get('trader_scale', 1) for s in members)
        if hub not in rw['trade']['carriers']:
            rw['trade']['carriers'][hub] = {'scale': scale, 'stock': {}, 'ledger': {
                'opening': {}, 'from_settlements': {}, 'to_settlements': {}, 'imported': {}, 'exported': {}},
                'stats': {'visits': 0, 'coin_in_from_abroad': 0, 'coin_out_abroad': 0}}
            _record(rw, 'carrier set out', f'{_name(r, hub)} has become a {spec["hub_levels"][0]} or larger and has a '
                    f'carrier of its own, starting with an empty cart and purse', hub=hub)
        rw['trade']['carriers'][hub]['scale'] = scale
    _record(rw, 'circuits drawn', 'the carriers\' rounds drawn again: ' + '; '.join(
        f'{_name(r, h)}: {len(m)}' for h, m in sorted(rw['trade']['circuits'].items())))


def advance(rw, days, after_day=None):
    """Run the region and its settlements by whole days, with the carriers going their rounds on visit days."""
    spec = data()['profiles'][rw['trade']['profile']]
    trader_spec = materials.data()['trader']
    for _ in range(days):
        region.advance(rw['region'], 1)
        any_w = next(iter(rw['places'].values()))['world']
        visit = (any_w['seconds'] // 86400) % trader_spec['every_days'] == trader_spec['every_days'] - 1
        order = []
        if visit:
            for hub, members in sorted(rw['trade']['circuits'].items()):
                _abroad(rw, hub, spec)
                order += [(s, hub) for s in members]
        carried_by = dict((s, hub) for s, hub in order)
        for sid in sorted(rw['places'], key=lambda s: ([o for o, _ in order].index(s) if s in carried_by else 10 ** 6, s)):
            rs = rw['places'][sid]
            w = rs['world']
            hub = carried_by.get(sid)
            if w.pop('carrier_called', None):  # rise-world-2: the carrier called at its hour on this place's own clock
                hub = None
            if hub:
                c = rw['trade']['carriers'][hub]
                w['carrier_in'] = c['stock']
                pays = _outside_pays(rw, c, spec)
                if pays:
                    w['carrier_pays_percent'] = pays
                sells = _unsold_percent(c, spec)
                if sells:
                    w['carrier_sells_percent'] = sells
                limit = _cart_room(rw, c, spec, sid)
                if limit is not None:
                    w['carrier_buys_up_to'] = limit
                brought = dict(w['carrier_in'])
                for m, q in c['stock'].items():
                    _add(c['ledger']['to_settlements'], m, q)
                c['stock'] = {}
            RS._settlement_day(rs)
            w.pop('carrier_pays_percent', None)
            w.pop('carrier_sells_percent', None)
            w.pop('carrier_buys_up_to', None)
            if hub:
                c = rw['trade']['carriers'][hub]
                back = w.pop('carrier_out', None)
                if back is None:  # no visit happened (the trader stayed away): the goods never left the cart
                    back = w.pop('carrier_in')
                else:
                    c['stats']['visits'] += 1
                for m, q in back.items():
                    _add(c['stock'], m, q)
                    _add(c['ledger']['from_settlements'], m, q)
                if spec.get('unsold_food_discount'):
                    for m, q in brought.items():
                        if m != 'money' and q > back.get(m, 0):
                            c.setdefault('sold_since', {})[m] = c.get('sold_since', {}).get(m, 0) + q - back.get(m, 0)
        import region_migration
        region_migration.advance(rw)
        import region_growth
        region_growth.end_of_day(rw)
        if after_day:
            after_day(rw)


def validate(rw):
    """Every carrier's stock equals its opening, plus what it took on, minus what it gave out."""
    for hub, c in rw['trade']['carriers'].items():
        led = c['ledger']
        for m in set(c['stock']) | set(led['opening']) | set(led['from_settlements']) | set(led['to_settlements']) \
                | set(led['imported']) | set(led['exported']):
            expected = (led['opening'].get(m, 0) + led['from_settlements'].get(m, 0) + led['imported'].get(m, 0)
                        - led['to_settlements'].get(m, 0) - led['exported'].get(m, 0))
            assert c['stock'].get(m, 0) == expected and expected >= 0, (hub, m)
    for rs in rw['places'].values():
        people.validate(rs['world'])
