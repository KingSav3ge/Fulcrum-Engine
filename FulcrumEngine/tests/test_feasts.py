"""Feast days and baking to order (proposed profile feast-1): orders, held ingredients, delivery and refunds."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import copy
import unittest

import feasts
import materials
import people
import production
import settlement_gen

DAY, HOUR = 86400, 3600
RULES = {'cooking': 'cook-split-1', 'labour': 'labour-1', 'economy': 'trade-1'}


def village(feast_rule='feast-1', trader=True, seed=1, households=30):
    cast = settlement_gen.generate(seed, households)
    cast['conditions'] = {'harvest_percent': 100, 'trader': trader}
    cast['rules'] = dict(RULES, **({'feasts': feast_rule} if feast_rule else {}))
    return people.build(cast)


class ProfileTests(unittest.TestCase):
    def test_data_is_valid_and_every_number_is_whole(self):
        d = feasts.data()
        self.assertEqual(d['default_profile'], 'none-1')
        prof = d['profiles']['feast-1']
        self.assertEqual(len(prof['feast_days']), 8)
        self.assertTrue(all(type(g) is int for g in prof['trader_brings_g'].values()))
        self.assertEqual({k for k, _ in feasts.recipes('meat_pie')}, {'bake_meat_pie', 'bake_pork_pie'})

    def test_worlds_without_a_profile_are_unchanged(self):
        w = village(feast_rule=None)
        self.assertEqual(feasts.profile(w)[0], 'none-1')
        self.assertNotIn('feasts', w)
        self.assertEqual(feasts.trader_brings(w), {})
        self.assertEqual(feasts.meal_stock(w, 'h1'), w['stocks']['h1'])
        proc = production.data()['processes']['bake_meat_pie']
        self.assertEqual(feasts.target_g(w, 'h1', proc), proc['target_g'])
        people.advance(w, 7 * DAY)
        self.assertEqual(w['production'].get('meat_pie', 0), 0)
        self.assertFalse(any(d.get('kind') == 'ordered' for d in w['decisions']))
        people.validate(w)

    def test_orders_need_a_cooking_profile(self):
        cast = settlement_gen.generate(1, 30)
        cast['rules'] = {'feasts': 'feast-1'}
        with self.assertRaises(AssertionError):
            people.build(cast)


class WeeklyOrderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = village()
        cls.baker = feasts.bakery(cls.w)
        people.advance(cls.w, 6 * DAY + 11 * HOUR)  # through the first trader's visit (day 6, 10:00)

    def test_comfortable_and_wealthy_households_order_and_pay(self):
        w = self.w
        ordered = [d for d in w['decisions'] if d.get('kind') == 'ordered']
        self.assertTrue(ordered)
        for o in w['feasts']['orders']:
            self.assertIn(w['households'][o['household']]['wealth_class'], ('comfortable', 'wealthy'))
            self.assertEqual(o['part'], 'weekly')
            self.assertEqual(o['paid'], people._price(w, o['kind'], o['grams']))
        self.assertGreater(w['feasts']['stats']['paid_coins'], 0)
        people.validate(w)  # every gram and coin accounted for

    def test_the_baker_holds_the_ingredients_for_open_orders(self):
        w = self.w
        need = {}
        for o in w['feasts']['orders']:
            for m, g in feasts._amounts(feasts._recipe(o['recipe']), o['grams'] - o['delivered']).items():
                need[m] = need.get(m, 0) + g
        held = feasts.reserved(w, self.baker, keeps=False)
        for m, g in need.items():
            self.assertGreaterEqual(held.get(m, 0), g * 98 // 100, m)  # a little may have spoiled
        meal = feasts.meal_stock(w, self.baker)
        for m, g in held.items():
            self.assertEqual(meal.get(m, 0), w['stocks'][self.baker][m] - feasts.reserved(w, self.baker)[m])

    def test_orders_are_baked_and_delivered(self):
        w = copy.deepcopy(self.w)
        people.advance(w, 2 * DAY)
        stats = w['feasts']['stats']
        self.assertGreater(sum(stats['delivered_g'].values()), 0)
        self.assertTrue(any(d.get('kind') == 'received' for d in w['decisions']))
        self.assertGreater(w['production'].get('meat_pie', 0) + w['production'].get('honey_cake', 0), 0)
        people.validate(w)


class RefundTests(unittest.TestCase):
    def test_an_order_not_baked_in_time_is_paid_back(self):
        w = village()
        people.advance(w, 6 * DAY + 11 * HOUR)
        orders = w['feasts']['orders']
        self.assertTrue(orders)
        o = orders[0]
        o['bake_from'] = w['seconds'] + 10 * DAY  # never due before it lapses
        people.advance(w, 2 * DAY)
        self.assertNotIn(o, w['feasts']['orders'])
        refunded = [d for d in w['decisions'] if d.get('kind') == 'refunded' and d.get('order') == o['id']]
        self.assertEqual(len(refunded), 1)
        stats = w['feasts']['stats']
        self.assertGreater(stats['refunded_coins'] + stats['refunded_in_kind_coins'], 0)
        people.validate(w)


class FeastOrderTests(unittest.TestCase):
    def test_every_class_orders_at_the_last_visit_before_a_feast(self):
        w = village()
        people.advance(w, 20 * DAY + 11 * HOUR)  # day 20 is a trader's day; Easter is day 21
        feast = [o for o in w['feasts']['orders'] if o['part'] == 'feast']
        self.assertTrue(feast)
        self.assertEqual({o['occasion'] for o in feast}, {'Easter'})
        self.assertEqual({o['refund_at'] for o in feast}, {22 * DAY})
        self.assertEqual({o['bake_from'] for o in feast}, {w['seconds'] - HOUR})  # ordered at 10:00 on day 20
        classes = {w['households'][o['household']]['wealth_class'] for o in feast}
        self.assertTrue(classes - {'comfortable', 'wealthy'})  # poorer households order for feasts too
        self.assertEqual(w['feasts']['stats']['feasts_held'], 1)
        people.validate(w)

    def test_without_a_trader_missing_ingredients_are_reported(self):
        w = village(trader=False)
        people.advance(w, 19 * DAY + 10 * HOUR)  # 09:00 two days before Easter
        stats = w['feasts']['stats']
        self.assertEqual(stats['feasts_held'], 1)
        reasons = ' '.join(stats['not_ordered'])
        self.assertIn('butter', reasons)  # no dairy in the village and no trader: honestly unmet
        self.assertEqual(materials.data()['trader']['every_days'], 7)
        people.validate(w)


if __name__ == '__main__':
    unittest.main()
