"""Animal trails across a region (profile region-1, 2 December 2026).

Wild animals wear paths between where they feed and where they drink, and red deer
move between summer high ground and winter woods. Each trail follows the least
effort over the land: slope, and the kind of ground (crag, marsh and open water are
hard going; grass is easy). A cell crossed by at least `trail_from_uses` paths, or
on a seasonal route, carries a trail. Feeding grounds are the best grazing cell
in each block of `hub_block_km`. Settlements' roads can later follow them (R4).
Deterministic: no chance is involved. Numbers: data/region.json, section "trails".
"""
import heapq
import math

import region


def spec():
    return region.data()['trails']


def _costs(r):
    t = spec()
    n = r['side_cells']
    elev = {(c['x'], c['y']): c['elevation_m'] for c in r['cells']}
    side = math.isqrt(r['cell_m2'])
    out = []
    for c in r['cells']:
        x, y = c['x'], c['y']
        near = [elev[x + dx, y + dy] for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                if (dx or dy) and 0 <= x + dx < n and 0 <= y + dy < n]
        slope = max(abs(c['elevation_m'] - e) for e in near) * 1000 // side
        ground = sum(m2 * t['cover_cost'].get(k, 0) for k, m2 in c['cover'].items()) // r['cell_m2']
        out.append(t['cost_base'] + slope * t['cost_per_m_per_km_of_slope_x10'] // 10 + ground)
    return out


def _dijkstra(r, costs, sources):
    """Least-effort distance from the nearest source to every cell, and the next cell on the way back to it."""
    n = r['side_cells']
    dist = [None] * len(costs)
    step = [None] * len(costs)
    heap = [(0, i) for i in sorted(sources)]
    for _, i in heap:
        dist[i] = 0
    heapq.heapify(heap)
    while heap:
        d, i = heapq.heappop(heap)
        if d != dist[i]:
            continue
        x, y = i % n, i // n
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if not (dx or dy) or not (0 <= x + dx < n and 0 <= y + dy < n):
                    continue
                j = (y + dy) * n + x + dx
                nd = d + (costs[i] + costs[j]) * (14 if dx and dy else 10) // 20
                if dist[j] is None or nd < dist[j]:
                    dist[j] = nd
                    step[j] = i
                    heapq.heappush(heap, (nd, j))
    return dist, step


def _link(r, costs, a, b, pad):
    """Least-effort path from cell a to cell b, searching only the box around them."""
    n = r['side_cells']
    ax, ay, bx, by = a % n, a // n, b % n, b // n
    x0, x1 = max(0, min(ax, bx) - pad), min(n - 1, max(ax, bx) + pad)
    y0, y1 = max(0, min(ay, by) - pad), min(n - 1, max(ay, by) + pad)
    dist = {a: 0}
    step = {a: None}
    heap = [(0, a)]
    while heap:
        d, i = heapq.heappop(heap)
        if i == b:
            break
        if d != dist[i]:
            continue
        x, y = i % n, i // n
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if not (dx or dy) or not (x0 <= x + dx <= x1 and y0 <= y + dy <= y1):
                    continue
                j = (y + dy) * n + x + dx
                nd = d + (costs[i] + costs[j]) * (14 if dx and dy else 10) // 20
                if j not in dist or nd < dist[j]:
                    dist[j] = nd
                    step[j] = i
                    heapq.heappush(heap, (nd, j))
    path = [b]
    while step[path[-1]] is not None:
        path.append(step[path[-1]])
    return path[::-1]


def _trace(step, start):
    path = [start]
    while step[path[-1]] is not None:
        path.append(step[path[-1]])
    return path


def _habitat(r, cell):
    sp = region.data()['wildlife']['species']
    return sum(m2 * s['per_100km2'].get(k, 0) for key, s in sp.items() if s['kind'] == 'grazer'
               for k, m2 in cell['cover'].items())


def make(r):
    """Work out the region's animal trails and store them in r['trails']."""
    t = spec()
    n = r['side_cells']
    cells = r['cells']
    assert all(c['y'] * n + c['x'] == i for i, c in enumerate(cells))
    costs = _costs(r)
    water = [i for i, c in enumerate(cells) if c.get('river_m') or c.get('mere')]
    _, to_water = _dijkstra(r, costs, water)
    block = t['hub_block_km'] * 1000 // math.isqrt(r['cell_m2'])
    hubs = []
    for by in range(0, n, block):
        for bx in range(0, n, block):
            inside = [y * n + x for y in range(by, min(n, by + block)) for x in range(bx, min(n, bx + block))]
            best = max(inside, key=lambda i: (_habitat(r, cells[i]), -i))
            hubs.append(best)
    uses = {}
    paths = []
    for h in hubs:
        path = _trace(to_water, h)
        if len(path) > 1:
            paths.append({'kind': 'to water', 'cells': path})
            for i in path:
                uses[i] = uses.get(i, 0) + 1
    # between neighbouring feeding grounds
    per_row = -(-n // block)
    for k, h in enumerate(hubs):
        for other in ((k + 1) if (k + 1) % per_row else None, k + per_row if k + per_row < len(hubs) else None):
            if other is None:
                continue
            path = _link(r, costs, h, hubs[other], t['link_search_pad_cells'])
            paths.append({'kind': 'between feeding grounds', 'cells': path})
            for i in path:
                uses[i] = uses.get(i, 0) + 1
    # red deer: from summer high ground down to winter woods
    heights = sorted(cells[i]['elevation_m'] for i in hubs)
    high_from = heights[len(heights) * t['seasonal_from_permille_of_height'] // 1000] if heights else 0
    lows = [i for i in hubs if cells[i]['elevation_m'] < heights[len(heights) // 2]
            and cells[i]['cover'].get('woodland', 0) * 10 >= r['cell_m2'] * 3]
    highs = sorted((i for i in hubs if cells[i]['elevation_m'] >= high_from
                    and (cells[i]['cover'].get('heath_moor', 0) + cells[i]['cover'].get('woodland', 0)) * 2 >= r['cell_m2']),
                   key=lambda i: (-_habitat(r, cells[i]), i))[:t['seasonal_routes_max']]
    if lows and highs:
        _, to_woods = _dijkstra(r, costs, lows)
        for h in highs:
            path = _trace(to_woods, h)
            if len(path) > 1:
                paths.append({'kind': 'seasonal (red deer)', 'cells': path})
                for i in path:
                    uses[i] = uses.get(i, 0) + t['trail_from_uses']
    trail_cells = sorted(i for i, u in uses.items() if u >= t['trail_from_uses'])
    r['trails'] = {'paths': paths, 'cells': trail_cells}
    return r['trails']
