"""Seeded settlement generator for the people model.

Builds a cast of any size with realistic pre-industrial households: couples with
children, extended families with an elder, single adults, widowed elders,
siblings sharing a home. It also creates married-out kin links between households,
friendships and rivalries, a job mix, the tools each job needs, stored food and
fields sized to need. The same seed always gives the same settlement. Generation
uses its own seeded random source; play-time contests use chance.py.
"""
import random

import materials

GIVEN_F = ['Ada', 'Agnes', 'Alys', 'Beatrix', 'Cecily', 'Edith', 'Elin', 'Emma', 'Hawise', 'Isabel', 'Joan',
           'Juliana', 'Mabel', 'Margery', 'Matilda', 'Maud', 'Mira', 'Nell', 'Petronel', 'Rose', 'Sela', 'Sybil',
           'Wenna', 'Avice', 'Christina', 'Denise', 'Ellen', 'Gunnora', 'Idonea', 'Lettice']
GIVEN_M = ['Adam', 'Alan', 'Bram', 'Colin', 'Edmund', 'Geoffrey', 'Gilbert', 'Hamon', 'Henry', 'Hugh', 'Jory',
           'John', 'Martin', 'Nicholas', 'Oren', 'Osbert', 'Pip', 'Ralph', 'Reginald', 'Robert', 'Roger', 'Simon',
           'Tam', 'Thomas', 'Walter', 'William', 'Wulfric', 'Elias', 'Fulk', 'Lambert']
SURNAMES = ['Ash', 'Brook', 'Cotter', 'Dale', 'Fenn', 'Ford', 'Green', 'Hayward', 'Hill', 'Holt', 'Lane', 'Marsh',
            'Mill', 'Moor', 'Reed', 'Rowe', 'Shaw', 'Thatcher', 'Wade', 'Well', 'Wood', 'Wright', 'Croft', 'Hythe',
            'Lea', 'Stone', 'Thorn', 'Warren', 'Weald', 'Yew']
CROPS = [('wheat', 30), ('rye', 20), ('barley', 20), ('oats', 15), ('pulses', 15)]
GARDEN = [('cabbage', 40), ('onions', 30), ('turnips', 30)]
# Coins by wealth class, in multiples of a penny's worth (scaled to the setting's coin).
MONEY_PENCE = {'poor': (0, 6), 'modest': (12, 120), 'comfortable': (240, 720), 'wealthy': (1200, 4800)}
WEALTH = [('poor', 40), ('modest', 40), ('comfortable', 15), ('wealthy', 5)]
# Goods that make up a household's wealth beyond its food, as shares of the tier's value.
WEALTH_GOODS = {'timber': 30, 'plank': 20, 'iron': 15, 'barley': 35}
SHAPES = [('nuclear', 55), ('extended', 15), ('single', 10), ('widowed', 8), ('siblings', 7), ('old_couple', 5)]
ADULT_JOBS = [('farmer', 55), ('woodcutter', 10), ('forager', 12), ('hurdler', 8), ('thatcher', 8), ('farmer', 7)]
TOOLS = {'farmer': ['spade', 'sickle'], 'woodcutter': ['axe'], 'hurdler': ['billhook'], 'thatcher': ['sickle'],
         'forager': ['knife'], 'steward': [], 'elder': [], 'child': [],
         'miller': [], 'baker': [], 'brewer': [], 'collier': ['axe'], 'carpenter': ['axe'], 'smith': [],
         'quarryman': ['spade'], 'mason': [], 'herder': ['sickle'], 'dairymaid': [], 'butcher': ['knife'],
         'tanner': ['knife'], 'weaver': [], 'handyman': ['axe', 'billhook', 'spade'], 'healer': ['knife'],
         'teacher': [], 'constable': []}
# Livestock by wealth class: (species, low, high).
HERDS = {'poor': [('hen', 2, 8), ('goat', 0, 2)],
         'modest': [('hen', 4, 12), ('pig', 0, 2), ('sheep', 0, 8), ('goat', 0, 3), ('cow', 0, 1)],
         'comfortable': [('hen', 8, 16), ('pig', 1, 4), ('sheep', 6, 30), ('cow', 1, 3), ('ox', 0, 2)],
         'wealthy': [('hen', 10, 20), ('pig', 2, 6), ('sheep', 20, 60), ('cow', 2, 5), ('ox', 2, 4), ('horse', 1, 2)]}
CYCLE_KCAL_PER_100M2 = None


def _pick(rng, weighted):
    total = sum(w for _, w in weighted)
    point = rng.randrange(total)
    for value, weight in weighted:
        if point < weight:
            return value
        point -= weight
    return weighted[-1][0]


