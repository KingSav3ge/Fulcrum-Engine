"""Free text on the engine side (proposal profile freetext-1; need C6.3).

Opt-in only: a cast selects `rules: {"freetext": "freetext-1", "contests": "<profile>"}`.
Every number is in data/freetext.json and is Claude's PROVISIONAL figure (2 December
2026). The design is docs/engine/FREE_TEXT_ENGINE_DESIGN.md.

A player's words are an attempt. The interpreter (the AI in the app, or `parse` here
as the rule-based fallback) turns them into an interpretation:

    {"schema": "fulcrum-interpretation-1", "actor": "oren", "text": "...",
     "speech": [{"words": "...", "to": "jory"}],
     "actions": [{"verb": "strike", "target": "jory", "instrument": "knife",
                  "intent": "hurt", "sneak": false, "confidence": 90}],
     "hopes": ["his teeth fly across the room"]}

`review` checks it against what the character can see and own, and says whether it
is ready, needs one question, or needs confirming (risky). `resolve` plays it:
speech always happens; each action gives everyone present who notices it a chance to
react (step in, strike first, flee), then the engine settles what is left with
contests.py and chance.py. Hopes are kept as the character's intention and never
recorded as fact. A request id can be resolved once; a retry returns the same record.
"""
import copy
import json
import re
from functools import lru_cache
from pathlib import Path

import contests

DATA = Path(__file__).resolve().parents[1] / 'data'
PHYSICAL = ('strike', 'shove', 'grapple')


@lru_cache(maxsize=1)
def data():
    d = json.loads((DATA / 'freetext.json').read_text(encoding='utf-8'))
    for verb, v in d['verbs'].items():
        if verb == 'note':
            continue
        assert v['resolver'] in ('speech', 'look', 'strike', 'contested', 'flee', 'unsimulated'), verb
        assert v.get('contest') is None or v['contest'] in contests.data()['odds']['base'], verb
    for verb in d['parser']['verbs']:
        assert verb in d['verbs'], verb
    for key, value in d['choices'].items():
        if key != 'note' and not key.endswith('_options'):
            assert value in d['choices'][key[:2] + '_options'], key
    return d


def rule_choice(key):
    """The rule choices F1 to F4 (data: choices). PROVISIONAL until the user decides."""
    return data()['choices'][key]


def _band(odds):
    return next(label for limit, label in data()['risk_bands'] if odds < limit)


def profile_name(w):
    return w.get('rules', {}).get('freetext')


def enabled(w):
    return profile_name(w) in data().get('profiles', {'freetext-1': {}}) and profile_name(w) != 'note' \
        and contests.profile(w) is not None


def everyday_on(w):
    import everyday
    return everyday.enabled(w)


def present(w, actor):
    """Who the actor can see: the living people at the same place, not away."""
    here = w['people'][actor]['location']
    return sorted(q for q, p in w['people'].items() if q != actor and p['alive'] and p['location'] == here
                  and q not in w.get('away', {}))


def _owns(w, actor, item):
    return w['stocks'].get(w['people'][actor]['household'], {}).get(item, 0) > 0


# ---------------------------------------------------------------- the rule-based parser

