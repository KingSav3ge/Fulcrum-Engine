"""Money in line with each scenario's setting.

Money is held as a whole number of the setting's smallest coin (material `money`),
so the Core's exact conservation holds. Each currency's price level says how many
of those coins buy goods worth 1 kg of barley; every price follows the published
value table in data/materials.json. Data: data/currencies.json.
"""
import json
from functools import lru_cache
from pathlib import Path

import materials

DATA = Path(__file__).resolve().parents[1] / 'data' / 'currencies.json'


@lru_cache(maxsize=1)
def data():
    d = json.loads(DATA.read_text(encoding='utf-8'))
    for key, c in d['currencies'].items():
        units = [u[2] for u in c['denominations']]
        assert units == sorted(units, reverse=True) and units[-1] == 1, key
        assert type(c['base_per_kg_barley']) is int and c['base_per_kg_barley'] > 0, key
    return d


def currency(key):
    return data()['currencies'][key]


def value_g(material, quantity):
    """Worth in grams of barley at the published values."""
    v = materials.data()['value_in_barley']
    if material in v['per_kg']:
        return quantity * v['per_kg'][material] // 1000
    if material in v['per_piece']:
        return quantity * v['per_piece'][material]
    return 0


def price(material, quantity, key):
    """Price in the currency's smallest coin, rounded down (never below 1 for a non-zero value)."""
    worth = value_g(material, quantity)
    coins = worth * currency(key)['base_per_kg_barley'] // 1000
    return max(coins, 1 if worth else 0)


def quantity_for(material, coins, key):
    """The most of a material that a sum buys at the published price."""
    per_kg = materials.data()['value_in_barley']['per_kg'][material]
    return coins * 1000 * 1000 // (per_kg * currency(key)['base_per_kg_barley'])


def coins_to_barley_g(coins, key):
    return coins * 1000 // currency(key)['base_per_kg_barley']


def display(coins, key):
    """A readable sum: '£1 4s 2d', '3 den. 2 HS', '2gc 5sm'."""
    parts, left = [], coins
    denominations = currency(key)['denominations']
    for name, symbol, size in denominations:
        n, left = divmod(left, size)
        if n:
            parts.append(f'{symbol}{n}' if symbol == '£' else f'{n}{symbol}' if len(symbol) <= 2 else f'{n} {symbol}')
    return ' '.join(parts) or f'0{denominations[-1][1]}'
