"""Check a duchy run against the release pass/fail bars (data/release_bar.json, PROPOSED 4 December 2026).

Usage: python -B tools/duchy_bar.py DIR      (DIR holds year-NN.json from tools/duchy_years.py)

Prints, for each bar, PASS or FAIL and every year and check that failed. Exit code 0 when the chosen bar (or,
until the user chooses, the recommended one) passes, 1 otherwise.
"""
import json
import sys
from pathlib import Path

BAR = Path(__file__).resolve().parents[1] / 'FulcrumEngine' / 'data' / 'release_bar.json'


def years(run_dir):
    out = []
    for f in sorted(Path(run_dir).glob('year-*.json')):
        out.append(json.loads(f.read_text(encoding='utf-8')))
    return out


def check(bar, ys, ordinary):
    fails = []
    if not ys:
        return ['no years found']
    for y in ys:
        t = y['total']
        n, k = y['year'], t.get('year_kind') or ''
        permille = 1000 * t['deaths_hunger'] / max(1, t['alive'])
        any_lim = bar['max_hunger_deaths_permille_any_year']
        if any_lim is not None and permille > any_lim:
            fails.append(f'year {n} ({k}): {t["deaths_hunger"]} hunger deaths, {permille / 10:.2f}% of people')
        lim = bar.get('max_hunger_deaths_permille_ordinary_year')
        if (lim is not None and any(k.startswith(o) for o in ordinary) and permille > lim
                and not (any_lim is not None and permille > any_lim)):
            fails.append(f'year {n} ({k}, not a bad year): {t["deaths_hunger"]} hunger deaths, {permille / 10:.2f}% of people')
        lim = bar.get('max_poor_short_percent_any_year')
        if lim is not None and t['poor_short_percent'] > lim:
            fails.append(f'year {n} ({k}): poor households short on {t["poor_short_percent"]}% of days')
        lim = bar.get('max_coin_fall_percent_any_year')
        if lim is not None and t['coin_end'] * 100 < t['coin_start'] * (100 - lim):
            fails.append(f'year {n} ({k}): coin fell {100 - 100 * t["coin_end"] / t["coin_start"]:.1f}%')
    first, last = ys[0]['total'], ys[-1]['total']
    start_people = first['alive'] - first['births'] + first['deaths_other'] + first['deaths_hunger'] \
        - first['moved_in'] + first['moved_out']
    lim = bar.get('min_people_end_vs_start_percent')
    if lim is not None and last['alive'] * 100 < start_people * lim:
        fails.append(f'people: {start_people} at the start, {last["alive"]} at the end')
    lim = bar.get('max_coin_growth_percent_whole_run')
    if lim is not None and last['coin_end'] * 100 > first['coin_start'] * (100 + lim):
        fails.append(f'coin grew {100 * last["coin_end"] / first["coin_start"] - 100:.0f}% over the run')
    return fails


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    spec = json.loads(BAR.read_text(encoding='utf-8'))
    ys = years(sys.argv[1])
    use = spec['chosen'] or spec['recommended']
    ok = True
    print(f'{len(ys)} years checked')
    for key, bar in sorted(spec['bars'].items()):
        fails = check(bar, ys, spec['ordinary_year_kinds'])
        tag = ' (chosen)' if key == spec['chosen'] else ' (recommended, not yet chosen)' if key == use else ''
        print(f'bar {key}{tag}: {"PASS" if not fails else "FAIL"}')
        for f in fails:
            print('  - ' + f)
        if key == use:
            ok = not fails
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
