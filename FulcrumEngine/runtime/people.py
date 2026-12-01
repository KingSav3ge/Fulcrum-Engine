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
    w['trader_scale'] = cast.get('trader_scale', 1)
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
    validate(w)
    return w


# ---------------------------------------------------------------- helpers

def _record(w, who, decision, reason, **details):
    w['decisions'].append({'at': w['seconds'], 'person': who, 'decision': decision, 'reason': reason, **details})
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
    present = [p for p in living(w, household) if w['people'][p]['location'] == home]
    if not present:
        return
    meal = materials.serve_meal(w['stocks'][household], [w['people'][p]['need'] for p in present])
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


def _farm(w, person, seconds):
    """An hour of field work: harvest ripe crops first, then tend, then sow. False if there is none."""
    p = w['people'][person]
    household = p['household']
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
        grain = min(credit, w['stocks']['trader'].get('barley', 0))
        if not grain:
            continue
        # Sell only as much as the grain bought pays for.
        paid = grain * 100 // spec['buys_at_percent']
        for material, surplus in sold.items():
            worth = surplus * values[material] // 1000
            part = surplus if worth <= paid else paid * 1000 // values[material]
            if part:
                _move(w, household, 'trader', material, part, 'sold to the trader')
                wants[material] -= part
            paid -= min(worth, paid)
        _move(w, 'trader', household, 'barley', grain, 'bought from the trader')
        head = max((p for p in living(w, household) if w['people'][p]['age'] >= ADULT_AGE), default=living(w, household)[0],
                   key=lambda p: w['people'][p]['traits']['pride'])
        _record(w, head, f'traded with the trader for {materials.display("barley", grain)} of barley',
                'trade rule: surplus above what the household keeps, at 80% of published value',
                sold={m: q for m, q in sold.items()})
    for material, q in list(w['stocks']['trader'].items()):
        if q:
            _consume(w, 'trader', material, q)  # the trader leaves with goods and unsold grain


def _steward_care(w, household, asker, need):
    """Rule community-care-1: when kin and friends don't help, the steward gives a day of food
    from the steward's household if it holds over 10 days. A duty, not generosity."""
    stewards = [p for p, v in w['people'].items() if v['alive'] and v['job'] == 'steward']
    if not stewards:
        return False
    steward = stewards[0]
    source = w['people'][steward]['household']
    if source == household or food_days_x10(w, source) < 100:
        _record(w, steward, 'could not give relief', 'community-care-1: ' +
                ('the steward\'s own household' if source == household else 'holds under 10 days of food'), to=household)
        return False
    remaining = need
    for material in materials.foods(w['stocks'][source]):
        if remaining <= 0:
            break
        grams = min(w['stocks'][source][material], materials.grams_for_kcal(material, remaining))
        _move(w, source, household, material, grams, f'{w["people"][steward]["name"]} gives relief')
        remaining -= materials.kcal(material, grams)
    w['affinity'][asker][steward] = min(100, w['affinity'][asker].get(steward, 0) + 5)
    _record(w, steward, 'gave relief', f'community-care-1: no kin or friend helped {w["people"][asker]["name"]}; '
            'the steward holds over 10 days of food', to=household)
    return True


def _morning(w):
    """Households short of food look for help: kin first, then friends; else they forage."""
    rule = 'help-seeking-1'
    for household, h in w['households'].items():
        h['forage_today'] = False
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
        if not p['alive'] or p['player']:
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
    if hour == routine['sleep'][1]:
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
        if p['alive'] and not p['player'] and w['households'][p['household']]['auto']:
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