def parse(w, actor, text):
    """Fallback interpreter: quoted speech, one action per clause, the hoped-for outcome split off.
    Under freetext-2 the everyday verbs are read too, and a clause with no verb the engine knows is kept in
    'unrecognised' so that review asks about it instead of dropping it."""
    P = data()['parser']
    daily = everyday_on(w)
    if daily:
        import everyday
    speech = [{'words': s, 'to': None} for s in re.findall(r'"([^"]+)"', text)]
    rest = re.sub(r'"[^"]*"', ' ', text)
    names = {w['people'][q]['name'].split()[0].lower(): q for q in present(w, actor)}
    actions, hopes, last_target, unrecognised = [], [], None, []
    splits = r'\.\s+|;\s*|,?\s+then\s+' + ('|' + everyday.splitter() if daily else '')
    for clause in re.split(splits, rest, flags=re.I if daily else 0):
        clause = (clause or '').strip()
        duration = {}
        if daily:
            clause, duration = everyday.take_duration(clause)
        low = clause.lower()
        cut = min([i for i in (low.find(m) for m in P['hope_markers']) if i > 0] or [len(low)])
        if clause[cut:].strip(' ,.'):
            hopes.append(clause[cut:].strip(' ,.'))
        low = ' ' + low[:cut] + ' '
        found = [(low.find(' ' + word), (-len(word) if daily else 0), verb) for verb, words in P['verbs'].items()
                 for word in words if low.find(' ' + word) >= 0]
        if daily:
            hit = everyday.find(low)  # (position of the word, length, verb, phrase); found holds the space before it
            named = bool(any(re.search(r'\b' + re.escape(n) + r'\b', low) for n in names)
                         or re.search(r'\b(him|her|them)\b', low))
            mine = (hit[0] - 1, -hit[1]) if hit else None
            if hit and (not found or mine < min(found)[:2] or (mine == min(found)[:2] and not named)):
                a = everyday.parse_clause(low, duration)
                if a and not (a['verb'] == 'gather' and a.get('what') is None and named and found):
                    a.pop('phrase', None)
                    actions.append(a)
                    continue
        if not found:
            if daily and speech and any(re.search(r'(?<![a-z])' + re.escape(v) + r'(?![a-z])', low)
                                        for v in everyday.data()['parser']['speech_words']):
                if not speech[0]['to']:  # 'I say "..." to Hale': the words are for Hale
                    to = next((q for n, q in names.items() if re.search(r'\b' + re.escape(n) + r'\b', low)), None)
                    for s in speech:
                        s['to'] = s['to'] or to
                continue  # the words around quoted speech ('I say ... to Hale') are the speech itself
            if daily and re.search(r'[a-z]{2,}', low) and low.strip(' ,.!?') not in ('i', 'and', 'then'):
                unrecognised.append(clause.strip(' ,.'))
            continue
        verb = min(found)[2]
        target = next((q for n, q in names.items() if re.search(r'\b' + re.escape(n) + r'\b', low)), None)
        confidence = 90
        if target is None and re.search(r'\b(him|her|them)\b', low):
            target = last_target or (next(iter(names.values())) if len(names) == 1 else None)
            confidence = 75 if target else 40
        if target is None and data()['verbs'][verb]['needs_target']:
            confidence = 40
        instrument = next((i for i in contests.data()['weapons'] if i not in ('note', 'none')
                           and re.search(r'\b' + i + r'\b', low)), None)
        intent = ('kill' if any(k in low for k in P['kill_words']) else 'hurt')
        actions.append({'verb': verb, 'target': target, 'instrument': instrument, 'intent': intent,
                        'sneak': any(s in low for s in P['sneak_words']), 'confidence': confidence})
        last_target = target or last_target
    if speech and actions and actions[0]['target']:
        for s in speech:
            s['to'] = actions[0]['target']
    out = {'schema': data()['interpretation_schema'], 'actor': actor, 'text': text, 'speech': speech,
           'actions': actions, 'hopes': hopes}
    if daily:
        out['unrecognised'] = unrecognised
    return out


# ---------------------------------------------------------------- review

def _warning(w, a):
    if a['verb'] != 'strike':
        return f'{a["verb"].capitalize()}ing someone can start a fight.'
    cls = contests.weapon(a.get('instrument'))['class']
    if cls == 'unarmed':
        return 'A blow can start a fight; fists rarely kill, but they can.'
    return f'Striking with a {a["instrument"]} can kill or maim, and can be stopped or turned against you.'


