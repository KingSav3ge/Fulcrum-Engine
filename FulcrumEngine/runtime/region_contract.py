"""The empty-region contract (empty-region-1, PROPOSED 2 December 2026).

A versioned way to make, describe, save and restore an empty region (stage R1) for other components (the
App via Emergent, Conductor's checks). It wraps region.generate and changes no result. Its data file,
data/region_contract.json, names the units, what each value is based on (the engine's own state, Claude's
provisional rule numbers, research windows, unknown, or absent) and the research rows each stands beside.

    initialize(request)  -> {'status': 'initialized', 'region', 'digest'} or {'status': 'rejected', 'code', 'reason'}
    describe(region)     -> the contract view: identity, units, land partition, deposits, living stocks,
                            wildlife and seasons, with a basis on every value and nulls for unknowns
    digest(region)       -> a fixed fingerprint of the whole state
    restore(saved)       -> the same as initialize's answer, for a saved region (JSON text or dict)
"""
import copy
import hashlib
import json
from functools import lru_cache
from pathlib import Path

import region

FIELDS = {'contract', 'seed', 'size', 'kind', 'profile'}


@lru_cache(maxsize=1)
def spec():
    return json.loads((Path(__file__).resolve().parents[1] / 'data' / 'region_contract.json').read_text())


def _reject(code, detail=''):
    reason = spec()['rejections'][code]
    return {'status': 'rejected', 'code': code, 'reason': reason + (f': {detail}' if detail else '')}


def check_request(request):
    """None if the request is valid, else the rejection."""
    d = region.data()
    if not isinstance(request, dict):
        return _reject('unknown_field', 'the request is not a set of named fields')
    if request.get('contract') != spec()['contract']:
        return _reject('unknown_contract', repr(request.get('contract')))
    extra = sorted(set(request) - FIELDS)
    if extra:
        return _reject('unknown_field', ', '.join(extra))
    seed = request.get('seed')
    if not isinstance(seed, str) or not seed or len(seed) > 200:
        return _reject('bad_seed')
    if request.get('size') not in d['sizes']:
        return _reject('unknown_size', repr(request.get('size')))
    kind = request.get('kind')
    if kind is not None and kind not in d['kinds'] and kind != 'mixed':
        return _reject('unknown_kind', repr(kind))
    if request.get('profile', 'region-1') not in d['profiles']:
        return _reject('unknown_profile', repr(request.get('profile')))
    return None


def initialize(request):
    """Make the empty region a request asks for. Pure: the same request always gives the same region."""
    bad = check_request(request)
    if bad:
        return bad
    r = region.generate(request['seed'], request['size'], profile=request.get('profile', 'region-1'),
                        kind=request.get('kind'))
    r['contract'] = spec()['contract']
    return {'status': 'initialized', 'region': r, 'digest': digest(r)}


