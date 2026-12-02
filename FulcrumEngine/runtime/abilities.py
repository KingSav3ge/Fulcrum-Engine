"""Stats, skills and traits for simulated people (rule abilities-1; needs C2.1 to C2.3).

Every number lives in data/abilities.json and is PROVISIONAL (set by Claude on
1 December 2026 for the user to review; the stat list is user decision U1).

- Stats (0 to 100) come from a person's adult potential, inherited from their
  parents, scaled by an age curve. They drift one point at a time toward a target
  that heavy or fine work raises and hunger or illness lowers.
- Skills (0 to 100) rise with practice at a cost that grows with each point,
  faster for people with good wits, curiosity, patience and ambition; they fade
  slowly with disuse. Children learn a trade at home and letters at school.
  Skill and the skill's governing stats set work output.
- Traits (0 to 100) are inherited loosely and shaped by upbringing at 13.

Uncertain starting values use replayable draws from chance.py keyed to the cast,
so the same cast always gives the same people. Everything is whole numbers.
"""
import json
from functools import lru_cache
from pathlib import Path

import chance

DATA = Path(__file__).resolve().parents[1] / 'data'
HOUR, DAY = 3600, 86400


@lru_cache(maxsize=1)
def data():
    d = json.loads((DATA / 'abilities.json').read_text(encoding='utf-8'))
    validate_data(d)
    return d


@lru_cache(maxsize=1)
def _point_cost():
    """Seconds of practice for the next point, for each skill level 0..99."""
    learning = data()['learning']
    cost, out = learning['first_point_hours'] * HOUR, []
    for _ in range(100):
        out.append(cost)
        cost = cost * learning['growth_per_point_x1000'] // 1000
    return out


@lru_cache(maxsize=1)
def _uses():
    """work or process name -> skill."""
    out = {}
    for skill, spec in data()['skills'].items():
        for kind in ('work', 'process'):
            for name in spec.get(kind, []):
                out[f'{kind}:{name}'] = skill
    return out


@lru_cache(maxsize=1)
def _job_skills():
    out = {}
    for skill, spec in data()['skills'].items():
        for job in spec.get('jobs', []):
            out.setdefault(job, []).append(skill)
    return out


def skill_for(kind, name):
    """The skill used by a gathering work ('work', 'fell_timber') or craft process ('process', 'bake')."""
    return _uses().get(f'{kind}:{name}')


def validate_data(d):
    low, high = d['scale']
    assert (low, high) == (0, 100)
    assert d['stats'] and d['skills'] and d['traits']
    for stat, s in d['stats'].items():
        assert s['curve'] in d['age_curves_percent'], stat
    for curve, points in d['age_curves_percent'].items():
        if curve == 'note':
            continue
        assert [a for a, _ in points] == sorted(a for a, _ in points) and all(0 <= v <= 100 for _, v in points)
    for skill, s in d['skills'].items():
        assert s['stats'] and all(k in d['stats'] and type(v) is int and v > 0 for k, v in s['stats'].items()), skill
    for k in ('base_percent', 'skill_reference', 'percent_per_skill_point_x100', 'percent_per_stat_point_x100',
              'min_percent', 'max_percent'):
        assert type(d['output'][k]) is int
    assert d['learning']['growth_per_point_x1000'] >= 1000 and d['learning']['first_point_hours'] > 0


def _clamp(v, low=0, high=100):
    return max(low, min(high, v))


# ---------------------------------------------------------------- deterministic draws

def _noise(seed, key, spread):
    """A bell-shaped whole number, mostly within +-spread, fixed for this seed and key."""
    total = sum(chance.draw(seed, f'{key}:{i}', 'ability') for i in range(3)) - 3 * chance.SCALE // 2
    return total * spread * 2 // (3 * chance.SCALE // 2)  # three draws: about +-2 spread at the extremes


def _curve(name, age):
    points = data()['age_curves_percent'][name]
    if age <= points[0][0]:
        return points[0][1]
    for (a0, v0), (a1, v1) in zip(points, points[1:]):
        if age <= a1:
            return v0 + (v1 - v0) * (age - a0) // (a1 - a0)
    return points[-1][1]


# ---------------------------------------------------------------- creating people

def _potentials(seed, pid, sex, parents):
    d = data()
    h = d['heredity']
    out = {}
    for stat, s in d['stats'].items():
        own = d['stat_mean'] + s['sex_offset'].get(sex, 0) + _noise(seed, f'pot:{pid}:{stat}', s['spread'])
        if parents:
            # Remove each parent's sex offset before averaging, then add the child's own.
            inherited = sum(p['potential'][stat] - s['sex_offset'].get(p['sex'], 0) for p in parents) // len(parents)
            inherited += s['sex_offset'].get(sex, 0) + _noise(seed, f'her:{pid}:{stat}', h['noise'])
            own = (inherited * h['parent_share_percent'] + own * (100 - h['parent_share_percent'])) // 100
        out[stat] = _clamp(own, 1, 100)
    return out


