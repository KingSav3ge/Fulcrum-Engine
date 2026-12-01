"""Stress-test the people model on generated settlements.

Usage: python -B tools/stress_people.py [--households 120] [--days 365] [--seed 7]
       [--harvest 100] [--no-trader] [--stores-days 0]
Reports population, deaths and causes, hunger, relief given, community building
condition and projects, saved size, and run time.
"""
import argparse
import collections
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'FulcrumEngine' / 'runtime'))
import materials  # noqa: E402
import people  # noqa: E402
import settlement_gen  # noqa: E402


def run(households, days, seed, harvest, trader, stores_days):
    cast = settlement_gen.generate(seed, households)
    cast['conditions'] = {'harvest_percent': harvest, 'trader': trader}
    if stores_days is not None:
        for h in cast['households'].values():
            h['stock']['barley'] = h['stock']['barley'] * stores_days // 45
    w = people.build(cast)
    start = time.time()
    people.advance(w, days * 86400)
    elapsed = time.time() - start
    counts = w['decision_counts']
    dead = [p for p in w['people'].values() if not p['alive']]
    return {'people': len(w['people']), 'households': len(w['households']), 'days': days,
            'seconds': round(elapsed, 1), 'deaths': len(dead),
            'deaths_by_age': dict(collections.Counter(('child' if p['age'] < 13 else 'elder' if p['age'] >= 60 else 'adult') for p in dead)),
            'health': dict(collections.Counter(p['health'] for p in w['people'].values())),
            'households_under_5_days_food': sum(people.food_days_x10(w, h) < 50 for h in w['households'] if people.living(w, h)),
            'notices_last_week': dict(collections.Counter(n['kind'] for n in w['notices'])),
            'chronicle': dict(collections.Counter(n['kind'] for n in w['chronicle'])),
            'community_buildings': _community(w),
            'community_projects': dict(collections.Counter(f"{p['type']} {p['status']}" for p in w['projects'].values()
                                                           if p['owner'] == 'community')),
            'treasury_money': w['stocks']['treasury'].get('money', 0),
            'saved_kb': len(json.dumps(w)) // 1024,
            'decisions_per_kind': dict(counts)}


def _community(w):
    rows = sorted((b['condition'] // 100, b['type']) for b in w['layout']['buildings'].values() if b['owner'] == 'community')
    if not rows:
        return {}
    return {'count': len(rows), 'average_percent': sum(r[0] for r in rows) // len(rows),
            'below_50_percent': [f'{t} {c}%' for c, t in rows if c < 50]}


if __name__ == '__main__':
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument('--households', type=int, default=120)
    a.add_argument('--days', type=int, default=365)
    a.add_argument('--seed', default='7')
    a.add_argument('--harvest', type=int, default=100)
    a.add_argument('--no-trader', action='store_true')
    a.add_argument('--stores-days', type=int)
    args = a.parse_args()
    print(json.dumps(run(args.households, args.days, args.seed, args.harvest, not args.no_trader, args.stores_days), indent=1))