def review(w, interp, ctx=None):
    """Check an interpretation against the world without changing it. ctx: what the game knows of the
    character's situation for everyday verbs ({'home': bool, 'carrier': ...}; see everyday.review)."""
    assert interp.get('schema') == data()['interpretation_schema'], 'unknown interpretation format'
    actor = interp['actor']
    if actor not in w['people'] or not w['people'][actor]['alive']:
        return {'status': 'rejected', 'reason': 'That character cannot act.'}
    here = present(w, actor)
    out, questions, warnings = [], [], []
    daily = everyday_on(w)
    if daily:
        import everyday
        for words in interp.get('unrecognised', []):
            questions.append(f'I did not understand "{words}". What do you want to do?')
        if not interp.get('actions') and not interp.get('speech') and not questions:
            questions.append('What do you want to do?')
    for n, a in enumerate(interp.get('actions', [])):
        v = data()['verbs'].get(a['verb'])
        row = {'n': n, 'verb': a['verb'], 'target': a.get('target'), 'instrument': a.get('instrument')}
        if daily and a['verb'] in everyday.verbs():
            for key in ('what', 'area', 'project', 'quantity', 'all', 'hours', 'until'):
                if a.get(key) is not None:
                    row[key] = a[key]
            if a.get('confidence', 100) < data()['clarify_below_confidence'] and a['verb'] == 'gather' and not a.get('what'):
                a = {**a, 'what': None}
            r = everyday.review(w, actor, a, ctx)
            row['status'] = r['status']
            if r['status'] == 'unclear':
                questions.append(r['question'])
            elif r['status'] == 'rejected':
                row['reason'] = r['reason']
            else:
                row['plan'] = r['plan']
            out.append(row)
            continue
        if daily and v is not None and not v['simulated']:
            row['status'] = 'rejected'
            row['reason'] = {'move': 'To travel, choose a place on the map.'}.get(
                a['verb'], f'The world cannot play "{a["verb"]}" yet.')
            out.append(row)
            continue
        if v is None:
            row['status'] = 'not_understood'
            questions.append('What do you want to do?')
        elif a.get('confidence', 100) < data()['clarify_below_confidence'] or (v['needs_target'] and not a.get('target')):
            row['status'] = 'unclear'
            questions.append(f'Who do you want to {a["verb"]}?' if v['needs_target'] and not a.get('target')
                             else f'Do you mean to {a["verb"]}?')
        elif a.get('target') and a['target'] not in here:
            row['status'] = 'rejected'
            row['reason'] = 'They are not here.'
        elif a.get('instrument') and (a['instrument'] not in contests.data()['weapons']
                                      or not _owns(w, actor, a['instrument'])):
            row['status'] = 'rejected'
            row['reason'] = f'You have no {a["instrument"]} to hand.'
        else:
            row['status'] = 'ready' if v['simulated'] else 'not_simulated'
            if v['risky']:
                row['confirm'] = True
                warnings.append(_warning(w, a))
            # F1: what the player sees before a risky attempt.
            if v.get('contest') and a.get('target') and rule_choice('F1_risk_shown') != 'words':
                wa, wd = contests.weapon(a.get('instrument')), contests.weapon(None)
                bonus = wa['hit'] + (wa['reach'] - wd['reach']) * contests.data()['position']['reach_per_step']
                kind = 'intimidate' if a['verb'] == 'threaten' else v['contest']
                odds = contests.odds(w['people'][actor], w['people'][a['target']], kind, bonus if kind == 'strike' else 0)
                row['risk'] = odds if rule_choice('F1_risk_shown') == 'odds' else _band(odds)
        out.append(row)
    status = ('clarify' if questions else 'rejected' if out and all(r['status'] == 'rejected' for r in out)
              and not interp.get('speech') else 'confirm' if warnings else 'ready')
    result = {'status': status, 'actions': out, 'question': questions[0] if questions else None,
              'warnings': warnings, 'speech': [s['words'] for s in interp.get('speech', [])],
              'hopes': [{'text': h, 'status': 'intended, not fact'} for h in interp.get('hopes', [])]}
    if daily:
        result['questions'] = questions
        if status == 'rejected':
            result['reason'] = '; '.join(r['reason'] for r in out if r.get('reason'))
    return result


# ---------------------------------------------------------------- reactions

def reaction_ms(person):
    r = data()['reaction']
    return max(200, r['base_ms'] - (person['stats']['agility'] - 50) * r['ms_per_agility_point']
               - (person['stats']['perception'] - 50) * r['ms_per_perception_point'])


def reach_ms(person, distance_m):
    r = data()['reaction']
    speed_x10 = r['run_m_per_s_base_x10'] + person['stats']['agility'] * r['run_m_per_s_per_agility_x100'] // 10
    return reaction_ms(person) + distance_m * 10_000 // max(1, speed_x10)