def _traits(seed, pid, parents, existing):
    d = data()
    h = d['trait_heredity']
    out = dict(existing or {})
    for trait in d['traits']:
        if trait in out:
            continue
        own = d['trait_mean'] + _noise(seed, f'trait:{pid}:{trait}', d['trait_spread'])
        known = [p['traits'][trait] for p in parents if trait in p.get('traits', {})]
        if known:
            inherited = sum(known) // len(known) + _noise(seed, f'trait-her:{pid}:{trait}', h['noise'])
            own = (inherited * h['parent_share_percent'] + own * (100 - h['parent_share_percent'])) // 100
        out[trait] = _clamp(own)
    return out


def stat_target(person):
    """Where a person's stats are heading: potential x age, plus work, minus hunger and illness."""
    d = data()
    change = d['stat_change']
    out = {}
    for stat, s in d['stats'].items():
        t = person['potential'][stat] * _curve(s['curve'], person['age']) // 100
        if person['age'] >= 13 and person['job'] in d['heavy_jobs']:
            t += s.get('heavy_work_bonus', 0)
        if person['age'] >= 13 and person['job'] in d['craft_jobs']:
            t += s.get('craft_work_bonus', 0)
        if s['hunger']:
            hungry = person.get('week_hungry', 0)
            starving = person.get('week_starving', 0)
            if starving >= change['hungry_days_in_week']:
                t -= change['starving_penalty']
            elif hungry + starving >= change['hungry_days_in_week']:
                t -= change['hungry_penalty']
        if stat == 'health' and person.get('health') in ('ill', 'weak'):
            t -= change['ill_penalty']
        out[stat] = _clamp(t, 1, 100)
    return out


