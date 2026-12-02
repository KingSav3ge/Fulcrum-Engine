"""Home plots and settlement farms (opt-in rule profile plots-1).

Adopted by the user on 1 December 2026 (docs/engine/LIVING_WORLD_DESIGN.md):

- **Home sidelines.** Each kind of home has a fixed allowance on its back plot: a
  vegetable garden, hens, pigs, goats, cows, apple trees and beehives (option A).
  Sidelines are nobody's job.
- **Chores.** Whoever is at home and not at work does the plot's work first, oldest
  first; what they cannot cover today comes out of the workers' day (option A). Animal
  care is real work under this profile, instead of the old free two hours a day.
- **Settlement farms.** Villages and towns start with farmland and animals owned by
  the settlement and kept in the steward's commons store. The council takes on
  farmhands, swineherds and cowherds at money wages paid from the treasury, and the
  produce goes to the commons store, whose surplus the treasury already sells (option
  A). The council may grow the farm when the treasury holds 90 days of wages for the
  larger farm (option A).

Numbers are in data/plots.json. Every stock is moved, produced or consumed through
people.py, so all of it is conserved; every decision is recorded with its reason.
Nothing here uses chance: the rules are deterministic.
"""
import json
from functools import lru_cache
from pathlib import Path

import materials

DATA = Path(__file__).resolve().parents[1] / 'data' / 'plots.json'
HOUR, DAY = 3600, 86400
_CACHE = {}


@lru_cache(maxsize=1)
def data():
    d = json.loads(DATA.read_text(encoding='utf-8'))
    validate_data(d)
    return d


def validate_data(d):
    assert d['schema_version'] == 1
    for key, p in d['profiles'].items():
        for home, a in p['allowances'].items():
            if home == 'note':
                continue
            assert all(type(a[k]) is int and a[k] >= 0 for k in
                       ('garden_m2', 'apple_trees', 'hives', *p['home_animals'])), (key, home)
        for crop, weight in p['garden_crops']:
            materials.crop_plan(crop, 100)
            assert type(weight) is int and weight > 0
        farm = p['settlement_farm']
        for tier, start in farm['start'].items():
            if start:
                for crop, area in start['fields']:
                    materials.crop_plan(crop, area)
                assert all(r in ('farmhand', 'swineherd', 'cowherd') for r in start['workers'])


def _p():
    import people
    return people


def profile_name(rules):
    return (rules or {}).get('plots')


def profile(w):
    name = profile_name(w.get('rules')) or w.get('plots', {}).get('profile')
    return data()['profiles'][name] if name else None