def _need(age, job):
    if age < 5:
        return 'small_child'
    if age < 13:
        return 'child'
    if age >= 60:
        return 'elder'
    return 'adult_heavy' if job in ('woodcutter', 'hurdler') else 'adult'


def _traits(rng):
    return {t: max(0, min(100, int(rng.gauss(50, 18)))) for t in
            ('generosity', 'diligence', 'caution', 'sociability', 'pride')}


def generate(seed, households, *, name=None, currency='medieval_english'):
    """A cast for people.build() with about `households` homes."""
    assert type(households) is int and households >= 1
    rng = random.Random(f'fulcrum-settlement:{seed}')
    cast = {'schema_version': 1, 'id': f'generated:{seed}:{households}', 'name': name or f'Settlement {seed}',
            'status': 'generated fictional cast', 'areas': {}, 'households': {}, 'people': {}, 'kin': [],
            'affinity': [], 'fields': {}, 'currency': currency}
    count = 0

    def person(hid, sex, age, job=None):
        nonlocal count
        count += 1
        pid = f'p{count}'
        given = rng.choice(GIVEN_F if sex == 'f' else GIVEN_M)
        if job is None:
            job = 'child' if age < 13 else 'elder' if age >= 65 else _pick(rng, ADULT_JOBS)
        cast['people'][pid] = {'name': f'{given} {cast["households"][hid]["surname"]}', 'age': age, 'sex': sex,
                               'job': job, 'need': _need(age, job), 'traits': _traits(rng), 'household': hid}
        return pid

    for n in range(households):
        hid = f'h{n + 1}'
        surname = rng.choice(SURNAMES)
        cast['households'][hid] = {'name': f'the {surname} household', 'home': 'village', 'surname': surname, 'stock': {}}
        shape = _pick(rng, SHAPES)
        members = []
        if shape in ('nuclear', 'extended'):
            a = rng.randint(20, 45)
            husband, wife = person(hid, 'm', a + rng.randint(0, 6)), person(hid, 'f', a)
            cast['kin'].append([husband, wife, 'spouse'])
            members += [husband, wife]
            children = [person(hid, rng.choice('mf'), rng.randint(0, min(16, a - 18))) for _ in range(rng.choice([0, 1, 2, 2, 3, 3, 4, 5]))]
            for c in children:
                cast['kin'] += [[husband, c, 'parent'], [wife, c, 'parent']]
            for i, c in enumerate(children):
                cast['kin'] += [[c, d, 'sibling'] for d in children[i + 1:]]
            members += children
            if shape == 'extended':
                elder = person(hid, rng.choice('mf'), rng.randint(62, 80))
                cast['kin'].append([elder, rng.choice([husband, wife]), 'parent'])
                members.append(elder)
        elif shape == 'single':
            members.append(person(hid, rng.choice('mf'), rng.randint(18, 60)))
        elif shape == 'widowed':
            members.append(person(hid, rng.choice('mf'), rng.randint(60, 82)))
        elif shape == 'siblings':
            a, b = person(hid, rng.choice('mf'), rng.randint(16, 40)), person(hid, rng.choice('mf'), rng.randint(16, 40))
            cast['kin'].append([a, b, 'sibling'])
            members += [a, b]
        else:
            a, b = person(hid, 'm', rng.randint(60, 75)), person(hid, 'f', rng.randint(58, 72))
            cast['kin'].append([a, b, 'spouse'])
            members += [a, b]
        cast['households'][hid]['members'] = members
    # One steward: the most cautious adult of middle age.
    adults = [p for p, v in cast['people'].items() if 30 <= v['age'] < 60]
    if adults:
        steward = max(adults, key=lambda p: cast['people'][p]['traits']['caution'])
        cast['people'][steward]['job'] = 'steward'
        cast['people'][steward]['need'] = 'adult'
    # Married-out kin: siblings living in other households.
    grown = [p for p, v in cast['people'].items() if 18 <= v['age'] < 60]
    for _ in range(len(cast['households']) // 3):
        a, b = rng.sample(grown, 2) if len(grown) >= 2 else (None, None)
        if a and cast['people'][a]['household'] != cast['people'][b]['household']:
            cast['kin'].append([a, b, 'sibling'])
    # Elders living apart have a grown child in another household.
    for p, v in cast['people'].items():
        if v['age'] >= 60:
            elsewhere = [q for q in grown if cast['people'][q]['household'] != v['household']
                         and 18 <= v['age'] - cast['people'][q]['age'] <= 45]
            if elsewhere:
                cast['kin'].append([p, rng.choice(elsewhere), 'parent'])
    # Friendships and rivalries between everyone over 16.
    seen = set()
    social = [p for p, v in cast['people'].items() if v['age'] >= 16]
    for p in social:
        grown_pool = social
        for _ in range(rng.randint(2, 4)):
            q = rng.choice(grown_pool)
            key = tuple(sorted((p, q)))
            if q != p and key not in seen:
                seen.add(key)
                cast['affinity'].append([p, q, rng.randint(20, 70)])
        if rng.random() < 0.25:
            q = rng.choice(grown_pool)
            key = tuple(sorted((p, q)))
            if q != p and key not in seen:
                seen.add(key)
                cast['affinity'].append([p, q, -rng.randint(10, 40)])
    # Stores, tools and fields sized to each household.
    cycle_kcal = materials.crop_plan('barley', 100)['harvest_g'] * materials.data()['materials']['barley']['food']['kcal_per_kg'] // 1000
    for hid, h in cast['households'].items():
        need = sum(materials.daily_need(cast['people'][p]['need']) for p in h['members'])
        farmer = any(cast['people'][p]['job'] == 'farmer' for p in h['members'])
        crop = _pick(rng, CROPS) if farmer else rng.choice(['barley', 'rye', 'wheat', 'oats'])
        h['crop'] = crop
        days = rng.randint(30, 60)
        # Stored food: mostly the household's grain or pulse, some pulses and roots.
        mix = {crop: 75, 'pulses' if crop != 'pulses' else 'oats': 13, rng.choice(['onions', 'turnips']): 12}
        for food, share in mix.items():
            h['stock'][food] = h['stock'].get(food, 0) + materials.grams_for_kcal(food, need * days * share // 100)
        for p in h['members']:
            for tool in TOOLS[cast['people'][p]['job']]:
                h['stock'][tool] = h['stock'].get(tool, 0) + 1
        # Wealth class: goods worth between this tier's threshold and the next one's.
        import buildings
        tiers = buildings.data()['affluence_tiers']
        cls = _pick(rng, WEALTH)
        order = buildings.TIER_ORDER
        low = tiers[cls]
        high = tiers[order[order.index(cls) + 1]] if cls != 'wealthy' else tiers['wealthy'] * 3
        target = rng.randint(low, high - 1) if high > low else low
        values = materials.data()['value_in_barley']['per_kg']
        have = buildings.value(h['stock'])
        for good, share in WEALTH_GOODS.items():
            extra = max(0, target - have) * share // 100
            if extra:
                h['stock'][good] = h['stock'].get(good, 0) + extra * 1000 // values[good]
        h['wealth_class'] = cls
        for kind, low, high in HERDS[cls]:
            n = rng.randint(low, high)
            if n:
                h['stock'][kind] = n
        winter_hay = sum(h['stock'].get(k, 0) * g for k, g in (('cow', 9000), ('ox', 10000), ('sheep', 1500),
                                                                ('goat', 1500), ('horse', 10000))) * 125
        if winter_hay:
            h['stock']['hay'] = winter_hay
        import money
        pence = rng.randint(*MONEY_PENCE[cls])
        coins = pence * money.currency(currency)['base_per_kg_barley'] * 4  # a penny buys about 4 kg of barley
        if coins:
            h['stock']['money'] = coins
        if cls in ('comfortable', 'wealthy'):
            h['stock']['cheese'] = h['stock'].get('cheese', 0) + rng.randint(2000, 8000)
            h['stock']['salt_pork'] = h['stock'].get('salt_pork', 0) + rng.randint(3000, 12000)
        fields = []
        if farmer:
            plan = materials.crop_plan(crop, 100)
            per_100 = plan['harvest_g'] * materials.data()['materials'][crop]['food']['kcal_per_kg'] // 1000
            area = -(-need * 30 * 13 // 10 * 100 // per_100 // 50) * 50
            fields.append({'area_m2': area, 'crop': crop, 'sown_day': -rng.randint(0, 25)})
        if rng.random() < 0.7:
            fields.append({'area_m2': 100, 'crop': _pick(rng, GARDEN), 'sown_day': -rng.randint(0, 20)})
        if fields:
            cast['fields'][hid] = fields
        del h['members'], h['surname']
    people_n = len(cast['people'])
    cast['areas'] = {'village': {'forage_g': 0}, 'commons': {'forage_g': 0},
                     'woods': {'forage_g': 6000 * people_n, 'regrow_g_per_day': 300 * people_n},
                     'reedbed': {'forage_g': 1500 * people_n, 'regrow_g_per_day': 80 * people_n},
                     'fields': {'forage_g': 2000 * people_n, 'regrow_g_per_day': 100 * people_n}}
    cast['trader_scale'] = max(1, people_n // 11)
    import buildings
    import animals
    cast['layout'] = buildings.plan(cast, rng)
    _staff_workplaces(cast, rng)
    # Common pasture sized to the herds (with some room to grow), and herders for the larger herds.
    demand = sum(h['stock'].get(k, 0) * s['pasture_m2_per_head'] for h in cast['households'].values()
                 for k, s in animals.species().items())
    cast['pasture_m2'] = demand * 13 // 10
    for hid, h in cast['households'].items():
        heads = sum(h['stock'].get(k, 0) for k in animals.species() if k != 'hen')
        if heads >= 12:
            hands = [p for p, v in cast['people'].items() if v['household'] == hid and 16 <= v['age'] < 60
                     and v['job'] in ('farmer', 'forager', 'woodcutter', 'hurdler', 'thatcher')]
            if hands:
                herder = min(hands, key=lambda p: cast['people'][p]['age'])
                cast['people'][herder]['job'] = 'herder'
                h['stock']['sickle'] = h['stock'].get('sickle', 0) + 1
    # Next season's seed, kept apart from food.
    cast['seed_stock'] = {}
    for hid, fields in cast['fields'].items():
        seeds = {}
        for f in fields:
            plan = materials.crop_plan(f['crop'], f['area_m2'])
            seeds[plan['seed']] = seeds.get(plan['seed'], 0) + plan['seed_g']
        cast['seed_stock'][hid] = seeds
    return cast


# Starting inputs for each trade, so a workshop can work from day one.
CRAFT_STOCK = {'miller': {'wheat': 120000, 'rye': 60000}, 'baker': {'flour': 60000, 'brush': 60000},
               'brewer': {'barley': 80000, 'brush': 40000}, 'collier': {'timber': 200000, 'axe': 1},
               'carpenter': {'timber': 150000, 'axe': 1}, 'smith': {'iron': 30000, 'charcoal': 60000, 'wood': 10000},
               'quarryman': {'spade': 1}, 'mason': {'stone': 300000}, 'dairymaid': {'salt': 3000},
               'butcher': {'salt': 6000, 'knife': 1}, 'tanner': {'knife': 1, 'bark': 40000}, 'weaver': {'wool': 10000},
               'handyman': {'axe': 1, 'billhook': 1, 'spade': 1, 'timber': 60000, 'thatch': 60000},
               'healer': {'knife': 1}, 'teacher': {}, 'constable': {}}
CRAFT_BUILDINGS = {'watermill': 'miller', 'windmill': 'miller', 'bakehouse': 'baker', 'brewhouse': 'brewer',
                   'charcoal_clamp': 'collier', 'carpentry': 'carpenter', 'smithy': 'smith', 'quarry': 'quarryman',
                   'dairy': 'dairymaid', 'butchers_shop': 'butcher', 'tannery': 'tanner', 'weaving_shed': 'weaver',
                   'handyman_yard': 'handyman', 'healers_cottage': 'healer', 'schoolroom': 'teacher',
                   'watch_house': 'constable'}


def _staff_workplaces(cast, rng):
    """Give each workshop in the layout its tradesperson, chosen from working adults, with starting inputs."""
    kinds = {b['type'] for b in cast['layout']['buildings'].values()}
    pool = [p for p, v in cast['people'].items() if 18 <= v['age'] < 60
            and v['job'] in ('farmer', 'forager', 'woodcutter', 'hurdler')]
    rng.shuffle(pool)
    for building, job in sorted(CRAFT_BUILDINGS.items()):
        if building not in kinds or not pool:
            continue
        worker = pool.pop()
        person = cast['people'][worker]
        person['job'] = job
        person['need'] = 'adult_heavy' if job in ('smith', 'collier', 'quarryman', 'mason', 'miller') else 'adult'
        stock = cast['households'][person['household']]['stock']
        for m, q in CRAFT_STOCK[job].items():
            stock[m] = stock.get(m, 0) + q
        if job == 'smith' and 'quarry' in kinds and pool:
            pass
    if 'quarry' in kinds and pool:
        mason = pool.pop()
        cast['people'][mason]['job'] = 'mason'
        stock = cast['households'][cast['people'][mason]['household']]['stock']
        for m, q in CRAFT_STOCK['mason'].items():
            stock[m] = stock.get(m, 0) + q
