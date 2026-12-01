"""Read-only views of goods: stock, consumption and wear as exact decimals.

Stock stays whole base units (see materials.py); these views only present it,
for the local app, the web app and tests. Wear and condition are shown as
fractions of whole items: two sickles, one of them 38% worn, are 1.62 sickles.
Nothing here changes a world.
"""
from decimal import Decimal, ROUND_DOWN

import materials
import money
import production

PLACES = Decimal('0.0001')  # wear and condition are shown to four decimals (0.01%)


def _fraction(value):
    """An exact Fraction as a Decimal cut (never rounded up) to four places."""
    return (Decimal(value.numerator) / Decimal(value.denominator)).quantize(PLACES, rounding=ROUND_DOWN)


def _text(value):
    return materials._plain(value)


def item_record(w, household, tool):
    """Whole pieces held, wear on the one in use, and the remaining amount as a decimal of items."""
    whole = w['stocks'][household].get(tool, 0)
    worn = _fraction(production.tool_worn(w, household, tool))
    return {'whole': whole, 'in_use_worn': _text(worn), 'in_use_condition': _text(1 - worn) if whole else '0',
            'remaining': _text(Decimal(whole) - worn), 'text': materials.display_items(tool, whole, worn)}


def stock_view(w, account, settings=None):
    """Every material an account holds, as exact decimals; worn items as fractions of whole items.

    `settings` are the viewing player's measurement settings (measures.py).
    """
    items = materials.data()['items']
    view = {}
    for material, quantity in sorted(w['stocks'][account].items()):
        if not quantity:
            continue
        record = materials.amount_record(material, quantity, settings)
        if material in items and items[material].get('wear_hours') and account in w.get('households', {}):
            record['wear'] = item_record(w, account, material)
            record['text'] = record['wear']['text']
        if material == 'money' and w.get('currency'):
            record['text'] = money.display(quantity, w['currency'])
        view[material] = record
    return view


def ledger_view(w, settings=None):
    """The world's opening, produced and consumed totals per material, as exact decimals."""
    return {part: {m: materials.amount_record(m, q, settings) for m, q in sorted(totals.items()) if q}
            for part, totals in w['ledger'].items()}


def building_condition(building):
    """A building's condition (hundredths of a percent) as a fraction of whole: 6250 -> '0.625'."""
    max_ = production.data()['upkeep']['condition_max']
    return _text((Decimal(building.get('condition', max_)) / max_).quantize(PLACES, rounding=ROUND_DOWN))
