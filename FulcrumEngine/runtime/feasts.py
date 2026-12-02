"""Feast days and baking to order (profile feast-1, adopted by the user 2 December 2026; opt-in).

Numbers and profiles are in data/feasts.json. A world's profile is chosen in its cast's rules
(`rules: {"feasts": "feast-1"}`); a world or save without one keeps none-1, which changes nothing.

Under feast-1, households order pies and cakes from the baker instead of hoping to find one spare:
- comfortable and wealthy households order each week while the trader is in the village;
- for a feast day, every household that can spare the coin orders at the trader's last visit before it
  (two days before, at 09:00, when no trader comes).
The baker takes an order only when it can bake it in time and can secure every ingredient at once: from the
bakehouse's own stock, the trader's cart, or households in the village with some to spare. The household
pays the baker when it orders; the baker buys the ingredients there and then, and holds them for the order,
out of the household's meals, the market and bread. Ordered pies are baked before bread (feast pies from two
days before the feast) and delivered as they come out of the oven. Whatever is not baked in time is paid
back from the baker's coin, and when the baker is short of coin it hands over the ingredients it bought for the
unbaked part; any shortfall left is counted, not hidden. A household that wanted
a pie but could not order one is counted by reason, so missing ingredients and a busy baker show in reports.
"""
import json
from functools import lru_cache
from pathlib import Path

import materials

DATA = Path(__file__).resolve().parents[1] / 'data' / 'feasts.json'
HOUR, DAY, YEAR_DAYS = 3600, 86400, 365


@lru_cache(maxsize=1)
def data():
    d = json.loads(DATA.read_text(encoding='utf-8'))
    validate(d)
    return d


def validate(d):
    mats = materials.data()['materials']
    assert d['schema_version'] == 1 and d['default_profile'] in d['profiles']
    for key, p in d['profiles'].items():
        if not p['orders']:
            continue
        for part in ('weekly', 'feast'):
            o = p[part]
            assert type(o['g_per_person']) is int and type(o['keep_days_of_food_coin']) is int, (key, part)
            assert all(c in p['prefer'] for c in o['wealth_classes']), (key, part)
        assert type(p['weekly']['refund_after_hours']) is int and p['weekly']['refund_after_hours'] > 0
        f = p['feast']
        assert 0 <= f['order_hour_without_trader'] < 24 and f['days_before_without_trader'] >= 1
        assert type(f['bake_from_days_before']) is int and f['bake_from_days_before'] >= 1
        assert type(p['baker_hours_percent']) is int and 0 < p['baker_hours_percent'] <= 100
        for kinds in p['prefer'].values():
            assert all(m in mats and 'food' in mats[m] for m in kinds), key
        for m, g in {**p['trader_brings_g'], **p['baker_keeps_g']}.items():
            assert m in mats and type(g) is int, (key, m)
        for s in p['trader_brings_seasonal_g']:
            assert s['material'] in mats and type(s['grams']) is int and 0 <= s['from_day'] <= s['to_day'] < YEAR_DAYS
        assert all(0 <= f['day'] < YEAR_DAYS for f in p['feast_days']), key


def _p():
    import people
    return people


def profile(w):
    name = w.get('rules', {}).get('feasts') or data()['default_profile']
    return name, data()['profiles'][name]


def orders_on(w):
    return profile(w)[1]['orders']


def build(w):
    """Check the profile; under an ordering profile, open the order book (worlds without one are untouched)."""
    import cooking
    name, prof = profile(w)
    if not prof['orders']:
        return
    assert cooking.enabled(w), f'{name} needs a cooking profile: pies and cakes belong to cooking'
    w.setdefault('feasts', {'orders': [], 'next': 1, 'stats': {
        'feasts_held': 0, 'ordered_g': {}, 'delivered_g': {}, 'orders': 0, 'refunds': 0,
        'paid_coins': 0, 'refunded_coins': 0, 'unrefunded_coins': 0, 'not_ordered': {}}})


