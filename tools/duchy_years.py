"""Run the whole first duchy for many years, with every adopted rule, and report year by year.

Usage: python -B tools/duchy_years.py [--years 25] [--city 2500] [--focus none|<settlement id>]
       [--out DIR] [--resume]

Rules: labour-1, cook-split-1, trade-1, plots-2, feast-1, settlements in their region under region-settle-3
(migration, newcomers get help first), carriers on the roads (carrier-1). --proposed runs the recommended
options on the cards of 2 December 2026 and the fixes instead (region-settle-4, carrier-2, trade-2). --city N puts N people on the
duchy's city site at the start (made by the settlement generator like every other settlement); 0 leaves it
empty. With no player (--focus none) every settlement is far from the player, so all run in daily summary
(the adopted detail-by-distance rule).

Each year it writes DIR/year-NN.json: for every settlement and in all, people alive, births, deaths (of age
and other causes, and of hunger), moves in and out, the share of days households and poor households were
short of food, coin, treasury, community buildings (average condition and how many at 0%), herds, and what
the carriers did. DIR/state.pickle holds the whole run after each year, so --resume carries on from it.
"""
import argparse
import collections
import json
import pickle
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'FulcrumEngine' / 'runtime'))
import duchy  # noqa: E402
import people  # noqa: E402
import region_roads  # noqa: E402
import region_settlement as RS  # noqa: E402
import region_trade  # noqa: E402
import settlement_gen  # noqa: E402

RULES = {'labour': 'labour-1', 'cooking': 'cook-split-1', 'economy': 'trade-1', 'plots': 'plots-2', 'feasts': 'feast-1'}
YEAR = 365


def coin(w):
    return sum(s.get('money', 0) for s in w['stocks'].values())


PROPOSED = {'settle': 'region-settle-4', 'carrier': 'carrier-2', 'economy': 'trade-2'}
ADOPTED = {'settle': 'region-settle-3', 'carrier': 'carrier-1', 'economy': 'trade-1'}