def _doy(w):
    return (w['seconds'] // DAY) % 365


def _year(w):
    return w['seconds'] // DAY // 365 if w['seconds'] >= 0 else -1


def _in(day, span):
    return span[0] <= day < span[1]


# ---------------------------------------------------------------- the cast (before the world is built)

def home_kind(cast_or_world, hid, household, spec):
    layout = cast_or_world.get('layout') or {}
    key = household.get('home_building')
    building = layout.get('buildings', {}).get(key) if key else None
    if building and building['type'] in spec['allowances']:
        return building['type']
    return spec['home_by_wealth'].get(household.get('wealth_class', 'modest'), 'cottage')


def _garden_beds(spec, area):
    """Split a garden into beds of the profile's bed size, crops in turn by their weights."""
    bed = spec['garden_bed_m2']
    crops = []
    for crop, weight in spec['garden_crops']:
        crops += [crop] * max(1, weight // 10)
    beds = []
    n = 0
    while area > 0:
        size = min(bed, area)
        beds.append((crops[n % len(crops)], size))
        area -= size
        n += 1
    return beds


def limits(spec, allow, *, wealth, able, level, site=None, short_days=0, hay_short=False):
    """What a home actually keeps under plots-2 (provisional, 2 December 2026): the home's allowance is the
    upper limit, cut by the household's affluence and hands, the settlement's size, what the land at the site
    offers, what is permitted, and whether it can feed what it has. Returns (limits, reasons)."""
    c = spec.get('circumstance')
    out = dict(allow)
    if not c:
        return out, []
    why = []

    def cut(keys, permille, reason):
        if permille >= 1000:
            return
        for k in keys:
            out[k] = out[k] * permille // 1000
        why.append(reason)

    a = c['affluence_permille'].get(wealth, 1000)
    cut(c['affluence_applies_to'], a, f'{wealth} household: {a // 10}% of the allowance in animals, trees and hives')
    if able < c['hands']['min_able']:
        cut(c['hands']['applies_to'], c['hands']['short_permille'],
            f'only {able} pair{"s" if able != 1 else ""} of hands for the chores')
    s = c['settlement_permille'].get(level, 1000)
    cut(c['settlement_applies_to'], s, f'a {level}: {s // 10}% of the room for gardens and larger animals')
    if site is not None:
        wood = site.get('woodland_permille', 1000)
        for key, need in sorted(c['site']['need_woodland_permille'].items()):
            if wood < need:
                out[key] = 0
                why.append(f'too little woodland near the site for {key.replace("_", " ")}')
    perm = c['permission']
    if not perm.get('pigs_on_commons', True) and level not in ('hamlet',):
        cut(['pig'], perm.get('pigs_without_commons_permille', 500), 'pigs may not run on the common')
    if perm.get('max_home_animals') is not None:
        for k in spec['home_animals']:
            out[k] = min(out[k], perm['max_home_animals'])
    sup = c['support']
    if short_days >= sup['short_food_days']:
        cut(sup['cut_when_short'], sup['cut_permille'], f'short of food for {short_days} days: cannot keep what it has')
    if hay_short:
        cut(sup['grazers'], sup['cut_permille'], 'not enough hay put by for the winter')
    if out.get('garden_m2') is not None and allow['garden_m2']:
        out['garden_m2'] = max(spec['garden_bed_m2'], out['garden_m2'])  # every home keeps at least one bed
    return out, why


def _level(people_count):
    import region_support
    return region_support.level_of(people_count)


def prepare_cast(cast):
    """Give each household its home allowance: animals up to the allowance, its garden beds, the seed for
    them and the winter hay for any animals added; and give a village or town its starting farm."""
    name = profile_name(cast.get('rules'))
    if not name:
        return cast
    spec = data()['profiles'][name]
    garden_crops = {c for c, _ in spec['garden_crops']}
    import animals
    hay_winter_days = 365 - (animals.data()['grazing_season_days'][1] - animals.data()['grazing_season_days'][0])
    added_pasture = 0
    cast.setdefault('fields', {})
    cast.setdefault('seed_stock', {})
    for hid in sorted(cast['households']):
        h = cast['households'][hid]
        kind = home_kind(cast, hid, h, spec)
        allow = spec['allowances'][kind]
        if spec.get('circumstance'):
            members = [p for p in cast['people'].values() if p['household'] == hid]
            able = sum(1 for p in members if p.get('age', 30) >= spec['chores']['min_age'] and p.get('age', 30) < 70)
            allow, why = limits(spec, allow, wealth=h.get('wealth_class', 'modest'), able=able,
                                level=_level(len(cast['people'])), site=cast.get('site'))
            h['plot_limits'] = allow
            h['plot_limits_why'] = why
        h['plot_home'] = kind
        if cast.get('founded_during_play'):
            continue  # region-settle-4 founding: they bring what they own; nothing is added from nowhere
        for animal in spec['home_animals']:
            have = h['stock'].get(animal, 0)
            if allow[animal] > have:
                extra = allow[animal] - have
                h['stock'][animal] = allow[animal]
                s = animals.species()[animal]
                added_pasture += s['pasture_m2_per_head'] * extra
                hay = s.get('hay_g_per_day', 0) * extra * hay_winter_days
                if hay:
                    h['stock']['hay'] = h['stock'].get('hay', 0) + hay
        fields = [f for f in cast['fields'].get(hid, []) if f['crop'] not in garden_crops]
        for n, (crop, area) in enumerate(_garden_beds(spec, allow['garden_m2'])):
            fields.append({'area_m2': area, 'crop': crop, 'sown_day': -((sum(map(ord, hid)) + 7 * n) % 20), 'plot': True})
        if fields:
            cast['fields'][hid] = fields
        seeds = {}
        for f in fields:
            plan = materials.crop_plan(f['crop'], f['area_m2'])
            seeds[plan['seed']] = seeds.get(plan['seed'], 0) + plan['seed_g']
        cast['seed_stock'][hid] = seeds
    farm = spec['settlement_farm']
    start = farm['start'].get((cast.get('layout') or {}).get('tier'))
    if start and not cast.get('founded_during_play'):
        account = farm['account']
        cast['fields'][account] = [{'area_m2': area, 'crop': crop, 'sown_day': -(10 * n % 25)}
                                   for n, (crop, area) in enumerate(start['fields'])]
        seeds = {}
        for f in cast['fields'][account]:
            plan = materials.crop_plan(f['crop'], f['area_m2'])
            seeds[plan['seed']] = seeds.get(plan['seed'], 0) + plan['seed_g']
        cast['seed_stock'][account] = seeds
        for animal, n in start['animals'].items():
            added_pasture += animals.species()[animal]['pasture_m2_per_head'] * n
    if 'pasture_m2' in cast:
        cast['pasture_m2'] += added_pasture * 13 // 10
    return cast


# ---------------------------------------------------------------- the world

def build(w, cast):
    """Plot records (trees, hives) for each home and the settlement farm's stock, herd, workers and funds.
    Runs during people.build, before the opening ledger is taken."""
    name = profile_name(cast.get('rules'))
    if not name:
        return
    spec = data()['profiles'][name]
    w['plots'] = {'profile': name, 'homes': {}, 'farm': None, 'stats': {}}
    if spec.get('circumstance') and cast.get('site') is not None:
        w['plots']['site'] = dict(cast['site'])
    for hid, h in w['households'].items():
        _home(w, hid, cast['households'][hid].get('plot_home'), established=not cast.get('founded_during_play'),
              limits_now=cast['households'][hid].get('plot_limits'))
        if 'limits' in w['plots']['homes'][hid]:
            w['plots']['homes'][hid]['limits_why'] = list(cast['households'][hid].get('plot_limits_why', []))
    farm = spec['settlement_farm']
    start = farm['start'].get(w['layout'].get('tier'))
    if not start or cast.get('founded_during_play'):
        return
    account = farm['account']
    stock = w['stocks'].setdefault(account, {})
    for tool, n in farm['tools'].items():
        stock[tool] = stock.get(tool, 0) + n
    import animals
    hay_winter_days = 365 - (animals.data()['grazing_season_days'][1] - animals.data()['grazing_season_days'][0])
    herds = w['herds'].setdefault(account, {})
    for kind, n in start['animals'].items():
        s = animals.species()[kind]
        stock[kind] = stock.get(kind, 0) + n
        ages = [s['adult_age_days'] + (i * 397) % max(1, s['life_days'] // 2 - s['adult_age_days']) for i in range(n)]
        herds[kind] = {'born': sorted(-a * DAY for a in ages), 'births_milli': 0, 'milk_until': 0, 'underfed_days': 0}
        if s.get('hay_g_per_day'):
            stock['hay'] = stock.get('hay', 0) + s['hay_g_per_day'] * n * hay_winter_days
    w['plots']['farm'] = {'account': account, 'slots': dict(start['workers']), 'workers': {}, 'owed': {},
                          'unpaid_days': {}, 'hours_today': {}, 'targets': dict(start['animals']), 'last_hire': None,
                          'grown': 0}
    import money
    base = money.currency(w['currency'])['base_per_kg_barley']
    coins = sum(start['workers'].values()) * farm['wages_g_per_day']['day'] * farm['start_treasury_wage_days'] * base // 1000
    purse = _purse(w)
    w['stocks'].setdefault(purse, {})
    w['stocks'][purse]['money'] = w['stocks'][purse].get('money', 0) + coins


def _home(w, hid, kind=None, established=False, limits_now=None):
    """A household's plot record, made on first use (new households start with no trees or hives)."""
    homes = w['plots']['homes']
    if hid not in homes:
        spec = profile(w)
        h = w['households'][hid]
        kind = kind or home_kind(w, hid, h, spec)
        allow = limits_now or spec['allowances'][kind]
        orchard = spec['orchard']
        trees = [-(orchard['bearing_age_days'] + (i * 211) % 2000) * DAY for i in range(allow['apple_trees'])] if established else []
        homes[hid] = {'kind': kind, 'trees': trees, 'hives': allow['hives'] if established else 0,
                      'work': {}, 'made': {}, 'hive_care_today': 0, 'hive_care_sum': 0, 'hive_care_days': 0,
                      'pruned_pct': 100}
        if spec.get('circumstance'):
            homes[hid].update(limits=dict(allow), short_days=0, limits_why=[])
    return homes[hid]


def farm_accounts(w):
    farm = w.get('plots', {}).get('farm')
    return (farm['account'],) if farm else ()


def _purse(w):
    """Where the farm's wages come from: its own purse (its account) when it sells its produce, else the treasury."""
    farm = w['plots']['farm']
    return farm['account'] if market_accounts(w) else 'treasury'


def market_accounts(w):
    """Accounts whose food is all offered at the weekly market for the treasury: the farm, when it sells."""
    farm = w.get('plots', {}).get('farm')
    if farm and farm['account'] != 'commons-store' and _farm_spec(w).get('produce', 'sell') == 'sell':
        return (farm['account'],)
    return ()


def free_animal_care(w):
    spec = profile(w)
    return True if spec is None else spec['chores']['free_animal_care']


def herd_target(w, hid, kind):
    """Under plots-1: home animals are kept up to the home's allowance, the farm's up to its herd target."""
    spec = profile(w)
    if spec is None:
        return None
    farm = w['plots']['farm']
    if farm and hid == farm['account']:
        return farm['targets'].get(kind)
    if hid in w['households'] and kind in spec['home_animals']:
        home = _home(w, hid)
        allow = home['limits'][kind] if 'limits' in home else spec['allowances'][home['kind']][kind]
        return allow or None
    return None


# ---------------------------------------------------------------- chores

def _care_needed(w, account):
    import animals
    return sum(animals.species()[k]['care_seconds_per_head_per_day'] * len(h['born'])
               for k, h in w['herds'].get(account, {}).items())


def _bearing(w, home, spec):
    return sum(1 for born in home['trees'] if w['seconds'] - born >= spec['orchard']['bearing_age_days'] * DAY)


def _spare_milk(w, account, spec):
    P = _p()
    keep = spec['butter']['keep_milk_ml_per_person'] * (len(P.living(w, account)) if account in w['households'] else 0)
    return w['stocks'][account].get('milk', 0) - keep


def _tasks(w, hid):
    """Today's plot tasks for a household: [(task, seconds left, must be done today)], in order."""
    spec = profile(w)
    home = _home(w, hid)
    doy, year = _doy(w), _year(w)
    out = []
    care = _care_needed(w, hid) - w['care_today'].get(hid, 0)
    if care > 0:
        out.append(('care', care, True))
    hive = home['hives'] * spec['hives']['care_seconds_per_hive_per_day'] - home['hive_care_today']
    if hive > 0:
        out.append(('hives', hive, True))
    bearing = _bearing(w, home, spec)
    for task, window, per in (('prune', spec['orchard']['prune_days'], bearing * spec['orchard']['prune_seconds_per_tree']),
                              ('pick', spec['orchard']['pick_days'], bearing * spec['orchard']['pick_seconds_per_tree']),
                              ('take', spec['hives']['take_days'], home['hives'] * spec['hives']['take_seconds_per_hive'])):
        if per and _in(doy, window) and home['made'].get(task) != year:
            out.append((task, per - home['work'].get(task, 0), True))
    spare = _spare_milk(w, hid, spec)
    if spare >= spec['butter']['min_batch_ml']:
        need = spec['butter']['churn_seconds'] * min(spare, spec['butter']['milk_ml_per_kg']) // spec['butter']['milk_ml_per_kg']
        out.append(('churn', max(0, need - home['work'].get('churn', 0)), True))
    beds = _plot_fields(w).get(hid, ())
    ripe = sum(f['harvest_needed'] - f['harvest_worked'] for f in beds if f['state'] == 'ripe')
    if ripe > 0:
        out.append(('garden', ripe, True))
    if any(f['state'] == 'empty' or (f['state'] == 'growing' and f['tended'] < f['tend_needed']) for f in beds):
        out.append(('garden', HOUR, False))
    return out


_BEDS = {}


def _plot_fields(w):
    """Garden beds by household (an index rebuilt when the set of fields changes)."""
    key = (id(w), len(w['fields']))
    if key not in _BEDS:
        _BEDS.clear()
        index = {}
        for f in w['fields'].values():
            if f.get('plot'):
                index.setdefault(f['household'], []).append(f)
        _BEDS[key] = index
    return _BEDS[key]


def _tasks_cached(w, hid):
    key = (id(w), w['seconds'], hid)
    if key not in _CACHE:
        if len(_CACHE) > 4096:
            _CACHE.clear()
        _CACHE[key] = _tasks(w, hid)
    return _CACHE[key]


def _job_hours(w, person):
    P = _p()
    p = w['people'][person]
    spans = [P.jobs()['jobs'][p['job']]['hours']]
    farm = w['plots'].get('farm')
    if farm and person in farm['workers']:
        spans.append(data()['profiles'][w['plots']['profile']]['settlement_farm']['work_hours'])
    lab = w.get('labour')
    if lab and (person in lab.get('servants', {}) or person in lab.get('hires', {})):
        spans.append([8, 16])
    return [s for s in spans if s]


def _can_do_chores(w, person, spec):
    p = w['people'][person]
    return p['alive'] and p['health'] == 'well' and p['age'] >= spec['chores']['min_age'] and person not in w['away']


def _free_hours_left(w, hid, hour, spec):
    """Member-hours the household can still give to chores today outside anyone's working hours."""
    P = _p()
    total = 0
    for q in P.living(w, hid):
        if not _can_do_chores(w, q, spec):
            continue
        spans = _job_hours(w, q)
        for h in range(hour + 1, spec['chores']['hours'][1]):
            if not any(P._in_hours(h, s) for s in spans):
                total += 1
    return total


def chore_hour(w, person, hour):
    """An hour of plot chores, if this person is the one to do them now. Returns True if the hour was spent."""
    spec = profile(w)
    if spec is None or not _in(hour, spec['chores']['hours']):
        return False
    P = _p()
    p = w['people'][person]
    hid = p['household']
    if not _can_do_chores(w, person, spec):
        return False
    tasks = _tasks_cached(w, hid)
    if not tasks:
        return False
    at_work = any(P._in_hours(hour, s) for s in _job_hours(w, person))
    if at_work:
        must = sum(s for _, s, today in tasks if today)
        if must <= 0 or must <= _free_hours_left(w, hid, hour, spec) * HOUR:
            return False
        # Someone free at home this hour does it instead (oldest first).
        others = [q for q in P.living(w, hid) if q != person and _can_do_chores(w, q, spec)
                  and not any(P._in_hours(hour, s) for s in _job_hours(w, q))]
        if others:
            return False
        why = 'plots-1: nobody at home can cover today\'s chores, so a worker gives an hour'
        _stat(w, 'worker_chore_hours')
    else:
        why = 'plots-1: chores are done by whoever is at home and not at work'
        _stat(w, 'home_chore_hours')
    _do_chores(w, person, hid, HOUR, why)
    _CACHE.pop((id(w), w['seconds'], hid), None)
    return True


def _do_chores(w, person, hid, seconds, why):
    P = _p()
    spec = profile(w)
    home = _home(w, hid)
    p = w['people'][person]
    p['location'] = w['households'][hid]['home']
    for task, left, _ in _tasks(w, hid):
        if seconds <= 0:
            break
        use = min(seconds, max(0, left))
        if task == 'care':
            w['care_today'][hid] = w['care_today'].get(hid, 0) + use
        elif task == 'hives':
            home['hive_care_today'] += use
        elif task == 'garden':
            if P._farm(w, person, seconds, household=hid, plot_only=True):
                use = seconds
            else:
                use = 0
        elif task == 'churn':
            _churn(w, person, hid, home, use, spec)
        else:
            _seasonal(w, person, hid, home, task, use, spec)
        seconds -= use
    _stat(w, 'chore_seconds', HOUR - seconds)


def _churn(w, person, account, rec, seconds, spec):
    """Churn spare milk into butter, up to one kilogram's worth at a time; the time taken is in proportion."""
    P = _p()
    b = spec['butter']
    batch = min(_spare_milk(w, account, spec), b['milk_ml_per_kg'])
    if batch < b['min_batch_ml']:
        rec['work']['churn'] = 0
        return
    rec['work']['churn'] = rec['work'].get('churn', 0) + seconds
    if rec['work']['churn'] >= b['churn_seconds'] * batch // b['milk_ml_per_kg']:
        rec['work']['churn'] = 0
        butter = batch * 1000 // b['milk_ml_per_kg']
        P._consume(w, account, 'milk', batch)
        P._produce(w, account, 'butter', butter)
        _stat(w, 'butter_g', butter)
        P._record(w, person, f'churned {materials.display("butter", butter)} of butter',
                  f'plots-1: about {b["milk_ml_per_kg"] // 1000} litres of spare milk make 1 kg', kind='churned')


def _seasonal(w, person, hid, home, task, seconds, spec):
    """Pruning, apple picking and taking honey; produce comes in proportion to the work done."""
    P = _p()
    bearing = _bearing(w, home, spec)
    if task == 'prune':
        need = bearing * spec['orchard']['prune_seconds_per_tree']
    elif task == 'pick':
        need = bearing * spec['orchard']['pick_seconds_per_tree']
        total = bearing * spec['orchard']['apples_g_per_tree_per_year'] * (75 + home['pruned_pct'] // 4) // 100
        material = 'apples'
    else:
        need = home['hives'] * spec['hives']['take_seconds_per_hive']
        care = home['hive_care_sum'] // max(1, home['hive_care_days'])
        total = home['hives'] * spec['hives']['honey_g_per_hive_per_year'] * min(100, care) // 100
        material = 'honey'
    before = home['work'].get(task, 0)
    after = min(need, before + seconds)
    home['work'][task] = after
    if task != 'prune':
        got = total * after // need - total * before // need
        if got > 0:
            P._produce(w, hid, material, got)
            _stat(w, material + '_g', got)
    if after >= need:
        home['made'][task] = _year(w)
        home['work'][task] = 0
        if task == 'prune':
            home['pruned_pct'] = 100
            P._record(w, person, f'pruned {bearing} apple trees', 'plots-1: winter pruning', kind='pruned')
        else:
            if task == 'take':
                home['hive_care_sum'] = home['hive_care_days'] = 0
            P._record(w, person, f'finished {"picking the apples" if task == "pick" else "taking the honey"}',
                      f'plots-1: {materials.display(material, total)} from the home plot this year', kind='brought_in')


def _stat(w, key, n=1):
    s = w['plots']['stats']
    s[key] = s.get(key, 0) + n


# ---------------------------------------------------------------- the settlement farm

def _farm_spec(w):
    return data()['profiles'][w['plots']['profile']]['settlement_farm']


def farm_hour(w, person, hour):
    """A farm worker's hour: the farm's animals first, hay in summer when winter hay is short, then the fields,
    then churning the farm's milk. False when there is no farm work this hour (they do their own)."""
    if profile(w) is None or not w['plots'].get('farm'):
        return False
    farm = w['plots']['farm']
    role = farm['workers'].get(person)
    if not role:
        return False
    P = _p()
    spec = _farm_spec(w)
    if w['people'][person]['health'] != 'well' or not P._in_hours(hour, spec['work_hours']):
        return False
    account = farm['account']
    import abilities
    import animals
    import production
    worked = False
    care_left = _care_needed(w, account) - w['care_today'].get(account, 0)
    if care_left > 0 and (role != 'farmhand' or not any(f['household'] == account and f['state'] == 'ripe'
                                                        for f in w['fields'].values())):
        w['people'][person]['location'] = 'pasture'
        w['care_today'][account] = w['care_today'].get(account, 0) + abilities.effective(w, person, 'work', 'herder', HOUR)
        worked = True
    elif (_in(_doy(w), animals.data()['grazing_season_days']) and animals.hay_needed(w, account) > 0
          and w['stocks'][account].get('sickle', 0) >= 1 and role != 'farmhand'):
        w['people'][person]['location'] = 'meadow'
        P._produce(w, account, 'hay', abilities.effective(w, person, 'work', 'make_hay', materials.gather_yield('make_hay', HOUR)))
        production.wear(w, account, ['sickle'], HOUR)
        worked = True
    elif P._farm(w, person, HOUR, household=account):
        worked = True
    elif _spare_milk(w, account, profile(w)) >= profile(w)['butter']['min_batch_ml']:
        rec = farm.setdefault('dairy', {'work': {}})
        _churn(w, person, account, rec, HOUR, profile(w))
        worked = True
    elif (_in(_doy(w), animals.data()['grazing_season_days']) and animals.hay_needed(w, account) > 0
          and w['stocks'][account].get('sickle', 0) >= 1):
        w['people'][person]['location'] = 'meadow'
        P._produce(w, account, 'hay', abilities.effective(w, person, 'work', 'make_hay', materials.gather_yield('make_hay', HOUR)))
        production.wear(w, account, ['sickle'], HOUR)
        worked = True
    if worked:
        farm['hours_today'][person] = farm['hours_today'].get(person, 0) + 1
        _stat(w, 'farm_hours')
    return worked


def _harvest_time(w, account):
    return any(f['household'] == account and f['state'] == 'ripe' for f in w['fields'].values())


def morning(w):
    """Daily: replace the farm's worn-out tools from the treasury; monthly: fill the farm's places."""
    if profile(w) is None or not w['plots'].get('farm'):
        return
    import production
    farm = w['plots']['farm']
    spec = _farm_spec(w)
    for tool, n in spec['tools'].items():
        if w['stocks'][farm['account']].get(tool, 0) < 1:
            if production.procure(w, 'treasury', tool, 1, into=farm['account'], why=f'a {tool} for the settlement farm'):
                _p()._record(w, w['governance']['leader'], f'bought a {tool} for the settlement farm',
                             'plots-1: the treasury replaces the farm\'s worn-out tools', kind='treasury_bought')
    for person in list(farm['workers']):
        p = w['people'][person]
        if not p['alive'] or p['age'] >= 60:
            del farm['workers'][person]
    day = w['seconds'] // DAY
    seasonal = spec.get('seasonal_roles') or []
    if seasonal:
        # user rule (2 December 2026): farmhands only while a field waits to be sown or harvested
        busy = _busy_season(w, farm['account'])
        if not busy:
            for person, role in sorted(farm['workers'].items()):
                if role in seasonal:
                    del farm['workers'][person]
                    _stat(w, 'farm_seasonal_let_go')
                    _p()._record(w, person, 'was let go from the settlement farm until the next sowing or harvest',
                                 'seasonal hiring (user, 2 December 2026): every farm field is growing', kind='farm_let_go')
        elif any(sum(1 for r in farm['workers'].values() if r == role) < farm['slots'].get(role, 0) for role in seasonal):
            _hire(w, farm, spec)
            return
    if farm['last_hire'] is None or day - farm['last_hire'] >= spec['hire_every_days']:
        farm['last_hire'] = day
        _hire(w, farm, spec)


def _busy_season(w, account):
    """A farm field waits to be sown or harvested."""
    return any(w['fields'][k]['state'] in ('empty', 'ripe') for k in _p().fields_of(w, account))


def _hire(w, farm, spec):
    P = _p()
    g = w.get('governance', {})
    officers = {g.get('leader'), *g.get('council', [])}
    lab = w.get('labour') or {}
    filled = {}
    for role in farm['workers'].values():
        filled[role] = filled.get(role, 0) + 1
    candidates = []
    for pid, p in w['people'].items():
        hid = p['household']
        if (not p['alive'] or p['player'] or not 16 <= p['age'] < 60 or p['health'] != 'well' or pid in w['away']
                or p['job'] not in spec['hire_from_jobs'] or pid in farm['workers'] or pid in officers
                or pid in lab.get('servants', {}) or not w['households'][hid]['auto']
                or w['households'][hid].get('wealth_class', 'modest') not in spec['hire_from_wealth']):
            continue
        others = [q for q in P._able(w, hid) if q != pid and q not in farm['workers']]
        if p['job'] == 'farmer' and not others:
            continue  # the household's only farmer stays on its own fields
        candidates.append((P.food_days_x10(w, hid), pid))
    candidates.sort()
    afford = None
    if spec.get('hire_needs_purse_days'):
        # plots-2 (provisional): the farm hires only workers its own purse can pay for that many days
        afford = w['stocks'].get(_purse(w), {}).get('money', 0) // max(1, _wage_coins(w, 1, spec['hire_needs_purse_days']))
        afford -= len(farm['workers'])
    quiet = spec.get('seasonal_roles') and not _busy_season(w, farm['account'])
    for role, want in sorted(farm['slots'].items()):
        if quiet and role in spec['seasonal_roles']:
            continue  # seasonal hiring: no farmhands while every field is growing
        for _ in range(want - filled.get(role, 0)):
            if not candidates:
                return
            if afford is not None and afford <= 0:
                _stat(w, 'farm_places_left_empty')
                return
            if afford is not None:
                afford -= 1
            _, pid = candidates.pop(0)
            farm['workers'][pid] = role
            farm['unpaid_days'][pid] = 0
            _stat(w, 'farm_hires')
            P._record(w, pid, f'took work as a {role} on the settlement farm',
                      'plots-1: the council hires for the farm at money wages; households shortest of food first', kind='farm_hired')


def day_end(w):
    """Pay farm workers for today's hours from the treasury, in money (user rule); unpaid workers leave."""
    if profile(w) is None or not w['plots'].get('farm'):
        return
    import labour
    P = _p()
    farm = w['plots']['farm']
    spec = _farm_spec(w)
    rate = spec['wages_g_per_day']['harvest' if _harvest_time(w, farm['account']) else 'day']
    span = spec['work_hours'][1] - spec['work_hours'][0]
    for person, hours in sorted(farm['hours_today'].items()):
        hid = w['people'][person]['household']
        farm['owed'][hid] = farm['owed'].get(hid, 0) + rate * hours // span
    farm['hours_today'] = {}
    purse = _purse(w)
    if purse != 'treasury':
        _balance_purse(w, farm, spec, purse)
    for hid in sorted(farm['owed']):
        before = farm['owed'][hid]
        farm['owed'][hid] = labour.settle(w, purse, hid, before, 'wages for work on the settlement farm')
        if farm['owed'][hid] and purse != 'treasury' and spec.get('wages_from', 'purse_then_treasury') != 'purse_only':
            farm['owed'][hid] = labour.settle(w, 'treasury', hid, farm['owed'][hid], 'wages for work on the settlement farm')
        _stat(w, 'farm_wages_g', before - farm['owed'][hid])
        if farm['owed'][hid] >= spec['wages_g_per_day']['day']:
            for person in [q for q, r in farm['workers'].items() if w['people'][q]['household'] == hid]:
                farm['unpaid_days'][person] = farm['unpaid_days'].get(person, 0) + 1
                if farm['unpaid_days'][person] >= spec['quit_after_unpaid_days']:
                    del farm['workers'][person]
                    _stat(w, 'farm_quits')
                    P._record(w, person, 'left the settlement farm',
                              f'plots-1: unpaid for {spec["quit_after_unpaid_days"]} days', kind='farm_quit')
        else:
            for person in [q for q in farm['workers'] if w['people'][q]['household'] == hid]:
                farm['unpaid_days'][person] = 0
        if farm['owed'][hid] == 0:
            del farm['owed'][hid]


def _balance_purse(w, farm, spec, purse):
    """The farm keeps its takings to pay its wages; above the growth reserve (90 days of wages) the rest goes to
    the treasury, monthly."""
    if (w['seconds'] // DAY) % 30:
        return
    keep = _wage_coins(w, sum(farm['slots'].values()), spec['grow']['treasury_wage_days'])
    extra = w['stocks'][purse].get('money', 0) - keep
    if extra > 0:
        _p()._pay(w, purse, 'treasury', extra, 'settlement farm takings above its wage reserve')
        _stat(w, 'farm_to_treasury', extra)


def _review_limits(w, spec):
    """plots-2, daily: count each home's days short of food; monthly, set what each home keeps from its
    circumstances now. Animals above the new limit are culled or sold by the usual cull; below it, the herd
    grows by its own births."""
    P = _p()
    c = spec['circumstance']
    import animals
    doy = _doy(w)
    monthly = doy % c['review_every_days'] == 0
    level = _level(sum(1 for p in w['people'].values() if p['alive'])) if monthly else None
    winter = 365 - (animals.data()['grazing_season_days'][1] - animals.data()['grazing_season_days'][0])
    for hid in sorted(w['plots']['homes']):
        home = w['plots']['homes'][hid]
        if hid not in w['households'] or 'limits' not in home or not P.living(w, hid):
            continue
        short = P.food_days_x10(w, hid) < c['support']['short_food_x10_below']
        home['short_days'] = home['short_days'] + 1 if short else 0
        if not monthly:
            continue
        herds = w['herds'].get(hid, {})
        hay_need = sum(animals.species()[k].get('hay_g_per_day', 0) * len(hd['born']) for k, hd in herds.items()) * winter
        hay_short = (doy >= animals.data()['grazing_season_days'][1] and hay_need
                     and w['stocks'][hid].get('hay', 0) < hay_need * c['support']['hay_permille_of_winter'] // 1000)
        able = sum(1 for q in w['households'][hid]['members'] if w['people'][q]['alive']
                   and spec['chores']['min_age'] <= w['people'][q]['age'] < 70)
        new, why = limits(spec, spec['allowances'][home['kind']], wealth=w['households'][hid].get('wealth_class', 'modest'),
                          able=able, level=level, site=w.get('plots', {}).get('site'), short_days=home['short_days'],
                          hay_short=bool(hay_short))
        if new != home['limits']:
            changed = {k: (home['limits'].get(k), v) for k, v in new.items() if home['limits'].get(k) != v}
            home['limits'], home['limits_why'] = new, why
            _stat(w, 'plot_limit_changes')
            P._record(w, P.living(w, hid)[0], 'what the home plot keeps changed: ' + ', '.join(
                f'{k.replace("_", " ")} {a} to {b}' for k, (a, b) in sorted(changed.items())),
                'plots-2: ' + ('; '.join(why) or 'circumstances allow the full allowance'), kind='plot_limits')


def day(w):
    """05:00, before livestock: tally how well each home's hives were looked after yesterday."""
    if profile(w) is None:
        return
    spec = profile(w)
    if spec.get('circumstance'):
        _review_limits(w, spec)
    for hid in list(w['plots']['homes']):
        if hid not in w['households']:
            continue
        home = w['plots']['homes'][hid]
        if home['hives']:
            need = home['hives'] * spec['hives']['care_seconds_per_hive_per_day']
            home['hive_care_sum'] += min(100, home['hive_care_today'] * 100 // need)
            home['hive_care_days'] += 1
        home['hive_care_today'] = 0
        if _doy(w) == spec['orchard']['prune_days'][1] and home['made'].get('prune') != _year(w) and home['trees']:
            bearing = max(1, _bearing(w, home, spec))
            done = home['work'].get('prune', 0) * 100 // (bearing * spec['orchard']['prune_seconds_per_tree'])
            home['pruned_pct'] = min(100, done)
            home['work']['prune'] = 0
        for task, window in (('pick', spec['orchard']['pick_days']), ('take', spec['hives']['take_days'])):
            if _doy(w) == window[1]:
                home['work'][task] = 0  # the season is over: whatever was not brought in is lost


# ---------------------------------------------------------------- the council grows the farm

def _wage_coins(w, workers, days):
    import money
    spec = _farm_spec(w)
    base = money.currency(w['currency'])['base_per_kg_barley']
    return workers * spec['wages_g_per_day']['day'] * days * base // 1000


def proposals(w, member):
    """A councillor may propose growing the farm when the treasury holds 90 days of wages for the larger farm."""
    if profile(w) is None or not w['plots'].get('farm'):
        return []
    farm = w['plots']['farm']
    spec = _farm_spec(w)['grow']
    area = sum(f['area_m2'] for f in w['fields'].values() if f['household'] == farm['account'])
    if area + spec['add_field_m2'] > spec['max_field_m2'].get(w['layout'].get('tier'), 0):
        return []
    workers = sum(farm['slots'].values()) + 1
    cost = _wage_coins(w, workers, spec['treasury_wage_days'])
    # plots-2 (provisional): a farm that pays only from its own purse grows only when the purse can carry it
    funds = _purse(w) if _farm_spec(w).get('wages_from') == 'purse_only' else 'treasury'
    if w['stocks'][funds].get('money', 0) < cost or w['people'][member]['traits']['diligence'] < 40:
        return []
    return [{'kind': 'farm', 'cost': cost, 'text': f'grow the settlement farm by {spec["add_field_m2"]} m² and '
             + ', '.join(f'{n} {k}s' for k, n in spec['add_animals'].items()) + f' with another {spec["add_worker"]}'}]


def grow(w):
    """Add a field (seed bought by the treasury), raise the farm's herd targets, and open another place."""
    P = _p()
    import production
    farm = w['plots']['farm']
    spec = _farm_spec(w)['grow']
    account = farm['account']
    crop = next((f['crop'] for f in w['fields'].values() if f['household'] == account), 'wheat')
    n = 1 + sum(1 for k in w['fields'] if k.startswith(account + ':'))
    plan = materials.crop_plan(crop, spec['add_field_m2'])
    w['fields'][f'{account}:field{n}'] = {
        'household': account, 'area_m2': spec['add_field_m2'], 'crop': crop, 'state': 'empty', 'sown_at': w['seconds'],
        'grow_seconds': plan['grow_seconds'], 'tend_needed': plan['labour_seconds']['tend'], 'tended': 0,
        'harvest_needed': plan['labour_seconds']['harvest'], 'harvest_worked': 0,
        'sow_needed': plan['labour_seconds']['sow'], 'sow_worked': 0}
    production.procure(w, 'treasury', plan['seed'], plan['seed_g'], into=production.seed_account(w, account),
                       why='seed for the settlement farm\'s new field')
    for kind, k in spec['add_animals'].items():
        farm['targets'][kind] = farm['targets'].get(kind, 0) + k
    farm['slots'][spec['add_worker']] = farm['slots'].get(spec['add_worker'], 0) + 1
    farm['grown'] += 1
    farm['last_hire'] = None
    _stat(w, 'farm_grown')


# ---------------------------------------------------------------- views and checks

def summary(w):
    """A plain view of home plots and the settlement farm, for reports and the web app."""
    if profile(w) is None:
        return None
    farm = w['plots'].get('farm')
    out = {'profile': w['plots']['profile'], 'stats': dict(w['plots']['stats']),
           'homes': {k: sum(1 for h in w['plots']['homes'].values() if h['kind'] == k)
                     for k in sorted({h['kind'] for h in w['plots']['homes'].values()})}}
    if farm:
        account = farm['account']
        out['farm'] = {'fields_m2': sum(f['area_m2'] for f in w['fields'].values() if f['household'] == account),
                       'animals': {k: len(h['born']) for k, h in w['herds'].get(account, {}).items()},
                       'places': dict(farm['slots']), 'workers': len(farm['workers']), 'grown': farm['grown'],
                       'wages_owed_g': sum(farm['owed'].values())}
    return out


def validate(w):
    if 'plots' not in w:
        return
    farm = w['plots'].get('farm')
    if farm:
        for person, role in farm['workers'].items():
            assert person in w['people'] and role in ('farmhand', 'swineherd', 'cowherd'), person
        assert all(type(v) is int and v >= 0 for v in farm['owed'].values())
    for hid, home in w['plots']['homes'].items():
        assert type(home['hives']) is int and home['hives'] >= 0, hid