def _bystander_choice(w, q, actor, target):
    r = data()['reaction']
    p = w['people'][q]
    rule = rule_choice('F4_bystanders')  # who steps in on their own
    if rule == 'nobody':
        return 'watch'
    cares = q in w['kin'].get(target, {}) or p.get('job') in r['intervene_jobs']
    if rule == 'own_rules':
        cares = cares or w['affinity'][q].get(target, 0) >= r['intervene_affinity_at_least']
    if not cares or p.get('injuries') and contests.pain(p) >= contests.data()['fight']['down_pain']:
        return 'watch'
    return 'intervene' if p['traits']['courage'] >= r['intervene_courage_at_least'] else 'shout'


def _target_choice(w, target, wind_up):
    r = data()['reaction']
    p = w['people'][target]
    quick = reaction_ms(p) < wind_up
    if quick and p['traits']['temper'] >= r['strike_first_temper_at_least']:
        return 'strike_first'
    if quick and p['traits']['courage'] < r['flee_courage_below']:
        return 'flee'
    return 'defend'


# ---------------------------------------------------------------- resolution

def _side(w, pid):
    s = copy.deepcopy(w['people'][pid])
    s['_id'] = pid
    s.setdefault('injuries', [])
    return s


def _wound(w, pid, injury, rec, facts):
    import demography
    p = w['people'][pid]
    p.setdefault('injuries', []).append(injury)
    facts.append({'fact': 'wounded', 'who': pid, 'by': rec['by'], 'severity': injury['severity'],
                  'where': injury['where'], 'weapon': injury['weapon'], 'odds': rec['odds'], 'draw': rec['draw']})
    if rec.get('killed'):
        demography._die(w, pid, f'freetext-1/{contests.profile_name(w)}: killed by a blow to the {injury["where"]} '
                                f'from {rec["by"]} ({injury["weapon"]})')
        facts.append({'fact': 'killed', 'who': pid, 'by': rec['by']})


def _blow(w, rid, label, att, dfn, weapon, intent, surprise, facts):
    prof = contests.profile(w)
    rec, injury = contests.blow(contests.state_digest(w), rid, label, prof, _side(w, att), _side(w, dfn),
                                weapon_a=weapon, intent=intent, surprise=surprise)
    if injury:
        _wound(w, dfn, injury, rec, facts)
    else:
        facts.append({'fact': 'missed', 'who': att, 'at': dfn, 'odds': rec['odds'], 'draw': rec['draw']})
    return rec, injury


def _affinity(w, a, b, change):
    w['affinity'][a][b] = max(-100, min(100, w['affinity'][a].get(b, 0) + change))


