"""Everyday verbs for free text (profile freetext-2, PROVISIONAL, 3 December 2026).

freetext-2 is freetext-1 with the everyday verbs added. Each verb is played by a household
action the engine already has, hour by hour, while the world's clock runs:

    gather       a gathering job from data/materials.json 'gathering' (brush, timber, wattle,
                 thatch, earth, stone) or foraging an area's wild food; tools and the land's
                 limits apply as for everyone (people.land_take, production.wear)
    fetch_water  under water-1 (adopted 3 December 2026) water is carried home and stored, 40 litres an
                 hour, and cooking uses it first; without it, water is drawn when it is used and
                 nothing is stored
    build        an hour on one of the household's open building projects (construction.work_hour)
    sow, tend, harvest, farm
                 field work (people._farm, limited to that job; 'farm' does whichever is due)
    cook         the founder cooks the household's next meal (cooking.plan honours 'cook_next')
    eat          E3 'next_meal': at home, the household's next mealtime; away, a meal from what the
                 visitor carried, now
    buy, sell    with the carrier serving the place, while it is there (E4), at the published
                 prices the trader already uses
    rest         time passes and the character does no work

Everything uncertain in these verbs is already settled by the existing rules (yields, the land,
seed, materials); no new chance draws are made. Numbers are in data/everyday.json (Claude's, for
the user to review). An action the engine cannot play is never dropped silently: review gives a
question (`unclear`) or a reason (`rejected`) for every one.

Interpretation format (fulcrum-interpretation-1; the app's interpreter may send these directly):

    {"verb": "gather", "what": "brush"|"timber"|"wattle"|"thatch"|"earth"|"stone"|"forage",
     "area": "woods"|"reedbed"|"fields" (forage only), "hours": 3, "until": 12 | "done"}
    {"verb": "build", "project": "<project id or building type>", "hours": ..., "until": ...}
    {"verb": "buy"|"sell", "what": "<material>", "quantity": <grams, or pieces for items>,
     "all": true (sell only: everything the household holds of it)}
    {"verb": "fetch_water"|"sow"|"tend"|"harvest"|"farm"|"rest", "hours": ..., "until": ...}
    {"verb": "cook"|"eat"}
"""
import json
import re
from functools import lru_cache
from pathlib import Path

import materials

import cooking

HOUR, DAY = 3600, 86400
DATA = Path(__file__).resolve().parents[1] / 'data' / 'everyday.json'


@lru_cache(maxsize=1)
def data():
    d = json.loads(DATA.read_text(encoding='utf-8'))
    assert d['schema_version'] == 1
    gathering = materials.data()['gathering']
    for kind, spec in d['gather']['kinds'].items():
        assert spec['job'] in gathering, kind
        assert gathering[spec['job']]['output'] == kind, kind
    for verb in d['parser']['phrases']:
        assert verb in d['verbs'], verb
    for section, key in (('hours', 'E1_default_length'), ('water', 'E2_water'), ('eat', 'E3_eat'), ('carrier', 'E4_when')):
        assert d[section][key] in d[section][key[:2] + '_options'], key
    for m in d['parser']['materials']:
        assert m in d['gather']['kinds'], m
    return d


def verbs():
    return tuple(data()['verbs'])


def _p():
    import people
    return people


def enabled(w):
    """freetext-2 (or a later profile with everyday verbs) is selected."""
    import freetext
    prof = freetext.data().get('profiles', {}).get(w.get('rules', {}).get('freetext'))
    return bool(prof and prof.get('everyday'))


