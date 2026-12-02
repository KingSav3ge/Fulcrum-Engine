"""What each region size can support (profile region-1, stage R2).

Usage: python -B tools/support_region.py [--sizes dale,hundred,march,shire,duchy] [--seeds 1,...,10] [--detail]
For every size and seed: the people the land feeds and warms in an ordinary year
(as found, and with good woodland cleared to fields), in a drought year (60% growth),
what limits them, where food comes from, how many settlements the founding rule
allows (the cap), and how many there are, at what size levels, if each grows to its
land before the next is founded. Then a summary per
size and kind of region (lowest, median and highest over the seeds).
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'FulcrumEngine' / 'runtime'))
import region  # noqa: E402
import region_support  # noqa: E402


def run(seed, size):
    r = region.generate(seed, size)
    rep = region_support.report(r)
    return {'seed': seed, 'size': size, 'kind': r['kind'], **rep}


def spread(values):
    v = sorted(values)
    return f'{v[0]}-{v[len(v) // 2]}-{v[-1]}' if v else '-'


def summarise(results):
    lines = [f"Each figure is lowest-median-highest over the seeds. People need {region_support.mean_need_kcal()} kcal a day "
             f"on average; land fit for the plough gives {region_support.grain_kcal_per_m2()} kcal of grain per m2 a year net."]
    for size in dict.fromkeys(r['size'] for r in results):
        res = [r for r in results if r['size'] == size]
        km2 = res[0]['as_found']['km2']
        lines.append(f"\n{size} ({km2} km2), {len(res)} seeds")
        for kind in sorted({r['kind'] for r in res}):
            rk = [r for r in res if r['kind'] == kind]
            lines.append(f"  {kind} ({len(rk)}): people as found {spread([r['as_found']['people'] for r in rk])}"
                         f" ({spread([r['as_found']['people_per_km2'] for r in rk])} per km2); cleared "
                         f"{spread([r['cleared']['people'] for r in rk])}; drought year {spread([r['drought_year']['people'] for r in rk])};"
                         f" limited by {sorted({r['as_found']['limit'] for r in rk})}; fuel for "
                         f"{spread([r['as_found']['by_fuel'] for r in rk])}")
        lines.append(f"  settlements that can be founded under the founding rule (the cap): {spread([r['cap'] for r in res])}")
        lines.append(f"  if each grows to its land before the next is founded: {spread([r['grown']['count'] for r in res])} settlements,"
                     f" {spread([r['grown']['people'] for r in res])} people")
        lines.append('     ' + ', '.join(f"{name} {spread([r['grown']['levels'][name] for r in res])}"
                                       for name, _ in region_support.levels()))
    return '\n'.join(lines)


if __name__ == '__main__':
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument('--sizes', default='dale,hundred,march,shire,duchy')
    a.add_argument('--seeds', default=','.join(str(i) for i in range(1, 11)))
    a.add_argument('--detail', action='store_true')
    args = a.parse_args()
    results = [run(seed, size) for size in args.sizes.split(',') for seed in args.seeds.split(',')]
    if args.detail:
        print(json.dumps(results, indent=1))
    print(summarise(results))
