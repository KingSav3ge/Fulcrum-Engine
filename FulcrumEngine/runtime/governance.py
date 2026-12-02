"""Community institutions that appear as a settlement grows (rule council-1).

- A hamlet has a headman; a village a village chief (reeve) and a council of 3; a town
  a mayor and a council of 5, plus one seat per 500 people above 400 (at most 12).
- Each year, and whenever a seat falls empty or the settlement changes tier, the
  heads of households choose: standing comes from how fond others are of a person,
  their age, pride, caution and wealth.
- The council meets monthly. Each councillor proposes from what they see and their
  own character: repair a failing community building, build what the settlement
  lacks, house families without homes, change the tithe, or pay for relief. The leader
  approves what has the most support and the treasury can pay for, weighted by
  their own traits. Approved work is carried out: paid repairs by the handyman,
  construction projects, or a new tithe.
- The treasury (account `treasury`) takes a toll of a twentieth of market sales and
  fines from caught thieves, and sells the commons store's surplus at market.

Every meeting is minuted: who proposed what, the support, and the decision.
"""
import buildings
import materials

DAY = 86400
TITLES = {'hamlet': 'headman', 'village': 'village chief', 'town': 'mayor'}


def _p():
    import people
    return people


def council_size(tier, population):
    if tier == 'hamlet':
        return 0
    if tier == 'village':
        return 3
    return min(12, 5 + max(0, population - 400) // 500)


def build(w):
    w['governance'] = {'tier': None, 'leader': None, 'title': None, 'council': [], 'tithe_percent': 10,
                       'minutes': [], 'founded': [], 'next_election': 0}
    w['stocks'].setdefault('treasury', {})


def _population(w):
    return sum(1 for p in w['people'].values() if p['alive'])


def _heads(w):
    P = _p()
    heads = []
    for hid in w['households']:
        adults = [p for p in P.living(w, hid) if w['people'][p]['age'] >= 18]
        if adults:
            heads.append(max(adults, key=lambda p: (w['people'][p]['age'], p)))
    return heads


def standing(w, pid, voters):
    p = w['people'][pid]
    fondness = sum(w['affinity'][v].get(pid, 0) for v in voters if v != pid)
    wealth = {'poor': 0, 'modest': 10, 'comfortable': 25, 'wealthy': 40}.get(
        w['households'][p['household']].get('wealth_class'), 0)
    return fondness + p['traits']['pride'] // 2 + p['traits']['caution'] // 4 + min(30, max(0, p['age'] - 30)) + wealth


def election(w, why):
    P = _p()
    import buildings as B
    g = w['governance']
    tier = B.settlement_tier(_population(w))
    voters = _heads(w)
    candidates = [p for p in voters if 25 <= w['people'][p]['age'] < 75 and w['people'][p]['health'] == 'well']
    if not candidates:
        return
    ranked = sorted(candidates, key=lambda p: (-standing(w, p, voters), p))
    leader = ranked[0]
    seats = council_size(tier, _population(w))
    council = [p for p in ranked[1:] if w['people'][p]['household'] != w['people'][leader]['household']][:seats]
    if g['tier'] != tier:
        g['founded'].append({'at': w['seconds'], 'tier': tier, 'title': TITLES[tier], 'council_seats': seats})
        P._notice(w, leader, 'institution', f'The settlement is now a {tier}: it chooses a {TITLES[tier]}'
                  + (f' and a council of {seats}.' if seats else '.'))
    g.update(tier=tier, leader=leader, title=TITLES[tier], council=council,
             next_election=w['seconds'] + 365 * DAY)
    P._record(w, leader, f'was chosen as {TITLES[tier]}', f'council-1: {why}; the most standing among household heads',
              council=council, kind='chosen_leader')


def day(w):
    g = w['governance']
    import buildings as B
    tier = B.settlement_tier(_population(w))
    leader_gone = g['leader'] and not w['people'][g['leader']]['alive']
    council_gone = any(not w['people'][c]['alive'] for c in g['council'])
    if g['leader'] is None or tier != g['tier'] or w['seconds'] >= g['next_election'] or leader_gone or council_gone:
        election(w, 'first choosing' if g['leader'] is None else 'the settlement grew' if tier != g['tier']
                 else 'a seat fell empty' if (leader_gone or council_gone) else 'the yearly choosing')
    if (w['seconds'] // DAY) % 30 == 15 and g['leader']:
        meeting(w)


# ---------------------------------------------------------------- the council meeting

def _proposals(w, member):
    """What a councillor (or the leader alone, in a hamlet) proposes, from what they see and their character."""
    P = _p()
    import production
    t = w['people'][member]['traits']
    out = []
    community = {k: b for k, b in w['layout']['buildings'].items() if b['owner'] == 'community'
                 and k not in w.get('community_repairs', {})}
    worst = min(community.items(), key=lambda kv: kv[1]['condition'], default=None)
    if worst and worst[1]['condition'] < 5000 and (t['caution'] >= 40 or worst[1]['condition'] < 2500):
        out.append({'kind': 'repair', 'building': worst[0], 'cost': production.wage(w, 'skilled', 40 * 3600),
                    'text': f'repair the {buildings.building(worst[1]["type"])["label"]} ({worst[1]["condition"] // 100}%)'})
    lodging = [h for h, v in w['households'].items() if v.get('lodging_with') and v['auto']]
    if lodging and t['generosity'] >= 45:
        out.append({'kind': 'help_build', 'household': lodging[0], 'cost': 0,
                    'text': f'help {w["households"][lodging[0]]["name"]} build their home'})
    tier = buildings.data()['settlement_tiers'][w['governance']['tier']]
    have = {b['type'] for b in w['layout']['buildings'].values()} | {p['type'] for p in w['projects'].values()
                                                                    if p['status'] == 'open'}
    missing = [k for k in tier['requires'] if k not in have]
    wanted = missing or ([k for k in tier['common'] if k not in have] if t['diligence'] >= 55 else [])
    if not missing and t['pride'] >= 60 and w['governance']['council'] and 'moot_hall' not in have:
        wanted = ['moot_hall'] + wanted
    if wanted:
        kind = wanted[0]
        cost = sum(buildings.cost(kind)['materials_g'].get(m, 0) * materials.data()['value_in_barley']['per_kg'].get(m, 0)
                   // 1000 for m in buildings.cost(kind)['materials_g'])
        import money
        out.append({'kind': 'build', 'building_type': kind, 'cost': cost * money.currency(w['currency'])['base_per_kg_barley'] // 1000,
                    'text': f'build a {buildings.building(kind)["label"]}'})
    store_days = P.food_kcal(w, 'commons-store') * 10 // max(1, sum(P.daily_need(w, h) for h in w['households'] if P.living(w, h)))
    g = w['governance']
    if store_days < 50 and g['tithe_percent'] < 15 and t['caution'] >= 50:
        out.append({'kind': 'tithe', 'percent': g['tithe_percent'] + 2, 'cost': 0, 'text': f'raise the tithe to {g["tithe_percent"] + 2}%'})
    elif store_days > 600 and g['tithe_percent'] > 5 and t['generosity'] >= 50:
        out.append({'kind': 'tithe', 'percent': g['tithe_percent'] - 2, 'cost': 0, 'text': f'lower the tithe to {g["tithe_percent"] - 2}%'})
    import plots
    out += plots.proposals(w, member)
    return out


def meeting(w):
    P = _p()
    import construction
    import production
    g = w['governance']
    members = g['council'] or [g['leader']]
    proposals = []
    for m in members:
        for prop in _proposals(w, m):
            same = next((x for x in proposals if x['text'] == prop['text']), None)
            if same:
                same['support'].append(m)
            else:
                proposals.append({**prop, 'by': m, 'support': [m]})
    lt = w['people'][g['leader']]['traits']
    weight = {'repair': lt['caution'], 'build': lt['pride'], 'help_build': lt['generosity'], 'tithe': lt['caution'], 'farm': lt['diligence']}
    purse = w['stocks']['treasury'].get('money', 0)
    decided = []
    for prop in sorted(proposals, key=lambda x: (-(len(x['support']) * 100 + weight[x['kind']]), x['text'])):
        if len(decided) >= 2:
            break
        if prop['cost'] > purse and prop['kind'] in ('repair', 'build', 'farm'):
            prop['decision'] = 'deferred: the treasury cannot pay'
            continue
        if prop['kind'] == 'repair' and production.hire_handyman(w, prop['building'], 'treasury', 'the council ordered it'):
            prop['decision'] = 'approved: the handyman is hired'
        elif prop['kind'] == 'build':
            construction.start(w, prop['building_type'], 'community', 'the council ordered it')
            prop['decision'] = 'approved: building begins'
        elif prop['kind'] == 'help_build':
            w['households'][prop['household']]['community_help'] = True
            prop['decision'] = 'approved: neighbours give a day a week'
        elif prop['kind'] == 'farm':
            import plots
            plots.grow(w)
            prop['decision'] = 'approved: the settlement farm grows (the treasury holds 90 days of its wages)'
        elif prop['kind'] == 'tithe':
            g['tithe_percent'] = prop['percent']
            prop['decision'] = f'approved: the tithe is now {prop["percent"]}%'
        else:
            prop['decision'] = 'not possible now'
            continue
        purse -= prop['cost'] if prop['kind'] in ('build', 'farm') else 0
        decided.append(prop)
    for prop in proposals:
        prop.setdefault('decision', 'not taken up this month')
    g['minutes'].append({'at': w['seconds'], 'leader': g['leader'], 'council': list(g['council']),
                         'proposals': [{k: v for k, v in x.items() if k in ('text', 'by', 'support', 'decision')} for x in proposals]})
    del g['minutes'][:-60]
    if decided:
        P._record(w, g['leader'], f'the {g["title"]} decided: ' + '; '.join(x['text'] for x in decided),
                  'council-1: most support and the treasury can pay', kind='council_decided')


def toll(w, coins):
    """A twentieth of market sales goes to the treasury (taken from the seller's takings)."""
    return coins // 20