def hour_of(w):
    return (w['seconds'] // HOUR) % 24


def is_night(hour):
    sleep = _p().jobs()['routine']['sleep']
    return _p()._in_hours(hour, sleep)


# ---------------------------------------------------------------- the rule-based parser

def _phrase_regex():
    words = sorted({w for ws in data()['parser']['phrases'].values() for w in ws}, key=len, reverse=True)
    return '|'.join(re.escape(w) for w in words)


def splitter():
    """A pattern that splits '... and cook supper' into clauses, only before a verb phrase."""
    return r',?\s+and\s+(?:then\s+)?(?=(?:i\s+)?(?:' + _phrase_regex() + r')\b)'


def find(low):
    """(position, length, verb, phrase) of the earliest, longest everyday phrase in a clause, or None."""
    best = None
    for verb, words in data()['parser']['phrases'].items():
        for word in words:
            m = re.search(r'(?<![a-z])' + re.escape(word) + r'(?![a-z])', low)
            if m and (best is None or (m.start(), -len(word)) < (best[0], -best[1])):
                best = (m.start(), len(word), verb, word)
    return best


def take_duration(clause):
    """Split a duration off a clause: (rest of clause, {'hours': n} or {'until': hour or 'done'} or {})."""
    P = data()['parser']
    low = clause.lower()
    for phrase in P['until_done_words']:
        i = low.find(phrase)
        if i >= 0:
            return (clause[:i] + clause[i + len(phrase):]).strip(' ,'), {'until': 'done'}
    for phrase in P['all_day_words']:
        i = low.find(phrase)
        if i >= 0:
            return (clause[:i] + clause[i + len(phrase):]).strip(' ,'), {'until': data()['hours']['working_day_ends_hour']}
    numbers = P['number_words']
    m = re.search(r'\bfor\s+(\d+|' + '|'.join(numbers) + r')\s+hours?\b', low)
    if m:
        n = int(m.group(1)) if m.group(1).isdigit() else numbers[m.group(1)]
        return (clause[:m.start()] + clause[m.end():]).strip(' ,'), {'hours': n}
    m = re.search(r'\b(?:until|till|til)\s+(?:the\s+)?(\d{1,2})(?::00)?\s*(am|pm|o\'?clock)?|\b(?:until|till|til)\s+(?:the\s+)?('
                  + '|'.join(data()['hours']['named_hours']) + r')\b', low)
    if m:
        if m.group(3):
            hour = data()['hours']['named_hours'][m.group(3)]
        else:
            hour = int(m.group(1)) % 24
            if m.group(2) == 'pm' and hour < 12:
                hour += 12
        return (clause[:m.start()] + clause[m.end():]).strip(' ,'), {'until': hour}
    return clause, {}


def _material_word(low, table):
    best = None
    for m, words in table.items():
        for word in words:
            hit = re.search(r'(?<![a-z])' + re.escape(word) + r'(?![a-z])', low)
            if hit and (best is None or (hit.start(), -len(word)) < (best[0], -best[1])):
                best = (hit.start(), -len(word), m)
    return best[2] if best else None


def market_material(low):
    """A material named in the text, by its id or label, singular or plural (for buying and selling)."""
    table = {}
    for m, spec in materials.data()['materials'].items():
        if m == 'money':
            continue
        label = spec.get('label', m.replace('_', ' ')).lower()
        names = {m.replace('_', ' '), label}
        names |= {n + 's' for n in list(names)} | {n + 'es' for n in list(names)}
        table[m] = sorted(names)
    table['brush'] = sorted(set(table['brush']) | set(data()['parser']['materials']['brush']))
    return _material_word(low, table)


def _quantity(low, material):
    """(quantity in base units, 'all' flag) from words like '20 kg', 'an axe', '3 sickles', 'all'."""
    P = data()['parser']
    if any(re.search(r'(?<![a-z])' + re.escape(a) + r'(?![a-z])', low) for a in P['all_words']):
        return None, True
    item = materials.data()['materials'][material].get('item') if material else False
    units = '|'.join(sorted(P['units_g'], key=len, reverse=True))
    m = re.search(r'(\d+(?:\.\d+)?)\s*(' + units + r')\b', low)
    if m and not item:
        whole, _, frac = m.group(1).partition('.')
        base = P['units_g'][m.group(2)]
        return int(whole) * base + (int(frac) * base // 10 ** len(frac) if frac else 0), False
    m = re.search(r'\b(\d+)\b', low)
    if m and item:
        return int(m.group(1)), False
    if item:
        for word, n in P['number_words'].items():
            if re.search(r'(?<![a-z])' + re.escape(word) + r'(?![a-z])', low):
                return n, False
    return None, False


def parse_clause(low, duration):
    """An everyday action from one lower-cased clause (with its duration already split off), or None."""
    hit = find(low)
    if not hit:
        return None
    _, _, verb, phrase = hit
    P = data()['parser']
    a = {'verb': verb, 'confidence': 90, **duration}
    after = low[hit[0]:]
    if verb == 'gather':
        what = ('forage' if P['chop_means'].get(phrase) == 'forage' else
                _material_word(after, P['materials']) or P['chop_means'].get(phrase))
        if what is None:
            return {**a, 'what': None, 'confidence': 40, 'phrase': phrase}
        a['what'] = what
        if what == 'forage':
            area = _material_word(after, data()['gather']['forage_areas'])
            if area:
                a['area'] = area
    elif verb == 'build':
        a['project'] = next((t for name, t in _building_names() if re.search(r'\b' + re.escape(name) + r'\b', after)), None)
        if a['project'] is None:
            m = re.search(re.escape(phrase) + r'\s+(?:a|an|the|my|our|some)?\s*([a-z]+)', after)
            if m and m.group(1) not in P['home_words']:
                a['project'] = m.group(1)  # something the household is not building: review says so
    elif verb in ('buy', 'sell'):
        what = market_material(after)
        a['what'] = what
        q, every = _quantity(after, what)
        if every:
            a['all'] = True
        if q is not None:
            a['quantity'] = q
        if what is None or (q is None and not every):
            a['confidence'] = 40
    return a


@lru_cache(maxsize=1)
def _building_names():
    """(name, building type) for every building, by its id and its label, longest names first."""
    import buildings
    names = set()
    for t, b in buildings.data()['buildings'].items():
        names.add((t.replace('_', ' '), t))
        if b.get('label'):
            names.add((b['label'].lower(), t))
    return tuple(sorted(names, key=lambda n: (-len(n[0]), n)))


# ---------------------------------------------------------------- review

def _household(w, actor):
    return w['people'][actor]['household']


def carrier(ctx):
    """The carrier as the character knows it now (ctx 'carrier_fn' is asked afresh, since time passes in an act)."""
    ctx = ctx or {}
    return ctx['carrier_fn']() if ctx.get('carrier_fn') else ctx.get('carrier')


def _carrier_line(ctx):
    c = carrier(ctx)
    if not c:
        return 'No carrier calls here.'
    return c.get('when', 'The carrier is not here now.')


def _farm_work(w, household, job):
    P = _p()
    fields = [w['fields'][k] for k in P.fields_of(w, household)]
    if job == 'harvest':
        return [f for f in fields if f['state'] == 'ripe']
    if job == 'tend':
        return [f for f in fields if f['state'] == 'growing' and f['tended'] < f['tend_needed']]
    if job == 'sow':
        return [f for f in fields if f['state'] == 'empty']
    return [f for f in fields if f['state'] != 'growing' or f['tended'] < f['tend_needed']]


def _next_ripe_days(w, household):
    P = _p()
    days = [(f['sown_at'] + f['grow_seconds'] - w['seconds']) // DAY for f in (w['fields'][k] for k in P.fields_of(w, household))
            if f['state'] == 'growing']
    return min(days) if days else None


def _project(w, household, wanted):
    import construction
    import buildings
    open_ = construction.open_projects(w, owner=household)
    if wanted:
        for key in open_:
            if wanted in (key, w['projects'][key]['type']):
                return key, None
        label = buildings.building(wanted)['label'] if wanted in buildings.data()['buildings'] else wanted
        return None, f'Your household is not building a {label}.' + (
            f' It is building: {", ".join(buildings.building(w["projects"][k]["type"])["label"] for k in open_)}.' if open_ else '')
    if not open_:
        return None, 'Your household has no building under way.'
    return open_[0], None


def hours_planned(w, a):
    """How many hours the action may run, from now: what the player said, else the default length (E1)."""
    H = data()['hours']
    now = hour_of(w)
    verb = a['verb']
    if verb in ('buy', 'sell'):
        return H['trade_hours']
    if verb in ('cook', 'eat'):
        return None  # until the meal
    if a.get('hours'):
        n = int(a['hours'])
    elif isinstance(a.get('until'), int):
        n = (a['until'] - now) % 24 or 24
    elif a.get('until') == 'done':
        n = H['most_hours']
    elif verb == 'fetch_water':
        n = H['fetch_water_hours']
    elif verb == 'rest':
        n = H['rest_default_hours']
    else:
        rule = H['E1_default_length']
        n = {'half_day': H['half_day_hours'], 'one_hour': 1,
             'working_day': max(1, (H['working_day_ends_hour'] - now) % 24)}[rule]
    n = max(1, min(n, H['most_hours']))
    if data()['verbs'][verb]['work']:  # work stops when the household goes to bed
        bed = _p().jobs()['routine']['sleep'][0]
        n = max(1, min(n, (bed - now) % 24))
    return n


def review(w, actor, a, ctx=None):
    """{'status': 'ready'|'unclear'|'rejected', 'question' or 'reason', 'plan'} for one everyday action.
    Nothing changes. ctx (from the game): {'home': bool, 'carrier': {...} or None}."""
    P = _p()
    ctx = ctx or {}
    verb = a['verb']
    spec = data()['verbs'][verb]
    p = w['people'][actor]
    hid = _household(w, actor)
    stock = w['stocks'].get(hid, {})
    home = ctx.get('home', True)
    if spec['home_only'] and not home:
        return {'status': 'rejected', 'reason': f'You are away from home; you can {spec["label"]} when you are back.'}
    if spec['work'] and is_night(hour_of(w)):
        return {'status': 'unclear', 'question': f'It is dark ({hour_of(w)}:00). Wait until morning first, then {spec["label"]}?'}
    if spec['work'] and p['health'] != 'well':
        return {'status': 'rejected', 'reason': 'You are too weak from hunger for heavy work.' if p['health'] == 'weak'
                else 'You are too ill to work.'}
    if verb == 'gather':
        if not a.get('what'):
            return {'status': 'unclear', 'question': 'What do you want to gather: firewood, timber, wattle, thatch, earth, stone, or wild food?'}
        kind = data()['gather']['kinds'][a['what']]
        g = materials.data()['gathering'][kind['job']]
        missing = [t for t in g['tools'] if stock.get(t, 0) < 1]
        if missing:
            return {'status': 'rejected', 'reason': f'You need a {missing[0]} to gather {a["what"]}, and your household has none.'}
        if kind['job'] == 'forage':
            area = a.get('area') or kind['area']
            if area not in w['areas'] or not w['stocks'].get('area:' + area, {}).get('forage', 0):
                return {'status': 'rejected', 'reason': f'There is no wild food left to find in the {area} today.'}
        else:
            land = w.get('land')
            if land and g['output'] in land['left'] and land['left'][g['output']] <= 0:
                return {'status': 'rejected', 'reason': f'There is no {g["output"]} left within reach today.'}
    elif verb == 'build':
        key, why = _project(w, hid, a.get('project'))
        if key is None:
            return {'status': 'rejected', 'reason': why}
        a = {**a, 'project': key}
    elif verb in ('sow', 'tend', 'harvest', 'farm'):
        if not _farm_work(w, hid, verb):
            if verb == 'harvest':
                days = _next_ripe_days(w, hid)
                why = 'Nothing is ripe yet' + (f'; your crop should be ripe in about {days} days.' if days is not None else '.')
            elif verb == 'sow':
                why = 'There is no empty field to sow.'
            elif verb == 'tend':
                why = 'Your fields need no tending now.'
            else:
                why = 'There is no field work to do now.'
            return {'status': 'rejected', 'reason': why}
    elif verb == 'cook':
        import cooking
        fuel = cooking.data()['fuel']
        if not cooking.enabled(w):
            return {'status': 'rejected', 'reason': 'Meals here are not cooked separately; the household eats at mealtimes.'}
        if stock.get(fuel['material'], 0) < fuel['g_per_meal']:
            return {'status': 'rejected', 'reason': f'You have no {fuel["material"]} to cook with; gather some first.'}
        if not materials.foods(stock):
            return {'status': 'rejected', 'reason': 'There is nothing in the stores to cook.'}
    elif verb == 'eat':
        if not materials.foods(stock):
            return {'status': 'rejected', 'reason': 'You have no food.' if home else 'You carry no food.'}
    elif verb in ('buy', 'sell'):
        out = _review_trade(w, actor, a, ctx)
        if out:
            return out
    return {'status': 'ready', 'plan': {'hours': hours_planned(w, a), **({'project': a['project']} if verb == 'build' else {})}}


def _review_trade(w, actor, a, ctx):
    verb = a['verb']
    c = carrier(ctx)
    if not a.get('what'):
        return {'status': 'unclear', 'question': f'What do you want to {verb}?'}
    if a['what'] not in materials.data()['materials'] or a['what'] == 'money':
        return {'status': 'rejected', 'reason': f'Nobody deals in {a["what"]} here.'}
    if a.get('quantity') is None and not (verb == 'sell' and a.get('all')):
        unit = 'How many' if materials.data()['materials'][a['what']].get('item') else 'How much (in kg)'
        return {'status': 'unclear', 'question': f'{unit} {a["what"].replace("_", " ")} do you want to {verb}?'}
    if not c or not c.get('here'):
        return {'status': 'rejected', 'reason': _carrier_line(ctx)}
    deal = trade_terms(w, actor, a, ctx)
    if deal.get('reason'):
        return {'status': 'rejected', 'reason': deal['reason']}
    return None


def trade_terms(w, actor, a, ctx):
    """What a deal with the carrier would be: {'quantity', 'coins'} or {'reason'}. Changes nothing."""
    P = _p()
    import economy
    c = carrier(ctx)
    m = a['what']
    hid = _household(w, actor)
    have = w['stocks'][hid].get(m, 0)
    money_have = w['stocks'][hid].get('money', 0)
    label = m.replace('_', ' ')
    if a['verb'] == 'buy':
        q = int(a['quantity'])
        held = c['stock'].get(m, 0)
        if q <= 0:
            return {'reason': 'Say how much to buy.'}
        if held <= 0:
            return {'reason': f'The carrier has no {label}.'}
        if q > held:
            return {'reason': f'The carrier has only {materials.display(m, held)} of {label}.'}
        cost = P._price(w, m, q)
        if cost > money_have:
            return {'reason': f'{materials.display(m, q)} of {label} costs {P._display_money(w, cost)}; '
                              f'you have {P._display_money(w, money_have)}.'}
        return {'quantity': q, 'coins': cost}
    t = materials.data()['trader']
    keep, wants = economy.trader_terms(w, t['keep_g'], t['buys_up_to_g'], w.get('trader_scale', 1))
    if m not in wants:
        return {'reason': f'The carrier does not buy {label}. It buys: {", ".join(sorted(x.replace("_", " ") for x in wants))}.'}
    q = have if a.get('all') else int(a['quantity'])
    if q <= 0 or have <= 0:
        return {'reason': f'Your household has no {label} to sell.'}
    if q > have:
        return {'reason': f'Your household has only {materials.display(m, have)} of {label}.'}
    q = min(q, wants[m])
    percent = t['buys_at_percent'] if m in t['keep_g'] else economy.buys_at_percent(w, t['buys_at_percent'])
    percent = P._wood_price_percent(w, m, percent)
    percent = min(percent, c.get('pays_percent', {}).get(m, percent))
    pay = P._price(w, m, q) * percent // 100
    purse = c['stock'].get('money', 0)
    while pay > purse and q > 0:
        q = q * purse // pay
        pay = P._price(w, m, q) * percent // 100 if q else 0
    if q <= 0 or pay <= 0:
        return {'reason': 'The carrier has no coin left to buy with.'}
    return {'quantity': q, 'coins': pay, 'percent': percent}


# ---------------------------------------------------------------- playing an action

def play(w, actor, a, plan, ctx, advance, request_id):
    """Play one reviewed everyday action. advance() moves the clock one hour (and returns a true value if the
    character learns of something that should stop them). Returns (status, facts)."""
    P = _p()
    verb = a['verb']
    p = w['people'][actor]
    hid = _household(w, actor)
    home = w['households'][hid]['home']
    facts = []
    why = f'everyday-1: chosen by the player in free text ({request_id})'
    if verb in ('buy', 'sell'):
        c = carrier(ctx)
        deal = trade_terms(w, actor, a, ctx) if c and c.get('here') else {'reason': _carrier_line(ctx)}
        if deal.get('reason'):
            return 'rejected', [{'fact': 'no_deal', 'reason': deal['reason']}]
        _trade(w, hid, c, verb, a['what'], deal['quantity'], deal['coins'])
        text = (f'bought {materials.display(a["what"], deal["quantity"])} of {a["what"].replace("_", " ")} for '
                if verb == 'buy' else f'sold {materials.display(a["what"], deal["quantity"])} of {a["what"].replace("_", " ")} for ')
        P._record(w, actor, text + P._display_money(w, deal['coins']), why + '; published price'
                  + (f', {deal["percent"]}% to sellers' if verb == 'sell' else ''), kind='everyday_trade')
        facts.append({'fact': 'bought' if verb == 'buy' else 'sold', 'material': a['what'], 'quantity': deal['quantity'],
                      'coins': deal['coins']})
        for _ in range(plan['hours']):
            advance()
        return 'done', facts
    if verb in ('cook', 'eat'):
        return _meal_action(w, actor, a, ctx, advance, why)
    hours = plan['hours']
    done_hours, total, status, stop_reason = 0, 0, 'done', None
    for _ in range(hours):
        if not p['alive']:
            status = 'could_not'
            break
        if verb != 'rest' and p['health'] != 'well':
            status, stop_reason = 'stopped', 'too weak to go on'
            break
        if verb == 'rest':
            p['location'] = home
            got = True
        elif verb == 'fetch_water':
            p['location'] = 'stream'
            got = True
            if cooking.water_rule(w):  # water-1 (user, 3 December 2026): carried home and stored
                total += cooking.fetch_water(w, actor, HOUR)
        elif verb == 'gather':
            got = _gather_hour(w, actor, a)
            total += got
        elif verb == 'build':
            got = _build_hour(w, actor, plan['project'])
        else:
            got = P._farm(w, actor, _paced(p, HOUR), only=None if verb == 'farm' else verb)
        if not got:
            status = 'stopped'
            stop_reason = _why_stopped(w, actor, a, plan)
            break
        done_hours += 1
        stop = advance()
        if verb == 'build' and w['projects'][plan['project']]['status'] == 'done':
            status = 'finished'
            break
        if verb in ('sow', 'tend', 'harvest') and not _farm_work(w, hid, verb):
            status = 'finished'
            break
        if stop and done_hours < hours:
            status = 'interrupted'
            break
    fact = {'fact': {'gather': 'gathered', 'fetch_water': 'fetched_water', 'build': 'built', 'rest': 'rested'}.get(verb, 'farmed'),
            'hours': done_hours}
    if verb == 'gather':
        fact.update(material=materials.data()['gathering'][data()['gather']['kinds'][a['what']]['job']]['output'], grams=total)
    if verb == 'fetch_water':
        fact['stored'] = total  # millilitres; 0 without water-1 (water is then drawn when it is used)
    if verb == 'build':
        pr = w['projects'][plan['project']]
        fact.update(project=plan['project'], type=pr['type'], labour_left_hours=max(0, pr['labour_left']) // HOUR,
                    project_status=pr['status'])
    if stop_reason:
        fact['stopped_because'] = stop_reason
    facts.append(fact)
    if done_hours:
        P._record(w, actor, _summary(w, a, fact), why, kind='everyday', hours=done_hours)
    return (status if done_hours or status in ('could_not',) else 'stopped'), facts


def _paced(p, seconds):
    pace = data()['gather']['hungry_pace_percent'] if p.get('yesterday') in ('hungry', 'starving') else 100
    return seconds * pace // 100


def _gather_hour(w, actor, a):
    P = _p()
    import abilities
    import production
    kind = data()['gather']['kinds'][a['what']]
    job = kind['job']
    spec = materials.data()['gathering'][job]
    p = w['people'][actor]
    hid = p['household']
    grams = abilities.effective(w, actor, 'work', job, materials.gather_yield(job, _paced(p, HOUR)))
    if job == 'forage':
        area = a.get('area') or kind['area']
        p['location'] = area
        grams = min(grams, w['stocks'].get('area:' + area, {}).get('forage', 0))
        if grams:
            P._move(w, 'area:' + area, hid, 'forage', grams, f'{p["name"]} forages')
    else:
        p['location'] = kind['where']
        grams = P.land_take(w, spec['output'], grams)
        if grams:
            P._produce(w, hid, spec['output'], grams)
    if grams:
        production.wear(w, hid, spec['tools'], HOUR)
    return grams


def _build_hour(w, actor, key):
    import construction
    return construction.work_hour(w, actor, key)


def _why_stopped(w, actor, a, plan):
    verb = a['verb']
    if verb == 'gather':
        return 'nothing more to be had within reach today'
    if verb == 'build':
        pr = w['projects'][plan['project']]
        if pr['status'] != 'open':
            return 'the building is finished'
        acct = w['stocks']['project:' + plan['project']]
        short = {m: g - acct.get(m, 0) for m, g in {**pr['needed'], **pr['fittings']}.items() if acct.get(m, 0) < g}
        return 'the materials could not be got: short of ' + ', '.join(f'{materials.display(m, g)} of {m}' for m, g in sorted(short.items()))
    if verb == 'sow':
        return 'no seed could be found'
    return 'the work is done'


def _summary(w, a, fact):
    verb = a['verb']
    h = f'{fact["hours"]} hour' + ('' if fact['hours'] == 1 else 's')
    if verb == 'gather':
        return f'gathered {materials.display(fact["material"], fact["grams"])} of {fact["material"]} in {h}'
    if verb == 'build':
        return f'worked {h} on the {fact["type"]}'
    if verb == 'fetch_water':
        return f'fetched water for {h}' + (f' and stored {materials.display("water", fact["stored"])}' if fact['stored'] else '')
    if verb == 'rest':
        return f'rested for {h}'
    return f'worked {h} in the fields ({verb})'


def _meal_action(w, actor, a, ctx, advance, why):
    """Cook the household's next meal, or eat: at home at the next mealtime (E3 'next_meal'); away, now."""
    P = _p()
    p = w['people'][actor]
    hid = p['household']
    meals = P.jobs()['routine']['meals']
    if not ctx.get('home', True):  # a visitor carries their food; they eat it now
        before = P.food_kcal(w, hid)
        P._meal(w, hid)
        eaten = before - P.food_kcal(w, hid)
        P._record(w, actor, 'ate from what they carried', why, kind='everyday')
        advance()
        return 'done', [{'fact': 'ate', 'kcal': eaten}]
    if a['verb'] == 'cook':
        w['households'][hid]['cook_next'] = actor
    start = w['seconds']
    for _ in range(25):
        p['location'] = w['households'][hid]['home']
        meal_now = hour_of(w) in meals
        advance()
        if meal_now:
            break
    w['households'][hid].pop('cook_next', None)
    new = [d for d in reversed(w['decisions']) if d['at'] >= start]
    cooked = next((d for d in new if d.get('kind') == 'cooked' and d.get('household') == hid), None)
    plain = next((d for d in new if d.get('kind') == 'ate' and d.get('household') == hid), None)
    fact = {'fact': 'meal', 'cooked_by': cooked['person'] if cooked else None,
            'dish': (cooked or plain or {}).get('dish')}
    return 'done', [fact]


def _trade(w, hid, carrier, verb, m, q, coins):
    """Goods and coin change hands between the household and the carrier; both ledgers record it."""
    P = _p()

    def add(stock, mat, n):
        stock[mat] = stock.get(mat, 0) + n
        if not stock[mat]:
            del stock[mat]
    led = carrier['ledger']
    if verb == 'buy':
        out, back = (m, q), ('money', coins)
    else:
        out, back = ('money', coins), (m, q)
    # carrier -> household
    add(carrier['stock'], out[0], -out[1])
    add(led['to_settlements'], out[0], out[1])
    P._produce(w, hid, out[0], out[1])
    # household -> carrier
    P._consume(w, hid, back[0], back[1])
    add(carrier['stock'], back[0], back[1])
    add(led['from_settlements'], back[0], back[1])
