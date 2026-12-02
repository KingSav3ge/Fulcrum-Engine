"""Roads between a region's settlements (stage R4, 2 December 2026, PROVISIONAL).

Each settlement is joined to its nearest settlement of a larger level (a hamlet to
the nearest village or town, a village to the nearest town), and the towns and the
city site to each other, in the order of the founding plan. Each road follows the
least effort over the land, as the animal trails do (region_trails costs), and keeps
to cells already crossed by trails where it can, since those are cheaper to follow.
A road records its cells, its length in km and how long it takes on foot. Which
places are joined, and the walking speeds, are Claude's choices, for review.
Numbers: data/region.json, section "roads". Deterministic.
"""
import math

import region
import region_support as S
import region_trails


def spec():
    return region.data()['roads']


def _rank(level):
    names = ['hamlet', 'small village', 'large village', 'town', 'city site', 'city']
    return names.index(level)


def plan_links(settlements):
    """Which settlements a road joins: (a id, b id) pairs, each once."""
    by_id = {s['id']: s for s in settlements}
    links = set()

    def dist(a, b):
        return math.hypot(a['x'] - b['x'], a['y'] - b['y'])

    for s in settlements:
        bigger = [o for o in settlements if _rank(o['level']) > _rank(s['level'])]
        if bigger:
            o = min(bigger, key=lambda o: (dist(s, o), o['id']))
            links.add(tuple(sorted((s['id'], o['id']))))
    top = [s for s in settlements if _rank(s['level']) >= _rank('town')]
    for i, a in enumerate(top):
        for b in top[i + 1:]:
            links.add(tuple(sorted((a['id'], b['id']))))
    return sorted(l for l in links if l[0] in by_id and l[1] in by_id)


def make(r, settlements):
    """Lay the roads and store them in r['roads']: [{'from', 'to', 'cells', 'km', 'hours'}]."""
    t = spec()
    costs = region_trails._costs(r)
    trail = set(r.get('trails', {}).get('cells', []))
    costs = [c * t['on_trail_cost_permille'] // 1000 if i in trail else c for i, c in enumerate(costs)]
    n = r['side_cells']
    side = math.isqrt(r['cell_m2'])
    by_id = {s['id']: s for s in settlements}
    roads = [_lay(r, costs, by_id[a], by_id[b]) for a, b in plan_links(settlements)]
    r['roads'] = roads
    region._record(r, 'roads laid', f'{len(roads)} roads joining each settlement to its nearest larger one and the '
                   f'towns to each other, by the easiest ground; {sum(x["km"] for x in roads):.0f} km in all',
                   roads=len(roads))
    return roads


def _road_costs(r):
    t = spec()
    costs = region_trails._costs(r)
    trail = set(r.get('trails', {}).get('cells', []))
    return [c * t['on_trail_cost_permille'] // 1000 if i in trail else c for i, c in enumerate(costs)]


def _lay(r, costs, sa, sb):
    """One road between two settlements by the easiest ground."""
    t = spec()
    n = r['side_cells']
    side = math.isqrt(r['cell_m2'])
    ca = sa['y'] * n + sa['x']
    cb = sb['y'] * n + sb['x']
    cells = region_trails._link(r, costs, ca, cb, t['search_pad_cells'])
    m = 0
    effort = 0
    for i, j in zip(cells, cells[1:]):
        step = side * (14 if i % n != j % n and i // n != j // n else 10) // 10
        m += step
        effort += step * (costs[i] + costs[j]) // 2
    km_x10 = m // 100
    # walking time: base speed on easy ground, slower in proportion to the effort of the way
    hours_x10 = effort * 10 // max(1, t['walk_m_per_hour'] * t['easy_cost'])
    return {'from': sa['id'], 'to': sb['id'], 'cells': cells, 'km': km_x10 / 10, 'hours': hours_x10 / 10}


def join_new(r, s):
    """A settlement founded during play gets a road to its nearest settlement of a larger level (or the nearest
    of any level, if none is larger), as the first roads were laid."""
    others = [o for o in r['settlements'] if o['id'] != s['id'] and not o.get('reserved')]
    if not others:
        return None
    bigger = [o for o in others if _rank(o['level']) > _rank(s['level'])] or others
    o = min(bigger, key=lambda o: (math.hypot(s['x'] - o['x'], s['y'] - o['y']), o['id']))
    road = _lay(r, _road_costs(r), s, o)
    r.setdefault('roads', []).append(road)
    region._record(r, 'road laid', f'a road from {s["name"]} to {o["name"]}, {road["km"]} km', road=[s['id'], o['id']])
    return road


def leader(settlements):
    """The region's de-facto leader (user rule, 2 December 2026): the first settlement to be 2 size levels
    bigger than every other. Returns (id or None, reason). The city site counts only once it has people."""
    live = [s for s in settlements if not s.get('reserved')]
    names = [n for n, _ in S.levels()]
    if len(live) < 2:
        return (live[0]['id'] if live else None), 'the only settlement'
    ranked = sorted(live, key=lambda s: (-names.index(S.level_of(s['people'])), s['id']))
    top, second = ranked[0], ranked[1]
    gap = names.index(S.level_of(top['people'])) - names.index(S.level_of(second['people']))
    if gap >= 2:
        return top['id'], f'{top["name"]} is a {S.level_of(top["people"])}, 2 or more levels above every other'
    return None, (f'no leader: the largest, {top["name"]} ({S.level_of(top["people"])}), is only {gap} level(s) above '
                  f'the next, {second["name"]} ({S.level_of(second["people"])})')
