"""Community work: a monthly work day and paid labourers (rules workday-1 and labour-hire-1).

Adopted by the user on 1 December 2026. Community buildings decay like homes, and
community building projects need labour. Two kinds of worker now do that work:

- **The work day (`workday-1`).** Once a month the settlement's leader calls a work
  day when a community building is below its repair threshold or a community
  project is open. Each household holding enough food sends its most diligent able
  adult for the working hours, unpaid.
- **Paid labourers (`labour-hire-1`).** On other days, while a community project
  is open or a community building has fallen below 50% (work the monthly day is not
  keeping up with) and the treasury can pay, the leader hires a few able adults
  from households short of food (or poor). The treasury pays each a labourer's
  wage for the hours worked at the end of the working day.

Both repair the worst community building first, then work on open community
projects. A repair spends the building's yearly upkeep materials and labour in
proportion to the condition restored, like a home repair (upkeep-1): the treasury
buys materials it lacks, and the worker gathers what can be gathered (paid in
labour time). A material nobody can supply limits how much is restored.
Settings: data/production.json `community_work`.
"""
HOUR, DAY = 3600, 86400


def _p():
    import people
    return people


def spec():
    import production
    return production.data()['community_work']


def build(w):
    w.setdefault('community_repairs', {})  # building -> {'restore', 'labour_left', 'started'}
    w.setdefault('community_today', {})    # person -> 'work day' | 'hired'
    w.setdefault('community_hours', {})    # hired person -> seconds worked today, paid at day's end


def _needing_repair(w):
    """Community buildings below the threshold, worst first. One queued for the handyman but not
    yet begun is included: whoever reaches it first does the work."""
    queued = {j['building'] for j in w['repair_jobs'] if j['worked'] or j['payer'] != 'treasury'}
    rows = [(b['condition'], k) for k, b in w['layout'].get('buildings', {}).items()
            if b['owner'] == 'community' and b['condition'] < spec()['repair_below'] and k not in queued
            and b.get('unrepairable_until', -1) <= w['seconds']]
    return [k for _, k in sorted(rows)]


def buy_from_trader(w):
    """While the trader is here, the treasury buys materials for community repairs that no one
    in the settlement can supply (lead: user decision, 1 December 2026), as far as it can pay."""
    P = _p()
    import buildings
    import production
    u = production.data()['upkeep']
    wanted = {}
    for key in _needing_repair(w):
        b = w['layout']['buildings'][key]
        restore = u['condition_max'] - b['condition']
        for m, g in buildings.building(b['type'])['upkeep_per_year']['materials_g'].items():
            wanted[m] = wanted.get(m, 0) + g * restore // u['condition_max']
    leader = w['governance'].get('leader')
    for m, g in sorted(wanted.items()):
        short = min(g - w['stocks']['treasury'].get(m, 0), w['stocks']['trader'].get(m, 0))
        if short <= 0:
            continue
        purse = w['stocks']['treasury'].get('money', 0)
        cost = P._price(w, m, short)
        if cost > purse:
            import money
            short = money.quantity_for(m, purse, w['currency'])
            cost = P._price(w, m, short)
        if short <= 0 or cost > purse:
            continue
        P._move(w, 'trader', 'treasury', m, short, 'the treasury bought materials for community repairs')
        P._pay(w, 'treasury', 'trader', cost, 'the treasury bought materials for community repairs')
        for b in w['layout']['buildings'].values():
            b.pop('unrepairable_until', None)  # try again with what has arrived
        if leader:
            P._record(w, leader, f'bought {materials_display(m, short)} from the trader for community repairs',
                      f'local-supply-1: nobody here can supply it; {P._display_money(w, cost)} from the treasury', kind='treasury_bought')


def materials_display(material, quantity):
    import materials
    return materials.display(material, quantity)


def work_waiting(w):
    import construction
    return bool(w['community_repairs'] or _needing_repair(w) or construction.open_projects(w, owner='community'))


