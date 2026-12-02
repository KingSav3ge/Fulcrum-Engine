"""The player's grant within the region's cap (stage R5 preparation, PROVISIONAL, 2 December 2026).

The region's cap is the number of settlements the founding rule allows (region_support.sites). A grant is
the site of a new settlement: lawful under the founding rule (min_spacing_km from every centre, outside
every claim, room for its own claim) and with water in or beside its cell. Once no lawful site is left,
the region is at its cap and every grant is refused. The rule in force is region.json 'grant' 'rule'.
"""
import math

import region
import region_support as S


def spec():
    return S.spec()['grant']


def _wet(r, index):
    n = r['side_cells']
    w = S.spec()['sites']['needs_water_within_cells']
    x, y = index % n, index // n
    return any(0 <= x + dx < n and 0 <= y + dy < n
               and (r['cells'][(y + dy) * n + x + dx].get('river_m') or r['cells'][(y + dy) * n + x + dx].get('mere'))
               for dx in range(-w, w + 1) for dy in range(-w, w + 1))


def _per_person(r):
    return S._land_per_person(r, [S.cell_supply(r, i, c['cover']) for i, c in enumerate(r['cells'])])


def _far_enough(r, settlements, index, km):
    n = r['side_cells']
    side = math.isqrt(r['cell_m2'])
    return all(((index % n - s['cell'] % n) ** 2 + (index // n - s['cell'] // n) ** 2) * side * side >= (km * 1000) ** 2
               for s in settlements)


def lawful(r, settlements, index, *, per_person=None, rule=None):
    """(True, reason) if a new settlement may be founded at this cell under the grant rule, else (False, why)."""
    rule = rule or spec()['rule']
    sites = S.spec()['sites']
    per_person = per_person or _per_person(r)
    if not 0 <= index < len(r['cells']):
        return False, 'that place is outside the region'
    if not _wet(r, index):
        return False, 'no water in or beside that place'
    if not S.may_found(r, list(settlements), index, per_person):
        return False, (f'too close: the founding rule needs {sites["min_spacing_km"]} km from every settlement and '
                       'room outside the land each one claims')
    if rule == 'start_spacing' and not _far_enough(r, settlements, index, sites['start_spacing_km']):
        return False, f'the grant rule needs {sites["start_spacing_km"]} km from every settlement'
    return True, 'obeys the founding rule, with water at hand'


def room(r, settlements):
    """How many more settlements the founding rule still allows beside these, each newly founded and the best
    sites first, as the region's cap is counted (region_support.sites): what is left under the cap."""
    return len(S.sites(r, existing=settlements))


def grant(r, settlements, cell=None, *, rule=None):
    """The player's grant. Returns {'granted': bool, 'cell', 'people', 'claim_radius_m', 'reason'} and records
    the decision in the region's records. The grant gives a site; founding the settlement there is separate."""
    import region_settlement as RS
    rule = rule or spec()['rule']
    founded = S.spec()['sites']['founded_people']
    per_person = _per_person(r)
    if not any(_wet(r, i) and S.may_found(r, list(settlements), i, per_person) for i in range(len(r['cells']))):
        out = {'granted': False, 'cell': cell, 'reason': 'the region is at its cap: no site is left that the founding rule allows'}
    elif cell is not None and rule != 'best_site':
        ok, why = lawful(r, settlements, cell, per_person=per_person, rule=rule)
        out = {'granted': ok, 'cell': cell, 'reason': why}
    else:
        best, why = None, None
        try:
            best, why = RS.choose_site(r, founded, settlements)
        except AssertionError:
            pass
        if best is not None and rule == 'start_spacing' and not _far_enough(r, settlements, best, S.spec()['sites']['start_spacing_km']):
            best, why = None, None
        out = ({'granted': True, 'cell': best, 'reason': 'the best free site: ' + why} if best is not None else
               {'granted': False, 'cell': None, 'reason': 'no free site meets the grant rule'})
        if cell is not None and rule == 'best_site':
            out['reason'] += ' (the best_site rule assigns the site; the place asked for is not used)'
    if out['granted']:
        out.update(people=founded, claim_radius_m=S.claim_radius_m(r, founded, per_person))
    region._record(r, 'grant ' + ('made' if out['granted'] else 'refused'), f'{rule} rule: {out["reason"]}',
                   cell=out['cell'])
    return out
