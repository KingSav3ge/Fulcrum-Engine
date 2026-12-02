"""Contests and injuries (proposal profiles contest-1-*; needs C5.1 and C5.2, decision U2).

Opt-in only: a cast selects a profile with `rules: {"contests": "contest-1-grounded"}`
(or forgiving, harsh, intent). Without it nothing here runs. Every number is in
data/contests.json and is Claude's PROVISIONAL figure (2 December 2026) until the user
chooses how deadly contests are (U2).

- **One draw per question.** Each blow asks "does it land?", "how bad?" and "where?";
  a wound asks "does it kill?" and "does it leave lasting harm?" once, on its crisis
  day. Every draw comes from chance.py keyed to the world state, the request id and
  a label, so a retry of the same request at the same state gives the same result
  and nothing can be rerolled.
- **Odds from published rules.** Stats, skills and traits (abilities-1), hunger,
  illness and pain, weapon and reach, surprise and position set the odds; nothing
  else does.
- **Resolve, then apply.** `fight` and `contest` only read the world and return a
  record; `apply_fight` writes it. A rejected or previewed attempt changes nothing.
- **Recorded.** Every blow, wound, death and lasting harm is recorded with its odds
  and the draw that decided it.
"""
import copy
import json
from functools import lru_cache
from pathlib import Path

import chance

DATA = Path(__file__).resolve().parents[1] / 'data'
DAY = 86400


@lru_cache(maxsize=1)
def data():
    d = json.loads((DATA / 'contests.json').read_text(encoding='utf-8'))
    validate_data(d)
    return d


def validate_data(d):
    sev = d['severities']
    assert sev == ['bruise', 'minor', 'serious', 'critical']
    classes = {w['class'] for k, w in d['weapons'].items() if k != 'note'}
    for name, prof in d['profiles'].items():
        assert set(prof['severity_weights_per_1000']) == classes, name
        for cls, weights in prof['severity_weights_per_1000'].items():
            assert len(weights) == 4 and sum(weights) == 1000 and all(type(x) is int and x >= 0 for x in weights), (name, cls)
        assert set(prof['injuries']) == set(sev), name
        for s, inj in prof['injuries'].items():
            for k in ('outright', 'death', 'death_cared', 'lasting'):
                assert type(inj[k]) is int and 0 <= inj[k] <= chance.SCALE, (name, s, k)
            assert inj['death_cared'] <= inj['death'], (name, s)
            assert type(inj['heal_days']) is int and inj['heal_days'] > 0
    for kind in d['odds']['base']:
        assert kind in d['scores'] and f'{kind}_defend' in d['scores'], kind
    assert sum(v['weight'] for k, v in d['locations'].items() if k != 'note') > 0
    assert d['provisional_profile'] in d['profiles']
    assert set(d['intent']) - {'note'} == {'subdue', 'hurt', 'kill'}
    assert set(d['wound_death_percent']) - {'note'} == classes


def profile_name(w):
    """The contests profile in force. A cast that selects free text (freetext-1) without naming a
    contests profile gets the provisional choice for U2 (data: provisional_profile)."""
    rules = w.get('rules', {})
    key = rules.get('contests')
    if key is None and rules.get('freetext') == 'freetext-1':
        key = data()['provisional_profile']
    return key


def profile(w):
    key = profile_name(w)
    return data()['profiles'][key] if key else None


def state_digest(w):
    """The world state a draw is keyed to: the cast and the moment."""
    return f'{w["cast"]}@{w["seconds"]}'


# ---------------------------------------------------------------- scores and odds

def pain(person):
    return sum(i['pain'] for i in person.get('injuries', []) if i['heal_left_x100'] > 0)


def condition_penalty(person):
    c = data()['condition']
    out = 0
    if person.get('yesterday') == 'starving' or person.get('days_starving', 0) > 0:
        out += c['starving']
    elif person.get('yesterday') in ('hungry', 'underfed'):
        out += c['hungry']
    if person.get('health') in ('ill', 'weak'):
        out += c['ill']
    out += min(c['pain_cap'], pain(person)) * c['pain_percent'] // 100
    return out


def score(person, kind):
    """A person's score for one side of a contest (data: scores)."""
    spec = data()['scores'][kind]
    stats = person['stats']
    weight = sum(spec['stats'].values())
    s = sum(stats.get(k, 50) * n for k, n in spec['stats'].items()) // weight
    if spec.get('skill'):
        s += person.get('skills', {}).get(spec['skill'], 0) * spec['skill_percent'] // 100
    for trait, pct in spec.get('traits', {}).items():
        s += (person.get('traits', {}).get(trait, 50) - 50) * pct // 100
    return s - condition_penalty(person)


