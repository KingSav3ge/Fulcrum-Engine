"""The labour market (profile labour-1): day labourers, live-in servants, and care for those who cannot work.

Needs C3.2 and C3.13 in docs/engine/NEEDS_LIST.md. Opt-in: a cast selects it with
`rules: {"labour": "labour-1"}`; without it nothing here runs and the settlement
behaves as before. Numbers are in data/labour.json.

- **Hiring call** each morning: adults whose own work stood idle yesterday offer a day's
  work, those from households holding under 20 days of food first. Households
  whose outstanding field and building work would take their own hands more than 3
  days hire them, as far as they can pay.
- **Wages** set in grams of barley's worth a day (more at harvest) and paid at day's end
  in the setting's money only (user rule, 1 December 2026). A household hires only with
  the cash to pay. Fractions of a coin are carried, never lost.
- **Servants**: comfortable and wealthy households keep live-in servants from poor
  households. The master provides their food: a servant eats at the employer's table, works the employer's work, and
  is paid quarterly; one who cannot be paid is let go.
- **Care** (user rule, 1 December 2026): weekly, a household with no adult able to
  work is provided for by kin, with a supplement from the steward's commons store. If
  that is still not enough, its members may go to an almshouse that has room, which the
  treasury supplies with food bought at published prices.

Every hire, payment, dismissal and gift is recorded with its reason. Stock is
conserved: wages and gifts are transfers between accounts.
"""
import json
from functools import lru_cache
from pathlib import Path

import materials

DATA = Path(__file__).resolve().parents[1] / 'data' / 'labour.json'
HOUR, DAY = 3600, 86400


@lru_cache(maxsize=1)
def data():
    d = json.loads(DATA.read_text(encoding='utf-8'))
    for key, spec in d['profiles'].items():
        assert spec['wages_g_per_day']['day'] > 0 and spec['wages_g_per_day']['harvest'] > 0, key
        assert spec['servants']['paid_every_days'] > 0 and spec['care']['every_days'] > 0, key
        assert spec['care']['top_up_to_days'] >= spec['care']['every_days'], key  # a week's allowance must last the week
        assert spec['care']['almshouse_supply_days'] >= spec['care']['every_days'], key
    return d


def _p():
    import people
    return people


def profile(w):
    key = w.get('rules', {}).get('labour')
    return data()['profiles'][key] if key else None


def build(w, cast):
    w['rules'] = dict(cast.get('rules', {}))
    if w['rules'].get('labour'):
        assert w['rules']['labour'] in data()['profiles'], w['rules']['labour']
        w['labour'] = {'hires': {}, 'owed': {}, 'servants': {}, 'almshouse': {}, 'stats': {}}


def _stat(w, key, n=1):
    s = w['labour']['stats']
    s[key] = s.get(key, 0) + n


# ---------------------------------------------------------------- paying

def _per_kg(material):
    return materials.data()['value_in_barley']['per_kg'].get(material, 0)


