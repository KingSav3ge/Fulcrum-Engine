"""Fulcrum people model: characters with families, friends, traits, jobs and routines.

Phase 2 of docs/engine/LIVING_WORLD_DESIGN.md. Every non-player character lives
hour by hour: sleeps, eats real grams of food at mealtimes, works their job for real
output, and, when their household runs short, asks kin and friends for help by a
published rule. Health follows the adopted hunger and starvation steps, with
warnings first. All stock is conserved; every decision is recorded with its reason.
The engine decides; nothing here is chosen by AI or by chance.
"""
import contextlib
import copy
import json
from functools import lru_cache
from pathlib import Path

import abilities
import animals
import community
import construction
import demography
import economy
import governance
import labour
import logs
import materials
import production
import cooking
import plots
import feasts

DATA = Path(__file__).resolve().parents[1] / 'data'
SCHEMA = 'fulcrum-people-1'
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
    plots.prepare_cast(cast)
    w = {'schema': SCHEMA, 'cast': cast['id'], 'seconds': 0, 'households': {}, 'stocks': {}, 'people': {},
         'decision_counts': {}, 'spoiled': {},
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
            if f.get('plot'):
                w['fields'][f'{hid}:field{n + 1}']['plot'] = True  # a home-plot garden bed (plots-1)
    w['stocks']['trader'] = {}
    w['stocks']['commons-store'] = {}  # the tithe store the steward keeps (relief-1)
    w['credit'] = {}                   # household -> {'owed' (coins), 'visits_unpaid', 'bad'}
    w['currency'] = cast.get('currency', 'medieval_english')
    w['away'] = {}                     # person -> return time (left to seek work)
    w['visits'] = 0
    w['trader_scale'] = cast.get('trader_scale', 1)
    w['layout'] = copy.deepcopy(cast.get('layout', {'tier': None, 'buildings': {}, 'roads': {}}))
    for b in w['layout']['buildings'].values():
        if b.get('condition', 100) <= 100:
            b['condition'] = b.get('condition', 100) * 100  # hundredths of a percent
    w['production'], w['forge'], w['tool_wear'], w['tool_demand'] = {}, {}, {}, {}
    w['projects'], w['repair_jobs'], w['care_today'], w['produced_animal'] = {}, [], {}, {}
    for hid, h in cast['households'].items():
        if 'wealth_class' in h:
            w['households'][hid]['wealth_class'] = h['wealth_class']
    animals.build(w, cast)
    governance.build(w)
    labour.build(w, cast)
    economy.validate_rules(w)
    plots.build(w, cast)
    logs.build(w)
    community.build(w)
    for hid, seeds in cast.get('seed_stock', {}).items():
        w['stocks']['seed:' + hid] = dict(seeds)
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
    cooking.build(w)
    feasts.build(w)
    for stock in w['stocks'].values():
        for material, q in stock.items():
            w['ledger']['opening'][material] = w['ledger']['opening'].get(material, 0) + q
    abilities.equip_all(w)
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


def _record(w, who, decision, reason, *, kind=None, **details):
    """Record a decision with its reason. `kind` is an explicit short label for counts and summaries (never
    taken from the wording, which once filed records under words like "the" and "was"). Every call in the engine
    passes one; a call without it falls back to the first word, and test_economy checks that none is missing."""
    record = {'at': w['seconds'], 'person': who, 'decision': decision, 'reason': reason, **details}
    if kind:
        record['kind'] = kind
    w['decisions'].append(record)
    kind = logs.decision_kind(record)
    w['decision_counts'][kind] = w['decision_counts'].get(kind, 0) + 1


def _notice(w, about, kind, text):
    w['notices'].append({'at': w['seconds'], 'about': about, 'kind': kind, 'text': text})


def _move(w, source, target, material, quantity, why):
    assert quantity > 0 and w['stocks'][source].get(material, 0) >= quantity
    w['stocks'][source][material] -= quantity
    w['stocks'][target][material] = w['stocks'][target].get(material, 0) + quantity
    if material == 'money' and 'trader' in (source, target):
        _trade_flow(w, 'to_village' if source == 'trader' else 'from_village', quantity)
    w['transfers'].append({'at': w['seconds'], 'from': source, 'to': target, 'material': material,
                           'quantity': quantity, 'why': why})


def _trade_flow(w, way, coins):
    """Running totals of coin paid by the trader to the settlement and by the settlement to the trader."""
    flows = w.setdefault('trade_flows', {'to_village': 0, 'from_village': 0})
    flows[way] += coins


def _produce(w, target, material, quantity):
    w['stocks'][target][material] = w['stocks'][target].get(material, 0) + quantity
    w['ledger']['produced'][material] = w['ledger']['produced'].get(material, 0) + quantity


def _consume(w, source, material, quantity):
    if quantity == 0:
        return
    assert w['stocks'][source].get(material, 0) >= quantity
    w['stocks'][source][material] -= quantity
    w['ledger']['consumed'][material] = w['ledger']['consumed'].get(material, 0) + quantity


def land_take(w, material, grams, whole=False):
    """What the land lets a gatherer take. Without a region (every profile before region-settle-1) the land
    is unlimited, as before. In a region, only what is left within reach today can be taken, and what is
    taken is recorded so the region's own stocks are drawn down (region_settlement.py). With whole=True it
    is all or nothing."""
    land = w.get('land')
    if not land or material not in land['left']:
        return grams
    got = min(grams, land['left'][material])
    if whole and got < grams:
        got = 0
    if got < grams:
        land['short'][material] = land['short'].get(material, 0) + 1
    land['left'][material] -= got
    land['taken'][material] = land['taken'].get(material, 0) + got
    return got


def living(w, household):
    if household not in w['households']:
        return []  # an account that is not a household (the settlement farm's commons store)
    return [p for p in w['households'][household]['members'] if w['people'][p]['alive']]


def daily_need(w, household):
    if household not in w['households']:
        return 0
    eaters = labour.diners(w, household) if w.get('labour') else living(w, household)
    return sum(materials.daily_need(w['people'][p]['need']) for p in eaters)


def food_kcal(w, account):
    return sum(materials.kcal(m, q) for m, q in w['stocks'][account].items()
               if q and 'food' in materials.data()['materials'][m])


def food_days_x10(w, household):
    """Days of food a household holds, in tenths of a day."""
    need = daily_need(w, household)
    if not need:  # nobody eats here: no one left, or (labour-1) everyone is in service and eats at the employer's table
        return 10 ** 6 if living(w, household) else 0
    return 10 * food_kcal(w, household) // need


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
    # Everyone in the settlement comes home to eat; a herder out from 06:00 to 18:00 still takes both meals.
    present = labour.diners(w, household) if labour.profile(w) else [p for p in living(w, household) if p not in w['away']]
    for p in present:
        w['people'][p]['location'] = home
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
    hour = (w['seconds'] // HOUR) % 24
    value_percent, cook = cooking.plan(w, household, present, hour)
    meal = materials.serve_meal_in_order(feasts.meal_stock(w, household), needs, groups, value_percent=value_percent)
    for material, grams in meal['consumed'].items():
        _consume(w, household, material, grams)
        groups = w['households'][household].setdefault('groups_today', [])
        if materials.food_group(material) not in groups:
            groups.append(materials.food_group(material))
    if value_percent is not None:  # a cooking profile is in force
        cooking.cook(w, household, meal['consumed'], cook, hour)
    for person, got in zip(present, meal['received_kcal']):
        w['people'][person]['today_kcal'] += got


def _work(w, person, hour, routine, summary=False):
    p = w['people'][person]
    job = jobs()['jobs'][p['job']]
    home = w['households'][p['household']]['home']
    if not summary and p.get('cooking_at') == w['seconds']:
        p['location'] = home  # cooking the household's meal this hour
        return
    if cooking.fuel_hour(w, person, hour):
        return
    if cooking.water_hour(w, person, hour):
        return
    if community.hour(w, person, hour):
        return
    if plots.chore_hour(w, person, hour):
        return
    foraging_day = w['households'][p['household']].get('forage_today') and p['need'] in ('adult', 'adult_heavy')
    working = (_in_hours(hour, job['hours']) or (foraging_day and _in_hours(hour, [7, 13]))) and p['health'] in ('well',)
    if not working:
        p['location'] = home
        return
    if p.get('repairing', 0) > 0 and _in_hours(hour, [8, 17]):
        p['repairing'] = max(0, p['repairing'] - HOUR)
        p['location'] = home
        return
    if plots.farm_hour(w, person, hour):
        return
    if labour.profile(w) and labour.work_hour(w, person, hour):
        return
    hired = w['households'][p['household']].get('hired_by')
    if hired and hired[0] == person and _in_hours(hour, [8, 16]) and p['health'] == 'well':
        employer = hired[1]
        p['location'] = 'fields'
        if _farm(w, person, HOUR, household=employer):
            return
        etype = next((jobs()['jobs'][w['people'][e]['job']]['work'] for e in living(w, employer)
                      if jobs()['jobs'][w['people'][e]['job']]['work'] in materials.data()['gathering']), 'forage')
        spec = materials.data()['gathering'][etype]
        if all(w['stocks'][employer].get(tool, 0) >= 1 for tool in spec['tools']):
            if etype == 'forage':
                grams = min(abilities.effective(w, person, 'work', 'forage', materials.gather_yield('forage', HOUR)),
                            w['stocks']['area:woods'].get('forage', 0))
                if grams:
                    _move(w, 'area:woods', employer, 'forage', grams, f'{p["name"]} forages for an employer')
            else:
                grams = land_take(w, spec['output'], abilities.effective(w, person, 'work', etype, materials.gather_yield(etype, HOUR)))
                if grams:
                    _produce(w, employer, spec['output'], grams)
        return
    work = 'forage' if foraging_day else job['work']
    if not foraging_day and _special_work(w, person, hour, job):
        return
    if work in ('herder', 'handyman', 'healer', 'teacher', 'constable'):
        work = 'forage'  # nothing to do in the role this hour: gather food instead
    if w['households'][p['household']].get('harvest_today') and p['need'] in ('adult', 'adult_heavy'):
        work = 'farm'
    if work == 'farm':
        if _farm(w, person, HOUR * (75 if p['yesterday'] in ('hungry', 'starving') else 100) // 100):
            return
        if animals.make_hay_hour(w, person):
            return
        work = 'forage'
    if work == 'craft':
        if production.craft_hour(w, person):
            production.wear(w, p['household'], job.get('tools', []), HOUR)
            return
        work = 'forage'
    if work is None:
        p['location'] = job['workplace'] if job['workplace'] != 'home' else home
        return
    if (work != 'forage' and work in materials.data()['gathering']
            and _felled_enough(w, p['household'], materials.data()['gathering'][work]['output'])):
        work = 'forage'  # need-based felling: enough cut for the household and the buyer
    if labour.profile(w) and work == 'forage' and job['work'] != 'forage' and not foraging_day:
        labour.note_idle(w, person)  # their own trade had nothing for them this hour
    spec = materials.data()['gathering'][work]
    if any(w['stocks'][p['household']].get(tool, 0) < 1 for tool in spec['tools']):
        if labour.profile(w):
            labour.note_idle(w, person)
        p['location'] = home
        return
    area = 'woods' if foraging_day else job['workplace']
    p['location'] = area
    pace = 75 if p['yesterday'] in ('hungry', 'starving') else 100
    grams = abilities.effective(w, person, 'work', work, materials.gather_yield(work, HOUR * pace // 100))
    if work == 'forage':
        grams = min(grams, w['stocks'].get('area:' + area, {}).get('forage', 0))
        if grams:
            _move(w, 'area:' + area, p['household'], 'forage', grams, f'{p["name"]} forages')
    elif grams:
        grams = land_take(w, spec['output'], grams)
        if grams:
            _produce(w, p['household'], spec['output'], grams)
    production.wear(w, p['household'], spec['tools'], HOUR)


def _special_work(w, person, hour, job):
    """Herding, paid repairs, building work, and the community's own offices."""
    p = w['people'][person]
    household = p['household']
    if not _in_hours(hour, job['hours'] or [8, 16]) or p['health'] != 'well':
        return False
    if job['work'] == 'herder':
        return animals.herder_hour(w, person)
    if job['work'] == 'handyman':
        if production.handyman_hour(w, person):
            return True
        for key in construction.open_projects(w, owner='community'):
            if construction.work_hour(w, person, key):
                pay = min(production.wage(w, 'skilled', HOUR), w['stocks']['treasury'].get('money', 0))
                if pay:
                    _pay(w, 'treasury', household, pay, 'paid for building work')
                return True
        return False
    if job['work'] in ('healer', 'teacher', 'constable'):
        p['location'] = job['workplace']
        return True
    # A household building its own home works on it before its usual job, while it has food.
    mine = construction.open_projects(w, owner=household)
    if mine and food_days_x10(w, household) >= 30 and p['need'] in ('adult', 'adult_heavy'):
        return construction.work_hour(w, person, mine[0])
    # Neighbours give a day a week to families the council asked them to help.
    if (p['need'] in ('adult', 'adult_heavy') and (w['seconds'] // DAY) % 7 == sum(map(ord, person)) % 7
            and p['traits']['generosity'] >= 50):
        for h, v in w['households'].items():
            if v.get('community_help') and h != household:
                theirs = construction.open_projects(w, owner=h)
                if theirs and construction.work_hour(w, person, theirs[0]):
                    return True
    return False


def _ripen(w):
    for f in w['fields'].values():
        if f['state'] == 'growing' and w['seconds'] >= f['sown_at'] + f['grow_seconds']:
            f['state'] = 'ripe'


def fields_of(w, household):
    """The keys of a household's fields, in the order of w['fields'] (fields are only ever added, never moved
    between households, so the index is rebuilt only when one is added; it is dropped at each validate)."""
    cache = w.get('_fields_by')
    if cache is None or cache[0] != len(w['fields']):
        index = {}
        for k, f in w['fields'].items():
            index.setdefault(f['household'], []).append(k)
        cache = w['_fields_by'] = (len(w['fields']), index)
    return cache[1].get(household, [])


def _farm(w, person, seconds, household=None, plot_only=False, only=None):
    """An hour of field work: harvest ripe crops first, then tend, then sow. False if there is none.
    only: 'harvest', 'tend' or 'sow' limits the hour to that job (a player's everyday verb, everyday.py)."""
    p = w['people'][person]
    household = household or p['household']
    mine = fields_of(w, household)
    if plot_only:
        mine = [k for k in mine if w['fields'][k].get('plot')]
    if not any(w['fields'][k]['state'] != 'growing' or w['fields'][k]['tended'] < w['fields'][k]['tend_needed'] for k in mine):
        return False
    ripe = [k for k in mine if w['fields'][k]['state'] == 'ripe']
    tend = [k for k in mine if w['fields'][k]['state'] == 'growing' and w['fields'][k]['tended'] < w['fields'][k]['tend_needed']]
    empty = [k for k in mine if w['fields'][k]['state'] == 'empty']
    if only is not None:
        assert only in ('harvest', 'tend', 'sow'), only
        ripe, tend, empty = (ripe if only == 'harvest' else []), (tend if only == 'tend' else []), (empty if only == 'sow' else [])
        if not (ripe or tend or empty):
            return False
    seconds = abilities.effective(w, person, 'work', 'farm', seconds, seconds)
    p['location'] = 'fields'
    if ripe:
        f = w['fields'][ripe[0]]
        f['harvest_worked'] += seconds
        if f['harvest_worked'] >= f['harvest_needed']:
            plan = materials.crop_plan(f['crop'], f['area_m2'])
            care = max(25, min(100, f['tended'] * 100 // f['tend_needed']))
            crop = plan['harvest_g'] * care // 100 * w['conditions']['harvest_percent'] // 100
            _produce(w, household, plan['food'], crop)
            straw = w.get('straw_thatch')
            if straw and f['crop'] in straw['crops'] and crop:
                _produce(w, household, 'thatch', crop * straw['g_per_kg_grain'] // 1000)
                _record(w, person, f'kept the straw as thatch', f'straw rule (user, 2 December 2026): '
                        f'{straw["g_per_kg_grain"]} g of straw per kg of grain', field=ripe[0], kind='straw_kept')
            tithe = crop * w['governance']['tithe_percent'] // 100
            if tithe and household != 'commons-store':
                _move(w, household, 'commons-store', plan['food'], tithe, 'harvest tithe to the commons store')
            production.set_aside_seed(w, household, ripe[0], plan, person)
            production.wear(w, household, ['sickle'], seconds)
            f.update(state='empty', harvest_worked=0, tended=0, sow_worked=0)
            _record(w, person, f'harvested {materials.display(plan["food"], crop)} of {f["crop"]}',
                    f'field rule: ripe after {f["grow_seconds"] // DAY} days; tended {care}%', field=ripe[0], kind='harvested')
        return True
    if tend:
        f = w['fields'][tend[0]]
        f['tended'] = min(f['tend_needed'], f['tended'] + seconds)
        production.wear(w, household, ['spade'], seconds)
        return True
    for key in empty:
        f = w['fields'][key]
        plan = materials.crop_plan(f['crop'], f['area_m2'])
        if f['sow_worked'] == 0 and not f.get('seed_ready'):
            if not production.take_seed(w, household, plan, person):
                continue
            f['seed_ready'] = True
        f['sow_worked'] += seconds
        production.wear(w, household, ['spade'], seconds)
        if f['sow_worked'] >= f['sow_needed']:
            f.update(state='growing', sown_at=w['seconds'], tended=0, sow_worked=0, seed_ready=False)
            _record(w, person, f'sowed {materials.display(plan["seed"], plan["seed_g"])} of {f["crop"]}',
                    'seed-1: seed from the seed store, spare crop, or bought', field=key, kind='sowed')
        return True
    return False


def _price(w, material, quantity):
    import money
    return money.price(material, quantity, w['currency'])


def _pay(w, payer, payee, coins, why):
    if coins > 0:
        _move(w, payer, payee, 'money', coins, why)


def _buy_food(w, household, seller, want_kcal, *, prefer_groups=None, why='bought food'):
    """Buy food from a seller's stock with money, up to `want_kcal`. Returns kcal bought."""
    bought = 0
    offers = materials.foods(w['stocks'][seller])
    if economy.thrifty(w):  # trade-1: the most energy for the money first
        offers = economy.coins_per_kcal_order(w, offers)
    if prefer_groups:
        offers.sort(key=lambda m: materials.food_group(m) not in prefer_groups)
    for material in offers:
        if bought >= want_kcal:
            break
        grams = min(w['stocks'][seller][material], materials.grams_for_kcal(material, want_kcal - bought))
        afford = w['stocks'][household].get('money', 0)
        pct = w.get('carrier_sells_percent', {}).get(material, 100) if seller == 'trader' else 100  # carrier-3
        cost = _price(w, material, grams) * pct // 100
        if cost > afford:
            import money
            grams = min(grams, money.quantity_for(material, afford * 100 // pct, w['currency']))
            cost = _price(w, material, grams) * pct // 100
        if grams <= 0 or cost > afford:
            continue
        _move(w, seller, household, material, grams, why)
        _pay(w, household, seller, cost, why)
        bought += materials.kcal(material, grams)
    return bought


def _wood_price_percent(w, material, percent):
    """Moving prices (user, 2 December 2026; region-settle-2): the usual price for the first tonnes a settlement
    sells in 30 days, then less for each further tonne. Unchanged without the rule."""
    rule = w.get('wood_trade')
    if not rule or material not in rule['materials']:
        return percent
    day = w['seconds'] // DAY
    if day - rule['since_day'] >= 30:
        rule['sold'], rule['since_day'] = {}, day
    usual = rule['usual_g_per_month'] * w.get('trader_scale', 1)
    extra_t = max(0, rule['sold'].get(material, 0) - usual) // 1_000_000
    return percent * max(rule['floor_percent'], 100 - rule['price_drop_percent_per_t'] * extra_t) // 100


def _wood_sold(w, material, grams):
    rule = w.get('wood_trade')
    if rule and material in rule['materials']:
        rule['sold'][material] = rule['sold'].get(material, 0) + grams


def _felled_enough(w, household, material):
    """Need-based felling (user, 2 December 2026; region-settle-2): the household already holds what it keeps
    plus one visit's order from the buyer."""
    rule = w.get('wood_trade')
    if not rule or not rule.get('fell_to_need') or material not in rule['materials']:
        return False
    t = materials.data()['trader']
    return w['stocks'][household].get(material, 0) >= t['keep_g'].get(material, 0) + t['buys_up_to_g'].get(material, 0)


def _trader(w):
    """The travelling trader buys surplus goods and sells food, for money, at the published prices."""
    spec = materials.data()['trader']
    scale = w.get('trader_scale', 1)  # a larger settlement draws a proportionally larger market
    incoming = w.pop('carrier_in', None)  # carrier-1 (R4, provisional): a region's carrier brings what it holds
    if incoming is not None:
        for material, q in sorted(incoming.items()):
            if q:
                _produce(w, 'trader', material, q)
    else:
        for food, grams in spec['brings_g'].items():
            _produce(w, 'trader', food, grams * scale)
        _produce(w, 'trader', 'money', spec['purse_coins'] * scale)
        for item, n in spec.get('brings_items', {}).items():
            _produce(w, 'trader', item, n * scale)
        for seed, grams in spec.get('brings_seed_g', {}).items():
            _produce(w, 'trader', seed, grams * scale)
    for food, grams in feasts.trader_brings(w).items():
        _produce(w, 'trader', food, grams * scale)  # feasts profiles only
    feasts.at_trader(w)
    # Finite demand each visit; trade-1 adds worked and animal goods (and optionally grain).
    keep, wants = economy.trader_terms(w, spec['keep_g'], spec['buys_up_to_g'], scale)
    grain = economy.grain_terms(w, scale)
    if grain:
        wants.update(grain[1])
    for material, room in w.get('carrier_buys_up_to', {}).items():  # carrier-4 (proposed): the cart is full
        if material in wants:
            wants[material] = min(wants[material], room)
    for household in sorted((h for h in w['households'] if w['households'][h]['auto'] and living(w, h)),
                            key=lambda h: food_days_x10(w, h)):
        head = living(w, household)[0]
        earned = 0
        offers = [(m, w['stocks'][household].get(m, 0) - k) for m, k in keep.items()]
        if grain:  # trade-1 option: grain beyond `keep_days` of the household's own food
            spare = food_kcal(w, household) - grain[0] * daily_need(w, household)
            for m in sorted(grain[1]):
                if spare <= 0:
                    break
                g = min(w['stocks'][household].get(m, 0), materials.grams_for_kcal(m, spare))
                if g > 0:
                    offers.append((m, g))
                    spare -= materials.kcal(m, g)
        for material, spare in offers:
            surplus = min(spare, wants.get(material, 0))
            if surplus <= 0:
                continue
            percent = spec['buys_at_percent'] if material in spec['keep_g'] else economy.buys_at_percent(w, spec['buys_at_percent'])
            percent = _wood_price_percent(w, material, percent)
            percent = min(percent, w.get('carrier_pays_percent', {}).get(material, percent))  # carrier-2
            pay = _price(w, material, surplus) * percent // 100
            pay = min(pay, w['stocks']['trader'].get('money', 0))
            if pay <= 0:
                continue
            _move(w, household, 'trader', material, surplus, 'sold to the trader')
            _pay(w, 'trader', household, pay, 'sold to the trader')
            _wood_sold(w, material, surplus)
            wants[material] -= surplus
            earned += pay
        _repay_credit(w, household)
        _buy_tools_and_seed(w, household)
        if food_days_x10(w, household) < 200 and w['stocks'][household].get('money', 0) > 0:
            want = 30 * daily_need(w, household) - food_kcal(w, household)
            got = _buy_food(w, household, 'trader', want, why='bought from the trader')
            if got:
                _record(w, head, 'bought food from the trader', f'trade rule: under 20 days of food; '
                        f'{got} kcal for money at published prices', kind='bought')
        if earned:
            _record(w, head, f'sold goods to the trader for {_display_money(w, earned)}',
                    'trade rule: surplus above what the household keeps, at 80% of the published price', kind='sold')
        _credit(w, household)
    for account in plots.market_accounts(w):  # after the households: the settlement farm sells its surplus (plots-1)
        for material in spec['keep_g']:
            surplus = min(w['stocks'][account].get(material, 0), wants.get(material, 0))
            percent = _wood_price_percent(w, material, spec['buys_at_percent'])
            percent = min(percent, w.get('carrier_pays_percent', {}).get(material, percent))  # carrier-2
            pay = min(_price(w, material, surplus) * percent // 100, w['stocks']['trader'].get('money', 0)) if surplus > 0 else 0
            if pay > 0:
                _move(w, account, 'trader', material, surplus, 'sold to the trader')
                _pay(w, 'trader', account, pay, 'sold to the trader')
                _wood_sold(w, material, surplus)
                wants[material] -= surplus
    for household, debt in w['credit'].items():
        if debt['owed'] and not debt['bad']:
            debt['visits_unpaid'] += 1
            if debt['visits_unpaid'] >= 8:
                debt['bad'] = True
                _record(w, living(w, household)[0] if living(w, household) else household, 'defaulted on credit',
                        'credit-1: unpaid after 8 visits; the trader refuses further dealings and tells the steward', kind='defaulted')
                _notice(w, household, 'bad_debt', f'{w["households"][household]["name"]} have defaulted on their debt to the trader.')
    community.buy_from_trader(w)
    out = {}
    for material, q in list(w['stocks']['trader'].items()):
        if q:
            _consume(w, 'trader', material, q)  # the trader leaves with goods, money and unsold food
            out[material] = q
    if incoming is not None:
        w['carrier_out'] = out


def _buy_tools_and_seed(w, household):
    """At the trader's visit: buy a missing work tool, and seed for fields that have none."""
    def buy(material, qty, why):
        have = w['stocks']['trader'].get(material, 0)
        take = min(qty, have)
        if take <= 0:
            return 0
        cost = _price(w, material, take)
        if cost > w['stocks'][household].get('money', 0):
            return 0
        _move(w, 'trader', household, material, take, why)
        _pay(w, household, 'trader', cost, why)
        return take
    for p in living(w, household):
        for tool in jobs()['jobs'][w['people'][p]['job']].get('tools', []):
            if w['stocks'][household].get(tool, 0) < 1 and buy(tool, 1, f'bought a {tool} from the trader'):
                w['tool_demand'][tool] = max(0, w['tool_demand'].get(tool, 0) - 1)
    account = production.seed_account(w, household)
    for f in w['fields'].values():
        if f['household'] == household and f['state'] == 'empty':
            plan = materials.crop_plan(f['crop'], f['area_m2'])
            short = plan['seed_g'] - w['stocks'][account].get(plan['seed'], 0)
            if short > 0:
                got = buy(plan['seed'], short, 'bought seed from the trader')
                if got:
                    _move(w, household, account, plan['seed'], got, 'seed put by for sowing')


def _display_money(w, coins):
    import money
    return money.display(coins, w['currency'])


def _repay_credit(w, household):
    debt = w['credit'].get(household)
    if not debt or not debt['owed'] or debt['bad']:
        return
    pay = min(debt['owed'], w['stocks'][household].get('money', 0))
    if pay:
        _pay(w, household, 'trader', pay, 'repaid credit')
        debt['owed'] -= pay
        _record(w, living(w, household)[0], f'repaid {_display_money(w, pay)} of credit', 'credit-1: repaid in money', kind='repaid')
    if not debt['owed']:
        debt['visits_unpaid'] = 0


def _credit(w, household):
    """Rule credit-1: a household with under 3 days of food and no money may take 7 days of food on credit."""
    debt = w['credit'].setdefault(household, {'owed': 0, 'visits_unpaid': 0, 'bad': False})
    if (debt['bad'] or debt['owed'] or food_days_x10(w, household) >= 30 or not living(w, household)
            or w['stocks'][household].get('money', 0) > 0):
        return
    want = 7 * daily_need(w, household)
    owed = 0
    for material in materials.foods(w['stocks']['trader']):
        if want <= 0:
            break
        grams = min(w['stocks']['trader'][material], materials.grams_for_kcal(material, want))
        _move(w, 'trader', household, material, grams, 'taken on credit from the trader')
        owed += _price(w, material, grams)
        want -= materials.kcal(material, grams)
    if owed:
        debt.update(owed=owed, visits_unpaid=0)
        _record(w, living(w, household)[0], f'took food worth {_display_money(w, owed)} on credit',
                'credit-1: under 3 days of food and no money; repay at later visits', kind='took_credit')


def barter_quantity(give, give_qty, get):
    """How much of `get` equals the value of `give_qty` of `give` (equal value, never equal quantity)."""
    import money
    worth = money.value_g(give, give_qty)
    per_kg = materials.data()['value_in_barley']['per_kg'][get]
    return worth * 1000 // per_kg


def _barter_at_market(w, household, stall, offered, want_kcal, prefer):
    """Swap surplus goods or plentiful food for market food of equal value. Returns kcal received."""
    import money
    spec = materials.data()
    keep = spec['trader']['keep_g']
    goods = {m: w['stocks'][household].get(m, 0) - keep.get(m, 0) for m in spec['barter']['tradeable']}
    held = {}
    for m in materials.foods(w['stocks'][household]):
        held.setdefault(materials.food_group(m), []).append(m)
    for group, items in held.items():  # food of a group the household has plenty of can be swapped
        for m in items:
            if w['stocks'][household][m] > materials.grams_for_kcal(m, 15 * daily_need(w, household)):
                goods[m] = w['stocks'][household][m] - materials.grams_for_kcal(m, 15 * daily_need(w, household))
    got = 0
    wanted = sorted(offered, key=lambda m: materials.food_group(m) not in prefer)
    for get in wanted:
        if got >= want_kcal:
            break
        for give, spare in goods.items():
            if spare <= 0 or give == get or got >= want_kcal or w['stocks'][stall].get(get, 0) <= 0:
                continue
            take = min(w['stocks'][stall][get], materials.grams_for_kcal(get, want_kcal - got),
                       barter_quantity(give, spare, get))
            if take <= 0:
                continue
            per_kg_give = spec['value_in_barley']['per_kg'][give]
            if per_kg_give <= 0:
                continue
            for row in offered[get]:
                if take <= 0 or goods[give] <= 0:
                    break
                part = min(take, row[1])
                if part <= 0:
                    continue
                # Equal value: the goods given cover the food's value, rounded up so the seller is never short.
                part_give = -(-money.value_g(get, part) * 1000 // per_kg_give)
                if part_give > goods[give]:
                    part = barter_quantity(give, goods[give], get)
                    part_give = goods[give]
                if part <= 0 or part_give <= 0:
                    continue
                _move(w, stall, household, get, part, 'bartered at market')
                _move(w, household, row[0], give, part_give, 'bartered at market')
                row[1] -= part
                take -= part
                goods[give] -= part_give
                got += materials.kcal(get, part)
    if got:
        _record(w, living(w, household)[0], 'bartered goods for food at market',
                'barter rule: goods exchanged for food of equal value at published prices', kind='bartered')
    return got


def _market(w):
    """Weekly market: households sell food beyond 40 days and buy what they lack, for money."""
    sellers = [h for h in w['households'] if living(w, h) and food_days_x10(w, h) > 400]
    buyers = sorted((h for h in w['households'] if living(w, h) and food_days_x10(w, h) <= 400),
                    key=lambda h: food_days_x10(w, h))
    if not sellers:
        return
    stall = 'market'
    w['stocks'].setdefault(stall, {})
    offered = {}
    # The commons store sells what is beyond 60 days of the settlement's need; takings go to the treasury.
    settlement_need = sum(daily_need(w, h) for h in w['households'] if living(w, h))
    surplus = food_kcal(w, 'commons-store') - 60 * settlement_need
    for material in materials.foods(w['stocks']['commons-store']):
        if surplus <= 0:
            break
        grams = min(w['stocks']['commons-store'][material], materials.grams_for_kcal(material, surplus))
        _move(w, 'commons-store', stall, material, grams, 'commons surplus brought to market')
        offered.setdefault(material, []).append(['commons-store', grams])
        surplus -= materials.kcal(material, grams)
    for account in plots.market_accounts(w):  # the settlement farm sells its produce for the treasury (plots-1)
        for material in sorted(materials.foods(w['stocks'][account])):
            grams = w['stocks'][account][material]
            _move(w, account, stall, material, grams, 'settlement farm produce brought to market')
            offered.setdefault(material, []).append([account, grams])
    for s in sellers:
        surplus = food_kcal(w, s) - 40 * daily_need(w, s)
        stock = feasts.meal_stock(w, s)  # feasts profiles: the baker's held ingredients stay in the bakehouse
        for material in sorted(materials.foods(stock), key=lambda m: -stock[m]):
            if surplus <= 0:
                break
            grams = min(stock[material], materials.grams_for_kcal(material, surplus))
            if grams <= 0:
                continue
            _move(w, s, stall, material, grams, 'brought to market')
            offered.setdefault(material, []).append([s, grams])
            surplus -= materials.kcal(material, grams)
    for b in buyers:
        held = {materials.food_group(m) for m in materials.foods(w['stocks'][b])}
        need = daily_need(w, b)
        short = max(0, 30 * need - food_kcal(w, b)) if food_days_x10(w, b) < 200 else 0
        variety = 7 * need if len(held) < materials.data()['diet']['prefer_groups_per_day'] else 0
        want = short + variety
        if want <= 0:
            continue
        before = dict(w['stocks'][b])
        prefer = {materials.food_group(m) for m in offered} - held
        if economy.thrifty(w) and w['stocks'][b].get('money', 0):
            # trade-1: the week of variety by food group, then the shortfall as cheaply as possible.
            got = _buy_food(w, b, stall, variety, prefer_groups=prefer, why='bought at market') if variety else 0
            if short:
                got += _buy_food(w, b, stall, short, why='bought at market')
        else:
            got = _buy_food(w, b, stall, want, prefer_groups=prefer, why='bought at market') if w['stocks'][b].get('money', 0) else 0
        # Pay each seller for what was bought from their goods, in the order they brought them. This runs
        # even when the food bought rounds to 0 kcal (a gram of milk), so the stall's account stays exact.
        for material, rows in offered.items():
            taken = w['stocks'][b].get(material, 0) - before.get(material, 0)
            for row in rows:
                if taken <= 0:
                    break
                part = min(taken, row[1])
                row[1] -= part
                taken -= part
                takings = min(_price(w, material, part), w['stocks'][stall].get('money', 0))
                toll = governance.toll(w, takings)
                _pay(w, stall, 'treasury', toll, 'market toll')
                _pay(w, stall, 'treasury' if row[0] == 'commons-store' or row[0] in plots.market_accounts(w) else row[0],
                     takings - toll, 'sold at market')
        if got:
            _record(w, living(w, b)[0], 'bought food at market',
                    'market rule: ' + ('short of food' if short else 'wants more than one kind of food'), kind='bought')
        if got < want:
            # The rest by barter: goods for food of equal value.
            for material in offered:
                offered[material] = [r for r in offered[material]]
            got += _barter_at_market(w, b, stall, offered, want - got, prefer)
    for material, rows in offered.items():  # unsold food goes home
        for seller, grams in rows:
            if grams:
                _move(w, stall, seller, material, grams, 'unsold, taken home')
    w['stocks'][stall] = {m: q for m, q in w['stocks'][stall].items() if q} or {}
    left = w['stocks'][stall].get('money', 0)
    if left:  # rounding remainders return to the last seller
        _pay(w, stall, sellers[-1], left, 'market rounding')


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
                to=household, kind='relief_refused')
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
            'a day of food from the tithed commons store', to=household, kind='gave_relief')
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
                    f'generosity {w["people"][head]["traits"]["generosity"]}', worker=worker, to=household, kind='hired_for_food')
            return True
        _record(w, head, 'turned away a worker', 'desperate-1: generosity under 40', worker=worker, to=household, kind='turned_away')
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
            'will return in 14 days', kind='left_for_work')
    return True


def _return_from_work(w):
    for person, back in list(w['away'].items()):
        if w['seconds'] >= back:
            del w['away'][person]
            p = w['people'][person]
            p['location'] = w['households'][p['household']]['home']
            wages = _price(w, 'barley', materials.grams_for_kcal('barley', 10 * daily_need(w, p['household'])))
            _produce(w, p['household'], 'money', wages)
            _record(w, person, f'came back from the market town with {_display_money(w, wages)} in wages',
                    'desperate-1: 14 days of work in town', kind='returned_from_work')


def _night_theft(w):
    """Rule desperate-1 (steal): desperate, careless and ungenerous adults may steal a day of food at night."""
    import chance
    for household, h in w['households'].items():
        if not h.get('desperate'):
            continue
        honest = abilities.data()['trait_rules']['theft_honesty_below']
        thieves = [p for p in _able(w, household) if w['people'][p]['traits']['caution'] < 35
                   and w['people'][p]['traits']['generosity'] < 50 and w['people'][p]['traits']['honesty'] < honest]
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
        # Abilities-1: the thief's stealth lowers the odds; the sharpest-eyed watcher's perception raises them.
        sharp = max(w['people'][p]['stats']['perception'] for p in watchers)
        odds = chance.clamp_odds(1500 + 600 * len(watchers) + 40 * care - 30 * w['people'][thief]['traits']['caution']
                                 - 15 * w['people'][thief]['skills'].get('stealth', 0) + 15 * (sharp - 50))
        abilities.practice(w, thief, 'stealth', HOUR)
        caught = chance.succeeds(odds, chance.draw(w['cast'], f'theft:{w["seconds"]}:{thief}', 'caught'))
        need = daily_need(w, household)
        if caught:
            for p in watchers:
                w['affinity'][p][thief] = max(-100, w['affinity'][p].get(thief, 0) - 40)
            w.setdefault('crimes', []).append({'at': w['seconds'], 'kind': 'theft', 'by': thief, 'from': victim,
                                               'caught': True, 'odds_caught': odds})
            fine = min(production.wage(w, 'labourer', 5 * 8 * HOUR), w['stocks'][household].get('money', 0))
            if fine:
                _pay(w, household, 'treasury', fine, 'fined for theft')
            _record(w, thief, 'was caught stealing food', f'desperate-1: caught at odds {odds / 100:g}%; '
                    f'fined {_display_money(w, fine)}', victim=victim, kind='caught_stealing')
            _notice(w, thief, 'crime', f'{w["people"][thief]["name"]} was caught stealing food from '
                    f'{w["households"][victim]["name"]}.')
        else:
            _give_food(w, victim, household, need, f'{w["people"][thief]["name"]} steals food at night')
            w.setdefault('crimes', []).append({'at': w['seconds'], 'kind': 'theft', 'by': thief, 'from': victim,
                                               'caught': False, 'odds_caught': odds})
            _record(w, thief, 'stole a day of food unseen', f'desperate-1: not caught (odds {odds / 100:g}%)', victim=victim, kind='stole')
            _notice(w, victim, 'missing', f'{w["households"][victim]["name"]} find food missing from their stores.')


def _morning(w):
    """Households short of food look for help: kin first, then friends; else they forage."""
    rule = 'help-seeking-1'
    production.replace_tools(w)
    cooking.morning(w)
    for household, h in w['households'].items():
        h['forage_today'] = False
        h['desperate'] = False
        h.pop('hired_by', None)
        has_farmer = any(jobs()['jobs'][w['people'][p]['job']]['work'] == 'farm' for p in living(w, household))
        h['harvest_today'] = (not has_farmer and any(w['fields'][k]['state'] == 'ripe'
                                                    for k in fields_of(w, household)))
        if not h['auto'] or not living(w, household):
            continue
        days = food_days_x10(w, household)
        if days >= FORAGE_BELOW_X10:
            continue
        if days >= 10:
            # Short but not desperate: forage instead of the usual job; no asking yet.
            h['forage_today'] = True
            _record(w, living(w, household)[0], 'household forages today', f'{rule}: under {FORAGE_BELOW_X10 // 10} days of food', kind='foraged')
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
            willing = (g['traits']['generosity'] + best // 2 + (30 if kin else 0)
                       + (g['traits']['loyalty'] - 50) // abilities.data()['trait_rules']['help_loyalty_divisor'])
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
                        to=household, kind='gave_food')
                helped = True
                break
            _record(w, giver, 'refused to give food',
                    f'{rule}: ' + ('holds under 5 days of food' if not spare else f'willingness {willing} under 60'), to=household, kind='refused_food')
            w['affinity'][asker][giver] = max(-100, w['affinity'][asker].get(giver, 0) - 3)
        if not helped:
            helped = _steward_care(w, household, asker, need)
        if not helped:
            helped = _work_for_food(w, household, need)
        if not helped:
            helped = animals.slaughter_for_food(w, household)
        if not helped:
            helped = _leave_for_work(w, household)
        if not helped and food_days_x10(w, household) < 5:
            helped = production.eat_seed(w, household)
        if not helped:
            h['desperate'] = True
            h['forage_today'] = True
            _record(w, asker, 'household forages today', f'{rule}: under a day of food and no help found', kind='foraged')


def _regrow(w):
    """Wild food renews daily toward each area's capacity (finite, never above it)."""
    for area, spec in w['areas'].items():
        account = 'area:' + area
        have = w['stocks'][account].get('forage', 0)
        grow = min(spec['regrow_g_per_day'], spec['capacity_g'] - have)
        if grow > 0:
            _produce(w, account, 'forage', grow)


def _spoil_and_diet(w):
    """Food spoils by shelf life; a household that ate only one food group has a monotonous day."""
    leaky = production.data()['upkeep']['leaky_below']
    for account in [h for h in w['households']] + ['commons-store'] + [a for a in plots.farm_accounts(w) if a != 'commons-store']:
        times = 2 if account in w['households'] and production.home_condition(w, account) < leaky else 1
        for _ in range(times):  # a leaking home spoils food twice as fast
            for material, grams in materials.spoilage(w['stocks'][account]).items():
                _consume(w, account, material, grams)
                w['spoiled'][material] = w['spoiled'].get(material, 0) + grams
    for household, h in w['households'].items():
        groups = h.pop('groups_today', [])
        if len(groups) == 1 and living(w, household):
            h['monotonous_days'] = h.get('monotonous_days', 0) + 1


def _day_end(w):
    """Health after a day of eating (adopted hunger and starvation steps, with warnings)."""
    _spoil_and_diet(w)
    production.upkeep_day(w)
    if labour.profile(w):
        labour.day_end(w)
    plots.day_end(w)
    s = materials.data()['starvation']
    weak_after = materials.data()['hunger']['weak_after_days']
    for person, p in w['people'].items():
        if not p['alive'] or p['player'] or person in w['away']:
            p['today_kcal'] = 0
            continue
        need = materials.daily_need(p['need'])
        status = materials.day_status(p['today_kcal'], need)
        p['yesterday'], p['today_kcal'] = status, 0
        abilities.after_day(p, status)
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
                        f'{s["death_after_days_ill_below_weak"]} days', kind='died')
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
    logs.roll(w)


def _hour(w):
    hour = (w['seconds'] // HOUR) % 24
    routine = jobs()['routine']
    if hour == 2:
        _night_theft(w)
    if hour == 5:
        plots.day(w)
        animals.day(w)
        demography.day(w)
        abilities.day(w)
        governance.day(w)
    if hour == routine['sleep'][1]:
        _return_from_work(w)
        _regrow(w)
        _ripen(w)
        _morning(w)
        if labour.profile(w):
            labour.morning(w)
        plots.morning(w)
        community.morning(w)
    spec = materials.data()['trader']
    if (hour == 10 and (w['seconds'] // DAY) % 7 == 3
            and w['layout'].get('tier') in ('village', 'town')):
        _market(w)
    if hour == 11:
        cooking.treats(w)
    feasts.hour(w, hour)
    if (w['conditions']['trader'] and hour == spec['arrives_hour']
            and (w['seconds'] // DAY) % spec['every_days'] == spec['every_days'] - 1):
        _trader(w)
    if hour == community.spec()['hours'][1]:
        community.pay_labourers(w)
    for household, h in w['households'].items():
        if h['auto'] and hour in routine['meals']:
            _meal(w, household)
    summary = w.get('detail') == 'daily_summary'
    for person, p in w['people'].items():
        if p['alive'] and not p['player'] and person not in w['away'] and w['households'][p['household']]['auto']:
            if _in_hours(hour, routine['sleep']):
                p['location'] = w['households'][p['household']]['home']
            elif not summary:
                _work(w, person, hour, routine)
            else:
                for anchor, hours in _summary_blocks(p, routine):
                    if anchor == hour:
                        _work_block(w, person, hour, routine, hours)
    w['seconds'] += HOUR
    if w['seconds'] % DAY == 0:
        _day_end(w)


# ---------------------------------------------------------------- daily summary (detail by distance, PROVISIONAL)
# A settlement far from the player (region_settlement.json 'detail') lives each person's waking day in two blocks
# instead of hour by hour: the working hours at one go, then the rest of the waking day. The same rules run, with
# an hour standing for the block's length, and every stock is still counted; only the order within a day blurs.

_SPAN_MODULES = (abilities, animals, community, construction, cooking, labour, plots, production)


@contextlib.contextmanager
def _span(hours):
    """Within this block, every work rule's hour stands for `hours` hours."""
    saved = [(m, m.HOUR) for m in _SPAN_MODULES]
    old = globals()['HOUR']
    try:
        for m, _ in saved:
            m.HOUR = hours * HOUR
        globals()['HOUR'] = hours * HOUR
        yield
    finally:
        globals()['HOUR'] = old
        for m, h in saved:
            m.HOUR = h


def _summary_blocks(p, routine):
    """[(hour, hours)]: the working block (at the anchor hour, if within the job's hours) and the rest of the day."""
    spec = jobs()['daily_summary']
    wake, sleep = routine['sleep'][1], routine['sleep'][0]
    awake = sleep - wake
    job = jobs()['jobs'][p['job']]['hours']
    if not job:
        return [(spec['anchor_hour'], awake)]
    start, end = max(job[0], wake), min(job[1], sleep)
    if end <= start:
        return [(spec['anchor_hour'], awake)]
    anchor = spec['anchor_hour'] if start <= spec['anchor_hour'] < end else start
    rest = awake - (end - start)
    blocks = [(anchor, end - start)]
    if rest > 0:
        blocks.append((end if end < sleep else wake, rest))
    return blocks


def _work_block(w, person, hour, routine, hours):
    """A block of `hours` hours of work: a planned hour of fuel gathering first, then the rest at one go."""
    if hours > 1 and w['people'][person].get('fuel_hours', 0) > 0:
        with _span(1):
            if cooking.fuel_hour(w, person, hour):
                hours -= 1
    if hours > 1 and w['people'][person].get('water_hours', 0) > 0:
        with _span(1):
            if cooking.water_hour(w, person, hour):
                hours -= 1
    with _span(hours):
        _work(w, person, hour, routine, summary=True)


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
    w.pop('_holders', None)  # a per-hour lookup index, not world state
    w.pop('_fields_by', None)  # an index of fields by household, not world state
    animals.validate(w)
    plots.validate(w)
    logs.validate(w)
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
    abilities.validate(w)
    feasts.validate_world(w)
