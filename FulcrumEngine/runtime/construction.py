"""Construction projects: new homes and community buildings from real materials and labour (rule build-1).

A project reserves its materials in its own stock account (`project:<id>`), from
the owner's stores, by purchase, or by gathering what can be gathered. Labour
accumulates from the people who work on it. When both are complete the materials
are consumed and the building joins the settlement's layout. Owners are a household
or the community (paid from the treasury).
"""
import abilities
import buildings
import materials

HOUR, DAY = 3600, 86400


def _p():
    import people
    return people


def start(w, kind, owner, why, *, for_household=None):
    P = _p()
    n = len(w['projects']) + 1
    key = f'project{n}'
    cost = buildings.cost(kind)
    w['projects'][key] = {'type': kind, 'owner': owner, 'for': for_household, 'needed': dict(cost['materials_g']),
                          'fittings': dict(cost['fittings']), 'labour_left': cost['labour_seconds'], 'started': w['seconds'],
                          'status': 'open', 'why': why}
    w['stocks']['project:' + key] = {}
    P._record(w, owner if owner in w['people'] else (P.living(w, owner)[0] if owner in w['households'] and P.living(w, owner) else 'community'),
              f'began building a {buildings.building(kind)["label"]}', f'build-1: {why}', project=key, kind='began_building')
    return key


def _payer(w, project):
    return project['owner'] if project['owner'] in w['households'] else 'treasury'


def _secure(w, key, person):
    """Bring materials into the project: from the owner's stock, by purchase, then by gathering. Returns labour spent."""
    P = _p()
    import production
    project = w['projects'][key]
    account = 'project:' + key
    payer = _payer(w, project)
    for m, g in list(project['needed'].items()) + list(project['fittings'].items()):
        have = w['stocks'][account].get(m, 0)
        short = g - have
        if short <= 0:
            continue
        if payer in w['households']:
            spare = w['stocks'][payer].get(m, 0)
            move = min(short, spare)
            if move:
                P._move(w, payer, account, m, move, 'materials for building')
                short -= move
        if short > 0:
            short -= production.procure(w, payer, m, short, into=account, why='bought materials for building')
        if short > 0:
            household = w['people'][person]['household']
            labour = production._gather_for_into(w, household, account, m, short)
            if labour:
                return labour
    return 0


def ready(w, key):
    project = w['projects'][key]
    account = w['stocks']['project:' + key]
    return all(account.get(m, 0) >= g for m, g in {**project['needed'], **project['fittings']}.items())


def work_hour(w, person, key):
    """An hour on a project: gather or secure materials first, then build."""
    P = _p()
    project = w['projects'][key]
    if project['status'] != 'open':
        return False
    p = w['people'][person]
    p['location'] = 'building site'
    if not ready(w, key):
        labour = _secure(w, key, person)
        if labour:
            project.setdefault('gathering_left', 0)
            project['gathering_left'] += labour - HOUR
            return True
        if not ready(w, key):
            return False
    if project.get('gathering_left', 0) > 0:
        project['gathering_left'] -= HOUR
        return True
    project['labour_left'] -= abilities.effective(w, person, 'work', 'construction', HOUR)
    if project['labour_left'] <= 0:
        _finish(w, key)
    return True


def _finish(w, key):
    P = _p()
    project = w['projects'][key]
    account = 'project:' + key
    for m, g in {**project['needed'], **project['fittings']}.items():
        P._consume(w, account, m, g)
    for m, q in list(w['stocks'][account].items()):  # leftovers return to the payer
        if q:
            P._move(w, account, _payer(w, project) if _payer(w, project) in w['stocks'] else 'treasury', m, q, 'leftover materials')
    bkey = f'b{len(w["layout"]["buildings"]) + 1}'
    while bkey in w['layout']['buildings']:
        bkey += 'x'
    owner = project['for'] or project['owner']
    w['layout']['buildings'][bkey] = {'type': project['type'], 'owner': owner if owner in w['households'] else 'community',
                                      'condition': 10000, 'built_at': w['seconds']}
    if project['for'] and project['for'] in w['households']:
        h = w['households'][project['for']]
        h['home_building'] = bkey
        h['home'] = 'village'
        h.pop('lodging_with', None)
        h.pop('community_help', None)
    project['status'] = 'done'
    project['done_at'] = w['seconds']
    P._record(w, 'community' if owner not in w['households'] else P.living(w, owner)[0] if P.living(w, owner) else owner,
              f'finished building a {buildings.building(project["type"])["label"]}', 'build-1: materials and labour complete',
              project=key, building=bkey, kind='finished')


def open_projects(w, *, owner=None):
    return [k for k, p in w['projects'].items() if p['status'] == 'open' and (owner is None or p['owner'] == owner or p['for'] == owner)]
