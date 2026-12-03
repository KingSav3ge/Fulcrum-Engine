"""Births, ageing, deaths of age, marriages and new households (rule life-1).

Uncertain life events use the replayable chance draw (one draw per person, day and
event), so the same world lives the same way and nothing can be rerolled.
New couples form a new household. They move into a vacant home or lodge with
the husband's family while they build one (construction.py).
Authored annual rates for play; not historical calibration.
"""
import chance
import economy
import materials

DAY, YEAR = 86400, 365 * 86400
BIRTHS_PER_YEAR_X100 = 28           # a married woman of 18-42, about one birth every three to four years
DEATH_PER_YEAR_X100 = [(1, 15), (5, 5), (13, 1), (50, 1), (60, 2), (70, 4), (80, 9), (90, 18), (200, 40)]
# About a quarter of children die before 5; adults about 1% a year; the old far more.
MARRY_AGES = (18, 35)


def _p():
    import people
    return people


def _birthday(person_id):
    return sum(map(ord, person_id)) % 365


def _roll(w, person, event, odds_x100_per_year, *, yearly=True):
    """True with the given yearly odds, from one fixed draw for this person, day and event."""
    odds = odds_x100_per_year * 100 if yearly else odds_x100_per_year
    return chance.succeeds(min(odds, chance.SCALE), chance.draw(w['cast'], f'{event}:{person}:{w["seconds"] // DAY}', event))


def _need(age, job):
    if age < 5:
        return 'small_child'
    if age < 13:
        return 'child'
    if age >= 60:
        return 'elder'
    return 'adult_heavy' if job in ('woodcutter', 'hurdler', 'smith', 'collier', 'quarryman', 'mason', 'miller') else 'adult'


def _spouse(w, pid):
    return next((o for o, r in w['kin'][pid].items() if r == 'spouse' and w['people'][o]['alive']), None)