def _physical(w, rid, n, actor, a, facts, positions):
    """Reactions and interruption, then the attempt itself if it survives."""
    import abilities
    r = data()['reaction']
    target, weapon = a['target'], a.get('instrument')
    v = data()['verbs'][a['verb']]
    held = w.setdefault('freetext', {}).setdefault('in_hand', {})
    wind_up = v['wind_up_ms'] + (data()['drawing_a_weapon_ms'] if weapon and held.get(actor) != weapon else 0)
    noticed = True
    if a.get('sneak'):
        c = contests.contest(w, 'notice', actor, target, rid, label=f'a{n}:notice')
        noticed = not c['success']
        facts.append({'fact': 'unnoticed' if not noticed else 'noticed', 'who': target, 'odds': c['odds'], 'draw': c['draw']})
    for q in present(w, actor):
        if q == target:
            continue
        choice = _bystander_choice(w, q, actor, target)
        if choice == 'watch':
            continue
        in_time = reach_ms(w['people'][q], positions.get(q, r['default_distance_m'])) < wind_up
        if choice == 'shout' or not in_time:
            facts.append({'fact': 'shouted' if choice == 'shout' else 'too_far_to_stop', 'who': q})
            continue
        c = contests.contest(w, 'grab_arm', q, actor, rid, label=f'a{n}:grab:{q}')
        facts.append({'fact': 'stepped_in', 'who': q, 'stopped': c['success'], 'odds': c['odds'], 'draw': c['draw']})
        if c['success']:
            return 'stopped'
    if noticed:
        choice = _target_choice(w, target, wind_up)
        if choice == 'strike_first':
            facts.append({'fact': 'struck_first', 'who': target})
            rec, injury = _blow(w, rid, f'a{n}:first', target, actor, None, 'hurt', False, facts)
            if not w['people'][actor]['alive'] or (injury and (injury['severity'] == 'critical' or
                                                               contests.pain(w['people'][actor]) >= contests.data()['fight']['down_pain'])):
                return 'pre-empted'
        elif choice == 'flee':
            c = contests.contest(w, 'chase', target, actor, rid, label=f'a{n}:flee')
            facts.append({'fact': 'fled', 'who': target, 'escaped': c['success'], 'odds': c['odds'], 'draw': c['draw']})
            if c['success']:
                return 'evaded'
    if weapon:
        held[actor] = weapon
    abilities.practice(w, actor, 'brawling', 600)
    _affinity(w, target, actor, r['struck_affinity_change'])
    for q in present(w, actor):
        if q != target:
            _affinity(w, q, actor, r['witness_affinity_change'])
    if a['verb'] == 'strike':
        rec, injury = _blow(w, rid, f'a{n}', actor, target, weapon, a.get('intent', 'hurt'), not noticed, facts)
        after = rule_choice('F3_after_blow')
        if w['people'][target]['alive'] and w['people'][actor]['alive'] and after == 'fight_to_end':
            fight = contests.fight(w, actor, target, f'{rid}:a{n}:fight', weapons=(weapon, None),
                                   intents=(a.get('intent', 'hurt'), 'hurt'))
            contests.apply_fight(w, fight, witnesses=present(w, actor))
            facts.append({'fact': 'fought_on', 'end': fight['end'], 'loser': fight['loser'],
                          'blows': len(fight['blows'])})
        elif w['people'][target]['alive'] and after == 'player_chooses':
            facts.append({'fact': 'squared_up', 'who': target, 'fight_offered': True})
        elif w['people'][target]['alive']:
            t = w['people'][target]
            if t['traits']['temper'] >= r['retaliate_temper_at_least'] and contests.pain(t) < contests.data()['fight']['down_pain']:
                facts.append({'fact': 'hit_back', 'who': target})
                _blow(w, rid, f'a{n}:back', target, actor, None, 'hurt', False, facts)
            else:
                facts.append({'fact': 'backed_away', 'who': target})
        return 'done' if injury else 'missed'
    bonus = contests.data()['position']['surprise'] if not noticed else 0
    c = contests.contest(w, a['verb'], actor, target, rid, bonus=bonus, label=f'a{n}')
    facts.append({'fact': {'shove': 'knocked_down', 'grapple': 'held'}[a['verb']] if c['success'] else 'resisted',
                  'who': target, 'odds': c['odds'], 'draw': c['draw']})
    return 'done' if c['success'] else 'failed'


def _contested_words(w, rid, n, actor, a, text, facts):
    r = data()['reaction']
    target = a['target']
    c = contests.contest(w, a['verb'] if a['verb'] != 'threaten' else 'intimidate', actor, target, rid, label=f'a{n}')
    t = w['people'][target]
    if a['verb'] == 'threaten':
        if c['success']:
            fact = 'backed_down'
            _affinity(w, target, actor, r['comply_affinity_change'])
        else:
            fact = 'squared_up' if t['traits']['temper'] >= r['threat_provokes_temper_at_least'] else 'refused'
    elif a['verb'] == 'persuade':
        fact = 'agreed' if c['success'] else 'refused'
        if c['success']:
            _affinity(w, target, actor, r['persuaded_affinity_change'])
    else:  # deceive: the target now believes what they were told, true or not
        fact = 'believed' if c['success'] else 'saw_through'
        if c['success']:
            w.setdefault('knowledge', {}).setdefault(target, []).append(
                {'claim': text, 'from': actor, 'at': w['seconds'], 'source': 'told', 'verified': False})
        else:
            _affinity(w, target, actor, r['witness_affinity_change'])
    facts.append({'fact': fact, 'who': target, 'odds': c['odds'], 'draw': c['draw']})
    return 'done' if c['success'] else 'failed'


def _flee(w, rid, n, actor, facts):
    pursuers = [q for q in present(w, actor) if w['affinity'][q].get(actor, 0) <= -30
                and w['people'][q]['traits']['courage'] >= data()['reaction']['intervene_courage_at_least']]
    for q in pursuers:
        c = contests.contest(w, 'chase', actor, q, rid, label=f'a{n}:chase:{q}')
        facts.append({'fact': 'chased', 'who': q, 'caught': not c['success'], 'odds': c['odds'], 'draw': c['draw']})
        if not c['success']:
            return 'caught'
    facts.append({'fact': 'got_away', 'who': actor})
    return 'done'


