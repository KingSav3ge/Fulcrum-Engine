"""Stress-test the people model on generated settlements.

Usage: python -B tools/stress_people.py [--households 120] [--days 365] [--seed 7]
       [--harvest 100] [--no-trader] [--stores-days 0] [--labour labour-1]
       [--cooking cook-split-1] [--plots plots-1]
Reports population, deaths and causes, hunger, relief given, community building
condition and projects, saved size, margin above survival, and run time.
"""
import argparse
import collections
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'FulcrumEngine' / 'runtime'))
import cooking as cooking_mod  # noqa: E402
import plots as plots_mod  # noqa: E402
import materials  # noqa: E402
import people  # noqa: E402
import settlement_gen  # noqa: E402


def run(households, days, seed, harvest, trader, stores_days, labour=None, cooking=None, plot_rules=None):
    cast = settlement_gen.generate(seed, households)
    cast['conditions'] = {'harvest_percent': harvest, 'trader': trader}
    if labour:
        cast['rules'] = {'labour': labour}
    if cooking:
        cast['rules'] = {**cast.get('rules', {}), 'cooking': cooking}
    if plot_rules:
        cast['rules'] = {**cast.get('rules', {}), 'plots': plot_rules}
    if stores_days is not None:
        for h in cast['households'].values():
            h['stock']['barley'] = h['stock']['barley'] * stores_days // 45
    w = people.build(cast)
    start = time.time()
    under5 = collections.Counter()
    for _ in range(days):
        people.advance(w, 86400)
        for h in w['households']:
            if people.living(w, h):
                under5[h, 'days'] += 1
                under5[h, 'short'] += people.food_days_x10(w, h) < 50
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
            'decisions_per_kind': dict(counts),
            'margin': margin(w, under5),
            'labour': w.get('labour', {}).get('stats', {}),
            'cooking_profile': cooking_mod.profile(w)[0],
            'cooked_kg': {k: v // 1000 for k, v in sorted(w.get('cooked', {}).items())},
            'uncooked_meals': w.get('uncooked_meals', 0),
            'baked_kg': {k: w['production'].get(k, 0) // 1000 for k in ('bread', 'meat_pie', 'apple_pie', 'honey_cake')},
            'plots': plots_mod.summary(w),
            'produced_kg': {k: w['ledger']['produced'].get(k, 0) // 1000 for k in ('apples', 'honey', 'butter', 'eggs', 'cheese', 'fresh_meat')}}


def margin(w, under5):
    """How far above bare survival households live: days under 5 days of food, money, and bad debts."""
    by_class = collections.defaultdict(lambda: [0, 0, []])
    worst = 0
    for h, v in w['households'].items():
        days = under5[h, 'days']
        if not days:
            continue
        c = by_class[v.get('wealth_class', 'new')]
        c[0] += days
        c[1] += under5[h, 'short']
        c[2].append(w['stocks'][h].get('money', 0))
        worst = max(worst, 100 * under5[h, 'short'] // days)
    return {'percent_of_days_under_5_days_food': {k: round(100 * v[1] / v[0], 1) for k, v in by_class.items()},
            'median_money_at_end': {k: sorted(v[2])[len(v[2]) // 2] for k, v in by_class.items()},
            'households_over_10_percent_of_days_short': sum(
                1 for h in w['households'] if under5[h, 'days'] and 10 * under5[h, 'short'] > under5[h, 'days']),
            'worst_household_percent_short': worst,
            'bad_debts': sum(1 for d in w['credit'].values() if d['bad'])}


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
    a.add_argument('--cooking', help='opt-in cooking rule profile from data/cooking.json, for example cook-split-1')
    a.add_argument('--labour', help='opt-in labour rule profile, for example labour-1')
    a.add_argument('--plots', help='opt-in home plots and settlement farm profile, for example plots-1')
    args = a.parse_args()
    print(json.dumps(run(args.households, args.days, args.seed, args.harvest, not args.no_trader, args.stores_days, args.labour, args.cooking, args.plots), indent=1))
