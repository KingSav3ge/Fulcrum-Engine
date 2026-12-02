"""Bounded logs (rule logs-1): full detail for recent days, monthly summaries after that.

A living world records every transfer, decision and notice as it happens. Kept
forever, a 120-household year leaves about 15 MB of transfers alone. Each day end,
entries older than `detail_days` fold into monthly summaries:

- transfers: by reason and material, the total quantity and how many there were;
- decisions: by their explicit kind (older records: the first word), a count;
- notices: chronicle kinds (births, deaths, marriages, new offices, defaults,
  crimes) are kept in full for good; other kinds become a count;
- crimes: by kind and whether the thief was caught, a count.

Nothing is lost from the stock ledger, the lifetime decision counts or any
character's state. Totals for a reason over the whole run stay available through
`transfer_total`. Settings: data/logs.json.
"""
import json
from bisect import bisect_left
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / 'data' / 'logs.json'
DAY = 86400


@lru_cache(maxsize=1)
def data():
    spec = json.loads(DATA.read_text(encoding='utf-8'))
    assert spec['schema_version'] == 1
    assert all(type(spec[k]) is int and spec[k] > 0 for k in ('detail_days', 'month_days', 'decision_cap'))
    return spec


def build(w):
    w['history'] = {'months': {}, 'notices_scanned': 0}  # month number (str) -> summaries
    w['chronicle'] = []
    w.setdefault('crimes', [])


def month_of(w, at):
    return str(at // (data()['month_days'] * DAY))


def _month(w, at):
    return w['history']['months'].setdefault(month_of(w, at), {'transfers': {}, 'decisions': {}, 'notices': {},
                                                                 'crimes': {}})


def _split(entries, cutoff):
    """Index of the first entry at or after `cutoff` (entries are in time order)."""
    return bisect_left([e['at'] for e in entries], cutoff)


def roll(w):
    """Fold everything older than the detail window into monthly summaries."""
    spec = data()
    if 'history' not in w:  # a world saved before logs-1
        build(w)
    cutoff = w['seconds'] - w['history'].get('detail_days', spec['detail_days']) * DAY
    keep = set(spec['chronicle_kinds'])
    # Chronicle notices are copied as they arrive, so recent ones are already safe.
    for n in w['notices'][w['history']['notices_scanned']:]:
        if n['kind'] in keep:
            w['chronicle'].append(dict(n))
    old = _split(w['notices'], cutoff)
    for n in w['notices'][:old]:
        if n['kind'] not in keep:
            counts = _month(w, n['at'])['notices']
            counts[n['kind']] = counts.get(n['kind'], 0) + 1
    del w['notices'][:old]
    w['history']['notices_scanned'] = len(w['notices'])
    old = _split(w['transfers'], cutoff)
    for t in w['transfers'][:old]:
        row = _month(w, t['at'])['transfers'].setdefault(t['why'] + '|' + t['material'], [0, 0])
        row[0] += t['quantity']
        row[1] += 1
    del w['transfers'][:old]
    old = max(_split(w['decisions'], cutoff), len(w['decisions']) - spec['decision_cap'])
    for d in w['decisions'][:old]:
        counts = _month(w, d['at'])['decisions']
        kind = decision_kind(d)
        counts[kind] = counts.get(kind, 0) + 1
    del w['decisions'][:old]
    crimes = w.get('crimes', [])
    old = _split(crimes, cutoff)
    for c in crimes[:old]:
        counts = _month(w, c['at'])['crimes']
        kind = c['kind'] + (' caught' if c['caught'] else ' unseen')
        counts[kind] = counts.get(kind, 0) + 1
    del crimes[:old]


def keep_detail(w, days):
    """Keep full detail for `days` in this world (for checks and debugging; saves grow)."""
    assert type(days) is int and days > 0
    w['history']['detail_days'] = days


def transfer_reasons(w):
    """Every reason anything was moved for, recent or summarised."""
    reasons = {t['why'] for t in w['transfers']}
    for m in w['history']['months'].values():
        reasons |= {key.rsplit('|', 1)[0] for key in m['transfers']}
    return reasons


def transfer_total(w, why, material=None):
    """(quantity, count) moved for a reason over the whole run, recent detail plus summaries."""
    qty = count = 0
    for t in w['transfers']:
        if t['why'] == why and (material is None or t['material'] == material):
            qty, count = qty + t['quantity'], count + 1
    for m in w['history']['months'].values():
        for key, (q, n) in m['transfers'].items():
            r, mat = key.rsplit('|', 1)
            if r == why and (material is None or mat == material):
                qty, count = qty + q, count + n
    return qty, count


def notice_kinds(w):
    """Every kind of notice that has happened, recent or summarised."""
    kinds = {n['kind'] for n in w['notices']} | {n['kind'] for n in w['chronicle']}
    for m in w['history']['months'].values():
        kinds |= set(m['notices'])
    return kinds


def decision_kind(d):
    """A decision's explicit kind; records saved before kinds were explicit fall back to their first word."""
    return d.get('kind') or d['decision'].split(' ')[0]


def decision_total(w, kind):
    """How many decisions of a kind are in the detail and the summaries."""
    total = sum(1 for d in w['decisions'] if decision_kind(d) == kind)
    return total + sum(m['decisions'].get(kind, 0) for m in w['history']['months'].values())


def validate(w):
    for name in ('transfers', 'decisions', 'notices'):
        ats = [e['at'] for e in w[name]]
        assert ats == sorted(ats), f'{name} out of time order'