def resolve(w, interp, request_id, *, confirmed=False, ctx=None, advance=None):
    """Play an interpretation. Changes the world; returns the what-happened record. Idempotent per request id.
    Everyday verbs (freetext-2) take time: advance() moves the clock one hour (default: this world alone) and
    returns a true value if the character learns of something that should interrupt them."""
    assert enabled(w), 'freetext-1 and a contests profile must be selected'
    done = w.setdefault('freetext', {}).setdefault('done', {})
    if request_id in done:
        return done[request_id]
    rv = review(w, interp, ctx)
    if rv['status'] in ('clarify', 'rejected') or (rv['status'] == 'confirm' and not confirmed):
        return {**rv, 'request_id': request_id, 'committed': False}
    import people
    actor = interp['actor']
    positions = interp.get('positions', {})
    record = {'request_id': request_id, 'actor': actor, 'at': w['seconds'], 'committed': True,
              'said': [{'words': s['words'], 'to': s.get('to'), 'heard_by': present(w, actor)} for s in interp.get('speech', [])],
              'attempts': [], 'hopes': rv['hopes'],
              'rules': {'freetext': profile_name(w), 'contests': contests.profile_name(w),
                        'choices': dict(data()['choices'])}}
    daily = everyday_on(w)
    if daily:
        import everyday
        record['rules']['everyday'] = {k: v for sec in ('hours', 'water', 'eat', 'carrier')
                                       for k, v in everyday.data()[sec].items() if k[:1] == 'E' and not k.endswith('_options')}
        if advance is None:
            def advance():
                import people as _people
                _people.advance(w, 3600)
                return False
    turn = rule_choice('F2_turn')
    halted = physical_done = False
    for n, (a, row) in enumerate(zip(interp.get('actions', []), rv['actions'])):
        facts = []
        if not w['people'][actor]['alive']:
            status = 'could_not'
        elif halted:
            status = 'not_reached'  # F2: an earlier attempt was stopped or the character was downed
        elif (turn == 'one_action' and n > 0) or (turn == 'one_physical' and a['verb'] in PHYSICAL and physical_done):
            status = 'not_this_turn'
        elif row['status'] != 'ready':
            status = row['status']
        elif daily and a['verb'] in everyday.verbs():
            held = w['people'][actor]['player']
            w['people'][actor]['player'] = True  # the character does this, not their usual routine
            try:
                status, facts = everyday.play(w, actor, a, row['plan'], ctx or {}, advance, request_id)
            finally:
                w['people'][actor]['player'] = held
        else:
            resolver = data()['verbs'][a['verb']]['resolver']
            if resolver == 'look':
                facts.append({'fact': 'saw', 'who': actor, 'people': present(w, actor)})
                status = 'done'
            elif resolver == 'flee':
                status = _flee(w, request_id, n, actor, facts)
            elif a['verb'] in PHYSICAL:
                status = _physical(w, request_id, n, actor, a, facts, positions)
            else:
                status = _contested_words(w, request_id, n, actor, a, interp.get('text', ''), facts)
        if a['verb'] in PHYSICAL and status not in ('not_this_turn', 'not_reached', 'rejected'):
            physical_done = True
        if turn == 'all_clauses' and (status in ('stopped', 'pre-empted') or not w['people'][actor]['alive']
                                      or contests.pain(w['people'][actor]) >= contests.data()['fight']['down_pain']):
            halted = True
        attempt = {'verb': a['verb'], 'target': a.get('target'), 'instrument': a.get('instrument'),
                   'status': status, 'facts': facts, 'reason': row.get('reason')}
        if daily and a['verb'] in everyday.verbs():
            attempt.update({k: row[k] for k in ('what', 'area', 'project', 'quantity', 'hours', 'until') if k in row})
        record['attempts'].append(attempt)
        people._record(w, actor, f'tried to {a["verb"]}' + (f' {a["target"]}' if a.get('target') else ''),
                       f'{profile_name(w)}: {status}; ' + ', '.join(f['fact'] for f in facts), kind='free_text',
                       request_id=request_id)
    done[request_id] = record
    return record
