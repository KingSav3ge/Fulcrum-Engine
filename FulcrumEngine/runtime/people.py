"""Fulcrum people model: characters with families, friends, traits, jobs and routines.

Phase 2 of docs/engine/LIVING_WORLD_DESIGN.md. Every non-player character lives
hour by hour: sleeps, eats real grams of food at mealtimes, works their job for real
output, and, when their household runs short, asks kin and friends for help by a
published rule. Health follows the adopted hunger and starvation steps, with
warnings first. All stock is conserved; every decision is recorded with its reason.
The engine decides; nothing here is chosen by AI or by chance.
"""
import copy
import json
from functools import lru_cache
from pathlib import Path

import materials

DATA = Path(__file__).resolve().parents[1] / 'data'
SCHEMA = 'fulcrum-people-1'
DECISION_LIMIT = 1000
ADULT_AGE = 16
FORAGE_BELOW_X10 = 50  # a household with under 5 days of food forages instead of its usual work
HOUR, DAY = 3600, 86400


def _json(name):
    return json.loads((DATA / name).read_text(encoding='utf-8'))


@lru_cache(maxsize=1)
def jobs():
    """Occupations and routine, shared and read-only."""
    return _json('jobs.json')


# ---------------------------------------------------------------- build

def build(cast=None):
    """A fresh life state from a cast (default: Greywater Reach)."""
    cast = copy.deepcopy(cast or _json('greywater_cast.json'))
    w = {'schema': SCHEMA, 'cast': cast['id'], 'seconds': 0, 'households': {}, 'stocks': {}, 'people': {},
         'decision_counts': {},
         'kin': {}, 'affinity': {}, 'decisions': [], 'notices': [], 'transfers': [],
         'ledger': {'opening': {}, 'produced': {}, 'consumed': {}}}
    w['areas'] = {}
    for area, a in cast['areas'].items():
        w['stocks']['area:' + area] = {'forage': a['forage_g']} if a['forage_g'] else {}
        w['areas'][area] = {'capacity_g': a['forage_g'], 'regrow_g_per_day': a.get('regrow_g_per_day', 0)}
    for hid, h in cast['households'].items():
        w['households'][hid] = {'name': h['name'], 'home': h['home'], 'members': [], 'auto': True}
        w['stocks'][hid] = dict(h['stock'])
    w['fields'] = {}
    for hid, fields in cast.get('fields', {}).items():
        for n, f in enumerate(fields):
            plan = materials.crop_plan(f['crop'], f['area_m2'])
            sown_at = f['sown_day'] * DAY
            fraction = min(100, -sown_at * 100 // plan['grow_seconds'])
            w['fields'][f'{hid}:field{n + 1}'] = {
                'household': hid, 'area_m2': f['area_m2'], 'crop': f['crop'], 'state': 'growing',
                'sown_at': sown_at, 'grow_seconds': plan['grow_seconds'],
                'tend_needed': plan['labour_seconds']['tend'], 'tended': plan['labour_seconds']['tend'] * fraction // 100,
                'harvest_needed': plan['labour_seconds']['harvest'], 'harvest_worked': 0,
                'sow_needed': plan['labour_seconds']['sow'], 'sow_worked': 0}
    w['stocks']['trader'] = {}
    w['stocks']['commons-store'] = {}  # the tithe store the steward keeps (relief-1)
    w['credit'] = {}                   # household -> {'owed_g', 'since_visit', 'bad'}
    w['away'] = {}                     # person -> return time (left to seek work)
    w['visits'] = 0
    w['trader_scale'] = cast.get('trader_scale', 1)
    w['layout'] = cast.get('layout', {'tier': None, 'buildings': {}, 'roads': {}})
    for hid, h in cast['households'].items():
        if 'home_building' in h:
            w['households'][hid]['home_building'] = h['home_building']
    # Scenario conditions for stress tests and campaigns (defaults: an ordinary year).
    w['conditions'] = {'harvest_percent': 100, 'trader': True, **cast.get('conditions', {})}
    for pid, p in cast['people'].items():
        w['people'][pid] = {**copy.deepcopy(p), 'alive': True, 'location': w['households'][p['household']]['home'],
                            'health': 'well', 'days_starving': 0, 'days_ill_starving': 0, 'recovery_days': 0,
                            'today_kcal': 0, 'yesterday': 'fed', 'player': False}
        w['households'][p['household']]['members'].append(pid)
        w['kin'][pid], w['affinity'][pid] = {}, {}
    for a, b, relation in cast['kin']:
        back = {'parent': 'child', 'child': 'parent'}.get(relation, relation)
        w['kin'][a][b], w['kin'][b][a] = relation, back
    for a, b, value in cast['affinity']:
        w['affinity'][a][b] = w['affinity'][b][a] = value
    for stock in w['stocks'].values():
        for material, q in stock.items():
            w['ledger']['opening'][material] = w['ledger']['opening'].get(material, 0) + q
    for household in w['households']:
        _set_meal_policy(w, household)
    validate(w)
    return w


# ---------------------------------------------------------------- helpers

def _set_meal_policy(w, household):
    """Rule meal-share-1: a household's adults decide who eats first when food is short."""
    adults = [w['people'][p] for p in w['households'][household]['members'] if w['people'][p]['age'] >= ADULT_AGE]
    if not adults:
        w['households'][household]['meal_policy'] = 'equal'
        return
    generosity = sum(a['traits']['generosity'] for a in adults) // len(adults)
    caution = sum(a['traits']['caution'] for a in adults) // len(adults)
    w['households'][household]['meal_policy'] = ('children_first' if generosity >= 60 else
                                                 'workers_first' if caution >= 60 else 'equal')


def _record(w, who, decision, reason, **details):
    w['decisions'].append({'at': w['seconds'], 'person': who, 'decision': decision, 'reason': reason, **details})
    kind = decision.split(' ')[0]
    w['decision_counts'][kind] = w['decision_counts'].get(kind, 0) + 1
    del w['decisions'][:-DECISION_LIMIT]


def _notice(w, about, kind, text):
    w['notices'].append({'at': w['seconds'], 'about': about, 'kind': kind, 'text': text})


def _move(w, source, target, material, quantity, why):
    assert quantity > 0 and w['stocks'][source].get(material, 0) >= quantity
    w['stocks'][source][material] -= quantity
    w['stocks'][target][material] = w['stocks'][target].get(material, 0) + quantity
    w['transfers'].append({'at': w['seconds'], 'from': source, 'to': target, 'material': material,
                           'quantity': quantity, 'why': why})


def _produce(w, target, material, quantity):
    w['stocks'][target][material] = w['stocks'][target].get(material, 0) + quantity
    w['ledger']['produced'][material] = w['ledger']['produced'].get(material, 0) + quantity


def _consume(w, source, material, quantity):
    assert w['stocks'][source].get(material, 0) >= quantity
    w['stocks'][source][material] -= quantity
    w['ledger']['consumed'][material] = w['ledger']['consumed'].get(material, 0) + quantity


def living(w, household):
    return [p for p in w['households'][household]['members'] if w['people'][p]['alive']]


def daily_need(w, household):
    return sum(materials.daily_need(w['people'][p]['need']) for p in living(w, household))


def food_kcal(w, account):
    return sum(materials.kcal(m, q) for m, q in w['stocks'][account].items()
               if q and 'food' in materials.data()['materials'][m])


def food_days_x10(w, household):
    """Days of food a household holds, in tenths of a day."""
    need = daily_need(w, household)
    return 10 * food_kcal(w, household) // need if need else 0


def related(w, a, b):
    return b in w['kin'][a]


def _in_hours(hour, span):
    if not span:
        return False
    start, end = span
    return start <= hour < end if start < end else hour >= start or hour < end


# ---------------------------------------------------------------- the hour

def _meal(w, household):
    home = w['households'][household]['home']
    present = [p for p in living(w, household) if w['people'][p]['location'] == home and p not in w['away']]
    if not present:
        return
    needs = [w['people'][p]['need'] for p in present]
    policy = w['households'][household].get('meal_policy', 'equal')
    if policy == 'children_first':
        kids = [i for i, n in enumerate(needs) if n in ('small_child', 'child')]
        groups = [kids, [i for i in range(len(needs)) if i not in kids]]
    elif policy == 'workers_first':
        workers = [i for i, n in enumerate(needs) if n in ('adult', 'adult_heavy')]
        groups = [workers, [i for i in range(len(needs)) if i not in workers]]
    else:
        groups = [list(range(len(needs)))]
    meal = materials.serve_meal_in_order(w['stocks'][household], needs, groups)
    for material, grams in meal['consumed'].items():
        _consume(w, household, material, grams)
    for person, got in zip(present, meal['received_kcal']):
        w['people'][person]['today_kcal'] += got


def _work(w, person, hour, routine):
    p = w['people'][person]
    job = jobs()['jobs'][p['job']]
    home = w['households'][p['household']]['home']
    foraging_day = w['households'][p['household']].get('forage_today') and p['need'] in ('adult', 'adult_heavy')
    working = (_in_hours(hour, job['hours']) or (foraging_day and _in_hours(hour, [7, 13]))) and p['health'] in ('well',)
    if not working:
        p['location'] = home
        return
    hired = w['households'][p['household']].get('hired_by')
    if hired and hired[0] == person and _in_hours(hour, [8, 16]) and p['health'] == 'well':
        employer = hired[1]
        p['location'] = 'fields'
        if _farm(w, person, HOUR, household=employer):
            return
        etype = next((jobs()['jobs'][w['people'][e]['job']]['work'] for e in living(w, employer)
                      if jobs()['jobs'][w['people'][e]['job']]['work'] not in (None, 'farm')), 'forage')
        spec = materials.data()['gathering'][etype]
        if all(w['stocks'][employer].get(tool, 0) >= 1 for tool in spec['tools']):
            if etype == 'forage':
                grams = min(materials.gather_yield('forage', HOUR), w['stocks']['area:woods'].get('forage', 0))
                if grams:
                    _move(w, 'area:woods', employer, 'forage', grams, f'{p["name"]} forages for an employer')
            else:
                _produce(w, employer, spec['output'], materials.gather_yield(etype, HOUR))
        return
    work = 'forage' if foraging_day else job['work']
    if w['households'][p['household']].get('harvest_today') and p['need'] in ('adult', 'adult_heavy'):
        work = 'farm'
    if work == 'farm':
        if _farm(w, person, HOUR * (75 if p['yesterday'] in ('hungry', 'starving') else 100) // 100):
            return
        work = 'forage'
    if work is None:
        p['location'] = job['workplace'] if job['workplace'] != 'home' else home
        return
    spec = materials.data()['gathering'][work]
    if any(w['stocks'][p['household']].get(tool, 0) < 1 for tool in spec['tools']):
        p['location'] = home
        return
    area = 'woods' if foraging_day else job['workplace']
    p['location'] = area
    pace = 75 if p['yesterday'] in ('hungry', 'starving') else 100
    grams = materials.gather_yield(work, HOUR * pace // 100)
    if work == 'forage':
        grams = min(grams, w['stocks'].get('area:' + area, {}).get('forage', 0))
        if grams:
            _move(w, 'area:' + area, p['household'], 'forage', grams, f'{p["name"]} forages')
    elif grams:
        _produce(w, p['household'], spec['output'], grams)


def _ripen(w):
    for f in w['fields'].values():
        if f['state'] == 'growing' and w['seconds'] >= f['sown_at'] + f['grow_seconds']:
            f['state'] = 'ripe'


def _farm(w, person, seconds, household=None):
    """An hour of field work: harvest ripe crops first, then tend, then sow. False if there is none."""
    p = w['people'][person]
    household = household or p['household']
    mine = [k for k, f in w['fields'].items() if f['household'] == household]
    ripe = [k for k in mine if w['fields'][k]['state'] == 'ripe']
    tend = [k for k in mine if w['fields'][k]['state'] == 'growing' and w['fields'][k]['tended'] < w['fields'][k]['tend_needed']]
    empty = [k for k in mine if w['fields'][k]['state'] == 'empty']
    p['location'] = 'fields'
    if ripe:
        f = w['fields'][ripe[0]]
        f['harvest_worked'] += seconds
        if f['harvest_worked'] >= f['harvest_needed']:
            plan = materials.crop_plan(f['crop'], f['area_m2'])
            care = max(25, min(100, f['tended'] * 100 // f['tend_needed']))
            crop = plan['harvest_g'] * care // 100 * w['conditions']['harvest_percent'] // 100
            _produce(w, household, plan['seed'], crop)
            tithe = crop // 10
            if tithe:
                _move(w, household, 'commons-store', plan['seed'], tithe, 'harvest tithe to the commons store')
            f.update(state='empty', harvest_worked=0, tended=0, sow_worked=0)
            _record(w, person, f'harvested {materials.display(plan["seed"], crop)} of {f["crop"]}',
                    f'field rule: ripe after {f["grow_seconds"] // DAY} days; tended {care}%', field=ripe[0])
        return True
    if tend:
        f = w['fields'][tend[0]]
        f['tended'] = min(f['tend_needed'], f['tended'] + seconds)
        return True
    for key in empty:
        f = w['fields'][key]
        plan = materials.crop_plan(f['crop'], f['area_m2'])
        keep = materials.grams_for_kcal(plan['seed'], 3 * daily_need(w, household))
        if w['stocks'][household].get(plan['seed'], 0) < plan['seed_g'] + keep:
            continue
        f['sow_worked'] += seconds
        if f['sow_worked'] >= f['sow_needed']:
            _consume(w, household, plan['seed'], plan['seed_g'])
            f.update(state='growing', sown_at=w['seconds'], tended=0, sow_worked=0)
            _record(w, person, f'sowed {materials.display(plan["seed"], plan["seed_g"])} of {f["crop"]}',
                    'field rule: empty field and seed to spare beyond 3 days of food', field=key)
        return True
    return False


def _trader(w):
    """The travelling trader buys surplus building materials for grain at the published values."""
    spec = materials.data()['trader']
    values = materials.data()['value_in_barley']['per_kg']
    scale = w.get('trader_scale', 1)  # a larger settlement draws a proportionally larger market
    _produce(w, 'trader', 'barley', spec['grain_brought_g'] * scale)
    wants = {m: q * scale for m, q in spec['buys_up_to_g'].items()}  # finite demand each visit
    for household in sorted((h for h in w['households'] if w['households'][h]['auto'] and living(w, h)),
                            key=lambda h: food_days_x10(w, h)):
        credit, sold = 0, {}
        for material, keep in spec['keep_g'].items():
            surplus = min(w['stocks'][household].get(material, 0) - keep, wants.get(material, 0))
            if surplus > 0:
                sold[material] = surplus
                credit += surplus * values[material] // 1000
        credit = credit * spec['buys_at_percent'] // 100
        debt = w['credit'].get(household)
        repay = min(credit, debt['owed_g']) if debt and not debt['bad'] else 0
        if repay:
            # Sales first repay what the household owes the trader (credit-1).
            debt['owed_g'] -= repay
            credit -= repay
            _record(w, living(w, household)[0], f'repaid {materials.display("barley", repay)} of credit',
                    'credit-1: sales repay the trader first', to='trader')
        grain = min(credit, w['stocks']['trader'].get('barley', 0))
        if repay:
            # Goods paying off the debt go to the trader too.
            paid_goods = (repay + grain) * 100 // spec['buys_at_percent']
        else:
            paid_goods = None
        if not grain and not repay:
            _credit(w, household)
            continue
        # Sell only as much as the grain bought (and any debt repaid) pays for.
        paid = paid_goods if paid_goods is not None else grain * 100 // spec['buys_at_percent']
        for material, surplus in sold.items():
            worth = surplus * values[material] // 1000
            part = surplus if worth <= paid else paid * 1000 // values[material]
            if part:
                _move(w, household, 'trader', material, part, 'sold to the trader')
                wants[material] -= part
            paid -= min(worth, paid)
        if grain:
            _move(w, 'trader', household, 'barley', grain, 'bought from the trader')
        _credit(w, household)
        head = max((p for p in living(w, household) if w['people'][p]['age'] >= ADULT_AGE), default=living(w, household)[0],
                   key=lambda p: w['people'][p]['traits']['pride'])
        _record(w, head, f'traded with the trader for {materials.display("barley", grain)} of barley',
                'trade rule: surplus above what the household keeps, at 80% of published value',
                sold={m: q for m, q in sold.items()})
    for household, debt in w['credit'].items():
        if debt['owed_g'] == 0 or debt['bad']:
            continue
        # credit-1: a household holding over 20 days of food repays in grain.
        spare_kcal = food_kcal(w, household) - 20 * daily_need(w, household)
        grain = min(debt['owed_g'], w['stocks'][household].get('barley', 0),
                    max(0, spare_kcal) * 1000 // materials.data()['materials']['barley']['food']['kcal_per_kg'])
        if grain > 0:
            _move(w, household, 'trader', 'barley', grain, 'repaid credit in grain')
            debt['owed_g'] -= grain
            _record(w, living(w, household)[0], f'repaid {materials.display("barley", grain)} of credit in grain',
                    'credit-1: holds over 20 days of food')
        if debt['owed_g'] == 0:
            debt['visits_unpaid'] = 0
            continue
        debt['visits_unpaid'] += 1
        if not debt['bad'] and debt['visits_unpaid'] >= 8:
            debt['bad'] = True
            _record(w, living(w, household)[0] if living(w, household) else household, 'defaulted on credit',
                    'credit-1: unpaid after 8 visits; the trader refuses further dealings and tells the steward')
            _notice(w, household, 'bad_debt', f'{w["households"][household]["name"]} have defaulted on their debt to the trader.')
    for material, q in list(w['stocks']['trader'].items()):
        if q:
            _consume(w, 'trader', material, q)  # the trader leaves with goods and unsold grain


def _credit(w, household):
    """Rule credit-1: a household with under 3 days of food may buy up to 7 days of grain on credit."""
    debt = w['credit'].setdefault(household, {'owed_g': 0, 'visits_unpaid': 0, 'bad': False})
    if debt['bad'] or debt['owed_g'] or food_days_x10(w, household) >= 30 or not living(w, household):
        if not debt['owed_g']:
            debt['visits_unpaid'] = 0
        return
    grams = min(materials.grams_for_kcal('barley', 7 * daily_need(w, household)), w['stocks']['trader'].get('barley', 0))
    if not grams:
        return
    _move(w, 'trader', household, 'barley', grams, 'bought on credit from the trader')
    debt.update(owed_g=grams, visits_unpaid=0)
    _record(w, living(w, household)[0], f'bought {materials.display("barley", grams)} of barley on credit',
            'credit-1: under 3 days of food; repay from later sales')


def _steward_care(w, household, asker, need):
    """Rule community-care-1: when kin and friends don't help, the steward gives a day of food
    from the steward's household if it holds over 10 days. A duty, not generosity."""
    stewards = [p for p, v in w['people'].items() if v['alive'] and v['job'] == 'steward']
    if not stewards:
        return False
    steward = stewards[0]
    source = 'commons-store'
    if food_kcal(w, source) < need:
        _record(w, steward, 'could not give relief', 'relief-1: the commons store holds less than a day of food',
                to=household)
        return False
    remaining = need
    for material in materials.foods(w['stocks'][source]):
        if remaining <= 0:
            break
        grams = min(w['stocks'][source][material], materials.grams_for_kcal(material, remaining))
        _move(w, source, household, material, grams, f'{w["people"][steward]["name"]} gives relief')
        remaining -= materials.kcal(material, grams)
    w['affinity'][asker][steward] = min(100, w['affinity'][asker].get(steward, 0) + 5)
    _record(w, steward, 'gave relief', f'relief-1: no kin or friend helped {w["people"][asker]["name"]}; '
            'a day of food from the tithed commons store', to=household)
    return True


def _able(w, household):
    return [p for p in living(w, household) if w['people'][p]['age'] >= ADULT_AGE and w['people'][p]['health'] == 'well'
            and p not in w['away'] and w['people'][p]['need'] in ('adult', 'adult_heavy')]


def _give_food(w, source, target, kcal_wanted, why):
    remaining = kcal_wanted
    for material in materials.foods(w['stocks'][source]):
        if remaining <= 0:
            break
        grams = min(w['stocks'][source][material], materials.grams_for_kcal(material, remaining))
        _move(w, source, target, material, grams, why)
        remaining -= materials.kcal(material, grams)


def _work_for_food(w, household, need):
    """Rule desperate-1 (work): the ablest adult offers a day's work to the richest willing household."""
    able = _able(w, household)
    if not able:
        return False
    worker = max(able, key=lambda p: w['people'][p]['traits']['diligence'])
    for employer in sorted((o for o in w['households'] if o != household and living(w, o)),
                           key=lambda o: food_days_x10(w, o), reverse=True)[:3]:
        if food_days_x10(w, employer) < 200:
            break
        adults = [p for p in living(w, employer) if w['people'][p]['age'] >= ADULT_AGE] or living(w, employer)
        head = max(adults, key=lambda p: w['people'][p]['traits']['generosity'])
        if w['people'][head]['traits']['generosity'] >= 40:
            _give_food(w, employer, household, need, f'{w["people"][head]["name"]} pays a day of food for a day\'s work')
            w['households'][household]['hired_by'] = (worker, employer)
            _record(w, head, 'hired a hungry worker for food', 'desperate-1: holds over 20 days of food; '
                    f'generosity {w["people"][head]["traits"]["generosity"]}', worker=worker, to=household)
            return True
        _record(w, head, 'turned away a worker', 'desperate-1: generosity under 40', worker=worker, to=household)
    return False


def _leave_for_work(w, household):
    """Rule desperate-1 (leave): a bold adult goes to the market town for 14 days and returns with food."""
    bold = [p for p in _able(w, household) if w['people'][p]['traits']['caution'] < 40]
    if not bold or food_days_x10(w, household) >= 5:
        return False
    leaver = min(bold, key=lambda p: w['people'][p]['traits']['caution'])
    w['away'][leaver] = w['seconds'] + 14 * DAY
    w['people'][leaver]['location'] = 'market town'
    _record(w, leaver, 'left to seek work in the market town', 'desperate-1: no help found; caution under 40; '
            'will return in 14 days')
    return True


def _return_from_work(w):
    for person, back in list(w['away'].items()):
        if w['seconds'] >= back:
            del w['away'][person]
            p = w['people'][person]
            p['location'] = w['households'][p['household']]['home']
            wages = materials.grams_for_kcal('barley', 10 * daily_need(w, p['household']))
            _produce(w, p['household'], 'barley', wages)
            _record(w, person, f'came back from the market town with {materials.display("barley", wages)} of barley',
                    'desperate-1: 14 days of work in town')


def _night_theft(w):
    """Rule desperate-1 (steal): desperate, careless and ungenerous adults may steal a day of food at night."""
    import chance
    for household, h in w['households'].items():
        if not h.get('desperate'):
            continue
        thieves = [p for p in _able(w, household) if w['people'][p]['traits']['caution'] < 35
                   and w['people'][p]['traits']['generosity'] < 50]
        if not thieves:
            continue
        thief = min(thieves, key=lambda p: w['people'][p]['traits']['caution'])
        victims = sorted((o for o in w['households'] if o != household and living(w, o) and food_days_x10(w, o) >= 30),
                         key=lambda o: food_days_x10(w, o), reverse=True)
        if not victims:
            continue
        victim = victims[0]
        watchers = living(w, victim)
        care = max(w['people'][p]['traits']['caution'] for p in watchers)
        # Odds of being caught: more people and more caution at the victim's home, less thief caution.
        odds = chance.clamp_odds(1500 + 600 * len(watchers) + 40 * care - 30 * w['people'][thief]['traits']['caution'])
        caught = chance.succeeds(odds, chance.draw(w['cast'], f'theft:{w["seconds"]}:{thief}', 'caught'))
        need = daily_need(w, household)
        if caught:
            for p in watchers:
                w['affinity'][p][thief] = max(-100, w['affinity'][p].get(thief, 0) - 40)
            w.setdefault('crimes', []).append({'at': w['seconds'], 'kind': 'theft', 'by': thief, 'from': victim,
                                               'caught': True, 'odds_caught': odds})
            _record(w, thief, 'was caught stealing food', f'desperate-1: caught at odds {odds / 100:g}%', victim=victim)
            _notice(w, thief, 'crime', f'{w["people"][thief]["name"]} was caught stealing food from '
                    f'{w["households"][victim]["name"]}.')
        else:
            _give_food(w, victim, household, need, f'{w["people"][thief]["name"]} steals food at night')
            w.setdefault('crimes', []).append({'at': w['seconds'], 'kind': 'theft', 'by': thief, 'from': victim,
                                               'caught': False, 'odds_caught': odds})
            _record(w, thief, 'stole a day of food unseen', f'desperate-1: not caught (odds {odds / 100:g}%)', victim=victim)
            _notice(w, victim, 'missing', f'{w["households"][victim]["name"]} find food missing from their stores.')


def _morning(w):
    """Households short of food look for help: kin first, then friends; else they forage."""
    rule = 'help-seeking-1'
    for household, h in w['households'].items():
        h['forage_today'] = False
        h['desperate'] = False
        h.pop('hired_by', None)
        has_farmer = any(jobs()['jobs'][w['people'][p]['job']]['work'] == 'farm' for p in living(w, household))
        h['harvest_today'] = (not has_farmer and any(f['household'] == household and f['state'] == 'ripe'
                                                    for f in w['fields'].values()))
        if not h['auto'] or not living(w, household):
            continue
        days = food_days_x10(w, household)
        if days >= FORAGE_BELOW_X10:
            continue
        if days >= 10:
            # Short but not desperate: forage instead of the usual job; no asking yet.
            h['forage_today'] = True
            _record(w, living(w, household)[0], 'household forages today', f'{rule}: under {FORAGE_BELOW_X10 // 10} days of food')
            continue
        grown = [p for p in living(w, household) if w['people'][p]['age'] >= ADULT_AGE] or living(w, household)
        asker = max(grown, key=lambda p: w['people'][p]['traits']['sociability'])
        need = daily_need(w, household)
        others = [o for o in w['households'] if o != household and living(w, o)]

        def closeness(other):
            kin = any(related(w, a, b) for a in living(w, household) for b in living(w, other))
            best = max((w['affinity'][a].get(b, 0) for a in living(w, household) for b in living(w, other)), default=0)
            return (kin, best)
        helped = False
        for other in sorted(others, key=closeness, reverse=True):
            kin, best = closeness(other)
            if not kin and best < 20:
                continue
            adults = [p for p in living(w, other) if w['people'][p]['age'] >= ADULT_AGE] or living(w, other)
            giver = max(adults, key=lambda p: w['people'][p]['traits']['generosity'])
            g = w['people'][giver]
            willing = g['traits']['generosity'] + best // 2 + (30 if kin else 0)
            spare = food_days_x10(w, other) >= 50
            if spare and willing >= 60:
                remaining = need
                for material in materials.foods(w['stocks'][other]):
                    if remaining <= 0:
                        break
                    grams = min(w['stocks'][other][material], materials.grams_for_kcal(material, remaining))
                    _move(w, other, household, material, grams, f'{g["name"]} gives food to {w["people"][asker]["name"]}')
                    remaining -= materials.kcal(material, grams)
                for a in living(w, household):
                    w['affinity'][a][giver] = min(100, w['affinity'][a].get(giver, 0) + 10)
                _record(w, giver, 'gave a day of food', f'{rule}: asked by {w["people"][asker]["name"]}; '
                        f'{"kin" if kin else "friend"}; generosity {g["traits"]["generosity"]}; holds over 5 days of food',
                        to=household)
                helped = True
                break
            _record(w, giver, 'refused to give food',
                    f'{rule}: ' + ('holds under 5 days of food' if not spare else f'willingness {willing} under 60'), to=household)
            w['affinity'][asker][giver] = max(-100, w['affinity'][asker].get(giver, 0) - 3)
        if not helped:
            helped = _steward_care(w, household, asker, need)
        if not helped:
            helped = _work_for_food(w, household, need)
        if not helped:
            helped = _leave_for_work(w, household)
        if not helped:
            h['desperate'] = True
            h['forage_today'] = True
            _record(w, asker, 'household forages today', f'{rule}: under a day of food and no help found')


def _regrow(w):
    """Wild food renews daily toward each area's capacity (finite, never above it)."""
    for area, spec in w['areas'].items():
        account = 'area:' + area
        have = w['stocks'][account].get('forage', 0)
        grow = min(spec['regrow_g_per_day'], spec['capacity_g'] - have)
        if grow > 0:
            _produce(w, account, 'forage', grow)


def _day_end(w):
    """Health after a day of eating (adopted hunger and starvation steps, with warnings)."""
    s = materials.data()['starvation']
    weak_after = materials.data()['hunger']['weak_after_days']
    for person, p in w['people'].items():
        if not p['alive'] or p['player'] or person in w['away']:
            p['today_kcal'] = 0
            continue
        need = materials.daily_need(p['need'])
        status = materials.day_status(p['today_kcal'], need)
        p['yesterday'], p['today_kcal'] = status, 0
        if status == 'starving':
            p['days_starving'] += 1
            if p['health'] == 'ill':
                p['days_ill_starving'] += 1
        else:
            p['days_starving'] = 0
        if p['health'] == 'ill':
            p['recovery_days'] = p['recovery_days'] + 1 if status == 'fed' else 0
            if p['recovery_days'] >= s['recover_days_at_full']:
                p.update(health='well', days_ill_starving=0, recovery_days=0)
                _notice(w, person, 'recovered', f'{p["name"]} has recovered.')
            elif p['days_ill_starving'] >= s['death_after_days_ill_below_weak']:
                p.update(alive=False, health='dead')
                _notice(w, person, 'death', f'{p["name"]} has died of starvation.')
                _record(w, person, 'died', 'starvation rule: ill and starving for '
                        f'{s["death_after_days_ill_below_weak"]} days')
            elif p['days_ill_starving'] == s['death_after_days_ill_below_weak'] - s['warn_days_before_death']:
                _notice(w, person, 'death_warning', f'{p["name"]} could die within {s["warn_days_before_death"]} days without food.')
        elif p['days_starving'] >= s['ill_after_days_below_weak']:
            p.update(health='ill', recovery_days=0)
            _notice(w, person, 'ill', f'{p["name"]} has fallen ill from hunger and cannot work.')
        elif p['days_starving'] >= weak_after and p['health'] == 'well':
            p['health'] = 'weak'
            _notice(w, person, 'weak', f'{p["name"]} is weak from hunger and cannot do heavy work.')
        elif p['health'] == 'weak' and status in ('fed', 'underfed'):
            p['health'] = 'well'


def _hour(w):
    hour = (w['seconds'] // HOUR) % 24
    routine = jobs()['routine']
    if hour == 2:
        _night_theft(w)
    if hour == routine['sleep'][1]:
        _return_from_work(w)
        _regrow(w)
        _ripen(w)
        _morning(w)
    spec = materials.data()['trader']
    if (w['conditions']['trader'] and hour == spec['arrives_hour']
            and (w['seconds'] // DAY) % spec['every_days'] == spec['every_days'] - 1):
        _trader(w)
    for household, h in w['households'].items():
        if h['auto'] and hour in routine['meals']:
            _meal(w, household)
    for person, p in w['people'].items():
        if p['alive'] and not p['player'] and person not in w['away'] and w['households'][p['household']]['auto']:
            if _in_hours(hour, routine['sleep']):
                p['location'] = w['households'][p['household']]['home']
            else:
                _work(w, person, hour, routine)
    w['seconds'] += HOUR
    if w['seconds'] % DAY == 0:
        _day_end(w)


def advance(w, seconds):
    """Live `seconds` (whole hours) of every non-player character's life."""
    assert type(seconds) is int and seconds > 0 and seconds % HOUR == 0 and w['seconds'] % HOUR == 0
    for _ in range(seconds // HOUR):
        _hour(w)
    validate(w)
    return w


# ---------------------------------------------------------------- checks

def validate(w):
    assert w['schema'] == SCHEMA
    totals = {}
    for account, stock in w['stocks'].items():
        for material, q in stock.items():
            assert type(q) is int and q >= 0, (account, material)
            totals[material] = totals.get(material, 0) + q
    ledger = w['ledger']
    for material in set(totals) | set(ledger['opening']) | set(ledger['produced']) | set(ledger['consumed']):
        expected = ledger['opening'].get(material, 0) + ledger['produced'].get(material, 0) - ledger['consumed'].get(material, 0)
        assert totals.get(material, 0) == expected, f'{material} is not conserved'
    for household, h in w['households'].items():
        assert all(w['people'][p]['household'] == household for p in h['members'])
    for person, p in w['people'].items():
        assert p['health'] in ('well', 'weak', 'ill', 'dead') and (p['health'] == 'dead') == (not p['alive'])
        for other, relation in w['kin'][person].items():
            assert person in w['kin'][other]
        assert all(-100 <= v <= 100 for v in w['affinity'][person].values())
