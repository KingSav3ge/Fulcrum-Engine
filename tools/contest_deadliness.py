"""How deadly is each contests profile? (decision U2; proposal profiles contest-1-*)

Usage: python -B tools/contest_deadliness.py [--fights 2000] [--seed 7] [--households 120] [--json out.json]

Builds a generated settlement, picks pairs of adults aged 16 to 50 (replayably), and
fights them under each profile in six situations. For every situation it reports, out
of 100 fights: someone killed on the spot, someone dead of wounds a few days later
(untended and with a healer), someone left with lasting harm, someone seriously
wounded, and the average number of blows. Nothing is written to any world.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'FulcrumEngine' / 'runtime'))
import chance  # noqa: E402
import contests  # noqa: E402
import people  # noqa: E402
import settlement_gen  # noqa: E402

SITUATIONS = [
    ('fist fight, both want to win', (None, None), ('subdue', 'subdue'), False),
    ('angry brawl, both want to hurt', (None, None), ('hurt', 'hurt'), False),
    ('knife against bare hands', ('knife', None), ('hurt', 'subdue'), False),
    ('knife against knife', ('knife', 'knife'), ('hurt', 'hurt'), False),
    ('axe against bare hands', ('axe', None), ('hurt', 'subdue'), False),
    ('ambush meaning to kill (knife)', ('knife', None), ('kill', 'subdue'), True),
]


def measure(w, pairs, prof_name):
    prof = contests.data()['profiles'][prof_name]
    w['rules']['contests'] = prof_name
    rows = []
    for label, weapons, intents, ambush in SITUATIONS:
        n = len(pairs)
        killed = died_untended = died_tended = lasting = serious = blows = 0
        for i, (a, b) in enumerate(pairs):
            rec = contests.fight(w, a, b, f'u2:{i}', weapons=weapons, intents=intents,
                                 surprise=a if ambush else None, prof=prof)
            blows += len(rec['blows'])
            if rec['killed']:
                killed += 1
                continue
            wounds = rec['injuries'][a] + rec['injuries'][b]
            if any(x['severity'] in ('serious', 'critical') for x in wounds):
                serious += 1
            dead_u = dead_t = harm = False
            for inj in wounds:
                if inj['crisis_done']:
                    continue
                u = contests.crisis(prof, inj, False, inj['digest'])
                t = contests.crisis(prof, inj, True, inj['digest'])
                dead_u |= u['dies']
                dead_t |= t['dies']
                harm |= t['lasting']
            died_untended += dead_u
            died_tended += dead_t
            lasting += harm
        pct = lambda x: round(100 * x / n, 1)  # noqa: E731
        rows.append({'situation': label, 'killed_on_the_spot': pct(killed),
                     'dead_within_days_untended': pct(killed + died_untended),
                     'dead_within_days_with_healer': pct(killed + died_tended),
                     'lasting_harm': pct(lasting), 'serious_wound': pct(serious),
                     'average_blows': round(blows / n, 1)})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--fights', type=int, default=2000)
    ap.add_argument('--seed', type=int, default=7)
    ap.add_argument('--households', type=int, default=120)
    ap.add_argument('--json')
    args = ap.parse_args()
    w = people.build(settlement_gen.generate(args.seed, args.households))
    adults = sorted(q for q, p in w['people'].items() if 16 <= p['age'] <= 50)
    pairs = []
    for i in range(args.fights):
        a = adults[chance.draw(w['cast'], f'pair:{i}', 'a') % len(adults)]
        b = adults[chance.draw(w['cast'], f'pair:{i}', 'b') % len(adults)]
        if a == b:
            b = adults[(adults.index(a) + 1) % len(adults)]
        pairs.append((a, b))
    out = {}
    for name, prof in contests.data()['profiles'].items():
        out[name] = measure(w, pairs, name)
        print(f'\n{name}: {prof["label"]}  ({len(pairs)} fights each, {len(adults)} adults, seed {args.seed})')
        print(f'  {"situation":34} {"killed":>7} {"dead,untended":>14} {"dead,healer":>12} {"lasting":>8} {"serious":>8} {"blows":>6}')
        for r in out[name]:
            print(f'  {r["situation"]:34} {r["killed_on_the_spot"]:>6}% {r["dead_within_days_untended"]:>13}% '
                  f'{r["dead_within_days_with_healer"]:>11}% {r["lasting_harm"]:>7}% {r["serious_wound"]:>7}% '
                  f'{r["average_blows"]:>6}')
    if args.json:
        Path(args.json).write_text(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