def digest(r):
    """sha256 of the region's canonical JSON (sorted keys, no spaces), as 64 hex characters."""
    return hashlib.sha256(json.dumps(r, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _problems(r):
    d = region.data()
    out = []
    for key in ('schema_version', 'profile', 'seed', 'size', 'kind', 'side_cells', 'cell_m2', 'cells', 'day',
                'weather', 'wildlife'):
        if key not in r:
            out.append(f'missing {key}')
    if out:
        return out
    if r['profile'] not in d['profiles'] or r['size'] not in d['sizes']:
        out.append('unknown profile or size')
    if len(r['cells']) != r['side_cells'] ** 2:
        out.append('cell count does not match the side')
    for i, c in enumerate(r['cells']):
        if sum(c['cover'].values()) != r['cell_m2']:
            out.append(f'cell {i}: cover does not add up to the cell area')
            break
        whole = list(c['cover'].values()) + list(c.get('deposits', {}).values()) + [
            c.get(k, 0) for k in ('timber_g', 'deadwood_g', 'fish_g')]
        if any(type(v) is not int or v < 0 for v in whole):
            out.append(f'cell {i}: a stock is not a whole non-negative number')
            break
    for k, s in r['wildlife'].items():
        if type(s['count']) is not int or s['count'] < 0:
            out.append(f'{k}: count is not a whole non-negative number')
    return out


def restore(saved, expected_digest=None):
    """A saved region back in play, checked. A digest given with the save must match."""
    try:
        r = json.loads(saved) if isinstance(saved, str) else copy.deepcopy(saved)
    except ValueError as e:
        return _reject('corrupt_state', f'not JSON ({e})')
    if not isinstance(r, dict):
        return _reject('corrupt_state', 'not a region')
    if r.get('contract', spec()['contract']) != spec()['contract']:
        return _reject('unknown_contract', repr(r.get('contract')))
    problems = _problems(r)
    if problems:
        return _reject('corrupt_state', '; '.join(problems[:3]))
    got = digest(r)
    if expected_digest is not None and got != expected_digest:
        return _reject('corrupt_state', 'the digest does not match the save')
    return {'status': 'initialized', 'region': r, 'digest': got}


def describe(r):
    """The contract view of a region: every value with its basis; unknowns are null, never zero."""
    d = region.data()
    s = spec()
    tot = region.totals(r)
    area = len(r['cells']) * r['cell_m2']
    month = region.calendar_date(r)
    deposits = {}
    for k in s['deposits']['kinds']:
        g = tot['deposits_g'].get(k, 0)
        deposits[k] = {'occurrence_g': g, 'occurrence_basis': 'absent' if g == 0 else s['deposits']['occurrence_basis'],
                       'accessible_stock_g': None, 'accessible_stock_basis': 'unknown',
                       'research_gap': s['deposits']['research_gap']}
    if r.get('salt_spring'):
        deposits['salt']['spring'] = {'flow_g_per_year': r['salt_spring']['flow_g_per_year'],
                                      'basis': 'model_provisional', 'note': 'a brine source; prepared salt needs work'}
    wildlife = {}
    for k, st in sorted(r['wildlife'].items()):
        wildlife[k] = {'count': st['count'], 'count_basis': 'state',
                       'capacity_milli': region.carrying_capacity_milli(r, k), 'capacity_basis': 'model_provisional',
                       'capacity_research_gap': s['wildlife']['capacity_milli']['research_gap'],
                       'survival_basis': 'model_provisional',
                       'survival_research_gap': s['wildlife']['survival']['research_gap']}
    wf = d['renewables']['wild_food']
    offered = sum(region.wild_food_g(r, c) for c in r['cells'])
    return {
        'contract': s['contract'],
        'identity': {'id': r['id'], 'profile': r['profile'], 'seed': r['seed'], 'size': r['size'], 'kind': r['kind'],
                     'day': r['day'], 'digest': digest(r), 'research': s['research']},
        'units': s['units'],
        'initial_state': s['initial_state'],
        'land': {'area_m2': area, 'cover_m2': tot['cover_m2'], 'partition_holds': sum(tot['cover_m2'].values()) == area,
                 'basis': s['land']['basis'], 'research_gap': s['land']['research_gap'],
                 'cover_meanings': s['land']['cover_meanings'], 'attributes_not_area': s['land']['attributes_not_area'],
                 'river_cells': tot['river_cells'], 'meres': tot['meres']},
        'deposits': deposits,
        'living_stocks': {k: {'g': tot[k], **v} for k, v in s['living_stocks'].items()},
        'wildlife': wildlife,
        'seasons': {
            'date': month,
            'wild_food_eligible_months': [i for i, v in enumerate(wf['month_share_permille']) if v > 0],
            'wild_food_eligible_basis': 'model_provisional',
            'wild_food_offered_g_this_month': offered, 'wild_food_offered_basis': 'state',
            'growth_index': region.growth_index(r), 'growth_index_basis': 'state',
            'year_kind': r['weather']['year_kind'], 'daily_weather_basis': 'model_provisional',
        },
        'unknowns': [
            {'value': 'accessible or extractable stock of every deposit', 'research_gap': 'R1-064'},
            {'value': 'local daily rainfall and spell distribution (the model uses its own monthly means)', 'research_gap': 'R1-059'},
            {'value': 'measured wildlife carrying capacity and survival (the model uses authored limits)', 'research_gap': 'R1-061, R1-062'},
            {'value': 'measured unmanaged woodland growth (the model uses its own rate)', 'research_gap': 'R1-060'},
            {'value': 'wild food left after wildlife eat their share (the model offers a share only)', 'research_gap': 'R1-063'},
            {'value': 'local land-cover proportions (the model uses its terrain rules)', 'research_gap': 'R1-065'},
            {'value': 'dated local presence of each species', 'research_gap': None},
        ],
    }
