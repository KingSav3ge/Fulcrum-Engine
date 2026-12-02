"""Livestock: feeding, products, breeding, ageing, herding and slaughter (rule livestock-1).

Animals are count stock (`cow`, `sheep`, `hen`, ...) so they are conserved like any
goods; each household also keeps the birth time of every animal, so ages are known.
Data: data/animals.json. Called by people.py once a day, by herders' working hours,
and by the hunger rules.
"""
import json
from functools import lru_cache
from pathlib import Path

import materials

DATA = Path(__file__).resolve().parents[1] / 'data' / 'animals.json'
DAY, HOUR = 86400, 3600


@lru_cache(maxsize=1)
def data():
    d = json.loads(DATA.read_text(encoding='utf-8'))
    mats = materials.data()['materials']
    for key, s in d['species'].items():
        assert key in mats and mats[key]['kind'] == 'count', key
        for product in s.get('slaughter', {}):
            assert product in mats, (key, product)
    return d


def _p():
    import people
    return people


def species():
    return data()['species']


def build(w, cast):
    """Record the birth times of the cast's starting animals (spread over their ages)."""
    w['herds'] = {}
    for hid in w['households']:
        for kind, spec in species().items():
            n = w['stocks'][hid].get(kind, 0)
            if n:
                ages = [spec['adult_age_days'] + (i * 397) % max(1, spec['life_days'] // 2 - spec['adult_age_days'])
                        for i in range(n)]
                w['herds'].setdefault(hid, {})[kind] = {'born': sorted(-a * DAY for a in ages), 'births_milli': 0,
                                                        'milk_until': 0, 'underfed_days': 0}
    w['pasture_m2'] = cast.get('pasture_m2', 0)


def _day_of_year(w):
    return (w['seconds'] // DAY) % 365


def _adults(w, herd, spec):
    return [b for b in herd['born'] if w['seconds'] - b >= spec['adult_age_days'] * DAY]


def day(w):
    """One day of every household's livestock."""
    P = _p()
    doy = _day_of_year(w)
    grazing = data()['grazing_season_days'][0] <= doy < data()['grazing_season_days'][1]
    demand = sum(species()[k]['pasture_m2_per_head'] * len(h['born'])
                 for herds in w['herds'].values() for k, h in herds.items())
    pasture_fraction = min(100, w.get('pasture_m2', 0) * 100 // demand) if demand else 100
    for hid, herds in w['herds'].items():
        import plots
        if hid not in w['households'] and hid not in plots.farm_accounts(w):
            continue
        stock = w['stocks'][hid]
        care_needed = sum(species()[k]['care_seconds_per_head_per_day'] * len(h['born']) for k, h in herds.items())
        free = sum(2 * HOUR for p in P._able(w, hid)) if hid in w['households'] and plots.free_animal_care(w) else 0
        care_given = w['care_today'].get(hid, 0) + free
        care = min(100, care_given * 100 // care_needed) if care_needed else 100
        for kind, herd in herds.items():
            spec = species()[kind]
            heads = len(herd['born'])
            if not heads:
                continue
            fed = 100
            if grazing and spec['pasture_m2_per_head']:
                fed = pasture_fraction
            elif spec.get('hay_g_per_day'):
                want = spec['hay_g_per_day'] * heads
                have = min(stock.get('hay', 0), want)
                if have:
                    P._consume(w, hid, 'hay', have)
                fed = have * 100 // want
            elif spec.get('scraps_g_per_day'):
                want = spec['scraps_g_per_day'] * heads
                have = min(w['stocks'].get('area:woods', {}).get('forage', 0), want)
                if have:
                    P._consume(w, 'area:woods', 'forage', have)
                for food in ('forage', 'cabbage', 'turnips', 'oats', 'barley', 'rye', 'pulses'):  # scraps, roots, grain
                    if have >= want:
                        break
                    take = min(stock.get(food, 0), (want - have) // 2)
                    if take:
                        P._consume(w, hid, food, take)
                        have += take * 2
                fed = min(100, have * 100 // want)
            if spec.get('grain_g_per_day'):
                want = spec['grain_g_per_day'] * heads
                got = 0
                for grain in ('oats', 'barley', 'rye', 'wheat'):
                    take = min(stock.get(grain, 0), want - got)
                    if take:
                        P._consume(w, hid, grain, take)
                        got += take
                fed = min(fed, got * 100 // want if want else 100)
            herd['underfed_days'] = herd['underfed_days'] + 1 if fed < 50 else 0
            output = min(fed, care)
            adults = _adults(w, herd, spec)
            females = len(adults) if kind not in ('ox', 'horse') else 0
            if kind == 'sheep' or kind == 'goat' or kind == 'pig':
                females = (len(adults) + 1) // 2
            if output >= 50:
                if spec.get('milk_ml_per_day') and w['seconds'] < herd['milk_until']:
                    milk = spec['milk_ml_per_day'] * females * output // 100
                    if milk:
                        P._produce(w, hid, 'milk', milk)
                        w['produced_animal']['milk'] = w['produced_animal'].get('milk', 0) + milk
                if spec.get('eggs_g_per_day'):
                    eggs = spec['eggs_g_per_day'] * len(adults) * output // 100
                    if eggs:
                        P._produce(w, hid, 'eggs', eggs)
                        w['produced_animal']['eggs'] = w['produced_animal'].get('eggs', 0) + eggs
                if spec.get('wool_g_per_year') and doy == spec['shearing_day']:
                    wool = spec['wool_g_per_year'] * len(adults)
                    if wool:
                        P._produce(w, hid, 'wool', wool)
                        w['produced_animal']['wool'] = w['produced_animal'].get('wool', 0) + wool
                        P._record(w, (P.living(w, hid) or [hid])[0], f'sheared {len(adults)} sheep', 'livestock-1: shearing day', kind='sheared')
                if spec.get('births_per_female_per_year_x100') and females:
                    herd['births_milli'] += females * spec['births_per_female_per_year_x100'] * 10 // 365
                    while herd['births_milli'] >= 1000:
                        herd['births_milli'] -= 1000
                        P._produce(w, hid, kind, 1)
                        herd['born'].append(w['seconds'])
                        if spec.get('milk_days_after_birth'):
                            herd['milk_until'] = max(herd['milk_until'], w['seconds'] + spec['milk_days_after_birth'] * DAY)
            # Old age, and starvation after 10 underfed days (one animal at a time).
            old = [b for b in herd['born'] if w['seconds'] - b >= spec['life_days'] * DAY]
            if herd['underfed_days'] >= 10 and herd['born']:
                old.append(herd['born'][0])
                herd['underfed_days'] = 0
            for b in old[:2]:
                herd['born'].remove(b)
                P._consume(w, hid, kind, 1)
                P._record(w, P.living(w, hid)[0] if P.living(w, hid) else hid, f'lost a {kind}',
                          'livestock-1: ' + ('old age' if w['seconds'] - b >= spec['life_days'] * DAY else 'underfed'), kind='lost_animal')
    w['care_today'] = {}
    if data()['slaughter_season_days'][0] <= doy < data()['slaughter_season_days'][1]:
        for hid in list(w['herds']):
            cull(w, hid)
    elif doy % 30 == 0:
        for hid in list(w['herds']):
            cull(w, hid, small_only=True)


def slaughter(w, hid, kind, why):
    """Kill one animal (the oldest) for its meat, hide and tallow."""
    P = _p()
    herd = w['herds'][hid][kind]
    if not herd['born']:
        return False
    herd['born'].pop(0)
    P._consume(w, hid, kind, 1)
    for product, grams in species()[kind].get('slaughter', {}).items():
        P._produce(w, hid, product, grams)
        w['produced_animal'][product] = w['produced_animal'].get(product, 0) + grams
    P._record(w, P.living(w, hid)[0] if P.living(w, hid) else hid, f'slaughtered a {kind}', why, kind='slaughtered')
    return True


def cull(w, hid, small_only=False):
    """Slaughter season: cull adults above the household's herd target (small stock monthly too)."""
    for kind, herd in w['herds'].get(hid, {}).items():
        spec = species()[kind]
        if small_only and kind not in ('hen', 'pig', 'goat'):
            continue
        import plots
        own = plots.herd_target(w, hid, kind)
        target = own if own is not None else spec.get('herd_target')
        excess = len(herd['born']) - target if target else 0
        for _ in range(max(0, excess)):
            slaughter(w, hid, kind, f'livestock-1: above the herd target of {target}')


def slaughter_for_food(w, hid):
    """In hunger, slaughter one animal: the one giving the most meat that isn't the last breeder."""
    best = None
    for kind, herd in w['herds'].get(hid, {}).items():
        meat = species()[kind].get('slaughter', {}).get('fresh_meat', 0)
        if len(herd['born']) >= 2 and meat and (best is None or meat > best[1]):
            best = (kind, meat)
    return bool(best) and slaughter(w, hid, best[0], 'livestock-1: hunger; one animal killed to eat')


def hay_needed(w, hid):
    winter_days = 365 - (data()['grazing_season_days'][1] - data()['grazing_season_days'][0])
    need = sum(species()[k].get('hay_g_per_day', 0) * len(h['born']) for k, h in w['herds'].get(hid, {}).items()) * winter_days
    return max(0, need - w['stocks'][hid].get('hay', 0))


def make_hay_hour(w, person):
    """Any household with grazing animals makes hay in summer when it needs it."""
    P = _p()
    hid = w['people'][person]['household']
    doy = _day_of_year(w)
    if not (data()['grazing_season_days'][0] <= doy < data()['grazing_season_days'][1]):
        return False
    if hay_needed(w, hid) <= 0 or w['stocks'][hid].get('sickle', 0) < 1:
        return False
    w['people'][person]['location'] = 'meadow'
    import abilities
    hay = P.land_take(w, 'hay', abilities.effective(w, person, 'work', 'make_hay', materials.gather_yield('make_hay', HOUR)))
    if not hay:
        return False
    P._produce(w, hid, 'hay', hay)
    import production
    production.wear(w, hid, ['sickle'], HOUR)
    return True


def herder_hour(w, person):
    """A herder's hour: make hay in the grazing season when winter hay is short, otherwise tend animals."""
    P = _p()
    p = w['people'][person]
    hid = p['household']
    doy = _day_of_year(w)
    grazing = data()['grazing_season_days'][0] <= doy < data()['grazing_season_days'][1]
    herds = w['herds'].get(hid, {})
    winter_days = 365 - (data()['grazing_season_days'][1] - data()['grazing_season_days'][0])
    hay_need = sum(species()[k].get('hay_g_per_day', 0) * len(h['born']) for k, h in herds.items()) * winter_days
    if grazing and w['stocks'][hid].get('hay', 0) < hay_need and w['stocks'][hid].get('sickle', 0) >= 1 and doy % 2 == 0:
        p['location'] = 'meadow'
        import abilities
        hay = P.land_take(w, 'hay', abilities.effective(w, person, 'work', 'make_hay', materials.gather_yield('make_hay', HOUR)))
        if hay:
            P._produce(w, hid, 'hay', hay)
        import production
        production.wear(w, hid, ['sickle'], HOUR)
        return True
    if not herds:
        return False
    p['location'] = 'pasture'
    import abilities
    w['care_today'][hid] = w['care_today'].get(hid, 0) + abilities.effective(w, person, 'work', 'herder', HOUR)
    return True


def validate(w):
    for hid, herds in w.get('herds', {}).items():
        for kind, herd in herds.items():
            assert len(herd['born']) == w['stocks'][hid].get(kind, 0), (hid, kind)
