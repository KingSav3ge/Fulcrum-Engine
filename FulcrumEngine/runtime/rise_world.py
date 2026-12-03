"""The Rise of... You on the living duchy (profile rise-world-1, stage R5, 2 December 2026, PROVISIONAL).

A game is the First Duchy living day by day (every settlement, the city, the carriers, migration), with
Greywater Reach placed in it around the authored characters (Steward Elin, Oren and Mira, from
greywater_cast.json), and the player's household founding its own place on a lawful grant within a day's walk
of the Reach. Numbers: data/rise_world.json (Claude's, for review); the start is the recommended option on the
card of 2 December 2026.

What the engine offers the app (see docs/engine/RISE_WORLD_API.md):

- new_game(options) -> game; save(game, path) and load(path) (gzip JSON).
- command(game, request_id, verb, **args): every change goes through here. Verbs: 'wait' (hours, days, or
  until something happens), 'act' (free text, freetext-1 with Grounded contests), 'go' (to another
  settlement by road and back home), 'routine' (the founder follows the household's routine while time
  passes, or holds still). Each command gets a receipt and is kept in the game's log; a request id is played
  once (a retry returns the same receipt); a command that fails changes nothing (atomic rejection).
- replay(options, log) -> game: the same game again from its start and its log (the engine is replayable:
  every uncertain outcome is a chance.py draw from the world's seed).
- Views limited to what the player's characters know (C1.3): household(game), people(game), map(game),
  market(game), council(game), what_happened(game, since_day=None).

The engine alone decides outcomes. A player's words are an attempt; the world answers.
"""
import copy
import gzip
import json
import math
from functools import lru_cache
from pathlib import Path

import duchy
import freetext
import materials
import people as P
import region
import region_grant
import region_roads
import region_settlement as RS
import region_support as S
import region_trade
import settlement_gen

DATA = Path(__file__).resolve().parents[1] / 'data'
DAY, HOUR = 86400, 3600
PLAYER_SID, REACH_SID = 'home', 'reach'
SCHEMA = 'fulcrum-rise-world-1'


DEFAULT_PROFILE = 'rise-world-2'


@lru_cache(maxsize=1)
def data():
    d = json.loads((DATA / 'rise_world.json').read_text(encoding='utf-8'))
    assert d['schema_version'] == 1
    for name, prof in list(d['profiles'].items()):  # a profile can be another with changes ('based_on')
        if 'based_on' in prof:
            d['profiles'][name] = {**d['profiles'][prof['based_on']], **prof}
    return d


def spec(game_or_profile=DEFAULT_PROFILE):
    name = game_or_profile['profile'] if isinstance(game_or_profile, dict) else game_or_profile
    return data()['profiles'][name]


# ---------------------------------------------------------------- setting up

