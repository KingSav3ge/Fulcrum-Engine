"""Run empty regions (profile region-1, stage R1) and report whether the land settles.

Usage: python -B tools/stress_region.py [--sizes dale,hundred,march,shire] [--seeds 1,2,3] [--years 10]
       [--kind vale|upland|forest] [--detail] [--summary]
For each region: its kind, land cover, deposits, regrowing stocks, the weather of each
year, and every wild species' numbers year by year. A species counts as settled
when, at every year's end, it stays between a quarter of and one and a half times
what the land holds in an ordinary year (Claude's test, for review). Drift compares
the average of the last three years with the first three. Species the land is too small to hold
(capacity under 2 heads) are listed as absent rather than failed.
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'FulcrumEngine' / 'runtime'))
import region  # noqa: E402


def run(seed, size, years, kind=None):
    t0 = time.time()
    r = region.generate(seed, size, kind=kind)
    gen = time.time() - t0
    start = region.totals(r)
    t0 = time.time()
    region.advance(r, years * region.data()['calendar']['year_days'])
    ran = time.time() - t0
    end = region.totals(r)
    area = sum(start['cover_m2'].values())
    species = {}
    for key in r['wildlife']:
        cap = r['wildlife'][key]['capacity_milli'] // 1000
        series = [start['wildlife'][key]] + [h['wildlife'][key]['end'] for h in r['history']]
        if cap < 2:
            species[key] = {'verdict': 'absent (land too small)', 'capacity': cap, 'series': series}
            continue
        first, last = series[0], series[-1]
        low, high = min(series), max(series)
        ok = low * 4 >= cap and high * 2 <= cap * 3
        early, late = sum(series[:3]) / 3, sum(series[-3:]) / 3
        species[key] = {'verdict': 'settled' if ok else 'NOT SETTLED', 'capacity': cap, 'start': first, 'end': last,
                        'low_percent_of_capacity': 100 * low // cap, 'high_percent_of_capacity': 100 * high // cap,
                        'drift_percent': round(100 * (late - early) / early) if early else None, 'series': series}
    return {
        'seed': seed, 'size': size, 'km2': area // 1_000_000, 'kind': r['kind'],
        'seconds': {'generate_and_settle': round(gen, 2), 'run': round(ran, 2)},
        'saved_kb': len(json.dumps(r)) // 1024,
        'cover_percent': {k: round(100 * v / area, 1) for k, v in start['cover_m2'].items()},
        'rivers': {'cells_with_stream_or_river': start['river_cells'], 'meres': start['meres'],
                   'inflow_catchment_km2': r['inflow_catchment_km2']},
        'deposits_t': {k: v // 1_000_000 for k, v in start['deposits_g'].items()},
        'deposits_unchanged': start['deposits_g'] == end['deposits_g'],
        'salt_spring_t_per_year': start['salt_spring_g_per_year'] // 1_000_000,
        'timber_t': [start['timber_g'] // 1_000_000, end['timber_g'] // 1_000_000],
        'fallen_wood_t': [start['deadwood_g'] // 1_000_000, end['deadwood_g'] // 1_000_000],
        'fish_kg': [start['fish_g'] // 1000, end['fish_g'] // 1000],
        'wild_food_t_per_year': sum(region.wild_food_g(r, c, m) for c in r['cells'] for m in range(12)) // 1_000_000,
        'years': [{'kind': h['year_kind'], 'growth': h['growth_index'], 'temp_c': h['mean_temp_dc'] / 10,
                   'rain_mm': h['rain_mm'], 'frost_days': h['frost_days']} for h in r['history']],
        'wildlife': species,
        'settled': all(not v['verdict'].startswith('NOT') for v in species.values()),
    }


def summarise(results):
    """One block per size across all seeds: wildlife range against capacity, stocks and timing."""
    lines = []
    for size in dict.fromkeys(r['size'] for r in results):
        res = [r for r in results if r['size'] == size]
        kinds = {}
        for r in res:
            kinds[r['kind']] = kinds.get(r['kind'], 0) + 1
        lines.append(f"{size} ({res[0]['km2']} km2): {sum(r['settled'] for r in res)} of {len(res)} settled; kinds {kinds}; "
                     f"slowest 10-year run {max(r['seconds']['run'] for r in res)} s; largest save {max(r['saved_kb'] for r in res)} KB")
        for key in res[0]['wildlife']:
            here = [r['wildlife'][key] for r in res if not r['wildlife'][key]['verdict'].startswith('absent')]
            caps = [r['wildlife'][key]['capacity'] for r in res]
            if not here:
                lines.append(f"  {key:10} absent everywhere (the land holds under 2; capacity {min(caps)}-{max(caps)})")
                continue
            lines.append(f"  {key:10} capacity {min(caps)}-{max(caps)}; end {min(h['end'] for h in here)}-{max(h['end'] for h in here)}; "
                         f"lowest {min(h['low_percent_of_capacity'] for h in here)}% and highest "
                         f"{max(h['high_percent_of_capacity'] for h in here)}% of capacity; drift "
                         f"{min(h['drift_percent'] for h in here):+d}% to {max(h['drift_percent'] for h in here):+d}%"
                         f"{'; absent in ' + str(len(res) - len(here)) if len(here) < len(res) else ''}")
        change = lambda pair: round(100 * (pair[1] - pair[0]) / pair[0], 1) if pair[0] else 0.0
        for label, field in (('standing timber', 'timber_t'), ('fallen wood', 'fallen_wood_t'), ('fish', 'fish_kg')):
            ch = [change(r[field]) for r in res]
            lines.append(f"  {label} change over the run: {min(ch)}% to {max(ch)}%")
        lines.append(f"  finite deposits unchanged with nobody digging: {all(r['deposits_unchanged'] for r in res)}")
    return '\n'.join(lines)


if __name__ == '__main__':
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument('--sizes', default=','.join(region.data()['sizes']))
    a.add_argument('--seeds', default='7')
    a.add_argument('--years', type=int, default=10)
    a.add_argument('--kind')
    a.add_argument('--detail', action='store_true', help='print every region in full, not just the summary table')
    a.add_argument('--summary', action='store_true', help='add a block per size across all seeds')
    args = a.parse_args()
    results = [run(seed, size, args.years, args.kind) for size in args.sizes.split(',') for seed in args.seeds.split(',')]
    if args.detail:
        print(json.dumps(results, indent=1))
    for res in results:
        bad = [k for k, v in res['wildlife'].items() if v['verdict'].startswith('NOT')]
        absent = [k for k, v in res['wildlife'].items() if v['verdict'].startswith('absent')]
        print(f"{res['size']:8} seed {res['seed']:>3} {res['kind']:7} {'settled' if res['settled'] else 'NOT SETTLED: ' + ','.join(bad)}"
              f"{'  absent: ' + ','.join(absent) if absent else ''}  run {res['seconds']['run']}s  save {res['saved_kb']} KB")
    print(f"{sum(r['settled'] for r in results)} of {len(results)} regions settled")
    if args.summary:
        print(summarise(results))