def settle(w, payer, payee, owed_g, why):
    """Pay `owed_g` grams of barley's worth in the setting's money (user rule, 1 December 2026: wages are paid
    in currency, never food). Returns what is still owed: fractions of a coin carry to the next payment, and
    anything the payer cannot cover stays owed."""
    import money
    P = _p()
    base = money.currency(w['currency'])['base_per_kg_barley']
    coins = min(owed_g * base // 1000, w['stocks'][payer].get('money', 0))
    if coins > 0:
        P._pay(w, payer, payee, coins, why)
        owed_g -= coins * 1000 // base
    return max(0, owed_g)


def _can_pay(w, household, owed_g):
    """Whether the household holds the money for these wages (cash only)."""
    import money
    return money.coins_to_barley_g(w['stocks'][household].get('money', 0), w['currency']) >= owed_g


# ---------------------------------------------------------------- work outstanding

def _field_hours(w, household):
    """Seconds of field work due now: harvest of ripe crops, tending due by this point, sowing with seed in hand."""
    import production
    total, harvest = 0, False
    for f in (w['fields'][k] for k in _p().fields_of(w, household)):
        if f['state'] == 'ripe':
            total += max(0, f['harvest_needed'] - f['harvest_worked'])
            harvest = True
        elif f['state'] == 'growing':
            elapsed = min(f['grow_seconds'], max(0, w['seconds'] - f['sown_at']))
            due = f['tend_needed'] * elapsed // f['grow_seconds'] if f['grow_seconds'] else f['tend_needed']
            total += max(0, due - f['tended'])
        elif f['state'] == 'empty':
            plan = materials.crop_plan(f['crop'], f['area_m2'])
            if f.get('seed_ready') or w['stocks'].get(production.seed_account(w, household), {}).get(plan['seed'], 0) >= plan['seed_g']:
                total += max(0, f['sow_needed'] - f['sow_worked'])
    return total, harvest


def outstanding(w, household):
    import construction
    fields, harvest = _field_hours(w, household)
    building = sum(max(0, w['projects'][k]['labour_left']) for k in construction.open_projects(w, owner=household))
    return fields + building, harvest


def _own_capacity(w, household):
    """Seconds a day the household's own able farmers and builders give to this work."""
    P = _p()
    jobs = P.jobs()['jobs']
    total = 0
    for person in P._able(w, household):
        job = jobs[w['people'][person]['job']]
        if job['work'] == 'farm':
            start, end = job['hours']
            total += (end - start) * HOUR
    return total


# ---------------------------------------------------------------- the hiring call

def _seekers(w, spec):
    P = _p()
    never = set(spec['seekers']['never'])
    servants = w['labour']['servants']
    out = []
    for household in w['households']:
        if not P.living(w, household):
            continue
        if w['households'][household].get('forage_today'):
            continue  # help-seeking-1: a household this short of food forages for itself rather than work for wages
        hungry = P.food_days_x10(w, household) < spec['seekers']['first_below_food_days'] * 10
        hired_by = w['households'][household].get('hired_by')
        for person in P._able(w, household):
            p = w['people'][person]
            if p['job'] in never or person in servants or (hired_by and hired_by[0] == person):
                continue
            if p.get('idle_hours', 0) >= spec['seekers']['idle_hours_yesterday']:  # their own work stood idle
                out.append((0 if hungry else 1, P.food_days_x10(w, household), person))
    return [person for *_, person in sorted(out)]


def hiring_call(w):
    """Each morning: match people seeking a day's work with households that have more work than hands."""
    P = _p()
    spec = profile(w)
    w['labour']['hires'] = {}
    seekers = _seekers(w, spec)
    for p in w['people'].values():
        p['idle_hours'] = 0
    track = 'unfilled' in w['labour']  # region-settle-4: day labour wanted but not found, for migration's work test
    if not seekers and not track:
        return
    wants = []
    for household in w['households']:
        if not P.living(w, household):
            continue
        work, harvest = outstanding(w, household)
        capacity = _own_capacity(w, household)
        over = work - spec['employers']['hire_when_outstanding_days'] * capacity
        if work <= 0 or over <= 0:
            continue
        span = (spec['work_hours'][1] - spec['work_hours'][0]) * HOUR
        n = min(spec['employers']['max_day_labourers'], -(-over // span))
        rate = spec['wages_g_per_day']['harvest' if harvest else 'day']
        wants.append((-over, household, n, rate, work, capacity))
    if track:
        day = w['seconds'] // DAY
        unmet = max(0, sum(n for _, _, n, _, _, _ in wants) - len(seekers))
        w['labour']['unfilled'] = {k: v for k, v in w['labour']['unfilled'].items() if day - int(k) < 60}
        if unmet:
            w['labour']['unfilled'][str(day)] = unmet
        if not seekers:
            return
    for _, employer, n, rate, work, capacity in sorted(wants):
        head = max(P.living(w, employer), key=lambda q: (w['people'][q]['age'] >= P.ADULT_AGE, w['people'][q]['traits']['diligence']))
        for _ in range(n):
            if not seekers or not _can_pay(w, employer, rate * (len([1 for v in w['labour']['hires'].values() if v == employer]) + 1)):
                break
            worker = next((s for s in seekers if w['people'][s]['household'] != employer), None)
            if worker is None:
                break
            seekers.remove(worker)
            w['labour']['hires'][worker] = employer
            _stat(w, 'day_hires')
            P._record(w, head, 'hired a day labourer',
                      f'labour-1: {work // HOUR} hours of field and building work outstanding, own hands give '
                      f'{capacity // HOUR} a day; wage {rate // 1000} kg of barley\'s worth a day',
                      worker=worker, to=w['people'][worker]['household'], kind='hired')


# ---------------------------------------------------------------- servants

def _married(w, person):
    return any(r == 'spouse' for r in w['kin'][person].values())


def review_servants(w):
    """Monthly: households of the classes that keep servants take them on, pay them quarterly, or let them go."""
    P = _p()
    spec = profile(w)['servants']
    servants = w['labour']['servants']
    for person, s in list(servants.items()):
        if not w['people'][person]['alive'] or not P.living(w, s['employer']):
            _end_service(w, person, 'the servant died' if not w['people'][person]['alive'] else 'the household is gone')
    if not spec['enabled']:
        return
    taken = {}
    for s in servants.values():
        taken[s['employer']] = taken.get(s['employer'], 0) + 1
    quarter = spec['wage_g_per_day'] * spec['paid_every_days']
    for employer, h in w['households'].items():
        want = spec['per_wealth_class'].get(h.get('wealth_class'), 0) - taken.get(employer, 0)
        if want <= 0 or not P.living(w, employer) or not _can_pay(w, employer, quarter):
            continue
        for _ in range(want):
            pool = [q for hid, v in w['households'].items() if v.get('wealth_class') in spec['from_wealth_class']
                    and hid != employer for q in P._able(w, hid)
                    if q not in servants and w['people'][q]['job'] not in profile(w)['seekers']['never']
                    and not (_married(w, q) and spec['unmarried_only'])
                    and len([o for o in P._able(w, hid) if o not in servants]) >= 2]  # never a household's only worker
            if not pool:
                return
            servant = min(pool, key=lambda q: (_married(w, q), -w['people'][q]['traits']['diligence'], q))
            servants[servant] = {'employer': employer, 'since': w['seconds'], 'owed_g': 0}
            head = max(P.living(w, employer), key=lambda q: (w['people'][q]['age'] >= P.ADULT_AGE, w['people'][q]['traits']['pride']))
            _stat(w, 'servants_taken')
            P._record(w, head, 'took on a servant',
                      f'labour-1: a {h["wealth_class"]} household keeps {spec["per_wealth_class"][h["wealth_class"]]}; '
                      f'meals and {spec["wage_g_per_day"] / 1000:g} kg of barley\'s worth a day, paid every '
                      f'{spec["paid_every_days"]} days', servant=servant, to=w['people'][servant]['household'], kind='took_servant')


def _end_service(w, person, why):
    P = _p()
    s = w['labour']['servants'].pop(person)
    p = w['people'][person]
    if p['alive']:
        p['location'] = w['households'][p['household']]['home']
    _stat(w, 'servants_left')
    P._record(w, person, 'left service', f'labour-1: {why}', employer=s['employer'], kind='left_service')


def servant_day(w):
    """Wages build up daily; each servant is paid on their quarter day, or let go if the employer cannot pay."""
    P = _p()
    spec = profile(w)['servants']
    for person, s in list(w['labour']['servants'].items()):
        if not w['people'][person]['alive'] or not P.living(w, s['employer']):
            _end_service(w, person, 'the servant died' if not w['people'][person]['alive'] else 'the household is gone')
            continue
        s['owed_g'] += spec['wage_g_per_day']
        if (w['seconds'] - s['since']) // DAY % spec['paid_every_days'] == 0:
            before = s['owed_g']
            s['owed_g'] = settle(w, s['employer'], w['people'][person]['household'], s['owed_g'], 'a servant\'s quarter wages')
            _stat(w, 'servant_wages_g', before - s['owed_g'])
            if s['owed_g'] >= 1000:
                P._record(w, s['employer'], 'could not pay a servant', 'labour-1: short of money for the quarter\'s wages',
                          servant=person, owed_g=s['owed_g'], kind='servant_unpaid')
                _end_service(w, person, 'the employer could not pay the quarter\'s wages')


def diners(w, household):
    """Who eats at this household's table: its members in the settlement who are not serving elsewhere, and its servants."""
    P = _p()
    servants = w['labour']['servants']
    own = [q for q in P.living(w, household) if q not in w['away'] and q not in servants]
    return own + [q for q, s in servants.items() if s['employer'] == household and w['people'][q]['alive']]


# ---------------------------------------------------------------- the working hour

def work_hour(w, person, hour):
    """A hired labourer's or servant's hour on the employer's work. False if they have none and do their own."""
    import construction
    P = _p()
    spec = profile(w)
    if w['people'][person]['health'] != 'well' or not P._in_hours(hour, spec['work_hours']):
        return False
    servant = w['labour']['servants'].get(person)
    employer = servant['employer'] if servant else w['labour']['hires'].get(person)
    if not employer:
        return False
    p = w['people'][person]
    harvest = any(w['fields'][k]['state'] == 'ripe' for k in P.fields_of(w, employer))
    worked = P._farm(w, person, HOUR, household=employer)
    if not worked:
        for key in construction.open_projects(w, owner=employer):
            if construction.work_hour(w, person, key):
                worked = True
                break
    if not worked and servant:
        worked = _household_chores(w, person, employer)
    if not worked:
        if not servant:
            del w['labour']['hires'][person]  # the work ran out: the labourer goes back to their own
        return False
    if not servant:
        rate = spec['wages_g_per_day']['harvest' if harvest else 'day']
        span = spec['work_hours'][1] - spec['work_hours'][0]
        key = f'{employer}>{p["household"]}'
        hours = min(span, HOUR // 3600)  # a daily-summary block pays for its hours, at most a day's
        w['labour']['owed'][key] = w['labour']['owed'].get(key, 0) + rate // span * hours
        _stat(w, 'labour_hours', hours)
    return True


def _household_chores(w, person, employer):
    """A servant with no field or building work gathers for the employer: their usual trade's goods, else wild food."""
    P = _p()
    jobs = P.jobs()['jobs']
    gathering = materials.data()['gathering']
    kind = next((jobs[w['people'][e]['job']]['work'] for e in P.living(w, employer)
                 if jobs[w['people'][e]['job']]['work'] in gathering and jobs[w['people'][e]['job']]['work'] != 'forage'), 'forage')
    spec = gathering[kind]
    if any(w['stocks'][employer].get(tool, 0) < 1 for tool in spec['tools']):
        kind, spec = 'forage', gathering['forage']
    w['people'][person]['location'] = 'woods'
    if kind == 'forage':
        grams = min(materials.gather_yield('forage', HOUR), w['stocks'].get('area:woods', {}).get('forage', 0))
        if grams:
            P._move(w, 'area:woods', employer, 'forage', grams, f'{w["people"][person]["name"]} forages for the household they serve')
    else:
        grams = P.land_take(w, spec['output'], materials.gather_yield(kind, HOUR))
        if grams:
            P._produce(w, employer, spec['output'], grams)
        import production
        production.wear(w, employer, spec['tools'], HOUR)
    return True


def note_idle(w, person):
    """An hour when a person's own trade had nothing for them (they fell back to foraging or stood idle)."""
    p = w['people'][person]
    p['idle_hours'] = p.get('idle_hours', 0) + HOUR // 3600  # a daily-summary block counts all its hours


# ---------------------------------------------------------------- the day

def day_end(w):
    """Pay the day's wages (fractions of a coin carry over), then servants' wages."""
    P = _p()
    for key, owed in list(w['labour']['owed'].items()):
        employer, worker_home = key.split('>')
        if not P.living(w, employer) or worker_home not in w['households']:
            del w['labour']['owed'][key]
            continue
        left = settle(w, employer, worker_home, owed, 'a day labourer\'s wages')
        _stat(w, 'day_wages_g', owed - left)
        if left:
            w['labour']['owed'][key] = left
        else:
            del w['labour']['owed'][key]
    w['labour']['hires'] = {}
    servant_day(w)


def morning(w):
    """At the hiring hour: care for those who cannot work (weekly), servants (monthly), then the hiring call."""
    spec = profile(w)
    day = w['seconds'] // DAY
    if day % spec['care']['every_days'] == 0:
        care(w)
    if day % spec['servants']['review_every_days'] == 0:
        review_servants(w)
    hiring_call(w)


# ---------------------------------------------------------------- care

def care(w):
    """Households with no adult able to work: kin give what they can spare, the steward's commons store supplies
    the rest up to 12 days of food, and if that is still not enough they may go to an almshouse with room.
    Topping up to more than a week means the allowance still leaves a reserve at week's end."""
    P = _p()
    spec = profile(w)['care']
    almshouse = w['labour'].setdefault('almshouse', {})  # household -> almshouse building
    for household in w['households']:
        members = P.living(w, household)
        if not members:
            almshouse.pop(household, None)
            continue
        if household in almshouse:
            if P._able(w, household):
                del almshouse[household]
                P._record(w, members[0], 'left the almshouse', 'labour-1: an adult in the household can work again', kind='left_almshouse')
            else:
                _supply_almshouse(w, household, spec)
            continue
        if P._able(w, household) or P.food_days_x10(w, household) >= spec['below_food_days'] * 10:
            continue
        need = P.daily_need(w, household)
        kin = {w['people'][o]['household'] for m in members for o in w['kin'][m] if w['people'][o]['alive']} - {household}
        for other in sorted(kin, key=lambda o: (-P.food_days_x10(w, o), o)):
            want = spec['top_up_to_days'] * need - P.food_kcal(w, household)
            spare = P.food_kcal(w, other) - spec['kin_keep_days'] * P.daily_need(w, other)
            if want <= 0:
                break
            if spare <= 0:
                continue
            _give_keeping_food(w, other, household, min(want, spare), 'kin provide for those who cannot work')
            giver = max(P.living(w, other), key=lambda q: (w['people'][q]['traits']['generosity'], q))
            for m in members:
                w['affinity'][m][giver] = min(100, w['affinity'][m].get(giver, 0) + 10)
            _stat(w, 'kin_care')
            P._record(w, giver, 'provided for kin who cannot work',
                      f'labour-1: no able adult in the household; kin keep {spec["kin_keep_days"]} days of their own',
                      to=household, kind='kin_care')
        want = spec['top_up_to_days'] * need - P.food_kcal(w, household)
        give = min(want, P.food_kcal(w, 'commons-store'))
        if give > 0:
            stewards = [q for q, v in w['people'].items() if v['alive'] and v['job'] == 'steward']
            _give_keeping_food(w, 'commons-store', household, give, 'the steward\'s supplement for those who cannot work')
            _stat(w, 'steward_care')
            P._record(w, stewards[0] if stewards else members[0], 'gave a supplement from the commons store',
                      f'labour-1: no able adult; kin gave what they could spare; topped up toward '
                      f'{spec["top_up_to_days"]} days', to=household, kind='steward_supplement')
        if P.food_days_x10(w, household) < spec['almshouse_below_food_days'] * 10:
            _enter_almshouse(w, household, spec)


def _almshouses(w):
    import buildings
    return [(k, buildings.building(b['type']).get('dwelling_capacity', 0)) for k, b in sorted(w['layout'].get('buildings', {}).items())
            if b['type'] == 'almshouse']


def _enter_almshouse(w, household, spec):
    P = _p()
    almshouse = w['labour']['almshouse']
    members = P.living(w, household)
    for key, capacity in _almshouses(w):
        used = sum(len(P.living(w, h)) for h, k in almshouse.items() if k == key)
        if used + len(members) <= capacity:
            almshouse[household] = key
            for m in members:
                w['people'][m]['location'] = 'almshouse'
            _stat(w, 'almshouse_entries')
            P._record(w, members[0], 'went to the almshouse',
                      'labour-1: kin and the steward\'s supplement left under '
                      f'{spec["almshouse_below_food_days"]} days of food; the almshouse had room', building=key, kind='went_to_almshouse')
            _supply_almshouse(w, household, spec)
            return True
    _stat(w, 'almshouse_full_or_absent')
    return False


def _supply_almshouse(w, household, spec):
    """The treasury buys food at published prices for almshouse residents, from households with plenty."""
    P = _p()
    want = spec['almshouse_supply_days'] * P.daily_need(w, household) - P.food_kcal(w, household)
    if want <= 0 or w['stocks']['treasury'].get('money', 0) <= 0:
        return
    got = 0
    for seller in sorted((h for h in w['households'] if h != household and P.living(w, h) and P.food_days_x10(w, h) > 400),
                         key=lambda h: (-P.food_days_x10(w, h), h)):
        if got >= want:
            break
        got += P._buy_food(w, 'treasury', seller, want - got, why='the treasury buys food for the almshouse')
    if got:
        P._give_food(w, 'treasury', household, got, 'food for the almshouse')
        _stat(w, 'almshouse_supplies')


def _give_keeping_food(w, source, target, kcal_wanted, why):
    """Give food that keeps (longest shelf life first), so a week's allowance lasts the week."""
    P = _p()
    remaining = kcal_wanted
    for material in reversed(materials.foods(w['stocks'][source])):
        if remaining <= 0:
            break
        grams = min(w['stocks'][source][material], materials.grams_for_kcal(material, remaining))
        if grams > 0:
            P._move(w, source, target, material, grams, why)
            remaining -= materials.kcal(material, grams)