def _reach_cast(sp, seed):
    """Greywater Reach: generated households around the authored ones, Elin its steward."""
    rs = sp['reach']
    cast = settlement_gen.generate(f'{seed}:reach', rs['generated_households'], name=rs['name'])
    authored = json.loads((DATA / rs['authored_cast']).read_text(encoding='utf-8'))
    taken = {p['name'].split()[0] for p in authored['people'].values()}
    spare = [g for g in settlement_gen.GIVEN_F + settlement_gen.GIVEN_M if g not in taken]
    for n, (pid, p) in enumerate(sorted(cast['people'].items())):
        if p['job'] == 'steward':
            p['job'] = 'farmer'  # the authored steward takes office
        first, _, rest = p['name'].partition(' ')
        if first in taken:  # one Elin in the Reach: a generated namesake takes another name
            pool = [g for g in spare if (g in settlement_gen.GIVEN_F) == (p['sex'] == 'f')] or spare
            p['name'] = f'{pool[n % len(pool)]} {rest}'.strip()
    for hid, h in authored['households'].items():
        members = [pid for pid, p in authored['people'].items() if p['household'] == hid]
        need = sum(materials.daily_need(authored['people'][p]['need']) for p in members)
        stock = dict(h['stock'])
        stock.pop('forage', None)
        crop = 'barley'
        stock[crop] = max(stock.get(crop, 0), materials.grams_for_kcal(crop, need * rs['authored_days_of_food']))
        cast['households'][hid] = {'name': h['name'], 'home': 'village', 'stock': stock,
                                   'wealth_class': rs['authored_wealth'].get(hid, 'modest')}
        plan = materials.crop_plan(crop, 100)
        per_100 = plan['harvest_g'] * materials.data()['materials'][crop]['food']['kcal_per_kg'] // 1000
        area = -(-need * 30 * 13 // 10 * 100 // per_100 // 50) * 50
        cast['fields'][hid] = [{'area_m2': area, 'crop': crop, 'sown_day': -10}]
        cast['seed_stock'][hid] = {crop: materials.crop_plan(crop, area)['seed_g']}
    for pid, p in authored['people'].items():
        cast['people'][pid] = {k: copy.deepcopy(v) for k, v in p.items()}
    cast['kin'] += [list(k) for k in authored['kin']]
    cast['affinity'] += [list(a) for a in authored.get('affinity', [])]
    cast['trader_scale'] = max(1, len(cast['people']) // 11)
    return cast


def _founder_cast(sp, seed, choices):
    fh = sp['founder_household']
    hid = 'founder-home'
    cast = {'schema_version': 1, 'id': f'rise-world:{seed}:founder', 'name': choices.get('settlement_name', 'the clearing'),
            'status': 'the player household', 'currency': 'medieval_english',
            'households': {hid: {'name': choices.get('household_name', 'your household'), 'home': 'village',
                                 'stock': dict(fh['stock']), 'wealth_class': fh['wealth_class']}},
            'people': {}, 'kin': [], 'affinity': [], 'fields': {hid: [{'area_m2': fh['field_m2'], 'crop': 'barley',
                                                                       'sown_day': 0}]},
            'seed_stock': {hid: dict(fh['seed'])}, 'founded_during_play': True}
    me = fh['founder']
    traits = me['traits']
    cast['people']['founder'] = {'name': choices.get('founder_name', 'You'), 'age': choices.get('founder_age', me['age']),
                                 'sex': choices.get('founder_sex', me['sex']), 'job': me['job'], 'need': 'adult',
                                 'traits': dict(choices.get('founder_traits', traits)), 'household': hid}
    for n, c in enumerate(fh['company'][choices.get('company', 'solo')]):
        pid = f'company{n + 1}'
        need = 'child' if c['job'] == 'child' else 'adult'
        cast['people'][pid] = {'name': c['name'], 'age': c['age'], 'sex': c['sex'], 'job': c['job'], 'need': need,
                               'traits': dict(traits), 'household': hid}
        kin = c.get('kin', 'sibling')
        cast['kin'].append(['founder', pid, {'child': 'parent'}.get(kin, kin)])
    people_n = len(cast['people'])
    cast['areas'] = {'village': {'forage_g': 0}, 'commons': {'forage_g': 0}}
    for area, v in fh['wild_food_per_person'].items():
        cast['areas'][area] = {k: q * people_n for k, q in v.items()}
    cast['trader_scale'] = 1
    cast['layout'] = {'tier': 'hamlet', 'buildings': {}, 'roads': {}}  # nothing built yet: the household camps
    cast['pasture_m2'] = 0
    return cast


def best_site_near(r, origin, km, people_count, settlements):
    """The lawful site with water within km of a cell whose land feeds the most people, or None."""
    n = r['side_cells']
    side_km = math.isqrt(r['cell_m2']) / 1000
    supply = [S.cell_supply(r, i, c['cover']) for i, c in enumerate(r['cells'])]
    per_person = S._land_per_person(r, supply)
    best = None
    for i in range(len(r['cells'])):
        if ((i % n - origin % n) ** 2 + (i // n - origin // n) ** 2) * side_km * side_km > km * km:
            continue
        if not region_grant._wet(r, i) or not S.may_found(r, settlements, i, per_person, people_count):
            continue
        reach = RS._reach(r, i)
        fed = S._people(sum(supply[j]['food_kcal'] for j in reach), sum(supply[j]['fuel_g'] for j in reach))['people']
        if best is None or (fed, -i) > (best[0], -best[1]):
            best = (fed, i)
    return best


def new_game(options=None):
    """A new game. options: profile, seed, founder_name, household_name, settlement_name, company ('solo',
    'sibling', 'family'), grant_cell (a cell index for the grant, else the best lawful site near the Reach),
    settlement_profiles ({'settle', 'carrier', 'economy'}), city_people."""
    options = dict(options or {})
    sp = spec(options.get('profile', DEFAULT_PROFILE))
    seed = options.get('seed', 'rise-world-1')
    profiles = {**sp['settlement_profiles'], **options.get('settlement_profiles', {})}
    rules = {**sp['rules'], 'economy': profiles['economy']}
    r = duchy.build(sp['duchy'])
    places = {}
    city_people = options.get('city_people', sp['city_people'])
    for s in r['settlements']:
        if s.get('reserved'):
            if not city_people:
                continue
            hh = max(1, city_people * 100 // duchy.people_per_household_x100())
            s.update(reserved=False, level='city', name='the City', households=hh, people=city_people,
                     settlement_seed=f'{sp["duchy"]}-city')
            cast = settlement_gen.generate(s['settlement_seed'], hh, name=s['name'])
        else:
            cast = duchy.cast(r, s['id'])
        cast['rules'] = dict(rules)
        places[s['id']] = (cast, s['cell'])
    # Greywater Reach, on the best free site the founding rule allows
    reach = _reach_cast(sp, seed)
    reach['rules'] = dict(rules)
    reach_cell, why = RS.choose_site(r, len(reach['people']), r['settlements'])
    n = r['side_cells']
    r['settlements'].append({'id': REACH_SID, 'name': sp['reach']['name'], 'level': S.level_of(len(reach['people'])),
                             'cell': reach_cell, 'people': len(reach['people']), 'x': reach_cell % n, 'y': reach_cell // n,
                             'authored': True})
    region_roads.join_new(r, r['settlements'][-1])
    places[REACH_SID] = (reach, reach_cell)
    # the player's grant
    founder = _founder_cast(sp, seed, options)
    founder['rules'] = dict(rules)
    if options.get('grant_cell') is not None:
        g = region_grant.grant(r, r['settlements'], options['grant_cell'])
        if not g['granted']:
            raise ValueError(f'grant refused: {g["reason"]}')
        cell, grant_why = g['cell'], g['reason']
    else:
        best = best_site_near(r, reach_cell, sp['grant']['within_km'], len(founder['people']), r['settlements'])
        if best is None:
            raise ValueError('no lawful site within a day\'s walk of Greywater Reach')
        cell = best[1]
        grant_why = (f'the best lawful site with water within {sp["grant"]["within_km"]} km of {sp["reach"]["name"]}; '
                     f'its land feeds about {best[0]} people')
        region._record(r, 'grant made', grant_why, cell=cell)
    r['settlements'].append({'id': PLAYER_SID, 'name': founder['name'], 'level': 'hamlet', 'cell': cell,
                             'people': len(founder['people']), 'x': cell % n, 'y': cell // n, 'player': True,
                             'founded_day': 0})
    region_roads.join_new(r, r['settlements'][-1])
    places[PLAYER_SID] = (founder, cell)
    rw = RS.found_all(r, places, profile=profiles['settle'])
    RS.set_focus(rw, cell)
    region_trade.start(rw, profiles['carrier'])
    w = rw['places'][PLAYER_SID]['world']
    w['people']['founder']['player'] = True
    import construction
    construction.start(w, sp['founder_household']['first_project'], 'founder-home',
                       'rise-world-1: a new household on its grant needs shelter first', for_household='founder-home')
    game = {'schema': SCHEMA, 'profile': options.get('profile', DEFAULT_PROFILE), 'options': options, 'rw': rw,
            'player': {'sid': PLAYER_SID, 'pid': 'founder', 'at': PLAYER_SID, 'routine': False},
            'log': [], 'receipts': {}, 'knowledge': {}, 'seen_notices': {}, 'day': 0}
    _learn(game, 'founder', {'kind': 'grant', 'how': 'told', 'text': f'You hold a grant of land: {grant_why}.'})
    _learn(game, 'founder', {'kind': 'neighbours', 'how': 'told',
                             'text': f'{sp["reach"]["name"]} lies {_km(r, cell, reach_cell)} km away by '
                                     f'{_road_km(r, PLAYER_SID, REACH_SID)} km of road; Steward Elin keeps it.'})
    return game


def _km(r, a, b):
    n = r['side_cells']
    side = math.isqrt(r['cell_m2'])
    return round(math.hypot(a % n - b % n, a // n - b // n) * side / 1000, 1)


def _road_km(r, a, b):
    d = region_trade._road_km(r, a).get(b)
    return None if d is None else round(d, 1)


# ---------------------------------------------------------------- knowledge (C1.3)

def _learn(game, who, fact):
    k = game['knowledge'].setdefault(who, [])
    rw = game['rw']
    fact = {'day': rw['region']['day'], 'hour': _hour_of_day(game), **fact}
    k.append(fact)
    del k[:-2000]


def _hour_of_day(game):
    w = game['rw']['places'][game['player']['sid']]['world']
    return (w['seconds'] % DAY) // HOUR


PUBLIC = {'death', 'ruinous', 'moved_in', 'founded', 'recovered'}


def _absorb_notices(game):
    """What the player's household saw or was told in its settlement since last time (C1.3): notices about its
    own members or household, and public events in the settlement where the founder is."""
    pl = game['player']
    for sid in (pl['sid'], pl['at']):
        w = game['rw']['places'][sid]['world']
        start = game['seen_notices'].get(sid, 0)
        notes = w['notices']
        if start > len(notes):
            start = 0  # the notice list was trimmed (bounded logs)
        own = set(P.living(w, 'founder-home')) | {'founder-home'} if sid == pl['sid'] else set()
        for note in notes[start:]:
            mine = note.get('about') in own
            public = note['kind'] in PUBLIC and (sid == pl['at'])
            if mine or public:
                _learn(game, pl['pid'], {'kind': note['kind'], 'how': 'saw' if public and not mine else 'told',
                                         'where': sid, 'text': note['text'], 'at_seconds': note['at']})
        game['seen_notices'][sid] = len(notes)


def _carrier_news(game):
    """The carrier tells what it saw on its round this week when it calls where the player is."""
    rw = game['rw']
    if not spec(game)['news']['carrier_brings_news'] or 'trade' not in rw:
        return
    at = game['player']['at']
    hub = next((h for h, members in rw['trade']['circuits'].items() if at in members), None)
    if hub is None:
        return
    lines = []
    for sid in rw['trade']['circuits'][hub]:
        if sid == at:
            continue
        w = rw['places'][sid]['world']
        week = w['seconds'] - 7 * DAY
        deaths = sum(1 for d in w['decisions'][-400:] if d.get('kind') == 'died' and d['at'] >= week)
        hungry = sum(1 for h, v in w['households'].items() if v['auto'] and P.living(w, h) and P.food_days_x10(w, h) < 50)
        name = next(s['name'] for s in rw['region']['settlements'] if s['id'] == sid)
        if deaths or hungry:
            lines.append(f'{name}: {deaths} dead this week, {hungry} households short of food')
    for f in rw.get('growth', {}).get('founded', []):
        if rw['region']['day'] - f['day'] < 7:
            lines.append(f'{f["name"]} was founded by people from {f["from"]}')
    text = 'The carrier brings news: ' + ('; '.join(lines) if lines else 'nothing out of the ordinary on the round') + '.'
    _learn(game, game['player']['pid'], {'kind': 'news', 'how': 'told', 'where': at, 'text': text})


def what_happened(game, since_day=None, who=None):
    """What the character knows happened since a day (default: since their last command), newest last."""
    who = who or game['player']['pid']
    if since_day is None:
        since_day = game['log'][-1]['day_before'] if game['log'] else 0
    return [f for f in game['knowledge'].get(who, []) if f['day'] >= since_day]


# ---------------------------------------------------------------- time

def _world_at(game):
    return game['rw']['places'][game['player']['at']]['world']


def _one_hour(game):
    """The player's settlement lives one hour; at midnight the whole duchy closes the day."""
    rw = game['rw']
    rs = rw['places'][game['player']['sid']]
    w = rs['world']
    _live_hour(game, game['player']['sid'])
    rs['ahead_s'] = rs.get('ahead_s', 0) + HOUR
    if game['player']['at'] != game['player']['sid']:
        other = rw['places'][game['player']['at']]
        _live_hour(game, game['player']['at'])
        other['ahead_s'] = other.get('ahead_s', 0) + HOUR
    if rs['ahead_s'] >= DAY:
        _close_day(game)


def _hub_of(game, sid):
    trade = game['rw'].get('trade')
    if not trade:
        return None
    return next((h for h, members in trade['circuits'].items() if sid in members), None)


def carrier_visit_today(w):
    t = materials.data()['trader']
    return (w['seconds'] // DAY) % t['every_days'] == t['every_days'] - 1


def _live_hour(game, sid):
    """One hour of a place lived hour by hour. Under a profile with carrier_calls_at_player, the region's carrier
    calls at its arrival hour on its visit day, as it does at every other place at its day's close."""
    rw = game['rw']
    w = rw['places'][sid]['world']
    hub = _hub_of(game, sid) if spec(game).get('carrier_calls_at_player') else None
    t = materials.data()['trader']
    calls = (hub and w['conditions'].get('trader') and (w['seconds'] // HOUR) % 24 == t['arrives_hour']
             and carrier_visit_today(w))
    if not calls:
        P.advance(w, HOUR)
        return
    c = rw['trade']['carriers'][hub]
    w['carrier_in'] = c['stock']
    pays = region_trade._outside_pays(rw, c, region_trade.data()['profiles'][rw['trade']['profile']])
    if pays:
        w['carrier_pays_percent'] = pays
    for m, q in c['stock'].items():
        region_trade._add(c['ledger']['to_settlements'], m, q)
    c['stock'] = {}
    P.advance(w, HOUR)
    w.pop('carrier_pays_percent', None)
    back = w.pop('carrier_out', None)
    if back is None:
        back = w.pop('carrier_in')
    else:
        c['stats']['visits'] += 1
    for m, q in back.items():
        region_trade._add(c['stock'], m, q)
        region_trade._add(c['ledger']['from_settlements'], m, q)
    w['carrier_called'] = True  # region_trade.advance: the carrier has been here today already


def _close_day(game):
    rw = game['rw']
    region_trade.advance(rw, 1)
    game['day'] = rw['region']['day']
    w = rw['places'][game['player']['at']]['world']
    visit_day = (w['seconds'] // DAY - 1) % materials.data()['trader']['every_days'] == materials.data()['trader']['every_days'] - 1
    if visit_day:
        _carrier_news(game)


def _hold(game):
    """While time passes the founder holds still (player) unless they follow the household routine."""
    w = game['rw']['places'][game['player']['sid']]['world']
    w['people'][game['player']['pid']]['player'] = not game['player']['routine']


def _interrupted(game, before):
    stops = set(spec(game)['interrupt_on'])
    k = game['knowledge'].get(game['player']['pid'], [])
    return [f for f in k[before:] if f['kind'] in stops]


def wait(game, hours=0, days=0, until=None, max_days=30):
    """Let time pass: whole hours, whole days, or until something the player's household should hear of happens
    (until='event'), at most max_days. Returns what the player learned and whether waiting was cut short."""
    _hold(game)
    total = hours + days * 24
    if until == 'event':
        total = max_days * 24
    before = len(game['knowledge'].get(game['player']['pid'], []))
    passed = 0
    stop = []
    while passed < total:
        _one_hour(game)
        passed += 1
        _absorb_notices(game)
        stop = _interrupted(game, before)
        if stop and (until == 'event' or passed < total):
            break
    return {'hours_passed': passed, 'interrupted_by': stop, 'learned': game['knowledge'].get(game['player']['pid'], [])[before:]}


# ---------------------------------------------------------------- acts

def carrier_context(game):
    """What the founder knows of the carrier serving where they are: whether it is here now and when it calls."""
    import everyday
    pl = game['player']
    hub = _hub_of(game, pl['at'])
    if hub is None:
        return None
    w = _world_at(game)
    t = materials.data()['trader']
    stays = everyday.data()['carrier']['stays_until_hour']
    hour = (w['seconds'] // HOUR) % 24
    rw = game['rw']
    c = rw['trade']['carriers'][hub]
    here = (bool(spec(game).get('carrier_calls_at_player')) and w['conditions'].get('trader')
            and carrier_visit_today(w) and t['arrives_hour'] <= hour < stays)
    day = w['seconds'] // DAY
    next_day = day + (t['every_days'] - 1 - day % t['every_days']) % t['every_days']
    if next_day == day and hour >= stays:
        next_day += t['every_days']
    when = (f'The carrier is here until {stays}:00.' if here else
            f'The carrier is not here now. It calls every {t["every_days"]} days from {t["arrives_hour"]}:00 to {stays}:00; '
            f'next on day {next_day}' + (' (today)' if next_day == day else '') + '.')
    return {'here': here, 'when': when, 'stock': c['stock'], 'ledger': c['ledger'],
            'pays_percent': region_trade._outside_pays(rw, c, region_trade.data()['profiles'][rw['trade']['profile']])}


def _everyday_text(w, a):
    """What the founder saw of their own everyday action, in plain words."""
    verb = a['verb']
    f = (a.get('facts') or [{}])[0]
    if a['status'] in ('rejected', 'unclear'):
        return f'You could not {verb.replace("_", " ")}: {a.get("reason") or "it was not clear what you meant"}'
    h = f.get('hours', 0)
    hours = f'{h} hour' + ('' if h == 1 else 's')
    tail = f' You stopped: {f["stopped_because"]}.' if f.get('stopped_because') else ''
    if a['status'] == 'interrupted':
        tail += ' You stopped when you heard news.'
    if f.get('fact') == 'gathered':
        return f'You gathered {materials.display(f["material"], f["grams"])} of {f["material"]} in {hours}.{tail}'
    if f.get('fact') == 'built':
        left = ('The building is finished.' if f['project_status'] == 'done'
                else f'About {f["labour_left_hours"]} hours of building work remain.')
        return f'You worked {hours} on the {f["type"]}. {left}{tail}'
    if f.get('fact') == 'farmed':
        return f'You worked {hours} in the fields ({verb}).{tail}'
    if f.get('fact') == 'fetched_water':
        return f'You fetched water for {hours}; water is drawn as it is needed, so none is stored.{tail}'
    if f.get('fact') == 'rested':
        return f'You rested for {hours}.{tail}'
    if f.get('fact') == 'meal':
        if f.get('cooked_by') == a.get('actor'):
            return f'You cooked {str(f.get("dish") or "a meal").replace("_", " ")} and your household ate.'
        return 'You ate with your household' + (f' ({str(f["dish"]).replace("_", " ")}).' if f.get('dish') else '.')
    if f.get('fact') == 'ate':
        return f'You ate from the food you carried ({f["kcal"]} kcal).'
    if f.get('fact') in ('bought', 'sold'):
        return (f'You {f["fact"]} {materials.display(f["material"], f["quantity"])} of {f["material"].replace("_", " ")} '
                f'for {P._display_money(w, f["coins"])}.')
    return f'You tried to {verb.replace("_", " ")}: {a["status"]}.{tail}'


def act(game, text, request_id, interpretation=None, confirmed=False):
    """Free text from the player (freetext-1, or freetext-2 with the everyday verbs): the interpreter's reading
    (or the rule-based parser's) is reviewed against what the founder can see and own, then the engine plays
    it. Everyday actions take time: the whole duchy lives while the founder works."""
    import everyday
    w = _world_at(game)
    pid = _pid_at(game)
    interp = interpretation or freetext.parse(w, pid, text)
    interp['actor'] = pid
    ctx = {'home': game['player']['at'] == game['player']['sid'], 'carrier_fn': lambda: carrier_context(game)}

    def advance():
        before = len(game['knowledge'].get(game['player']['pid'], []))
        _one_hour(game)
        _absorb_notices(game)
        return bool(_interrupted(game, before))
    rec = freetext.resolve(w, interp, request_id, confirmed=confirmed, ctx=ctx, advance=advance)
    _hold(game)
    daily = everyday.enabled(w)
    for a in rec.get('attempts', []):
        if daily and a['verb'] in everyday.verbs():
            text = _everyday_text(w, {**a, 'actor': pid})
        else:
            text = (f'You tried to {a["verb"]}' + (f' {_name_of(w, a["target"])}' if a.get('target') else '')
                    + f': {a["status"]}.')
        _learn(game, game['player']['pid'], {'kind': 'attempt', 'how': 'saw', 'where': game['player']['at'], 'text': text})
    for s in rec.get('said', []):
        _learn(game, game['player']['pid'], {'kind': 'said', 'how': 'saw', 'where': game['player']['at'],
                                             'text': f'You said: "{s["words"]}"'})
    return rec


def _pid_at(game):
    pl = game['player']
    return pl['pid'] if pl['at'] == pl['sid'] else pl.get('visitor_pid')


def _name_of(w, pid):
    return w['people'].get(pid, {}).get('name', pid)


def go(game, to):
    """The founder walks by road to another settlement (or home). Travel takes the road's walking time; while
    away from home the founder is a visitor there, and is away from their own household."""
    rw = game['rw']
    pl = game['player']
    if to == pl['at']:
        return {'moved': False, 'reason': 'already there'}
    if to not in rw['places']:
        return {'moved': False, 'reason': f'no settlement called {to}'}
    hours = _road_hours(rw['region'], pl['at'], to)
    if hours is None:
        return {'moved': False, 'reason': 'no road leads there'}
    home = rw['places'][pl['sid']]['world']
    for _ in range(max(1, math.ceil(hours))):
        _one_hour(game)
    if pl['at'] != pl['sid']:  # leave where we are visiting
        there = rw['places'][pl['at']]['world']
        vid = pl.pop('visitor_pid')
        back = there['people'][vid]
        keep = {k: home['people'][pl['pid']][k] for k in ('household', 'location', 'player')}
        home['people'][pl['pid']].update({k: copy.deepcopy(v) for k, v in back.items() if k not in ('moved_to',)}, **keep)
        _carry_goods(rw, there, home, 'visitors', 'founder-home', 'came home with what was left')
        there['people'][vid].update(alive=False, health='dead', moved_to=pl['sid'], location='away', household='moved-away')
        there['households']['visitors']['members'].remove(vid)
        there['households'].setdefault('moved-away', {'name': 'people who moved away', 'home': 'away', 'members': [],
                                                       'auto': False, 'meal_policy': 'equal'})
        there['stocks'].setdefault('moved-away', {})
        there['households']['moved-away']['members'].append(vid)
        home['away'].pop(pl['pid'], None)
        home['people'][pl['pid']]['location'] = home['households']['founder-home']['home']
    if to != pl['sid']:
        there = rw['places'][to]['world']
        there['households'].setdefault('visitors', {'name': 'visitors', 'home': 'commons', 'members': [], 'auto': False,
                                                    'meal_policy': 'equal'})
        there['stocks'].setdefault('visitors', {})
        vid = f'visitor.{pl["pid"]}.{rw["region"]["day"]}.{len(there["people"])}'
        q = copy.deepcopy(home['people'][pl['pid']])
        q.update(household='visitors', alive=True, location=_meeting_place(there), player=True)
        there['people'][vid] = q
        there['kin'][vid] = {}
        there['affinity'][vid] = {}
        there['households']['visitors']['members'].append(vid)
        pl['visitor_pid'] = vid
        home['away'][pl['pid']] = home['seconds'] + 30 * DAY
        days = spec(game)['travel_food_days']
        need = materials.daily_need(home['people'][pl['pid']]['need']) * days
        food = {}
        for m in materials.foods(home['stocks']['founder-home']):
            if need <= 0:
                break
            g = min(home['stocks']['founder-home'][m], materials.grams_for_kcal(m, need))
            if g:
                food[m] = g
                need -= materials.kcal(m, g)
        _carry_goods(rw, home, there, 'founder-home', 'visitors', f'food for {days} days on the road', food)
    pl['at'] = to
    game['seen_notices'][to] = len(rw['places'][to]['world']['notices'])
    name = next(s['name'] for s in rw['region']['settlements'] if s['id'] == to)
    _learn(game, pl['pid'], {'kind': 'arrived', 'how': 'saw', 'where': to,
                             'text': f'You walked {hours:.1f} hours and reached {name}.'})
    return {'moved': True, 'hours': hours, 'at': to}


def _carry_goods(rw, ws, wd, src, dst, why, goods=None):
    """Goods leave one settlement's books and enter the other's (as migration carries them)."""
    goods = {m: q for m, q in (goods if goods is not None else ws['stocks'].get(src, {})).items() if q}
    carried = rw.setdefault('migration', {}).setdefault('carried', {})
    for m, q in sorted(goods.items()):
        P._consume(ws, src, m, q)
        P._produce(wd, dst, m, q)
        carried[m] = carried.get(m, 0) + q
    if goods:
        P._record(wd, None, 'goods carried in', f'rise-world-1: {why}', kind='carried_in')


def _meeting_place(w):
    """Where a visitor arrives: where the steward or headman is now, else where most people are."""
    g = w.get('governance', {})
    for pid in [g.get('leader')] + [p for p, v in w['people'].items() if v['alive'] and v['job'] == 'steward']:
        if pid and w['people'].get(pid, {}).get('alive'):
            return w['people'][pid]['location']
    counts = {}
    for p in w['people'].values():
        if p['alive']:
            counts[p['location']] = counts.get(p['location'], 0) + 1
    return max(sorted(counts), key=lambda k: counts[k]) if counts else 'village'


def _road_hours(r, a, b):
    graph = {}
    for road in r.get('roads', []):
        graph.setdefault(road['from'], []).append((road['to'], road['hours']))
        graph.setdefault(road['to'], []).append((road['from'], road['hours']))
    import heapq
    dist, heap = {a: 0}, [(0, a)]
    while heap:
        d, x = heapq.heappop(heap)
        if x == b:
            return d
        if d > dist[x]:
            continue
        for y, h in graph.get(x, []):
            if d + h < dist.get(y, 1e18):
                dist[y] = d + h
                heapq.heappush(heap, (d + h, y))
    return None


# ---------------------------------------------------------------- commands, receipts, replay (C1.2)

def ask_help(game):
    """The founder asks the council of the settlement they are visiting to sponsor their new settlement
    (sponsorship, user rule of 2 December 2026). The council votes; the engine decides."""
    import region_growth
    pl = game['player']
    if pl['at'] == pl['sid']:
        return {'asked': False, 'reason': 'go to the settlement whose council you want to ask'}
    out = region_growth.ask(game['rw'], pl['at'], pl['sid'], 'the founder')
    name = next(s['name'] for s in game['rw']['region']['settlements'] if s['id'] == pl['at'])
    if out['asked']:
        text = (f'You asked the council of {name} for help. They voted yes and gave: '
                + ', '.join(P._display_money(game['rw']['places'][pl['at']]['world'], q) if m == 'money'
                            else f'{q / 1000:.1f} kg of {m}' for m, q in sorted(out['given'].items())) if out['helped']
                else f'You asked the council of {name} for help. They voted no.')
        _learn(game, pl['pid'], {'kind': 'offer', 'how': 'saw', 'where': pl['at'], 'text': text})
    return out


VERBS = {'wait', 'act', 'go', 'routine', 'ask_help'}


def _digest(game):
    import hashlib
    rw = game['rw']
    h = hashlib.sha256()
    for sid in sorted(rw['places']):
        w = rw['places'][sid]['world']
        h.update(json.dumps([sid, w['seconds'], w['stocks'], sorted((k, p['alive'], p['health']) for k, p in w['people'].items())],
                            sort_keys=True, default=str).encode())
    return h.hexdigest()[:16]


def command(game, request_id, verb, **args):
    """Play one command. Returns its receipt. A request id is played once; a command that fails is rolled back."""
    if request_id in game['receipts']:
        return game['receipts'][request_id]
    if verb not in VERBS:
        return {'request_id': request_id, 'verb': verb, 'committed': False, 'reason': f'unknown verb {verb}'}
    snapshot = copy.deepcopy({k: v for k, v in game.items() if k != 'receipts'})
    day_before = game['rw']['region']['day']
    try:
        if verb == 'wait':
            result = wait(game, **args)
        elif verb == 'act':
            result = act(game, args['text'], request_id, args.get('interpretation'), args.get('confirmed', False))
        elif verb == 'go':
            result = go(game, args['to'])
        elif verb == 'ask_help':
            result = ask_help(game)
        else:
            game['player']['routine'] = bool(args.get('follow', True))
            _hold(game)
            result = {'routine': game['player']['routine']}
        for rs in game['rw']['places'].values():
            P.validate(rs['world'])
        region_trade.validate(game['rw'])
    except Exception as e:  # atomic rejection: nothing the command did is kept
        game.clear()
        game.update(snapshot)
        game.setdefault('receipts', {})
        receipt = {'request_id': request_id, 'verb': verb, 'args': args, 'committed': False,
                   'reason': f'{type(e).__name__}: {e}'}
        game['receipts'][request_id] = receipt
        return receipt
    committed = not (verb == 'act' and result.get('committed') is False)
    receipt = {'request_id': request_id, 'verb': verb, 'args': args, 'committed': committed, 'result': result,
               'day': game['rw']['region']['day'], 'digest': _digest(game)}
    game['receipts'][request_id] = receipt
    game['log'].append({'request_id': request_id, 'verb': verb, 'args': args, 'day_before': day_before,
                        'digest': receipt['digest']})
    return receipt


def replay(options, log):
    """The same game from its start and its log; each command must give the same digest as recorded."""
    game = new_game(options)
    for entry in log:
        r = command(game, entry['request_id'], entry['verb'], **entry['args'])
        assert r['digest'] == entry['digest'], f'replay diverged at {entry["request_id"]}'
    return game


def save(game, path):
    with gzip.open(path, 'wt', encoding='utf-8') as f:
        json.dump(game, f, separators=(',', ':'))


def load(path):
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        return json.load(f)


# ---------------------------------------------------------------- views (what the player's characters know)

def household(game):
    w = game['rw']['places'][game['player']['sid']]['world']
    hid = 'founder-home'
    stock = w['stocks'][hid]
    return {'name': w['households'][hid]['name'], 'members': [
        {'id': pid, 'name': w['people'][pid]['name'], 'age': w['people'][pid]['age'], 'job': w['people'][pid]['job'],
         'health': w['people'][pid]['health'], 'player': pid == game['player']['pid'],
         'away': pid in w['away']} for pid in w['households'][hid]['members']],
        'food_days': P.food_days_x10(w, hid) / 10,
        'stock': {m: materials.display(m, q) if hasattr(materials, 'display') else q for m, q in sorted(stock.items()) if q},
        'seed': {m: q for m, q in w['stocks'].get('seed:' + hid, {}).items() if q},
        'fields': [{'crop': f['crop'], 'area_m2': f['area_m2'], 'state': f['state']}
                   for f in w['fields'].values() if f['household'] == hid],
        'projects': [{'type': p['type'], 'status': p['status'], 'labour_left_hours': p['labour_left'] // HOUR,
                      'needed': p['needed']} for p in w['projects'].values() if p.get('for') == hid or p['owner'] == hid],
        'home': w['households'][hid].get('home_building'), 'routine': game['player']['routine'],
        'at': game['player']['at'], 'day': game['rw']['region']['day'], 'hour': _hour_of_day(game)}


def people(game):
    """The people the founder can see where they are now, and those they have met before (names only)."""
    w = _world_at(game)
    pid = _pid_at(game)
    here = freetext.present(w, pid)
    return {'here': [{'id': q, 'name': w['people'][q]['name'], 'age': w['people'][q]['age'],
                      'job': w['people'][q]['job']} for q in here],
            'at': game['player']['at']}


def map_view(game):
    rw = game['rw']
    r = rw['region']
    pl = game['player']
    return {'side_km': r['side_cells'] * math.isqrt(r['cell_m2']) // 1000,
            'you_are_at': pl['at'], 'home': pl['sid'],
            'settlements': [{'id': s['id'], 'name': s['name'], 'level': s['level'], 'x': s['x'], 'y': s['y'],
                             'road_hours_from_you': (None if s['id'] == pl['at'] else
                                                     _road_hours(r, pl['at'], s['id']))}
                            for s in r['settlements'] if s['id'] in rw['places']],
            'roads': [{'from': x['from'], 'to': x['to'], 'km': x['km'], 'hours': x['hours']} for x in r.get('roads', [])]}


def market(game):
    """What the carrier who calls where the player is carries now, at the published prices."""
    import money
    rw = game['rw']
    at = game['player']['at']
    hub = next((h for h, members in rw['trade']['circuits'].items() if at in members), None)
    if hub is None:
        return {'carrier': None}
    c = rw['trade']['carriers'][hub]
    w = rw['places'][at]['world']
    return {'carrier_of': hub, 'goods': {m: {'quantity': q, 'price_each_kg_or_item': money.price(m, 1000 if not materials.data()['materials'][m].get('item') else 1, w['currency'])}
                                         for m, q in sorted(c['stock'].items()) if q and m != 'money'}}


def council(game):
    w = _world_at(game)
    g = w.get('governance', {})
    return {'leader': _name_of(w, g.get('leader')) if g.get('leader') else None,
            'council': [_name_of(w, p) for p in g.get('council', [])],
            'treasury': w['stocks'].get('treasury', {}).get('money', 0)}