def _start_repair(w, key, person):
    """Secure materials for a community repair; returns True if any condition can be restored."""
    P = _p()
    import buildings
    import production
    u = production.data()['upkeep']
    b = w['layout']['buildings'][key]
    upkeep = buildings.building(b['type'])['upkeep_per_year']
    restore = u['condition_max'] - b['condition']
    need = {m: g * restore // u['condition_max'] for m, g in upkeep['materials_g'].items()}
    gathering = 0
    for m, g in need.items():
        have = w['stocks']['treasury'].get(m, 0)
        if have < g:
            have += production.procure(w, 'treasury', m, g - have, why='the treasury bought materials for a community repair')
        if have < g:
            gathered = production._gather_for_into(w, w['people'][person]['household'], 'treasury', m, g - have)
            gathering += gathered
    fraction = min([u['condition_max']] + [w['stocks']['treasury'].get(m, 0) * u['condition_max'] // g
                                           for m, g in need.items() if g])
    gained = restore * fraction // u['condition_max']
    label = buildings.building(b['type'])['label']
    if gained <= 0:
        b['unrepairable_until'] = w['seconds'] + 30 * DAY
        short = [m for m, g in need.items() if g and w['stocks']['treasury'].get(m, 0) < g]
        P._record(w, person, f'could not repair the {label}', 'workday-1: nobody can supply ' + ', '.join(short),
                  building=key, kind='repair_blocked')
        return False
    for m, g in need.items():
        use = g * fraction // u['condition_max']
        if use:
            P._consume(w, 'treasury', m, use)
    labour = upkeep['labour_seconds'] * gained // u['condition_max'] + gathering
    w['repair_jobs'][:] = [j for j in w['repair_jobs'] if j['building'] != key]  # not yet begun by the handyman
    w['community_repairs'][key] = {'restore': gained, 'labour_left': max(HOUR, labour), 'started': w['seconds']}
    return True


def _finish_repair(w, key, person):
    P = _p()
    import buildings
    job = w['community_repairs'].pop(key)
    b = w['layout']['buildings'][key]
    before = b['condition']
    b['condition'] += job['restore']
    b.pop('ruinous', None)
    P._record(w, person, f'finished repairing the {buildings.building(b["type"])["label"]}',
              f'workday-1: condition {before // 100}% to {b["condition"] // 100}%', building=key, kind='repaired')


def work_hour(w, person):
    """An hour of community work: the repair under way, the worst building, then an open project."""
    import construction
    p = w['people'][person]
    for key in list(w['community_repairs']):
        job = w['community_repairs'][key]
        p['location'] = 'repair site'
        job['labour_left'] -= HOUR
        if job['labour_left'] <= 0:
            _finish_repair(w, key, person)
        return True
    for key in _needing_repair(w):
        if _start_repair(w, key, person):
            p['location'] = 'repair site'
            return True
    for key in construction.open_projects(w, owner='community'):
        if construction.work_hour(w, person, key):
            return True
    return False


def _candidate(w, household):
    P = _p()
    import construction
    able = [q for q in P._able(w, household) if not w['people'][q].get('repairing')]
    if not able or construction.open_projects(w, owner=household):
        return None
    return max(able, key=lambda q: (w['people'][q]['traits']['diligence'], q))


def morning(w):
    """Call the work day, or hire labourers, for today."""
    P = _p()
    import production
    s = spec()
    w['community_today'] = {}
    leader = w['governance'].get('leader')
    if leader and w['people'][leader]['alive'] and w.get('relief_work'):
        _relief(w, leader)
    if not leader or not w['people'][leader]['alive'] or not work_waiting(w):
        return
    day = w['seconds'] // DAY
    repairs, projects = len(_needing_repair(w)) + len(w['community_repairs']), None
    import construction
    projects = len(construction.open_projects(w, owner='community'))
    if day % s['work_day_every_days'] == s['work_day_offset_days']:
        sent = []
        for household, h in w['households'].items():
            if h['auto'] and P.living(w, household) and P.food_days_x10(w, household) >= s['work_day_min_food_days_x10']:
                worker = _candidate(w, household)
                if worker and worker not in w['community_today']:
                    w['community_today'][worker] = 'work day'
                    sent.append(worker)
        if sent:
            P._record(w, leader, 'called a community work day',
                      f'workday-1: {repairs} community buildings need repair, {projects} community projects open; '
                      f'{len(sent)} households each send one adult, unpaid', workers=len(sent), kind='called_work_day')
        return
    behind = [k for k in _needing_repair(w) if w['layout']['buildings'][k]['condition'] < s['labourers_for_repairs_below']]
    if not projects and not behind and not w['community_repairs']:
        return  # the monthly work day keeps up; the treasury keeps its money
    day_wage = production.wage(w, s['labourer_wage'], 8 * HOUR)
    purse = w['stocks']['treasury'].get('money', 0)
    places = min(s['labourers_max_per_day'], purse // day_wage if day_wage else 0)
    if places <= 0:
        return
    wanting = sorted((h for h, v in w['households'].items() if v['auto'] and P.living(w, h)
                      and (P.food_days_x10(w, h) < s['labourer_household_food_days_x10_below']
                           or v.get('wealth_class') == 'poor')),
                     key=lambda h: (P.food_days_x10(w, h), h))
    hired = []
    for household in wanting:
        if len(hired) >= places:
            break
        worker = _candidate(w, household)
        if worker and worker != leader and worker not in w['community_today']:
            w['community_today'][worker] = 'hired'
            hired.append(worker)
    if hired:
        P._record(w, leader, f'hired {len(hired)} labourers for community work',
                  f'labour-hire-1: {repairs} community buildings need repair, {projects} community projects open; '
                  f'the treasury holds {P._display_money(w, purse)}; a labourer\'s wage by the hour', workers=hired, kind='hired_community_labour')


def _relief(w, leader):
    """Relief work (region-settle-5, PROPOSED 4 December 2026, not adopted): while a household with an able adult
    holds under `below_food_days` of food and the treasury can pay, the leader hires one adult from it for the day at
    a labourer's wage. They repair community buildings if any need it; otherwise they work on the roads and
    ditches, which the engine does not model as goods. Numbers: the profile's 'relief_work'."""
    P = _p()
    import production
    r = w['relief_work']
    day_wage = production.wage(w, spec()['labourer_wage'], 8 * HOUR)
    places = w['stocks']['treasury'].get('money', 0) // day_wage if day_wage else 0
    if places <= 0:
        return
    hungry = sorted((P.food_days_x10(w, h), h) for h, v in w['households'].items()
                    if v['auto'] and P.living(w, h) and P.food_days_x10(w, h) < r['below_food_days'] * 10)
    hired = []
    for _, household in hungry:
        if len(hired) >= places:
            break
        worker = _candidate(w, household)
        if worker and worker != leader:
            w['community_today'][worker] = 'relief'
            hired.append(worker)
    if hired:
        P._record(w, leader, f'hired {len(hired)} hungry people for relief work',
                  f'relief work (region-settle-5, proposed): households with under {r["below_food_days"]} days of food '
                  f'and an able adult; a labourer\'s wage from the treasury', workers=hired, kind='hired_relief_work')


def hour(w, person, hour_of_day):
    """True if the person spent this hour on community work."""
    P = _p()
    import production
    role = w['community_today'].get(person)
    if not role or not P._in_hours(hour_of_day, spec()['hours']) or w['people'][person]['health'] != 'well':
        return False
    if not work_hour(w, person):
        if role != 'relief':
            del w['community_today'][person]  # nothing left to do: back to their own work
            return False
        w['people'][person]['location'] = 'roads and ditches'
    if role in ('hired', 'relief'):  # relief work with no repair to do goes on the roads and ditches
        w['community_hours'][person] = w['community_hours'].get(person, 0) + HOUR
    return True


def pay_labourers(w):
    """At the end of the working day the treasury pays each hired labourer for the hours worked."""
    P = _p()
    import production
    for person, seconds in sorted(w['community_hours'].items()):
        owed = production.wage(w, spec()['labourer_wage'], seconds)
        pay = min(owed, w['stocks']['treasury'].get('money', 0))
        if pay:
            P._pay(w, 'treasury', w['people'][person]['household'], pay, 'paid for community labour')
        if pay < owed:
            P._record(w, w['governance'].get('leader') or person, 'could not pay a labourer in full',
                      f'labour-hire-1: owed {P._display_money(w, owed)}, the treasury held {P._display_money(w, pay)}',
                      worker=person, kind='labour_unpaid')
    w['community_hours'] = {}
