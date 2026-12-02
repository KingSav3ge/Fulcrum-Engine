"""Stress-test a settlement placed in its region (profile region-settle-1, stage R3).

Usage: python -B tools/stress_region_settlement.py [--duchy first-duchy] [--settlement s4] [--years 1]
       [--bad-year] [--no-trader] [--harvest-rule growth_index] [--harvest 40] [--plots plots-1]
The settlement comes from the duchy (its own seed and households) and stands on its
own cell; the rest of the duchy's settlements are not simulated yet (R4). Runs with
the steady-state rules (labour-1, cook-split-1, trade-1) and reports the same checks
as stress_people.py, plus what the settlement took from the land within reach and
what is left there. --bad-year makes the first year a drought (the region's
'bad_dry' year kind); with --no-trader it is the famine check.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'FulcrumEngine' / 'runtime'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import duchy  # noqa: E402
import region_settlement as RS  # noqa: E402
import stress_people  # noqa: E402

RULES = {'labour': 'labour-1', 'cooking': 'cook-split-1', 'economy': 'trade-1'}


def run(duchy_id, settlement_id, years, bad_year, trader, harvest_rule=None, harvest=100, plots=None):
    r = duchy.build(duchy_id)
    s = next(x for x in r['settlements'] if x['id'] == settlement_id)
    if bad_year:
        r['forced_year_kinds'] = {'0': 'bad_dry'}
    cast = duchy.cast(r, settlement_id)
    cast['conditions'] = {'harvest_percent': harvest, 'trader': trader}
    cast['rules'] = dict(RULES)
    if plots:
        cast['rules']['plots'] = plots
    box = {}
    if harvest_rule:
        RS.data()['profiles'][RS.found.__kwdefaults__['profile']]['harvest_rule'] = harvest_rule

    def make(c):
        box['rs'] = RS.found(r, c, s['cell'])
        return box['rs']['world']

    def step(w):
        RS.advance(box['rs'], 1)

    out = stress_people.run(0, 365 * years, None, harvest, trader, None, cast=cast, make_world=make, step=step)
    out['settlement'] = {k: s[k] for k in ('id', 'name', 'level', 'people', 'households', 'x', 'y')}
    out['land'] = RS.report(box['rs'])
    out['records'] = [x['reason'] for x in box['rs']['records'] if x['kind'] in ('common pasture set', 'fields placed',
                                                                            'nothing left within reach')][:12]
    out['saved_kb_with_region'] = len(json.dumps(box['rs'])) // 1024
    return out


if __name__ == '__main__':
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument('--duchy', default='first-duchy')
    a.add_argument('--settlement', default='s4')
    a.add_argument('--years', type=int, default=1)
    a.add_argument('--bad-year', action='store_true')
    a.add_argument('--no-trader', action='store_true')
    a.add_argument('--harvest-rule')
    a.add_argument('--plots', help='home plots and settlement farm profile, for example plots-1')
    a.add_argument('--harvest', type=int, default=100, help='harvest percent, used with --harvest-rule fixed')
    args = a.parse_args()
    print(json.dumps(run(args.duchy, args.settlement, args.years, args.bad_year, not args.no_trader, args.harvest_rule,
                         args.harvest, args.plots),
                     indent=1))
