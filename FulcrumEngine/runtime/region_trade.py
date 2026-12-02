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
    for m in sorted(stock):
        if m == 'money':
            continue
        is_food = 'food' in materials.data()['materials'][m]
        if m in imports and not is_food:
            continue
        q = stock[m] - (food_keep.get(m, 0) if is_food else 0)
        if q <= 0:
            continue
        pay = money.price(m, q, w['currency']) * spec['abroad_buys_at_percent'] // 100
        _add(stock, m, -q)
        _add(led['exported'], m, q)
        _add(stock, 'money', pay)
        _add(led['imported'], 'money', pay)
        sold += pay
    t = materials.data()['trader']
    reserve = t['purse_coins'] * c['scale'] * spec['coin_reserve_visits']
    bought = 0
    for m, want in sorted(_brings(c['scale']).items()):
        if m not in imports:
            continue
        q = want - stock.get(m, 0)
        if q <= 0:
            continue
        cost = money.price(m, q, w['currency'])
        spare = stock.get('money', 0) - reserve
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
    c['stats']['coin_in_from_abroad'] += sold
    c['stats']['coin_out_abroad'] += bought
    _record(rw, 'carrier traded beyond the region', f'at {_name(rw["region"], hub)}: sold goods abroad for '
            f'{sold} and bought outside goods for {bought} (coin {"in" if sold >= bought else "out"} {abs(sold - bought)})',
            hub=hub, sold=sold, bought=bought)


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
            if hub:
                c = rw['trade']['carriers'][hub]
                w['carrier_in'] = c['stock']
                for m, q in c['stock'].items():
                    _add(c['ledger']['to_settlements'], m, q)
                c['stock'] = {}
            RS._settlement_day(rs)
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
        import region_migration
        region_migration.advance(rw)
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
