"""Player-local measurement: show and read amounts in each player's own units.

The engine keeps stock in whole base units (g, ml, piece) and lengths and areas in
metres and square metres. This module only converts, for display and for amounts a
player types. Each player's settings choose, per kind of measure, the units used
(several at once, like "5 lb 3 oz" or "5 ft 10 in"), which units apply at which
size (feet and inches under a kilometre, kilometres above), what each unit is
called, and any custom units of their own ("sack" = 50 kg). Unit definitions and
presets are in data/measures.json.

Settings shape (every field optional):
    {"preset": "canadian",
     "units": {"mass": ["kg"], "length": [{"below": "1000", "units": ["ft", "in"]}, {"units": ["km"]}]},
     "names": {"lb": "lbs", "km": {"one": "klick", "many": "klicks"}},
     "custom_units": {"sack": {"kind": "mass", "per": "50000", "one": "sack", "many": "sacks"}},
     "decimals": 2,
     "style": "symbol"}          # or "name": "5 pounds 3 ounces"

Amounts that convert exactly are shown exactly ("0.715 kg"); amounts that don't
(grams into pounds) are rounded for display to `decimals` places of the last unit.
Stock itself is never rounded.
"""
import copy
import json
import re
from decimal import Decimal, ROUND_HALF_EVEN
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / 'data' / 'measures.json'
EXACT_PLACES = 6     # a conversion that ends within this many places is shown exactly
MAX_DECIMALS = 6


@lru_cache(maxsize=1)
def _load():
    data = json.loads(DATA.read_text(encoding='utf-8'))
    validate(data)
    return data


def data():
    """The validated measurement data, shared and read-only: never modify it."""
    return _load()


def presets():
    """{preset key: label}, for a settings screen."""
    return {k: p['label'] for k, p in _load()['presets'].items()}


def _check_unit(key, u, kinds):
    assert u['kind'] in kinds, key
    assert Decimal(u['per']) > 0, key
    assert u.get('one') and u.get('many'), key


def _check_choice(choice, units, kind):
    """A kind's choice: a list of unit keys, or size bands each with a list of unit keys."""
    assert isinstance(choice, list) and choice, kind
    bands = choice if isinstance(choice[0], dict) else [{'units': choice}]
    last = Decimal(-1)
    for i, band in enumerate(bands):
        assert isinstance(band, dict) and band.get('units'), kind
        if i < len(bands) - 1:
            below = Decimal(band['below'])
            assert below > last, f'{kind}: size bands must rise'
            last = below
        else:
            assert 'below' not in band, f'{kind}: the last band covers every larger size'
        sizes = []
        for unit in band['units']:
            assert unit in units and units[unit]['kind'] == kind, (kind, unit)
            sizes.append(Decimal(units[unit]['per']))
        assert sizes == sorted(sizes, reverse=True) and len(set(sizes)) == len(sizes), \
            f'{kind}: mixed units go largest first'


def validate(data):
    assert data['schema_version'] == 1
    kinds = set(data['base_units'])
    for key, u in data['units'].items():
        _check_unit(key, u, kinds)
    for key, p in data['presets'].items():
        assert set(p['units']) == kinds, key
        for kind, choice in p['units'].items():
            _check_choice(choice, data['units'], kind)
    assert data['default_preset'] in data['presets']
    assert 0 <= data['default_decimals'] <= MAX_DECIMALS


@lru_cache(maxsize=1)
def _default():
    return _resolve({})


def resolve(settings=None):
    """A player's full settings: preset units with their overrides, names and custom units applied.

    The result is shared when `settings` is empty: never modify it.
    """
    if not settings:
        return _default()
    return _resolve(settings)


def _resolve(settings):
    d = _load()
    preset = settings.get('preset', d['default_preset'])
    assert preset in d['presets'], f'unknown preset {preset}'
    units = copy.deepcopy(d['units'])
    for key, u in settings.get('custom_units', {}).items():
        assert key not in d['units'], f'{key} is already a unit; rename it instead'
        u = {'symbol': '', **u}  # shown by name unless the player gives a symbol
        _check_unit(key, u, set(d['base_units']))
        units[key] = u
    for key, name in settings.get('names', {}).items():
        assert key in units, f'cannot rename unknown unit {key}'
        if isinstance(name, str):
            units[key]['symbol'] = name
            units[key]['one'] = units[key]['many'] = name
        else:
            units[key].update({k: v for k, v in name.items() if k in ('symbol', 'one', 'many')})
    choices = {**copy.deepcopy(d['presets'][preset]['units']), **settings.get('units', {})}
    for kind, choice in choices.items():
        assert kind in d['base_units'], f'unknown kind {kind}'
        _check_choice(choice, units, kind)
    decimals = settings.get('decimals', d['default_decimals'])
    assert type(decimals) is int and 0 <= decimals <= MAX_DECIMALS
    style = settings.get('style', 'symbol')
    assert style in ('symbol', 'name')
    return {'units': units, 'choices': choices, 'decimals': decimals, 'style': style}


