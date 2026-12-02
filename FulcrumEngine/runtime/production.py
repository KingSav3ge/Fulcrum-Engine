"""Seeds, production chains, buying inputs, tool wear and building upkeep.

Called by people.py. Data: data/production.json, data/materials.json and
data/buildings.json. Everything moves through conserved stock accounts and every
choice is recorded with its reason (rules seed-1, craft-1, supply-1, tools-1,
upkeep-1).
"""
import json
from functools import lru_cache
from pathlib import Path

import abilities
import cooking
import feasts
import materials

DATA = Path(__file__).resolve().parents[1] / 'data' / 'production.json'
HOUR, DAY = 3600, 86400


@lru_cache(maxsize=1)
def data():
    d = json.loads(DATA.read_text(encoding='utf-8'))
    mats = materials.data()['materials']
    for key, p in d['processes'].items():
        for m in list(p.get('inputs', {})) + [p.get('output')] + list(p.get('byproducts', {})):
            assert m is None or m in mats, (key, m)
        for m in p.get('makes_items', []):
            assert m in materials.data()['items'], (key, m)
    return d


def _p():
    import people
    return people


# ---------------------------------------------------------------- seeds (seed-1)

def seed_account(w, household):
    key = 'seed:' + household
    w['stocks'].setdefault(key, {})
    return key


def set_aside_seed(w, household, field, plan, person):
    """At harvest: keep next season's seed apart from food. Staples keep part of the crop;
    vegetables left partly to seed give separate seed."""
    P = _p()
    account = seed_account(w, household)
    if plan['seed'] == plan['food']:
        keep = min(plan['seed_g'] - w['stocks'][account].get(plan['seed'], 0), w['stocks'][household].get(plan['food'], 0))
        if keep > 0:
            P._move(w, household, account, plan['seed'], keep, 'seed kept back from the harvest')
    elif plan['seed_harvest_g']:
        P._produce(w, account, plan['seed'], plan['seed_harvest_g'])


def take_seed(w, household, plan, person):
    """Find seed for sowing: the seed store first, then spare crop, then buy it. True if sown seed is used."""
    P = _p()
    account = seed_account(w, household)
    need = plan['seed_g']
    have = w['stocks'][account].get(plan['seed'], 0)
    if have < need and plan['seed'] == plan['food'] and materials.food_group(plan['seed']) in ('grain', 'pulse'):
        spare = w['stocks'][household].get(plan['seed'], 0) - materials.grams_for_kcal(plan['seed'], 3 * P.daily_need(w, household))
        move = min(need - have, max(0, spare))
        if move > 0:
            P._move(w, household, account, plan['seed'], move, 'spare crop set aside as seed')
            have += move
    if have < need:
        have += procure(w, household, plan['seed'], need - have, into=account, why='bought seed')
    if have < need:
        return False
    P._consume(w, account, plan['seed'], need)
    return True


def eat_seed(w, household):
    """Rule seed-1 (desperate): a starving household eats its seed corn, losing next season's sowing."""
    P = _p()
    account = seed_account(w, household)
    eaten = []
    for material in list(w['stocks'][account]):
        q = w['stocks'][account][material]
        if q and 'food' in materials.data()['materials'][material]:
            P._move(w, account, household, material, q, 'seed corn eaten')
            eaten.append(material)
    if eaten:
        who = P.living(w, household)[0]
        P._record(w, who, 'ate the seed corn', 'seed-1: starving and no help found; next sowing is lost', seed=eaten, kind='ate_seed')
        P._notice(w, household, 'seed_eaten', f'{w["households"][household]["name"]} have eaten their seed corn.')
    return bool(eaten)


# ---------------------------------------------------------------- buying inputs (supply-1)

