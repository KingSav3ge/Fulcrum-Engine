"""Trade rules for a steady state that lasts years (profile trade-1, need C3.13; adopted by the user 2 December 2026).

Opt-in: a cast selects it with `rules: {"economy": "trade-1"}`; without it nothing here
runs and the settlement behaves as before. Numbers are in data/economy.json.

- **Thrifty buying**: a household short of food buys the most energy for its money
  first; only the week of variety it wants is bought by food group.
- **The trader buys village goods** (option, off in the draft): wool, yarn, cloth, hides, leather, tallow and
  planks, besides timber, wattle and thatch, at the published value less the trader's
  margin, with a capped demand each visit (optionally grain beyond 60 days too).
- **Heirless coin** goes to the treasury, which spends it on wages and repairs.

Every sale and purchase is a recorded transfer at published prices; stock is conserved.
"""
import json
from functools import lru_cache
from pathlib import Path

import materials

DATA = Path(__file__).resolve().parents[1] / 'data' / 'economy.json'


@lru_cache(maxsize=1)
def data():
    d = json.loads(DATA.read_text(encoding='utf-8'))
    assert d['schema_version'] == 1
    values = materials.data()['value_in_barley']['per_kg']
    for key, spec in d['profiles'].items():
        t = spec['trader_buys']
        assert 0 < t['buys_at_percent'] <= 100, key
        assert set(t['buys_up_to_g']) <= set(values) and set(t['keep_g']) <= set(values), key
        assert all(type(q) is int and q >= 0 for q in list(t['buys_up_to_g'].values()) + list(t['keep_g'].values())), key
        assert spec['heirless_money_to'] in ('treasury', 'commons-store'), key
    return d


def profile(w):
    key = w.get('rules', {}).get('economy')
    return data()['profiles'][key] if key else None


def validate_rules(w):
    key = w.get('rules', {}).get('economy')
    assert key is None or key in data()['profiles'], key


def coins_per_kcal_order(w, offers):
    """Foods ordered cheapest energy first (barley's worth per 1,000 kcal), then by name for replay."""
    values = materials.data()['value_in_barley']['per_kg']
    kcal = materials.data()['materials']

    def cost(m):
        return values[m] * 1000 // max(1, kcal[m]['food']['kcal_per_kg'])
    return sorted(offers, key=lambda m: (cost(m), m))


def thrifty(w):
    spec = profile(w)
    return bool(spec and spec['thrifty_buying']['enabled'])


def trader_terms(w, base_keep, base_wants, scale):
    """The trader's keep and demand for this visit under the profile: (keep_g, wants_g)."""
    spec = profile(w)
    keep, wants = dict(base_keep), {m: q * scale for m, q in base_wants.items()}
    if not spec:
        return keep, wants
    t = spec['trader_buys']
    if not t['enabled']:
        return keep, wants
    for m, q in t['buys_up_to_g'].items():
        wants[m] = wants.get(m, 0) + q * scale
        keep.setdefault(m, t['keep_g'].get(m, 0))
    return keep, wants


def grain_terms(w, scale):
    spec = profile(w)
    if not spec or not spec['trader_buys_grain']['enabled']:
        return None
    g = spec['trader_buys_grain']
    return g['keep_days'], {m: q * scale for m, q in g['buys_up_to_g'].items()}


def buys_at_percent(w, base):
    spec = profile(w)
    return spec['trader_buys']['buys_at_percent'] if spec else base


def heir_for_money(w, heir):
    """Where an heirless household's coin goes."""
    spec = profile(w)
    if spec and heir == 'commons-store':
        return spec['heirless_money_to']
    return heir