def _band(choice, base):
    bands = choice if isinstance(choice[0], dict) else [{'units': choice}]
    for band in bands:
        if 'below' not in band or abs(base) < Decimal(band['below']):
            return band['units']


def _plain(value):
    text = format(value, 'f')
    return text.rstrip('0').rstrip('.') if '.' in text else text


def _label(unit, value, style):
    if style == 'name' or not unit['symbol']:
        return unit['one'] if value == 1 else unit['many']
    return unit['symbol']


def parts(kind, base, settings=None):
    """The amount split into the player's units: [(unit key, Decimal value), ...], largest first."""
    r = resolve(settings) if settings is None or 'choices' not in settings else settings
    base = Decimal(base)
    keys = _band(r['choices'][kind], base)
    per = [Decimal(r['units'][k]['per']) for k in keys]
    smallest = base / per[-1]
    exact = smallest == smallest.quantize(Decimal(1).scaleb(-EXACT_PLACES))
    if not exact:
        smallest = smallest.quantize(Decimal(1).scaleb(-r['decimals']), rounding=ROUND_HALF_EVEN)
    total = smallest * per[-1]  # the shown amount in base units, after any display rounding
    out, rest = [], total
    for key, size in zip(keys[:-1], per[:-1]):
        whole = int(rest / size)
        if whole:
            out.append((key, Decimal(whole)))
            rest -= whole * size
    last = rest / per[-1]
    last = last.quantize(Decimal(1).scaleb(-EXACT_PLACES)) if exact else last.quantize(
        Decimal(1).scaleb(-r['decimals']), rounding=ROUND_HALF_EVEN)
    if last or not out:
        out.append((keys[-1], last.normalize() if last else Decimal(0)))
    return out


def display(kind, base, settings=None):
    """Text for an amount in the player's units: '5 lb 3.47 oz', '0.715 kg', '1.2 km'."""
    r = resolve(settings) if settings is None or 'choices' not in settings else settings
    pieces = []
    for key, value in parts(kind, base, r):
        unit = r['units'][key]
        label = _label(unit, value, r['style'])
        pieces.append(f'{_plain(value)} {label}' if label else _plain(value))
    return ' '.join(pieces)


_AMOUNT = re.compile(r'\s*(\d+(?:[.,]\d+)?|\d*[.,]\d+)\s*([^\d\s][^\d]*?)?\s*(?=\d|$)')


def parse(kind, text, settings=None):
    """The exact base amount (Decimal) for what a player typed: '5 lb 3 oz', '2.5 km', '3 sacks'.

    A bare number is read in the player's first unit for that kind. Any unit of the
    right kind is understood by its key, symbol or names, including renamed and
    custom units.
    """
    r = resolve(settings)
    lookup = {}
    choice = r['choices'][kind]
    chosen = [k for band in (choice if isinstance(choice[0], dict) else [{'units': choice}]) for k in band['units']]
    # The player's own units win when two share a word (US and imperial "fl oz").
    for key in chosen + [k for k in r['units'] if k not in chosen]:
        u = r['units'][key]
        if u['kind'] != kind:
            continue
        for word in (key, u['symbol'], u['one'], u['many']):
            if word:
                lookup.setdefault(word.lower(), key)
    default = _band(r['choices'][kind], 0)[0]
    total, pos, found = Decimal(0), 0, False
    text = text.strip()
    while pos < len(text):
        m = _AMOUNT.match(text, pos)
        assert m and m.end() > pos, f'cannot read "{text}"'
        number, word = m.group(1).replace(',', '.'), (m.group(2) or '').strip().lower().rstrip('.')
        key = lookup.get(word) if word else default
        assert key, f'"{word}" is not a {kind} unit'
        total += Decimal(number) * Decimal(r['units'][key]['per'])
        pos, found = m.end(), True
    assert found, f'cannot read "{text}"'
    return total


def to_stock(kind, text, settings=None):
    """Whole base units for a typed amount (nearest unit; halves to even), with what rounding changed.

    Returns (whole base units, Decimal difference from what was typed).
    """
    assert kind in ('mass', 'volume', 'count'), 'only stock kinds have whole base units'
    exact = parse(kind, text, settings)
    whole = int(exact.quantize(Decimal(1), rounding=ROUND_HALF_EVEN))
    return whole, Decimal(whole) - exact
