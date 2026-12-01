"""Stress-test the people model on generated settlements.

Usage: python -B tools/stress_people.py [--households 120] [--days 365] [--seed 7]
       [--harvest 100] [--no-trader] [--stores-days 0] [--cooking cook-split-1]
Reports population, deaths and causes, hunger, relief given, and run time.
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


def run(households, days, seed, harvest, trader, stores_days, cooking=None):
    cast = settlement_gen.generate(seed, households)
    cast['conditions'] = {'harvest_percent': harvest, 'trader': trader}
    if cooking:
        cast['cooking_profile'] = cooking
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
            'notices': dict(collections.Counter(n['kind'] for n in w['notices'])),
            'cooking_profile': w['cooking_profile'],
            'cooked_kg': {k: v // 1000 for k, v in sorted(w.get('cooked', {}).items())},
            'uncooked_meals': w.get('uncooked_meals', 0),
            'baked_kg': {k: w['production'].get(k, 0) // 1000 for k in ('bread', 'meat_pie', 'apple_pie', 'honey_cake')},
            'decisions_per_kind': dict(counts)}


if __name__ == '__main__':
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument('--households', type=int, default=120)
    a.add_argument('--days', type=int, default=365)
    a.add_argument('--seed', default='7')
    a.add_argument('--harvest', type=int, default=100)
    a.add_argument('--no-trader', action='store_true')
    a.add_argument('--stores-days', type=int)
    a.add_argument('--cooking', help='a cooking profile from data/cooking.json (default: the world default, raw-1)')
    args = a.parse_args()
    print(json.dumps(run(args.households, args.days, args.seed, args.harvest, not args.no_trader, args.stores_days, args.cooking), indent=1))