def learn_percent(person):
    """How much of an hour's practice counts: wits, curiosity, patience and ambition."""
    L = data()['learning']
    t, s = person['traits'], person['stats']
    pct = (L['speed_base_percent'] + s.get('wits', 50) * L['speed_per_wits_point_x100'] // 100
           + (t.get('curiosity', 50) - 50) * L['speed_per_curiosity_point_x100'] // 100
           + (t.get('patience', 50) - 50) * L['speed_per_patience_point_x100'] // 100
           + (t.get('ambition', 50) - 50) * L['speed_per_ambition_point_x100'] // 100)
    return _clamp(pct, 25, 200)


def skill_after(seconds, start=0):
    """The skill reached after `seconds` of counted practice from `start`; returns (skill, leftover seconds)."""
    costs, skill = _point_cost(), start
    while skill < 100 and seconds >= costs[skill]:
        seconds -= costs[skill]
        skill += 1
    return skill, (seconds if skill < 100 else 0)


def _starting_skills(seed, pid, person):
    """Skills from years of work: rural basics for everyone over 8, and the job's skills from age 14."""
    L = data()['learning']
    pct = learn_percent(person)
    skills, progress = {}, {}
    age = person['age']
    if age >= 8:
        for skill, (lo, hi) in L['everyone_rural'].items():
            span = hi - lo
            grown = min(age, 20) - 8
            skills[skill] = lo + span * grown // 12 + _noise(seed, f'rural:{pid}:{skill}', 3)
    years = max(0, age - 14)
    for skill in _job_skills().get(person['job'], []):
        seconds = years * L['work_hours_per_year_for_cast'] * HOUR * pct // 100
        level, left = skill_after(seconds)
        skills[skill] = max(skills.get(skill, 0), level)
        progress[skill] = left
    skills = {k: _clamp(v) for k, v in skills.items() if v > 0}
    return skills, {k: v for k, v in progress.items() if k in skills}


def equip(w, pid, *, parents=None):
    """Give a person any stats, potentials, skills and traits they lack (casts may author any of them)."""
    p = w['people'][pid]
    seed = w['cast']
    if parents is None:
        parents = [w['people'][o] for o, r in w['kin'].get(pid, {}).items()
                   if r == 'child' and 'potential' in w['people'][o]]  # kin[pid][parent] == 'child'
    p['traits'] = _traits(seed, pid, parents, p.get('traits'))
    if 'potential' not in p:
        p['potential'] = _potentials(seed, pid, p['sex'], parents)
    if 'stats' not in p:
        p['stats'] = stat_target(p)
    else:
        p['stats'] = {**stat_target(p), **p['stats']}
    if 'skills' not in p:
        p['skills'], progress = _starting_skills(seed, pid, p)
    else:
        progress = {}
    today = w['seconds'] // DAY
    learning = p.setdefault('learning', {})
    for skill, level in p['skills'].items():
        learning.setdefault(skill, {'progress': progress.get(skill, 0), 'last_used': today, 'peak': level})
    p.setdefault('stat_days', {})


def equip_all(w):
    """Equip everyone, parents before children so heredity can apply."""
    for pid in sorted(w['people'], key=lambda q: (-w['people'][q]['age'], q)):
        equip(w, pid)


def newborn(w, child, mother, father):
    """A baby's potentials and traits from both parents; stats follow from the age curve."""
    parents = [w['people'][mother], w['people'][father]]
    equip(w, child, parents=parents)


def come_of_age(w, pid):
    """Upbringing at 13: each trait moves part of the way toward the household's grown-ups."""
    h = data()['trait_heredity']
    p = w['people'][pid]
    import people
    adults = [w['people'][q] for q in people.living(w, p['household']) if q != pid and w['people'][q]['age'] >= 18]
    if not adults:
        return
    for trait in data()['traits']:
        home = sum(a['traits'].get(trait, 50) for a in adults) // len(adults)
        p['traits'][trait] = _clamp(p['traits'][trait] + (home - p['traits'][trait]) * h['upbringing_percent'] // 100)
    people._record(w, pid, 'came of age', f'abilities-1: traits moved {h["upbringing_percent"]}% toward the household\'s grown-ups', kind='came_of_age')


# ---------------------------------------------------------------- work

def output_percent(person, skill):
    """Work output percent for a skill: skill and its governing stats (data: output)."""
    o = data()['output']
    if skill is None:
        return o['base_percent']
    spec = data()['skills'][skill]
    weight = sum(spec['stats'].values())
    stats = person['stats']
    mix = sum(stats.get(s, 50) * n for s, n in spec['stats'].items()) // weight
    pct = (o['base_percent'] + (person['skills'].get(skill, 0) - o['skill_reference']) * o['percent_per_skill_point_x100'] // 100
           + (mix - 50) * o['percent_per_stat_point_x100'] // 100)
    return _clamp(pct, o['min_percent'], o['max_percent'])


def practice(w, pid, skill, seconds, *, rate_percent=100):
    """Count practice toward the next point; returns the new level."""
    p = w['people'][pid]
    if skill is None or seconds <= 0:
        return None
    level = p['skills'].get(skill, 0)
    log = p['learning'].setdefault(skill, {'progress': 0, 'last_used': 0, 'peak': level})
    log['last_used'] = w['seconds'] // DAY
    if level >= 100:
        return level
    log['progress'] += seconds * learn_percent(p) // 100 * rate_percent // 100
    new, log['progress'] = skill_after(log['progress'], level)
    if new != level:
        p['skills'][skill] = new
        log['peak'] = max(log['peak'], new)
        if new % 10 == 0:
            import people
            people._record(w, pid, f'reached {skill} {new}', 'abilities-1: practice', kind='skill_reached')
    return new


def work(w, pid, kind, name, seconds):
    """Practise the skill a work or process uses and return the effective seconds or output percent.
    Returns the percent of normal output this hour gives."""
    skill = skill_for(kind, name)
    p = w['people'][pid]
    pct = output_percent(p, skill)
    practice(w, pid, skill, seconds)
    return pct


def effective(w, pid, kind, name, quantity, seconds=None):
    """`quantity` scaled by the worker's output percent, with practice counted (an hour's, unless given)."""
    return quantity * work(w, pid, kind, name, HOUR if seconds is None else seconds) // 100


# ---------------------------------------------------------------- the day and week

def after_day(p, status):
    """Tally hunger for the weekly stat drift (called once a day after meals)."""
    if status == 'starving':
        p['week_starving'] = p.get('week_starving', 0) + 1
    elif status in ('hungry', 'underfed'):
        p['week_hungry'] = p.get('week_hungry', 0) + 1


def _drift(w, pid, p):
    change = data()['stat_change']
    target = stat_target(p)
    starving = p.get('week_starving', 0) >= change['hungry_days_in_week']
    hungry = p.get('week_hungry', 0) + p.get('week_starving', 0) >= change['hungry_days_in_week']
    days = p.setdefault('stat_days', {})
    for stat, goal in target.items():
        cur = p['stats'][stat]
        if cur == goal:
            days.pop(stat, None)
            continue
        if goal > cur:
            per = change['days_per_point_gain']
        elif starving and data()['stats'][stat]['hunger']:
            per = change['days_per_point_loss_starving']
        elif hungry and data()['stats'][stat]['hunger']:
            per = change['days_per_point_loss_hungry']
        else:
            per = change['days_per_point_loss']
        total = days.get(stat, 0) + 7
        step = min(total // per, abs(goal - cur))
        p['stats'][stat] = cur + (step if goal > cur else -step)
        days[stat] = total - step * per if p['stats'][stat] != goal else 0
        if not days[stat]:
            days.pop(stat)
    p['week_hungry'] = p['week_starving'] = 0


def _rust(w, pid, p):
    L = data()['learning']
    today = w['seconds'] // DAY
    for skill, log in p['learning'].items():
        level = p['skills'].get(skill, 0)
        floor = log['peak'] * L['disuse_floor_percent_of_peak'] // 100
        idle = today - log['last_used'] - L['disuse_after_days']
        if idle <= 0 or level <= floor:
            continue
        lost = min(level - floor, idle // L['disuse_days_per_point'] - log.get('lost', 0))
        if lost > 0:
            p['skills'][skill] = level - lost
            log['lost'] = log.get('lost', 0) + lost
            log['progress'] = 0
    for log in p['learning'].values():
        if today - log['last_used'] <= L['disuse_after_days']:
            log.pop('lost', None)


def _teach(w):
    """Children learn the household trade at home and letters at a school with a teacher."""
    import people
    L = data()['learning']
    home, school = L['home_teaching'], L['school']
    teachers = [q for q, v in w['people'].items() if v['alive'] and v['job'] == 'teacher' and v['health'] == 'well']
    teacher = max(teachers, key=lambda q: (w['people'][q]['skills'].get('letters', 0), q)) if teachers else None
    for pid, p in w['people'].items():
        if not p['alive'] or p.get('player') or p['health'] != 'well':
            continue
        if home['ages'][0] <= p['age'] <= home['ages'][1]:
            best = None
            for q in people.living(w, p['household']):
                v = w['people'][q]
                if q == pid or v['age'] < 16:
                    continue
                for skill in _job_skills().get(v['job'], []):
                    if skill in ('letters', 'persuasion', 'brawling'):
                        continue
                    level = v['skills'].get(skill, 0)
                    if best is None or level > best[1]:
                        best = (skill, level)
            if best and best[1] > p['skills'].get(best[0], 0):
                practice(w, pid, best[0], home['hours_per_day'] * HOUR, rate_percent=50 + best[1] // 2)
        if teacher and school['ages'][0] <= p['age'] <= school['ages'][1]:
            practice(w, pid, school['skill'], school['hours_per_day'] * HOUR,
                     rate_percent=50 + w['people'][teacher]['skills'].get(school['skill'], 0) // 2)


def day(w):
    """Daily teaching; on the seventh day, stats drift and unused skills fade."""
    _teach(w)
    if (w['seconds'] // DAY) % 7:
        return
    for pid, p in w['people'].items():
        if p['alive']:
            _drift(w, pid, p)
            _rust(w, pid, p)


# ---------------------------------------------------------------- reading and checking

BANDS = [(20, 'poor'), (40, 'fair'), (60, 'good'), (80, 'very good'), (101, 'excellent')]
SKILL_BANDS = [(1, 'none'), (20, 'novice'), (40, 'apprentice'), (60, 'journeyman'), (80, 'skilled'), (101, 'master')]


def _band(value, bands):
    return next(label for limit, label in bands if value < limit)


def describe(w, pid):
    """A person's stats, skills and traits for the app's household and people views (E1.1, E1.2)."""
    p = w['people'][pid]
    d = data()
    return {
        'person': pid,
        'stats': [{'stat': s, 'label': d['stats'][s]['label'], 'value': p['stats'][s], 'band': _band(p['stats'][s], BANDS)}
                  for s in d['stats']],
        'skills': sorted(({'skill': s, 'label': d['skills'][s]['label'], 'value': v, 'band': _band(v, SKILL_BANDS)}
                          for s, v in p['skills'].items() if v > 0), key=lambda r: (-r['value'], r['skill'])),
        'traits': [{'trait': t, 'label': d['traits'][t]['label'], 'value': p['traits'][t]} for t in d['traits']],
    }


def carry_limit_g(person):
    """What a person can carry, for transport (C3.6): the data file's limit scaled by strength and endurance."""
    import materials
    base = materials.data()['carry_limit_g_per_person']
    mix = (person['stats']['strength'] * 2 + person['stats']['endurance']) // 3
    return base * (50 + mix) // 100


def validate(w):
    d = data()
    for pid, p in w['people'].items():
        for group, names in (('stats', d['stats']), ('potential', d['stats']), ('traits', d['traits'])):
            assert set(p[group]) == set(names), (pid, group)
            assert all(type(v) is int and 0 <= v <= 100 for v in p[group].values()), (pid, group)
        assert all(s in d['skills'] and type(v) is int and 0 <= v <= 100 for s, v in p['skills'].items()), pid
