"""Run a whole duchy: every settlement living at once in its region (stage R4, provisional).

Usage: python -B tools/stress_duchy.py [--duchy first-duchy] [--days 365] [--plots plots-2] [--trade carrier-1]
       [--only s1,s4] [--workers 4]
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


def run(duchy_id='first-duchy', days=365, plots=None, only=None, after_day=None, rules=None, trade=None, simulate=None,
        focus=None):
    """focus: the settlement id where the player is (far ones run in daily summary). simulate: the settlement ids this process runs (the others are placed, so land is shared out the same
    way, then set aside). Used by run_parallel; without carriers settlements don't affect each other."""
    r = duchy.build(duchy_id)
    rules = dict(rules or RULES)
    if plots:
        rules['plots'] = plots
    places = {}
    for s in r['settlements']:
        if s.get('reserved') or (only and s['id'] not in only):
            continue
        if simulate is not None and s['id'] not in simulate:
            places[s['id']] = (None, s['cell'])  # placed only
            continue
        cast = duchy.cast(r, s['id'])
        cast['rules'] = dict(rules)
        places[s['id']] = (cast, s['cell'])
    assert simulate is None or not trade, 'carriers join the settlements every week: run them in one process'
    rw = RS.found_all(r, places, simulate=simulate)
    if focus:
        RS.set_focus(rw, next(s['cell'] for s in r['settlements'] if s['id'] == focus))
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
        dead = sum(1 for p in w['people'].values() if not p['alive'] and not p.get('moved_to'))
        moved = sum(1 for p in w['people'].values() if p.get('moved_to'))
        rows[sid] = {'name': names[sid]['name'], 'level': names[sid]['level'], 'people': len(w['people']) - moved,
                     'alive': len(w['people']) - moved - dead, 'deaths': dead, 'moved_away': moved, 'detail': w.get('detail', 'full'),
                     'poor_short_percent': round(100 * short[sid, 'short'] / max(1, short[sid, 'days']), 1),
                     'coin_start': start[sid], 'coin_end': coin(w), 'treasury': w['stocks']['treasury'].get('money', 0),
                     'drawn_t': {k: v // 1_000_000 for k, v in sorted(rs['drawn'].items()) if v >= 1_000_000},
                     'reach_km2': len(rs['reach']), '_poor_days': short[sid, 'days'], '_poor_short': short[sid, 'short']}
    for rs in rw['places'].values():
        people.validate(rs['world'])
    total = _total(rows, days, elapsed, [h['year_kind'] for h in r['history']][-(days // 365 or 1):])
    if trade:
        total['carriers'] = {hub: {'serves': len(rw['trade']['circuits'][hub]), **c['stats'],
                                   'coin_now': c['stock'].get('money', 0)} for hub, c in rw['trade']['carriers'].items()}
    return {'total': total, 'settlements': rows}, rw


def _total(rows, days, seconds, year_kinds):
    return {'settlements': len(rows), 'people': sum(x['people'] for x in rows.values()),
            'deaths': sum(x['deaths'] for x in rows.values()),
            'coin_start': sum(x['coin_start'] for x in rows.values()), 'coin_end': sum(x['coin_end'] for x in rows.values()),
            'poor_short_percent': round(100 * sum(x['_poor_short'] for x in rows.values())
                                        / max(1, sum(x['_poor_days'] for x in rows.values())), 1),
            'days': days, 'seconds': round(seconds, 1), 'year_kinds': year_kinds,
            'leader': region_roads.leader([{'id': sid, 'name': x['name'], 'people': x['alive']}
                                           for sid, x in rows.items()])[1]}


def _worker(job):
    out, _ = run(**job)
    return out


def run_parallel(workers, duchy_id='first-duchy', days=365, plots=None, only=None, rules=None, focus=None):
    """The same run split over several processes, settlements shared out by size. Gives exactly the same
    results as run() without carriers, since then settlements touch only their own land."""
    import multiprocessing
    r = duchy.build(duchy_id)
    ids = sorted((s for s in r['settlements'] if not s.get('reserved') and (not only or s['id'] in only)),
                 key=lambda s: (-s['people'], s['id']))
    groups = [[] for _ in range(workers)]
    load = [0] * workers
    for s in ids:  # largest first, each to the least loaded process
        k = load.index(min(load))
        groups[k].append(s['id'])
        load[k] += s['people']
    t0 = time.time()
    jobs = [dict(duchy_id=duchy_id, days=days, plots=plots, only=only, rules=rules, simulate=set(g), focus=focus)
            for g in groups if g]
    with multiprocessing.get_context('fork').Pool(len(jobs)) as pool:
        parts = pool.map(_worker, jobs)
    rows = {}
    for part in parts:
        rows.update(part['settlements'])
    rows = dict(sorted(rows.items()))
    total = _total(rows, days, time.time() - t0, parts[0]['total']['year_kinds'])
    total['processes'] = len(jobs)
    return {'total': total, 'settlements': rows}


if __name__ == '__main__':
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument('--duchy', default='first-duchy')
    a.add_argument('--days', type=int, default=365)
    a.add_argument('--plots')
    a.add_argument('--trade', help='trade between settlements, for example carrier-1')
    a.add_argument('--only', help='comma-separated settlement ids, for a smaller run')
    a.add_argument('--workers', type=int, default=1, help='processes to share the settlements over (not with --trade)')
    a.add_argument('--focus', help='settlement id where the player is: settlements far from it run in daily summary')
    args = a.parse_args()
    only = set(args.only.split(',')) if args.only else None
    if args.workers > 1 and not args.trade:
        out = run_parallel(args.workers, args.duchy, args.days, args.plots, only, focus=args.focus)
    else:
        out, _ = run(args.duchy, args.days, args.plots, only, trade=args.trade, focus=args.focus)
    print(json.dumps(out, indent=1, ensure_ascii=False))