def day_of_year(w, seconds=None):
    return ((w['seconds'] if seconds is None else seconds) // DAY) % YEAR_DAYS


def feast_on(w, day):
    return next((f for f in profile(w)[1]['feast_days'] if f['day'] == day % YEAR_DAYS), None)


def recipes(kind):
    """The baker's recipes that make a kind of pie or cake (cooking_only or feasts_only processes)."""
    import production
    return [(k, v) for k, v in production.data()['processes'].items()
            if v.get('output') == kind and v['job'] == 'baker' and (v.get('cooking_only') or v.get('feasts_only'))]


def _recipe(key):
    import production
    return production.data()['processes'][key]


_BAKERY = {}


def bakery(w):
    """The household of a living baker with a bakehouse in the settlement, or None (looked up once an hour)."""
    hit = _BAKERY.get(id(w))
    if hit and hit[0] == w['seconds'] and hit[1] is w:
        return hit[2]
    found = _find_bakery(w)
    _BAKERY.clear()
    _BAKERY[id(w)] = (w['seconds'], w, found)
    return found


def _find_bakery(w):
    P = _p()
    if not any(b['type'] == 'bakehouse' for b in w['layout'].get('buildings', {}).values()):
        return None
    homes = sorted({p['household'] for p in w['people'].values() if p['alive'] and p['job'] == 'baker'
                    and p['household'] in w['households'] and P.living(w, p['household'])})
    return homes[0] if homes else None


def trader_brings(w):
    """What the trader brings this visit under the profile, besides the ordinary goods."""
    name, prof = profile(w)
    if not prof['orders']:
        return {}
    brings = dict(prof['trader_brings_g'])
    day = day_of_year(w)
    for s in prof['trader_brings_seasonal_g']:
        if s['from_day'] <= day <= s['to_day']:
            brings[s['material']] = brings.get(s['material'], 0) + s['grams']
    return brings


def _count(stats, key, n=1):
    stats[key] = stats.get(key, 0) + n


# ---------------------------------------------------------------- when orders are taken

def at_trader(w):
    """While the trader is in the village: a coming feast's orders at its last visit before the feast, and
    the week's orders; then the baker tops up its stores of butter and honey from its own coin."""
    if not orders_on(w):
        return
    prof = profile(w)[1]
    today = w['seconds'] // DAY
    w['feasts']['trader_here'] = w['seconds']
    for days in range(1, materials.data()['trader']['every_days'] + 1):
        coming = feast_on(w, day_of_year(w) + days)
        if coming:
            _feast_orders(w, coming, today, days)
            break
    _take_orders(w, 'weekly', 'the weekly treat', bake_from=w['seconds'],
                 refund_at=w['seconds'] + prof['weekly']['refund_after_hours'] * HOUR)
    baker = bakery(w)
    if baker:
        stock = w['stocks'][baker]
        for m, g in sorted(prof['baker_keeps_g'].items()):
            short = min(g - stock.get(m, 0), w['stocks']['trader'].get(m, 0))
            if short > 0:
                _buy(w, baker, 'trader', m, short, 'for the bakehouse stores')


def hour(w, hour_of_day):
    """Refund lapsed orders; with no trader coming, a feast's orders are taken two days before it."""
    if not orders_on(w):
        return
    _refund_lapsed(w)
    prof = profile(w)[1]['feast']
    if not w['conditions']['trader'] and hour_of_day == prof['order_hour_without_trader']:
        days = prof['days_before_without_trader']
        coming = feast_on(w, day_of_year(w) + days)
        if coming:
            _feast_orders(w, coming, w['seconds'] // DAY, days)


def _feast_orders(w, feast, today, days):
    prof = profile(w)[1]
    w['feasts']['stats']['feasts_held'] += 1
    start = max(today, today + days - prof['feast']['bake_from_days_before'])
    _take_orders(w, 'feast', feast['name'], bake_from=max(w['seconds'], start * DAY), refund_at=(today + days + 1) * DAY)


# ---------------------------------------------------------------- taking an order

def _coin_reserve(w, household, days):
    import money
    barley = materials.grams_for_kcal('barley', days * _p().daily_need(w, household))
    return money.price('barley', barley, w['currency'])


def _working_hours(w, start, end):
    """The baker's working hours between two times."""
    P = _p()
    hours = P.jobs()['jobs']['baker']['hours']
    n, t = 0, (start // HOUR) * HOUR
    while t < end:
        n += P._in_hours((t // HOUR) % 24, hours)
        t += HOUR
    return n


def _hours_booked(w, baker, until):
    """Oven time (seconds) still needed by the open orders that compete for the baker's hours before
    `until` (any that may be baked before then), at one full batch an hour."""
    total = 0
    for o in w['feasts']['orders']:
        if o['baker'] == baker and o['bake_from'] < until:
            total += (o['grams'] - o['delivered']) * HOUR // _recipe(o['recipe'])['output_g']
    return total


def _amounts(proc, grams):
    """Ingredients for `grams` of a recipe's output (rounded up), fuel aside."""
    return {m: -(-g * grams // proc['output_g']) for m, g in proc['inputs'].items() if m != 'brush'}


def _trader_here(w):
    return w['conditions']['trader'] and w['feasts'].get('trader_here') == w['seconds']


def _sources(w, baker, material):
    """Where the baker could get a material now: [(seller, grams)], the trader's cart first."""
    import production
    out = []
    if _trader_here(w) and w['stocks']['trader'].get(material, 0):
        out.append(('trader', w['stocks']['trader'][material]))
    for h in production._holders(w, material):
        spare = production._spare(w, h, material, baker)
        if spare > 0:
            out.append((h, spare))
    return out


def _plan(w, baker, kind, grams, days=1):
    """The first recipe for which the baker can secure every ingredient now: (key, purchases, cost), or
    (None, missing materials, 0). Perishable ingredients are bought with enough over to cover what spoils
    in the `days` before the order is due."""
    P = _p()
    stock = w['stocks'][baker]
    held = reserved(w, baker, keeps=False)
    mats = materials.data()['materials']
    missing = set()
    for key, proc in recipes(kind):
        buys, cost, ok = [], 0, True
        for m, need in _amounts(proc, grams).items():
            bp = mats[m].get('food', {}).get('spoil_bp_per_day', 0)
            need += -(-need * bp * days // 10000)
            short = need - max(0, stock.get(m, 0) - held.get(m, 0))
            for seller, spare in _sources(w, baker, m):
                if short <= 0:
                    break
                take = min(short, spare)
                buys.append((seller, m, take))
                cost += P._price(w, m, take)
                short -= take
            if short > 0:
                ok = False
                missing.add(m)
        if ok:
            return key, buys, cost
    return None, sorted(missing), 0


def _take_orders(w, part, occasion, *, bake_from, refund_at):
    P = _p()
    name, prof = profile(w)
    spec = prof[part]
    book = w['feasts']
    baker = bakery(w)
    hours = _working_hours(w, bake_from, refund_at) * prof['baker_hours_percent'] // 100 * HOUR
    for household, h in sorted(w['households'].items()):
        cls = h.get('wealth_class')
        members = P.living(w, household)
        if not h['auto'] or not members or cls not in spec['wealth_classes'] or household == baker:
            continue
        if any(o['household'] == household and o['part'] == part for o in book['orders']):
            continue  # one open order of each kind of occasion at a time
        if baker is None:
            _count(book['stats']['not_ordered'], 'no baker with a bakehouse')
            continue
        grams = spec['g_per_person'] * len(members)
        price_any = min(P._price(w, k, grams) for k in prof['prefer'][cls])
        if w['stocks'][household].get('money', 0) - price_any < _coin_reserve(w, household, spec['keep_days_of_food_coin']):
            _count(book['stats']['not_ordered'], 'cannot spare the coin')
            continue
        missing, choice, short_of_coin = set(), None, False
        for kind in prof['prefer'][cls]:
            price = P._price(w, kind, grams)
            if w['stocks'][household].get('money', 0) - price < _coin_reserve(w, household, spec['keep_days_of_food_coin']):
                continue
            key, buys, cost = _plan(w, baker, kind, grams, days=-(-(refund_at - w['seconds']) // DAY))
            if key and cost <= w['stocks'][baker].get('money', 0) + price:
                choice = (kind, key, buys, price)
                break
            if key:
                short_of_coin = True
            else:
                missing |= set(buys)
        if choice is None:
            if short_of_coin:
                _count(book['stats']['not_ordered'], 'the baker cannot afford the ingredients at the price')
            else:
                _count(book['stats']['not_ordered'], 'no ingredients: ' + ', '.join(sorted(missing)))
            continue
        kind, key, buys, price = choice
        if _hours_booked(w, baker, refund_at) + grams * HOUR // _recipe(key)['output_g'] > hours:
            _count(book['stats']['not_ordered'], 'the baker is fully booked')
            continue
        label = materials.data()['materials'][kind]['label']
        why = f'{name}: ordered {materials.display(kind, grams)} of {label} for {occasion}'
        P._pay(w, household, baker, price, f'{name}: paid the baker for an order of {label}')
        for seller, m, take in buys:
            _buy(w, baker, seller, m, take, 'for an order')
        order = {'id': book['next'], 'household': household, 'baker': baker, 'kind': kind, 'recipe': key,
                 'grams': grams, 'delivered': 0, 'paid': price, 'at': w['seconds'], 'part': part,
                 'bake_from': bake_from, 'refund_at': refund_at, 'occasion': occasion}
        book['next'] += 1
        book['orders'].append(order)
        _count(book['stats']['ordered_g'], kind, grams)
        book['stats']['orders'] += 1
        book['stats']['paid_coins'] += price
        P._record(w, members[0], f'ordered {label} from the baker',
                  f'{why}; paid {P._display_money(w, price)}; the baker had or bought every ingredient '
                  f'({cls} household)', household=household, order=order['id'], kind='ordered')


def _buy(w, baker, seller, material, grams, purpose):
    import money
    P = _p()
    grams = min(grams, w['stocks'][seller].get(material, 0))
    cost = P._price(w, material, grams)
    purse = w['stocks'][baker].get('money', 0)
    if cost > purse:
        grams = min(grams, money.quantity_for(material, purse, w['currency']))
        cost = P._price(w, material, grams)
    if grams <= 0 or cost > purse:
        return 0
    why = f'{profile(w)[0]}: the baker bought {material.replace("_", " ")} {purpose}'
    P._move(w, seller, baker, material, grams, why)
    P._pay(w, baker, seller, cost, why)
    return grams


def _refund_lapsed(w):
    P = _p()
    book = w['feasts']
    keep = []
    for o in book['orders']:
        if w['seconds'] < o['refund_at']:
            keep.append(o)
            continue
        short = o['grams'] - o['delivered']
        due = o['paid'] * short // o['grams']
        back = min(due, w['stocks'][o['baker']].get('money', 0))
        why = f'{profile(w)[0]}: refund for an order not baked in time'
        if back:
            P._pay(w, o['baker'], o['household'], back, why)
        kind_value, given = 0, []
        if due > back:  # short of coin: the baker hands over what it bought for the undelivered part
            for m, g in sorted(_amounts(_recipe(o['recipe']), short).items()):
                g = min(g, w['stocks'][o['baker']].get(m, 0))
                if g > 0 and kind_value < due - back:
                    P._move(w, o['baker'], o['household'], m, g, why + ', in ingredients')
                    kind_value += P._price(w, m, g)
                    given.append(materials.display(m, g) + ' ' + m.replace('_', ' '))
        book['stats']['refunded_coins'] += back
        book['stats']['refunded_in_kind_coins'] = book['stats'].get('refunded_in_kind_coins', 0) + min(kind_value, due - back)
        book['stats']['unrefunded_coins'] += max(0, due - back - kind_value)
        book['stats']['refunds'] += 1
        who = P.living(w, o['household'])
        if who:
            P._record(w, who[0], 'refunded by the baker',
                      f'{why}: {short} g of {o["kind"].replace("_", " ")}; {P._display_money(w, back)} of {P._display_money(w, due)} paid back'
                      + (f', and {", ".join(given)} handed over' if given else ''),
                      household=o['household'], order=o['id'], kind='refunded')
    book['orders'] = keep


# ---------------------------------------------------------------- the baker at work

def _ordered_proc(w, proc):
    return orders_on(w) and bool(proc.get('cooking_only') or proc.get('feasts_only'))


def open_g(w, baker, kind, now=True):
    """Grams of a kind still to bake for open orders (by default only orders due to be baked now)."""
    if not orders_on(w):
        return 0
    return sum(o['grams'] - o['delivered'] for o in w['feasts']['orders']
               if o['baker'] == baker and o['kind'] == kind and (not now or o['bake_from'] <= w['seconds']))


def target_g(w, household, proc):
    """How much of a pie or cake the baker aims to hold: the profile's stock target, or under orders,
    what open orders due now still need."""
    if _ordered_proc(w, proc):
        return open_g(w, household, proc['output'])
    return proc['target_g']


def ordered_first(w, household, procs):
    """Under orders, recipes with open orders come before bread, the soonest due first."""
    if not orders_on(w):
        return procs
    def due(kv):
        if 'output' not in kv[1] or open_g(w, household, kv[1]['output']) <= 0:
            return (1, 0)
        return (0, min(o['refund_at'] for o in w['feasts']['orders']
                       if o['baker'] == household and o['kind'] == kv[1]['output'] and o['bake_from'] <= w['seconds']))
    return sorted(procs, key=due)


def buy_times(w, proc):
    """Craft-1 buys four batches' worth of a missing input; for baking to order, one batch."""
    return 1 if _ordered_proc(w, proc) else 4


def may_buy(w, household, proc, missing):
    """For baking to order, buy nothing unless every missing ingredient can be had in the village now (so
    meat is not bought to spoil while butter is missing)."""
    if not _ordered_proc(w, proc):
        return True
    return all(m == 'brush' or _sources(w, household, m) for m in missing)


def fit_percent(w, household, proc, pct):
    """For baking to order, a batch is no bigger than the open orders need, and is cut to what the bakehouse
    holds, so it is not held up for want of a few grams lost to spoilage."""
    if not _ordered_proc(w, proc):
        return pct
    stock = w['stocks'][household]
    wanted = -(-max(0, open_g(w, household, proc['output']) - stock.get(proc['output'], 0)) * 100 // proc['output_g'])
    pct = min(pct, max(1, wanted))
    fits = [stock.get(m, 0) * 100 // g for m, g in proc['inputs'].items() if m != 'brush' and g]
    if not fits or min(fits) >= pct:
        return pct
    return min(fits) or pct  # what the bakehouse holds (a few grams may have spoiled); none at all: buy as usual


def deliver(w, baker, kind):
    """Deliver what has just come out of the oven to open orders due now, oldest first."""
    if not orders_on(w):
        return
    P = _p()
    book = w['feasts']
    for o in book['orders']:
        if o['baker'] != baker or o['kind'] != kind or o['bake_from'] > w['seconds']:
            continue
        give = min(o['grams'] - o['delivered'], w['stocks'][baker].get(kind, 0))
        if give <= 0:
            break
        P._move(w, baker, o['household'], kind, give, f'{profile(w)[0]}: the baker delivered an order')
        o['delivered'] += give
        _count(book['stats']['delivered_g'], kind, give)
        if o['delivered'] >= o['grams']:
            who = P.living(w, o['household'])
            if who:
                P._record(w, who[0], f'received {materials.display(kind, o["grams"])} of {kind.replace("_", " ")}',
                          f'{profile(w)[0]}: order for {o["occasion"]} baked and delivered',
                          household=o['household'], order=o['id'], kind='received')
    book['orders'] = [o for o in book['orders'] if o['delivered'] < o['grams']]


def reserved(w, household, keeps=True):
    """What the baker holds for open orders (each by its recipe, for the grams not yet delivered) and the
    bakehouse's stores: kept out of the household's meals, the market, sales and bread."""
    if not orders_on(w):
        return {}
    out = {}
    for o in w['feasts']['orders']:
        if o['baker'] == household:
            for m, g in _amounts(_recipe(o['recipe']), o['grams'] - o['delivered']).items():
                out[m] = out.get(m, 0) + g
    if keeps and household == bakery(w):
        for m, g in profile(w)[1]['baker_keeps_g'].items():
            out[m] = out.get(m, 0) + g
    stock = w['stocks'][household]
    return {m: min(g, stock.get(m, 0)) for m, g in out.items() if stock.get(m, 0)}


def meal_stock(w, household):
    """The stock a household's meal (or market stall) is served from: everything, less what the baker holds."""
    stock = w['stocks'][household]
    held = reserved(w, household)
    if not held:
        return stock
    return {m: q - held.get(m, 0) for m, q in stock.items()}


def leaves_reserve(w, household, proc, inputs):
    """Under orders, other work (bread) may not use what the baker holds for open orders."""
    if not orders_on(w) or _ordered_proc(w, proc):
        return True
    held = reserved(w, household, keeps=False)
    stock = w['stocks'][household]
    return all(stock.get(m, 0) - q >= held.get(m, 0) for m, q in inputs.items() if m in held)


def validate_world(w):
    """Every open order names a known recipe for its kind and is partly undelivered."""
    for o in w.get('feasts', {}).get('orders', []):
        assert _recipe(o['recipe'])['output'] == o['kind'] and 0 <= o['delivered'] < o['grams']