def day(w):
    P = _p()
    doy = (w['seconds'] // DAY) % 365
    for pid, p in list(w['people'].items()):
        if not p['alive']:
            continue
        if _birthday(pid) == doy and w['seconds'] > 0:
            p['age'] += 1
            if p['age'] == 13 and p['job'] == 'child':
                parent = next((o for o, r in w['kin'][pid].items() if r == 'child' and w['people'][o]['alive']), None)
                p['job'] = w['people'][parent]['job'] if parent and w['people'][parent]['job'] not in (
                    'steward', 'elder', 'handyman', 'healer', 'teacher', 'constable') else 'farmer'
                P._record(w, pid, f'began work as a {p["job"]}', 'life-1: came of age at 13', kind='began_work')
            if p['age'] == 13:
                import abilities
                abilities.come_of_age(w, pid)
            if p['age'] >= 65 and p['job'] not in ('elder', 'steward'):
                p['job'] = 'elder'
            p['need'] = _need(p['age'], p['job'])
            rate = next(r for limit, r in DEATH_PER_YEAR_X100 if p['age'] < limit)
            if _roll(w, pid, 'old-age', rate):
                _die(w, pid, f'life-1: died at {p["age"]}')
                continue
    _births(w)
    if doy % 30 == 0:
        _marriages(w)


def _die(w, pid, why):
    P = _p()
    p = w['people'][pid]
    p.update(alive=False, health='dead')
    P._notice(w, pid, 'death', f'{p["name"]} has died, aged {p["age"]}.')
    P._record(w, pid, 'died', why, kind='died')
    _settle_estate(w, p['household'])


def _settle_estate(w, household):
    """A household with nobody left passes its goods to the nearest kin household; its home falls vacant."""
    P = _p()
    if P.living(w, household):
        return
    heirs = {w['people'][o]['household'] for m in w['households'][household]['members'] for o in w['kin'][m]
             if w['people'][o]['alive'] and w['people'][o]['household'] != household}
    heir = sorted(heirs)[0] if heirs else 'commons-store'
    for account in (household, 'seed:' + household):
        for m, q in list(w['stocks'].get(account, {}).items()):
            if q:
                herd = w.get('herds', {}).get(household, {}).pop(m, None) if account == household else None
                if herd and heir in w['households']:
                    w['herds'].setdefault(heir, {}).setdefault(m, {'born': [], 'births_milli': 0, 'milk_until': 0,
                                                                  'underfed_days': 0})
                    w['herds'][heir][m]['born'] = sorted(w['herds'][heir][m]['born'] + herd['born'])
                to = economy.heir_for_money(w, heir) if m == 'money' else heir
                P._move(w, account, to, m, q, 'inherited' if to == heir else 'heirless coin to the treasury')
    home = w['households'][household].get('home_building')
    if home in w['layout']['buildings']:
        w['layout']['buildings'][home]['owner'] = 'vacant'
    w['households'][household]['auto'] = False
    P._record(w, heir, 'inherited a household\'s goods', f'life-1: the {w["households"][household]["name"]} has no one left', kind='inherited')


def _births(w):
    P = _p()
    import settlement_gen
    for pid, p in list(w['people'].items()):
        if not p['alive'] or p['sex'] != 'f' or not (18 <= p['age'] <= 42) or p['health'] != 'well':
            continue
        husband = _spouse(w, pid)
        if not husband or w['people'][husband]['household'] != p['household']:
            continue
        if w['seconds'] - p.get('last_birth', -YEAR) < YEAR:
            continue
        if not _roll(w, pid, 'birth', BIRTHS_PER_YEAR_X100 * 100 // 365, yearly=False):  # per day, 1/10000ths
            continue
        n = len(w['people']) + 1
        child = f'p{n}'
        while child in w['people']:
            n += 1
            child = f'p{n}'
        sex = 'f' if chance.draw(w['cast'], f'sex:{child}', 'sex') % 2 else 'm'
        names = settlement_gen.GIVEN_F if sex == 'f' else settlement_gen.GIVEN_M
        given = names[chance.draw(w['cast'], f'name:{child}', 'name') % len(names)]
        surname = w['people'][husband]['name'].split(' ')[-1]
        w['people'][child] = {'name': f'{given} {surname}', 'age': 0, 'sex': sex, 'job': 'child', 'need': 'small_child',
                              'traits': {}, 'household': p['household'], 'alive': True,
                              'location': w['households'][p['household']]['home'], 'health': 'well', 'days_starving': 0,
                              'days_ill_starving': 0, 'recovery_days': 0, 'today_kcal': 0, 'yesterday': 'fed',
                              'player': False, 'born_at': w['seconds']}
        w['households'][p['household']]['members'].append(child)
        w['kin'][child], w['affinity'][child] = {}, {}
        import abilities
        abilities.newborn(w, child, pid, husband)  # abilities-1: potentials and traits from both parents
        for parent in (pid, husband):
            w['kin'][parent][child], w['kin'][child][parent] = 'parent', 'child'
        for sib, r in list(w['kin'][pid].items()):
            if r == 'parent' and sib != child and w['people'][sib]['household'] == p['household']:
                w['kin'][sib][child] = w['kin'][child][sib] = 'sibling'
        p['last_birth'] = w['seconds']
        P._record(w, pid, f'gave birth to {given}', 'life-1: married, 18 to 42', kind='birth')
        P._notice(w, child, 'birth', f'{given} {surname} was born.')


def _marriages(w):
    """Once a month, unmarried adults who are fond of each other may marry and set up a household."""
    P = _p()
    single = [p for p, v in w['people'].items() if v['alive'] and MARRY_AGES[0] <= v['age'] <= MARRY_AGES[1]
              and not _spouse(w, p) and v['health'] == 'well' and p not in w['away'] and not v.get('player')]
    men = [p for p in single if w['people'][p]['sex'] == 'm']
    women = [p for p in single if w['people'][p]['sex'] == 'f']
    taken = set()
    for man in sorted(men):
        options = [f for f in women if f not in taken and f not in w['kin'][man]
                   and w['people'][f]['household'] != w['people'][man]['household']]
        if not options:
            continue
        bride = max(options, key=lambda f: (w['affinity'][man].get(f, 0) + w['affinity'][f].get(man, 0), f))
        fondness = w['affinity'][man].get(bride, 0) + w['affinity'][bride].get(man, 0)
        # Fondness raises the monthly odds; strangers marry too, but rarely.
        if not _roll(w, man, 'marry', 800 + max(0, fondness) * 60, yearly=False):
            continue
        taken.add(bride)
        _wed(w, man, bride)


def _new_field(w, hid, family):
    """A new household clears a field beside the family's, sized to its need, with seed from the family's store."""
    P = _p()
    family_fields = [f for f in w['fields'].values() if f['household'] == family]
    crop = family_fields[0]['crop'] if family_fields else 'barley'
    plan100 = materials.crop_plan(crop, 100)
    per_100 = plan100['harvest_g'] * materials.data()['materials'][plan100['food']]['food']['kcal_per_kg'] // 1000
    need = P.daily_need(w, hid)
    area = max(100, -(-need * 30 * 13 // 10 * 100 // per_100 // 50) * 50)
    plan = materials.crop_plan(crop, area)
    w['fields'][f'{hid}:field1'] = {'household': hid, 'area_m2': area, 'crop': crop, 'state': 'empty',
                                    'sown_at': 0, 'grow_seconds': plan['grow_seconds'], 'tend_needed': plan['labour_seconds']['tend'],
                                    'tended': 0, 'harvest_needed': plan['labour_seconds']['harvest'], 'harvest_worked': 0,
                                    'sow_needed': plan['labour_seconds']['sow'], 'sow_worked': 0}
    seed = min(plan['seed_g'], w['stocks'].get('seed:' + family, {}).get(plan['seed'], 0))
    if seed:
        P._move(w, 'seed:' + family, 'seed:' + hid, plan['seed'], seed, 'seed for a new household')


def _wed(w, man, bride):
    P = _p()
    import construction
    import buildings
    w['kin'][man][bride] = w['kin'][bride][man] = 'spouse'
    old = {man: w['people'][man]['household'], bride: w['people'][bride]['household']}
    n = len(w['households']) + 1
    hid = f'h{n}'
    while hid in w['households']:
        n += 1
        hid = f'h{n}'
    surname = w['people'][man]['name'].split(' ')[-1]
    vacant = next((k for k, b in w['layout']['buildings'].items() if b['owner'] == 'vacant'
                   and buildings.building(b['type'])['category'] == 'home'), None)
    w['households'][hid] = {'name': f'the {surname} household', 'home': 'village', 'members': [], 'auto': True,
                            'meal_policy': 'equal', 'founded_at': w['seconds']}
    if w.get('classify_new_households'):  # region-settle-4: the groom's family's class (Claude's choice, for review)
        w['households'][hid]['wealth_class'] = w['households'][old[man]].get('wealth_class', 'poor')
    w['stocks'][hid] = {}
    w['stocks']['seed:' + hid] = {}
    for person, origin in old.items():
        w['households'][origin]['members'].remove(person)
        w['households'][hid]['members'].append(person)
        w['people'][person]['household'] = hid
        # Each brings a share of their family's food (30 days of their own need) and some money.
        share = 30 * materials.daily_need(w['people'][person]['need'])
        for m in materials.foods(w['stocks'][origin]):
            if share <= 0:
                break
            grams = min(w['stocks'][origin][m], materials.grams_for_kcal(m, share))
            P._move(w, origin, hid, m, grams, 'a wedding portion')
            share -= materials.kcal(m, grams)
        coins = w['stocks'][origin].get('money', 0) // 4
        if coins:
            P._move(w, origin, hid, 'money', coins, 'a wedding portion')
        for tool in P.jobs()['jobs'][w['people'][person]['job']].get('tools', []):
            if w['stocks'][origin].get(tool, 0) > 1:
                P._move(w, origin, hid, tool, 1, 'a wedding portion')
        _settle_estate(w, origin)
    P._set_meal_policy(w, hid)
    _new_field(w, hid, old[man])
    if vacant:
        w['layout']['buildings'][vacant]['owner'] = hid
        w['households'][hid]['home_building'] = vacant
        where = 'moved into an empty home'
    else:
        w['households'][hid]['home'] = w['households'][old[man]]['home']
        w['households'][hid]['lodging_with'] = old[man]
        construction.start(w, 'hovel', hid, 'a newly married couple needs a home', for_household=hid)
        where = 'lodge with family while they build a home'
    P._record(w, man, f'married {w["people"][bride]["name"]}', f'life-1: fond of each other; they {where}', kind='married')
    P._notice(w, man, 'marriage', f'{w["people"][man]["name"]} and {w["people"][bride]["name"]} have married.')