def odds(attacker, defender, kind, bonus=0):
    d = data()['odds']
    raw = d['base'][kind] + (score(attacker, kind) - score(defender, f'{kind}_defend')) * d['per_point'] + bonus
    return chance.clamp_odds(raw)


def contest(w, kind, attacker_id, defender_id, request_id, *, bonus=0, label=None):
    """One contested question (persuade, intimidate, deceive, notice, chase, grapple, shove,
    grab_arm), decided by one draw. Reads the world only."""
    a, b = w['people'][attacker_id], w['people'][defender_id]
    o = odds(a, b, kind, bonus)
    value = chance.draw(state_digest(w), request_id, label or f'{kind}:{attacker_id}:{defender_id}')
    return {'kind': kind, 'by': attacker_id, 'against': defender_id, 'odds': o, 'draw': value,
            'success': chance.succeeds(o, value)}


# ---------------------------------------------------------------- blows

def weapon(name):
    ws = data()['weapons']
    return ws[name or 'none']


def _severity(prof, weapon_name, attacker, defender, value, intent='hurt'):
    weights = list(prof['severity_weights_per_1000'][weapon(weapon_name)['class']])
    pct = data()['intent'][intent]
    heavy = [weights[2] * pct // 100, weights[3] * pct // 100]
    weights = [max(0, 1000 - weights[1] - sum(heavy)), weights[1]] + heavy
    shift = (attacker['stats'].get('strength', 50) - defender['stats'].get('endurance', 50)) // 10
    move = shift * data()['fight']['strength_shift_per_10_points']
    if move > 0:  # a strong blow on a less hardy body: weight moves from bruises to serious wounds
        move = min(move, weights[0])
        weights[0] -= move
        weights[2] += move
    elif move < 0:
        move = min(-move, weights[2])
        weights[2] -= move
        weights[0] += move
    names = data()['severities']
    return chance.pick(list(zip(names, weights)), value), weights


def blow(digest, request_id, label, prof, attacker, defender, *, weapon_a=None, weapon_d=None,
         intent='subdue', surprise=False, from_behind=False):
    """One blow: does it land, how bad, where. Pure: returns a record and a new injury or None."""
    pos = data()['position']
    wa, wd = weapon(weapon_a), weapon(weapon_d)
    bonus = wa['hit'] + (wa['reach'] - wd['reach']) * pos['reach_per_step']
    if surprise:
        bonus += pos['surprise']
    if from_behind:
        bonus += pos['from_behind']
    down = defender.get('_down', False)
    if down:
        bonus += pos['target_down']
    o = odds(attacker, defender, 'strike', bonus)
    hit_draw = chance.draw(digest, request_id, f'{label}:hit')
    rec = {'by': attacker['_id'], 'at': defender['_id'], 'weapon': weapon_a or 'none', 'odds': o,
           'draw': hit_draw, 'hit': chance.succeeds(o, hit_draw)}
    if not rec['hit']:
        return rec, None
    sev_draw = chance.draw(digest, request_id, f'{label}:severity')
    severity, weights = _severity(prof, weapon_a, attacker, defender, sev_draw, intent)
    if down and intent == 'kill' and severity in ('bruise', 'minor'):
        severity = 'serious'  # a deliberate blow on someone helpless
    locs = [(k, v['weight']) for k, v in data()['locations'].items() if k != 'note']
    where = chance.pick(locs, chance.draw(digest, request_id, f'{label}:where'))
    inj = prof['injuries'][severity]
    outright = False
    if inj['outright'] and not (prof['outright_needs_kill_intent'] and intent != 'kill'):
        outright = chance.succeeds(inj['outright'], chance.draw(digest, request_id, f'{label}:outright'))
    rec.update(severity=severity, where=where, weights=weights, killed=outright)
    injury = {'id': f'{request_id}:{label}', 'severity': severity, 'where': where, 'weapon': weapon_a or 'none',
              'by': attacker['_id'], 'pain': inj['pain'], 'heal_left_x100': inj['heal_days'] * 100,
              'days_since': 0, 'digest': digest, 'crisis_done': inj['death'] == 0 and inj['lasting'] == 0}
    return rec, injury


# ---------------------------------------------------------------- fights

def _yield_at(person):
    f = data()['fight']
    t = person.get('traits', {})
    return (f['yield_pain_base'] + t.get('courage', 50) * f['yield_pain_per_courage_x100'] // 100
            + t.get('temper', 50) * f['yield_pain_per_temper_x100'] // 100)


def _side(w, pid):
    p = copy.deepcopy(w['people'][pid])
    p['_id'] = pid
    p.setdefault('injuries', [])
    return p


def fight(w, a, b, request_id, *, weapons=(None, None), intents=('subdue', 'subdue'), surprise=None,
          prof=None):
    """Resolve a fight between a and b without changing the world. Ends when someone yields,
    goes down, dies, or the exchanges run out. Returns the full record."""
    prof = prof or profile(w)
    assert prof, 'no contests profile selected'
    digest = state_digest(w)
    f = data()['fight']
    sides = {a: _side(w, a), b: _side(w, b)}
    weapon_of = {a: weapons[0], b: weapons[1]}
    intent_of = {a: intents[0], b: intents[1]}
    # The quicker moves first; a surprised side does not strike in the first exchange.
    quick = {pid: sides[pid]['stats'].get('agility', 50) + sides[pid]['stats'].get('perception', 50) for pid in sides}
    order = sorted(sides, key=lambda pid: (pid != surprise, -quick[pid], pid))
    blows, new = [], {a: [], b: []}
    end, loser = 'separated', None
    for n in range(1, f['max_exchanges'] + 1):
        for att in order:
            dfn = b if att == a else a
            if n == 1 and surprise and att != surprise:
                continue
            A, D = sides[att], sides[dfn]
            if D.get('_down') and intent_of[att] != 'kill':
                continue
            rec, injury = blow(digest, request_id, f'x{n}:{att}', prof, A, D, weapon_a=weapon_of[att],
                               weapon_d=weapon_of[dfn], intent=intent_of[att],
                               surprise=(n == 1 and surprise == att))
            blows.append(rec)
            if injury:
                D['injuries'].append(injury)
                new[dfn].append(injury)
                if rec['killed']:
                    end, loser = 'killed', dfn
                    break
                if injury['severity'] == 'critical' or pain(D) >= f['down_pain']:
                    D['_down'] = True
                    if intent_of[att] != 'kill':
                        end, loser = 'down', dfn
                        break
                elif pain(D) >= _yield_at(D) and intent_of[dfn] != 'kill':
                    end, loser = 'yielded', dfn
                    break
        if end != 'separated':
            break
    return {'kind': 'fight', 'request_id': request_id, 'at': w['seconds'], 'between': [a, b],
            'weapons': {a: weapons[0] or 'none', b: weapons[1] or 'none'}, 'intents': intent_of,
            'surprise': surprise, 'blows': blows, 'end': end, 'loser': loser,
            'injuries': new, 'killed': [loser] if end == 'killed' else []}


def apply_fight(w, record, *, witnesses=()):
    """Write a fight's injuries, deaths, practice, affinity and records into the world."""
    import abilities
    import people
    f = data()['fight']
    a, b = record['between']
    for pid in (a, b):
        p = w['people'][pid]
        p.setdefault('injuries', []).extend(copy.deepcopy(record['injuries'][pid]))
        if p.get('skills') is not None:
            abilities.practice(w, pid, 'brawling', f['practice_seconds_per_fight'])
    for pid, other in ((a, b), (b, a)):
        if record['injuries'][pid]:
            w['affinity'][pid][other] = max(-100, w['affinity'][pid].get(other, 0) + f['affinity_struck'])
    for q in witnesses:
        if q in (a, b) or not w['people'][q]['alive']:
            continue
        for pid in (a, b):
            if record['intents'][pid] in ('hurt', 'kill') or (record['weapons'][pid] != 'none'):
                w['affinity'][q][pid] = max(-100, w['affinity'][q].get(pid, 0) + f['affinity_witness'])
    hits = sum(1 for x in record['blows'] if x['hit'])
    for pid in (a, b):
        wounds = ', '.join(f'{i["severity"]} ({i["where"]})' for i in record['injuries'][pid]) or 'unhurt'
        people._record(w, pid, f'fought {b if pid == a else a}',
                       f'{profile_name(w)}: {len(record["blows"])} blows, {hits} landed, ended {record["end"]}; '
                       f'wounds: {wounds}', kind='fought', request_id=record['request_id'])
    w.setdefault('contests', []).append({k: record[k] for k in ('kind', 'request_id', 'at', 'between', 'end', 'loser',
                                                               'weapons', 'intents')})
    for pid in record['killed']:
        import demography
        last = record['injuries'][pid][-1]
        demography._die(w, pid, f'{profile_name(w)}: killed by a {last["severity"]} blow to the {last["where"]} '
                                f'from {last["by"]} ({last["weapon"]})')


# ---------------------------------------------------------------- wounds over the following days

def healer(w):
    """The best healer alive, well and at home in the settlement, or None."""
    hs = [q for q, p in w['people'].items() if p['alive'] and p.get('job') == 'healer' and p.get('health') == 'well'
          and q not in w.get('away', {})]
    return max(hs, key=lambda q: (w['people'][q].get('skills', {}).get('healing', 0), q)) if hs else None


def crisis(prof, injury, cared, digest):
    """Does a wound kill, and does it leave lasting harm? One draw each, keyed to the wound."""
    inj = prof['injuries'][injury['severity']]
    share = data()['wound_death_percent'][weapon(injury['weapon'])['class']]
    death_odds = (inj['death_cared'] if cared else inj['death']) * share // 100
    out = {'death_odds': death_odds, 'dies': False, 'lasting_odds': inj['lasting'], 'lasting': False}
    if death_odds:
        out['death_draw'] = chance.draw(digest, injury['id'], 'wound:death')
        out['dies'] = chance.succeeds(death_odds, out['death_draw'])
    if not out['dies'] and inj['lasting']:
        out['lasting_draw'] = chance.draw(digest, injury['id'], 'wound:lasting')
        out['lasting'] = chance.succeeds(inj['lasting'], out['lasting_draw'])
    return out


def day(w):
    """Once a day: wounds heal, the grave ones reach their crisis (death or lasting harm)."""
    prof = profile(w)
    if not prof:
        return
    import demography
    import people
    h = data()['healing']
    carer = healer(w)
    skill = w['people'][carer].get('skills', {}).get('healing', 0) if carer else 0
    for pid, p in w['people'].items():
        if not p['alive'] or not p.get('injuries'):
            continue
        for inj in p['injuries']:
            if inj['heal_left_x100'] <= 0:
                continue
            inj['days_since'] += 1
            # A day heals a day; a healer's care heals faster with skill (data: healing).
            inj['heal_left_x100'] = max(0, inj['heal_left_x100'] - 100
                                        - (skill * h['faster_percent_per_healing_point_x100'] // 100 if carer else 0))
            if inj['crisis_done']:
                continue
            if inj['days_since'] == prof['crisis_day'] - h['warn_days_before_crisis']:
                people._notice(w, pid, 'wound', f'{p["name"]}\'s {inj["severity"]} wound to the {inj["where"]} '
                               f'is grave{"" if carer else " and nobody is tending it"}.')
            if inj['days_since'] >= prof['crisis_day']:
                inj['crisis_done'] = True
                out = crisis(prof, inj, carer is not None, inj['digest'])
                inj['crisis'] = {**out, 'cared_by': carer}
                if out['dies']:
                    demography._die(w, pid, f'{profile_name(w)}: died of a {inj["severity"]} wound to the '
                                            f'{inj["where"]} (odds {out["death_odds"] / 100:g}%, '
                                            f'{"tended by " + carer if carer else "untended"})')
                    break
                if out['lasting']:
                    loc = data()['locations'][inj['where']]
                    pts = prof['injuries'][inj['severity']]['lasting_points']
                    for stat in loc['lasting']:
                        p['potential'][stat] = max(1, p['potential'][stat] - pts)
                        p['stats'][stat] = max(1, p['stats'][stat] - pts)
                    people._record(w, pid, 'lasting harm', f'{profile_name(w)}: {inj["severity"]} wound to the '
                                   f'{inj["where"]} cost {pts} points of {" and ".join(loc["lasting"])} '
                                   f'(odds {out["lasting_odds"] / 100:g}%)', kind='lasting_harm')


def work_percent(w, person):
    """Share of normal work a wounded person manages: the worst of their open wounds."""
    prof = profile(w)
    if not prof:
        return 100
    return min([prof['injuries'][i['severity']]['work_percent'] for i in person.get('injuries', [])
                if i['heal_left_x100'] > 0] or [100])
