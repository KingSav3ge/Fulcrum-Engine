"""Run a whole duchy: every settlement living at once in its region (stage R4, provisional).

Usage: python -B tools/stress_duchy.py [--duchy first-duchy] [--days 365] [--plots plots-2] [--trade carrier-1]
       [--only s1,s4]
Each settlement is made from its own seed and households (duchy.cast) and stands on
its own cell; where reaches overlap, each cell belongs to the nearer settlement. The
region runs once a day, then every settlement. Rules: labour-1, cook-split-1 and
trade-1 (each settlement still has its own abstract trader until trade between
settlements is built). Reports, for each settlement and in all: people, deaths, the
share of days poor households were short of food (under 5 days), coin at the start
and end, the treasury, and what it took from its land; and the run time.
"""
import argparse
import collections
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'FulcrumEngine' / 'runtime'))
import duchy  # noqa: E402
import people  # noqa: E402
import region_roads  # noqa: E402
import region_settlement as RS  # noqa: E402
import region_trade  # noqa: E402

RULES = {'labour': 'labour-1', 'cooking': 'cook-split-1', 'economy': 'trade-1'}


def coin(w):
    return sum(s.get('money', 0) for s in w['stocks'].values())


def run(duchy_id='first-duchy', days=365, plots=None, only=None, after_day=None, rules=None, trade=None):
    r = duchy.build(duchy_id)
    rules = dict(rules or RULES)
    if plots:
        rules['plots'] = plots
    places = {}
    for s in r['settlements']:
        if s.get('reserved') or (only and s['id'] not in only):
            continue
        cast = duchy.cast(r, s['id'])
        cast['rules'] = dict(rules)
        places[s['id']] = (cast, s['cell'])
    rw = RS.found_all(r, places)
    start = {sid: coin(rs['world']) for sid, rs in rw['places'].items()}
    short = collections.Counter()
    t0 = time.time()

    def tally(rw):
        for sid, rs in rw['places'].items():
            w = rs['world']
            for h, v in w['households'].items():
                if v.get('wealth_class') == 'poor' and people.living(w, h):
                    short[sid, 'days'] += 1
                    short[sid, 'short'] += people.food_days_x10(w, h) < 50
        if after_day:
            after_day(rw)

    if trade:
        region_trade.start(rw, trade)
        region_trade.advance(rw, days, after_day=tally)
        region_trade.validate(rw)
    else:
        RS.advance_all(rw, days, after_day=tally)
    elapsed = time.time() - t0
    names = {s['id']: s for s in r['settlements']}
    rows = {}
    for sid, rs in sorted(rw['places'].items()):
        w = rs['world']
        dead = sum(1 for p in w['people'].values() if not p['alive'])
        rows[sid] = {'name': names[sid]['name'], 'level': names[sid]['level'], 'people': len(w['people']),
                     'alive': len(w['people']) - dead, 'deaths': dead,
                     'poor_short_percent': round(100 * short[sid, 'short'] / max(1, short[sid, 'days']), 1),
                     'coin_start': start[sid], 'coin_end': coin(w), 'treasury': w['stocks']['treasury'].get('money', 0),
                     'drawn_t': {k: v // 1_000_000 for k, v in sorted(rs['drawn'].items()) if v >= 1_000_000},
                     'reach_km2': len(rs['reach'])}
    for rs in rw['places'].values():
        people.validate(rs['world'])
    total = {'settlements': len(rows), 'people': sum(x['people'] for x in rows.values()),
             'deaths': sum(x['deaths'] for x in rows.values()),
             'coin_start': sum(start.values()), 'coin_end': sum(x['coin_end'] for x in rows.values()),
             'poor_short_percent': round(100 * sum(short[s, 'short'] for s in rows) / max(1, sum(short[s, 'days'] for s in rows)), 1),
             'days': days, 'seconds': round(elapsed, 1), 'year_kinds': [h['year_kind'] for h in r['history']][-(days // 365 or 1):],
             'leader': region_roads.leader([{'id': sid, 'name': x['name'], 'people': x['alive']}
                                            for sid, x in rows.items()])[1]}
    if trade:
        total['carriers'] = {hub: {'serves': len(rw['trade']['circuits'][hub]), **c['stats'],
                                   'coin_now': c['stock'].get('money', 0)} for hub, c in rw['trade']['carriers'].items()}
    return {'total': total, 'settlements': rows}, rw


if __name__ == '__main__':
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument('--duchy', default='first-duchy')
    a.add_argument('--days', type=int, default=365)
    a.add_argument('--plots')
    a.add_argument('--trade', help='trade between settlements, for example carrier-1')
    a.add_argument('--only', help='comma-separated settlement ids, for a smaller run')
    args = a.parse_args()
    out, _ = run(args.duchy, args.days, args.plots, set(args.only.split(',')) if args.only else None,
                 trade=args.trade)
    print(json.dumps(out, indent=1, ensure_ascii=False))