def _spare(w, seller, material, buyer):
    P = _p()
    if seller == buyer or seller.startswith(('area:', 'seed:')) or seller in ('trader', 'market', 'commons-store'):
        return 0
    have = w['stocks'][seller].get(material, 0)
    if not have or seller not in w['households'] or not P.living(w, seller):
        return 0
    have -= feasts.reserved(w, seller).get(material, 0)  # feasts profiles: the baker's held ingredients are not for sale
    if have <= 0:
        return 0
    mats = materials.data()['materials']
    if 'food' in mats[material]:
        surplus_kcal = P.food_kcal(w, seller) - 30 * P.daily_need(w, seller)
        return min(have, max(0, surplus_kcal) * 1000 // mats[material]['food']['kcal_per_kg'])
    if mats[material].get('item'):
        needed = sum(1 for p in P.living(w, seller)
                     if material in P.jobs()['jobs'][w['people'][p]['job']].get('tools', []))
        return max(0, have - needed - 0)
    reserve = data().get('keep_inputs_g', {}).get(material, 0)
    by_job = _input_reserves()
    for p in P.living(w, seller):
        reserve = max(reserve, by_job.get((w['people'][p]['job'], material), 0))
    return max(0, have - reserve)


_RESERVES = {}


def _input_reserves():
    """{(job, material): eight batches of that input} for every process, worked out once (speed only: the same
    figures _spare used to find by searching every process for each household)."""
    procs = data()['processes']
    if _RESERVES.get('of') is not procs:
        table = {}
        for proc in procs.values():
            for m, g in proc.get('inputs', {}).items():
                key = (proc.get('job'), m)
                table[key] = max(table.get(key, 0), g * 8)
        _RESERVES.clear()
        _RESERVES.update(of=procs, table=table)
    return _RESERVES['table']


def _holders(w, material):
    """Households holding a material, indexed once per simulated hour."""
    cache = w.setdefault('_holders', {})
    if cache.get('at') != w['seconds']:
        index = {}
        for h in w['households']:
            for m, q in w['stocks'][h].items():
                if q:
                    index.setdefault(m, []).append(h)
        cache.clear()
        cache.update(at=w['seconds'], index=index)
    return cache['index'].get(material, [])


def procure(w, buyer, material, quantity, *, into=None, why='bought'):
    """Buy up to `quantity` of a material from households that have it spare, for money at the published price.
    Returns the quantity obtained."""
    P = _p()
    import money
    into = into or buyer
    got = 0
    if w['stocks'][buyer].get('money', 0) <= 0:
        return 0
    candidates = _holders(w, material)
    # each seller's spare is worked out once: buying from one seller changes no other seller's spare
    spare = {h: _spare(w, h, material, buyer) for h in candidates}
    sellers = sorted((h for h in candidates if spare[h] > 0), key=lambda h: -spare[h])
    for seller in sellers:
        if got >= quantity:
            break
        purse = w['stocks'][buyer].get('money', 0)
        if purse <= 0:
            break
        take = min(quantity - got, spare[seller])
        cost = P._price(w, material, take)
        if cost > purse:
            if materials.data()['materials'][material].get('item'):
                take = purse // max(1, P._price(w, material, 1))
            else:
                take = money.quantity_for(material, purse, w['currency'])
            cost = P._price(w, material, take)
        if take <= 0 or cost > purse:
            continue
        P._move(w, seller, into, material, take, why)
        P._pay(w, buyer, seller, cost, why)
        got += take
    return got


# ---------------------------------------------------------------- crafts (craft-1)

def craft_hour(w, person):
    """One working hour at a trade. Makes goods while inputs are at hand and stock is below target;
    buys missing inputs; fetches fuel when short. Returns True if the hour was spent."""
    P = _p()
    p = w['people'][person]
    household = p['household']
    stock = w['stocks'][household]
    procs = feasts.ordered_first(w, household, [(k, v) for k, v in data()['processes'].items() if v['job'] == p['job']])
    built = {b['type'] for b in w['layout'].get('buildings', {}).values()}
    for key, proc in procs:
        if proc['building'] not in built:
            continue
        if proc.get('cooking_only') and not cooking.enabled(w):
            continue  # pies and cakes belong to the cooking rule profiles
        if proc.get('feasts_only') and not feasts.orders_on(w):
            continue  # extra recipes belong to the feasts rule profiles
        if any(stock.get(t, 0) < 1 for t in proc['tools']):
            continue
        p['location'] = proc['building']
        if key == 'forge':
            return _forge_hour(w, person, proc)
        if stock.get(proc['output'], 0) >= feasts.target_g(w, household, proc):
            continue
        inputs = dict(proc.get('inputs', {}))
        if 'inputs_any' in proc:
            options = proc['inputs_any']['grain']
            choice = max(options, key=lambda m: stock.get(m, 0))
            inputs[choice] = proc['input_g']
        # Abilities-1: a skilled worker gets through more in the hour, using inputs in proportion.
        pct = abilities.output_percent(p, abilities.skill_for('process', key))
        pct = feasts.fit_percent(w, household, proc, pct)
        inputs = {m: q * pct // 100 for m, q in inputs.items()}
        missing = {m: q - stock.get(m, 0) for m, q in inputs.items() if stock.get(m, 0) < q}
        if feasts.may_buy(w, household, proc, missing):
            for m, q in missing.items():
                procure(w, household, m, q * feasts.buy_times(w, proc), why=f'bought {m} for the {p["job"]}\'s work')
        missing = {m: q - stock.get(m, 0) for m, q in inputs.items() if stock.get(m, 0) < q}
        if missing:
            if set(missing) == {'brush'}:
                grams = P.land_take(w, 'brush', materials.gather_yield('gather_fuel', HOUR))
                if grams:
                    P._produce(w, household, 'brush', grams)  # gathering fallen wood and brush for fuel
                return True
            continue
        if not feasts.leaves_reserve(w, household, proc, inputs):
            continue  # bread waits rather than use flour the baker holds for orders
        made = proc['output_g'] * pct // 100
        if not inputs and P.land_take(w, proc['output'], made, whole=True) < made:
            continue  # dug from the land (stone at the quarry): nothing left within reach
        for m, q in inputs.items():
            P._consume(w, household, m, q)
        P._produce(w, household, proc['output'], made)
        for m, q in proc.get('byproducts', {}).items():
            P._produce(w, household, m, q * pct // 100)
        w['production'][proc['output']] = w['production'].get(proc['output'], 0) + made
        feasts.deliver(w, household, proc['output'])
        abilities.practice(w, person, abilities.skill_for('process', key), HOUR)
        return True
    return False


def _forge_hour(w, person, proc):
    P = _p()
    p = w['people'][person]
    household = p['household']
    stock = w['stocks'][household]
    work = w['forge'].setdefault(household, {'item': None, 'seconds': 0})
    if work['item'] is None:
        wanted = sorted(proc['makes_items'], key=lambda i: (stock.get(i, 0) - w['tool_demand'].get(i, 0), i))
        item = next((i for i in wanted if stock.get(i, 0) < proc['target_items'] + w['tool_demand'].get(i, 0)), None)
        if item is None:
            return False
        recipe = materials.item(item)['materials_g']
        need = {**recipe, 'charcoal': recipe.get('iron', 0) * proc['charcoal_g_per_kg_iron'] // 1000}
        for m, q in need.items():
            if stock.get(m, 0) < q:
                procure(w, household, m, (q - stock.get(m, 0)) * 3, why='bought materials for the smithy')
        if any(stock.get(m, 0) < q for m, q in need.items()):
            return False
        for m, q in need.items():
            P._consume(w, household, m, q)
        work.update(item=item, seconds=0, needed=max(HOUR, recipe.get('iron', 0) * proc['labour_seconds_per_kg_iron'] // 1000))
    work['seconds'] += abilities.effective(w, person, 'process', 'forge', HOUR)
    if work['seconds'] >= work['needed']:
        P._produce(w, household, work['item'], 1)
        w['production'][work['item']] = w['production'].get(work['item'], 0) + 1
        P._record(w, person, f'made a {work["item"]}', 'craft-1: tools wanted in the settlement', kind='made')
        work.update(item=None, seconds=0)
    return True


# ---------------------------------------------------------------- tools (tools-1)

def wear(w, household, tools, seconds):
    """Tools wear with use; at the end of their working life one breaks and must be replaced."""
    P = _p()
    for tool in tools:
        hours = materials.data()['items'][tool]['wear_hours']
        if not hours or w['stocks'][household].get(tool, 0) < 1:
            continue
        used = w['tool_wear'].setdefault(household, {})
        used[tool] = used.get(tool, 0) + seconds
        if used[tool] >= hours * HOUR:
            used[tool] = 0
            P._consume(w, household, tool, 1)
            w['tool_demand'][tool] = w['tool_demand'].get(tool, 0) + 1
            P._record(w, (P.living(w, household) or [household])[0], f'wore out a {tool}', f'tools-1: {hours} hours of use', kind='wore')


def tool_worn(w, household, tool):
    """How much of the tool in use is worn away, as an exact fraction of one whole item (0 to below 1).

    Wear is tracked in whole seconds of use against the item's working life, so the
    fraction is exact; only one item of a kind is worn at a time.
    """
    from fractions import Fraction
    hours = materials.data()['items'].get(tool, {}).get('wear_hours')
    if not hours or w['stocks'][household].get(tool, 0) < 1:
        return Fraction(0)
    return Fraction(w['tool_wear'].get(household, {}).get(tool, 0), hours * HOUR)


def replace_tools(w):
    """Each morning, households missing a tool their work needs try to buy one."""
    P = _p()
    for household in w['households']:
        if not P.living(w, household):
            continue
        for p in P.living(w, household):
            for tool in P.jobs()['jobs'][w['people'][p]['job']].get('tools', []):
                if w['stocks'][household].get(tool, 0) < 1:
                    if procure(w, household, tool, 1, why=f'bought a {tool}'):
                        w['tool_demand'][tool] = max(0, w['tool_demand'].get(tool, 0) - 1)
                        P._record(w, p, f'bought a {tool}', 'tools-1: work needs it', kind='bought_tool')


# ---------------------------------------------------------------- upkeep (upkeep-1)

def upkeep_day(w):
    """Homes decay daily; a household repairs its home with real materials and labour when it falls low."""
    P = _p()
    import buildings
    u = data()['upkeep']
    for key, b in w['layout'].get('buildings', {}).items():
        b['condition'] = max(0, b.get('condition', u['condition_max']) - u['decay_per_day'])
        owner = b['owner']
        if (owner in w['households'] and b['condition'] < u['repair_below'] and P.living(w, owner)
                and (not P._able(w, owner) or w['households'][owner].get('wealth_class') in ('comfortable', 'wealthy'))
                and w['stocks'][owner].get('money', 0) >= wage(w, 'skilled', 8 * HOUR)):
            if hire_handyman(w, key, owner, 'the household hired a handyman for its home'):
                continue
        if owner not in w['households'] or b['condition'] >= u['repair_below'] or not P._able(w, owner):
            if owner in w['households'] and b['condition'] < u['ruinous_below'] and not b.get('ruinous'):
                b['ruinous'] = True
                P._notice(w, owner, 'ruinous', f'The home of {w["households"][owner]["name"]} is falling down.')
            continue
        spec = buildings.building(b['type'])['upkeep_per_year']
        restore = u['condition_max'] - b['condition']
        need = {m: g * restore // u['condition_max'] for m, g in spec['materials_g'].items()}
        labour = 0
        for m, g in need.items():
            have = w['stocks'][owner].get(m, 0)
            if have < g:
                have += procure(w, owner, m, g - have, why='bought materials to repair the home')
            if have < g:
                labour += _gather_for(w, owner, m, g - have)
        fraction = min([u['condition_max']] + [w['stocks'][owner].get(m, 0) * u['condition_max'] // g
                                               for m, g in need.items() if g]) if need else u['condition_max']
        gained = restore * fraction // u['condition_max']
        if gained <= 0:
            continue
        for m, g in need.items():
            use = g * fraction // u['condition_max']
            if use:
                P._consume(w, owner, m, use)
        worker = max(P._able(w, owner), key=lambda q: w['people'][q]['traits']['diligence'])
        w['people'][worker]['repairing'] = spec['labour_seconds'] * gained // u['condition_max'] + labour
        b['condition'] += gained
        b.pop('ruinous', None)
        P._record(w, worker, 'repaired the home', f'upkeep-1: condition was {(b["condition"] - gained) // 100}%',
                  building=key, kind='repaired')


def _gather_for(w, household, material, grams):
    """Dig, cut or fell a building material the household can gather itself; returns the labour it costs."""
    return _gather_for_into(w, household, household, material, grams)


def _tool_at_hand(w, household, tool):
    """A tool the household owns, or can borrow from a kin household (rule tools-1)."""
    P = _p()
    if w['stocks'][household].get(tool, 0) >= 1:
        return True
    kin = {w['people'][o]['household'] for m in w['households'][household]['members'] for o in w['kin'].get(m, {})
           if w['people'][o]['alive']}
    return any(w['stocks'][h].get(tool, 0) >= 1 for h in kin if h in w['households'])


def _gather_for_into(w, household, into, material, grams):
    P = _p()
    for key, g in materials.data()['gathering'].items():
        if g['output'] == material and not g.get('input') and not g.get('finite_per_area'):
            if all(_tool_at_hand(w, household, tool) for tool in g['tools']):
                rate = g['play_g_per_hour']
                if P.land_take(w, material, grams, whole=True) < grams:
                    return 0
                P._produce(w, into, material, grams)
                return -(-grams * HOUR // rate)
    return _make_locally(w, household, into, material, grams)


def _can_gather(w, household, material):
    return any(g['output'] == material and not g.get('input') and not g.get('finite_per_area')
               and all(_tool_at_hand(w, household, tool) for tool in g['tools'])
               for g in materials.data()['gathering'].values())


def _make_locally(w, household, into, material, grams):
    """Rule local-supply-1: make a material from gathered inputs (lime burned from stone and fuel).
    The inputs are gathered, then consumed; returns the labour it all costs, or 0 if it can't be made."""
    P = _p()
    spec = data().get('local_supply', {}).get(material)
    if not spec:
        return 0
    inputs = {m: -(-g * grams // 1000) for m, g in spec['inputs_g_per_kg'].items()}
    labour = -(-spec['labour_seconds_per_kg'] * grams // 1000)
    if not all(_can_gather(w, household, m) for m in inputs):
        return 0
    account = 'kiln'  # inputs pass through the kiln and are burned there
    w['stocks'].setdefault(account, {})
    for m, g in inputs.items():
        labour += _gather_for_into(w, household, account, m, g)
    for m, g in inputs.items():
        P._consume(w, account, m, g)
    P._produce(w, into, material, grams)
    return labour


# ---------------------------------------------------------------- the handyman (handyman-1)

def handymen(w):
    P = _p()
    return [p for p, v in w['people'].items() if v['alive'] and v['job'] == 'handyman' and v['health'] == 'well'
            and p not in w['away']]


def wage(w, kind, seconds):
    """A day wage (labourer or skilled), pro rata for the seconds worked, in the setting's money."""
    import money
    per_day = data()['wages_in_barley_g_per_day'][kind]
    grams = per_day * seconds // (8 * HOUR)
    return grams * money.currency(w['currency'])['base_per_kg_barley'] // 1000


def hire_handyman(w, building_key, payer, why):
    """Queue a paid repair; the payer covers materials and a skilled wage for the hours worked."""
    P = _p()
    import buildings
    b = w['layout']['buildings'][building_key]
    if any(j['building'] == building_key for j in w['repair_jobs']) or not handymen(w):
        return False
    u = data()['upkeep']
    spec = buildings.building(b['type'])['upkeep_per_year']
    restore = u['condition_max'] - b['condition']
    seconds = spec['labour_seconds'] * restore // u['condition_max'] * 100 // data()['handyman']['speed_percent']
    w['repair_jobs'].append({'building': building_key, 'payer': payer, 'seconds_left': max(HOUR, seconds),
                             'worked': 0, 'restore': restore, 'why': why})
    return True


def handyman_hour(w, person):
    """A handyman's hour on the oldest queued repair; on completion the payer pays a skilled wage."""
    P = _p()
    import buildings
    if not w['repair_jobs']:
        return False
    job = w['repair_jobs'][0]
    b = w['layout']['buildings'][job['building']]
    payer = job['payer']
    if job['worked'] == 0:
        spec = buildings.building(b['type'])['upkeep_per_year']
        need = {m: g * job['restore'] // data()['upkeep']['condition_max'] for m, g in spec['materials_g'].items()}
        for m, g in need.items():
            have = w['stocks'][payer].get(m, 0)
            if have < g:
                have += procure(w, payer, m, g - have, why='bought materials for a repair')
            if have < g:
                _gather_for_into(w, w['people'][person]['household'], payer, m, g - have)
            P._consume(w, payer, m, min(g, w['stocks'][payer].get(m, 0)))
    w['people'][person]['location'] = 'repair site'
    job['worked'] += HOUR
    job['seconds_left'] -= abilities.effective(w, person, 'work', 'repair', HOUR)
    if job['seconds_left'] > 0:
        return True
    w['repair_jobs'].pop(0)
    b['condition'] = min(data()['upkeep']['condition_max'], b['condition'] + job['restore'])
    b.pop('ruinous', None)
    pay = min(wage(w, 'skilled', job['worked']), w['stocks'][payer].get('money', 0))
    if pay:
        P._pay(w, payer, w['people'][person]['household'], pay, 'paid the handyman')
    P._record(w, person, f'repaired a {buildings.building(b["type"])["label"]} for pay',
              f'handyman-1: {job["why"]}; paid {P._display_money(w, pay)}', building=job['building'], kind='repaired')
    return True


def home_condition(w, household):
    key = w['households'][household].get('home_building')
    b = w['layout'].get('buildings', {}).get(key)
    return b['condition'] if b else data()['upkeep']['condition_max']