def setup(city=2500, focus=None, duchy_id='first-duchy', rules=None, profiles=None):
    profiles = profiles or ADOPTED
    r = duchy.build(duchy_id)
    places = {}
    for s in r['settlements']:
        if s.get('reserved'):
            if not city:
                continue
            hh = max(1, city * 100 // duchy.people_per_household_x100())
            s.update(reserved=False, level='city', name='the City', households=hh, people=city,
                     settlement_seed=f'{duchy_id}-city')
            cast = settlement_gen.generate(s['settlement_seed'], hh, name=s['name'])
        else:
            cast = duchy.cast(r, s['id'])
        cast['rules'] = {**(rules or RULES), 'economy': profiles['economy']}
        places[s['id']] = (cast, s['cell'])
    rw = RS.found_all(r, places, profile=profiles['settle'])
    far_corner = 0  # nobody stands within 10 km of the duchy's corner, so every settlement is "far from the player"
    RS.set_focus(rw, far_corner if focus in (None, 'none') else
                 next(s['cell'] for s in r['settlements'] if s['id'] == focus))
    region_trade.start(rw, profiles['carrier'])
    rw['years_run'] = {'done': 0, 'seen': {sid: {pid for pid, p in rs['world']['people'].items()}
                                           for sid, rs in rw['places'].items()},
                       'alive': {sid: {pid for pid, p in rs['world']['people'].items() if p['alive']}
                                 for sid, rs in rw['places'].items()}}
    return rw


def _fresh_tally():
    return collections.Counter()


def run_year(rw, out_dir, t_start):
    yr = rw['years_run']
    tally = collections.Counter()

    def day(rw):
        for sid, rs in rw['places'].items():
            w = rs['world']
            for h, v in w['households'].items():
                if not people.living(w, h):
                    continue
                short = people.food_days_x10(w, h) < 50
                tally[sid, 'hh_days'] += 1
                tally[sid, 'hh_short'] += short
                if v.get('wealth_class') == 'poor':
                    tally[sid, 'poor_days'] += 1
                    tally[sid, 'poor_short'] += short
            seen, alive = yr['seen'].setdefault(sid, set()), yr['alive'].setdefault(sid, set())
            for pid, p in w['people'].items():
                if pid not in seen:
                    seen.add(pid)
                    if p.get('moved_from') or p.get('age', 0) > 0:
                        tally[sid, 'moved_in'] += 1
                    else:
                        tally[sid, 'births'] += 1
                    if p['alive']:
                        alive.add(pid)
                elif pid in alive and not p['alive']:
                    alive.discard(pid)
                    if p.get('moved_to'):
                        tally[sid, 'moved_out'] += 1
                    elif p.get('days_ill_starving', 0) > 0 or p.get('days_starving', 0) > 0:
                        tally[sid, 'deaths_hunger'] += 1
                    else:
                        tally[sid, 'deaths_other'] += 1

    coin0 = {sid: coin(rs['world']) for sid, rs in rw['places'].items()}
    carriers0 = {hub: dict(c['stats']) for hub, c in rw['trade']['carriers'].items()}
    t0 = time.time()
    region_trade.advance(rw, YEAR, after_day=day)
    region_trade.validate(rw)
    yr['done'] += 1
    r = rw['region']
    meta = {s['id']: s for s in r['settlements']}
    rows = {}
    for sid, rs in sorted(rw['places'].items()):
        w = rs['world']
        comm = [b['condition'] for b in w['layout']['buildings'].values() if b['owner'] == 'community']
        herds = collections.Counter()
        for hh in w.get('herds', {}).values():
            for kind, herd in hh.items():
                herds[kind] += len(herd.get('born', []))
        living_hh = [h for h in w['households'] if people.living(w, h)]
        rows[sid] = {
            'name': meta[sid]['name'], 'start_level': meta[sid]['level'],
            'alive': sum(1 for p in w['people'].values() if p['alive']),
            'households': len(living_hh),
            'births': tally[sid, 'births'], 'deaths_other': tally[sid, 'deaths_other'],
            'deaths_hunger': tally[sid, 'deaths_hunger'],
            'moved_in': tally[sid, 'moved_in'], 'moved_out': tally[sid, 'moved_out'],
            'short_percent': round(100 * tally[sid, 'hh_short'] / max(1, tally[sid, 'hh_days']), 1),
            'poor_short_percent': round(100 * tally[sid, 'poor_short'] / max(1, tally[sid, 'poor_days']), 1),
            'coin_start': coin0.get(sid, 0), 'coin_end': coin(w),
            'treasury': w['stocks'].get('treasury', {}).get('money', 0),
            'community_buildings': len(comm),
            'community_condition_avg': round(sum(comm) / max(1, len(comm)) / 100, 1),
            'community_at_zero': sum(1 for c in comm if c <= 0),
            'herds': dict(sorted(herds.items())),
            'harvest_percent': w['conditions'].get('harvest_percent'),
        }
    tot = {k: sum(x[k] for x in rows.values()) for k in
           ('alive', 'households', 'births', 'deaths_other', 'deaths_hunger', 'moved_in', 'moved_out',
            'coin_start', 'coin_end', 'treasury', 'community_buildings', 'community_at_zero')}
    tot['short_percent'] = round(100 * sum(tally[s, 'hh_short'] for s in rows) / max(1, sum(tally[s, 'hh_days'] for s in rows)), 1)
    tot['poor_short_percent'] = round(100 * sum(tally[s, 'poor_short'] for s in rows) / max(1, sum(tally[s, 'poor_days'] for s in rows)), 1)
    tot['year_kind'] = r['history'][-1]['year_kind'] if r.get('history') else None
    tot['leader'] = region_roads.leader([{'id': sid, 'name': x['name'], 'people': x['alive']} for sid, x in rows.items()])[1]
    tot['carriers'] = {hub: {k: c['stats'][k] - carriers0.get(hub, {}).get(k, 0) for k in c['stats']} | {'coin_now': c['stock'].get('money', 0)}
                       for hub, c in rw['trade']['carriers'].items()}
    tot['moves'] = len(rw.get('migration', {}).get('moves', []))
    # people alive who have moved more than once (a mover's id gains its old settlement's id each move)
    tot['alive_moved_twice_or_more'] = sum(1 for rs in rw['places'].values() for pid, p in rs['world']['people'].items()
                                           if p['alive'] and pid.count('.') >= 2)
    exported = collections.Counter()
    for hub, c in rw['trade']['carriers'].items():
        for m, q in c['ledger']['exported'].items():
            if m != 'money':
                exported[m] += q
    tot['carriers_exported_t_to_date'] = {m: q // 1_000_000 for m, q in sorted(exported.items()) if q >= 1_000_000}
    tot['founded'] = list(rw.get('growth', {}).get('founded', []))
    tot['levels'] = {s['id']: s['level'] for s in r['settlements'] if s['id'] in rw['places']}
    tot['seconds'] = round(time.time() - t0)
    tot['seconds_total'] = round(time.time() - t_start)
    out = {'year': yr['done'], 'total': tot, 'settlements': rows}
    (out_dir / f'year-{yr["done"]:02d}.json').write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding='utf-8')
    return out


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument('--years', type=int, default=25)
    a.add_argument('--city', type=int, default=2500)
    a.add_argument('--focus', default='none')
    a.add_argument('--out', default='duchy_years_out')
    a.add_argument('--resume', action='store_true')
    a.add_argument('--settle', default=None, help='a settlement profile instead of the set chosen (for example region-settle-5)')
    a.add_argument('--carrier', default=None, help='a carrier profile instead of the set chosen (for example carrier-3)')
    a.add_argument('--proposed', action='store_true',
                   help="the cards' recommended options and the fixes (region-settle-4, carrier-2, trade-2) instead of "
                        "the adopted rules (region-settle-3, carrier-1, trade-1)")
    args = a.parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    state = out_dir / 'state.pickle'
    t_start = time.time()
    if args.resume and state.exists():
        rw = pickle.loads(state.read_bytes())
    else:
        profiles = dict(PROPOSED if args.proposed else ADOPTED)
        if args.carrier:
            profiles['carrier'] = args.carrier
        if args.settle:
            profiles['settle'] = args.settle
        rw = setup(args.city, args.focus, profiles=profiles)
    while rw['years_run']['done'] < args.years:
        out = run_year(rw, out_dir, t_start)
        t = out['total']
        print(f"year {out['year']}: alive {t['alive']}, births {t['births']}, deaths {t['deaths_other']}+{t['deaths_hunger']} hunger, "
              f"moves in {t['moved_in']}, short {t['short_percent']}% (poor {t['poor_short_percent']}%), coin {t['coin_start']}->{t['coin_end']}, "
              f"treasury {t['treasury']}, buildings at 0%: {t['community_at_zero']}/{t['community_buildings']}, {t['seconds']} s", flush=True)
        tmp = state.with_suffix('.tmp')
        tmp.write_bytes(pickle.dumps(rw, protocol=pickle.HIGHEST_PROTOCOL))
        tmp.replace(state)


if __name__ == '__main__':
    main()
