"""Phase 1 of the living world: real quantities, recipes and replayable chance."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import copy
import unittest

import chance
import materials as m


class MaterialModelTests(unittest.TestCase):
    def test_data_validates_and_uses_whole_base_units(self):
        data = m.model()
        self.assertEqual(data['base_units'], {'mass': 'g', 'count': 'piece', 'volume': 'ml'})
        broken = copy.deepcopy(data)
        broken['structures']['hut']['materials_g']['timber'] = 450.5
        with self.assertRaises(AssertionError):
            m.validate(broken)
        broken = copy.deepcopy(data)
        broken['structures']['hut']['tools'].append('laser')
        with self.assertRaises(AssertionError):
            m.validate(broken)

    def test_one_kilogram_of_barley_feeds_an_adult_about_1_4_days(self):
        self.assertEqual(m.kcal('barley', 1000), 3500)
        days_x10 = 10 * m.kcal('barley', 1000) // m.daily_need('adult')
        self.assertEqual(days_x10, 14)
        self.assertEqual(m.grams_for_kcal('barley', 2500), 715)

    def test_a_meal_eats_only_the_grams_needed(self):
        stock = {'barley': 50000}
        meal = m.serve_meal(stock, ['adult', 'child'])
        need = m.meal_need('adult') + m.meal_need('child')
        self.assertEqual(meal['consumed'], {'barley': m.grams_for_kcal('barley', need)})
        self.assertLess(meal['consumed']['barley'], 1000, 'a two-person meal uses well under a kilogram')
        self.assertEqual(meal['received_kcal'], meal['needed_kcal'])
        self.assertEqual(stock, {'barley': 50000}, 'planning never changes the stock')

    def test_short_food_is_shared_by_need_and_mixed_foods_are_used_in_order(self):
        meal = m.serve_meal({'barley': 200, 'forage': 300}, ['adult', 'adult'])
        self.assertEqual(meal['consumed'], {'barley': 200, 'forage': 300})
        self.assertEqual(meal['received_kcal'][0], meal['received_kcal'][1])
        self.assertLess(sum(meal['received_kcal']), sum(meal['needed_kcal']))
        got = sum(meal['received_kcal'])
        self.assertEqual(got, m.kcal('barley', 200) + m.kcal('forage', 300))

    def test_day_status_thresholds(self):
        need = 2500
        self.assertEqual(m.day_status(2300, need), 'fed')
        self.assertEqual(m.day_status(2000, need), 'underfed')
        self.assertEqual(m.day_status(1500, need), 'hungry')
        self.assertEqual(m.day_status(1000, need), 'starving')

    def test_recipes_report_exactly_what_is_missing(self):
        hut = m.structure('hut')
        self.assertEqual(hut['materials_g']['timber'], 450000)
        self.assertEqual(hut['labour_seconds'], 160 * 3600)
        stock = {'timber': 500000, 'wattle': 100000, 'earth': 2500000, 'thatch': 700000, 'axe': 1, 'spade': 1}
        self.assertEqual(m.missing_for('hut', stock), {'wattle': 150000, 'billhook': 1})
        self.assertEqual(m.missing_for('axe', {'iron': 1300}, kind='item'), {'wood': 900})

    def test_gathering_and_crops_use_the_play_scale(self):
        self.assertEqual(m.gather_yield('fell_timber', 3600), 40000)
        self.assertEqual(m.gather_yield('fell_timber', 3600, play=False), 25000)
        self.assertEqual(m.gather_yield('forage', 1800), 300)
        plan = m.crop_plan('barley', 100)
        self.assertEqual((plan['seed_g'], plan['harvest_g'], plan['grow_seconds']), (1500, 12000, 30 * 86400))
        real = m.crop_plan('barley', 100, play=False)
        self.assertEqual((real['harvest_g'], real['grow_seconds']), (6000, 100 * 86400))

    def test_display(self):
        self.assertEqual(m.display('barley', 1400), '1.4 kg')
        self.assertEqual(m.display('earth', 2500000), '2.5 t')
        self.assertEqual(m.display('axe', 1), '1 piece')
        self.assertEqual(m.display('water', 500), '0.5 l')
        self.assertEqual(m.display('barley', 715), '0.715 kg')
        self.assertEqual(m.display('salt', 7), '0.007 kg')
        self.assertEqual(m.display('earth', 2500001), '2.500001 t')  # nothing rounded away


class ChanceTests(unittest.TestCase):
    def test_draws_are_fixed_per_request_and_differ_between_requests(self):
        a = chance.draw('state-1', 'punch-7', 'strike')
        self.assertEqual(a, chance.draw('state-1', 'punch-7', 'strike'))
        values = {chance.draw('state-1', f'punch-{i}', 'strike') for i in range(200)}
        self.assertGreater(len(values), 150)
        self.assertTrue(all(0 <= v < chance.SCALE for v in values))

    def test_odds_are_respected_over_many_draws(self):
        hits = sum(chance.succeeds(3000, chance.draw('s', f'r{i}', 'x')) for i in range(4000))
        self.assertTrue(1050 <= hits <= 1350, hits)  # about 30%

    def test_pick_and_clamp(self):
        self.assertEqual(chance.pick([('miss', 1), ('hit', 0)], 9999), 'miss')
        self.assertEqual(chance.pick([('miss', 0), ('hit', 1)], 0), 'hit')
        self.assertEqual(chance.clamp_odds(10000), 9500)
        self.assertEqual(chance.clamp_odds(0), 500)


if __name__ == '__main__':
    unittest.main()
