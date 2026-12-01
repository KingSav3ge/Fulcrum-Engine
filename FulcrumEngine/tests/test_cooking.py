"""Cooked meals: hearth dishes, fuel and the cook's hour, basic soaked grain, and baked goods."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import copy
import json
import unittest

import cooking
import materials
import people
import production

DAY, HOUR = 86400, 3600
GREYWATER = json.loads((people.DATA / 'greywater_cast.json').read_text(encoding='utf-8'))
FAMILY = ('oren', 'sela', 'nell', 'pip')


def world(profile, **stock_changes):
    cast = copy.deepcopy(GREYWATER)
    cast['rules'] = {'cooking': profile}
    for material, q in stock_changes.items():
        cast['households']['oren-home']['stock'][material] = q
    return people.build(cast)


class CookingTests(unittest.TestCase):
    def test_worlds_without_a_profile_keep_the_old_rule(self):
        w = people.build()
        self.assertEqual(cooking.profile(w)[0], 'raw-1')
        people.advance(w, 2 * DAY)
        self.assertNotIn('cooked', w)
        self.assertFalse(any(d['decision'].startswith('cooked') for d in w['decisions']))

    def test_dishes_are_named_by_what_is_in_the_pot(self):
        self.assertEqual(cooking.dish_for({'barley': 500, 'salt_pork': 100})['id'], 'stew')
        self.assertEqual(cooking.dish_for({'barley': 500, 'cabbage': 300})['id'], 'pottage')
        self.assertEqual(cooking.dish_for({'pulses': 500})['id'], 'pease_pottage')
        self.assertEqual(cooking.dish_for({'oats': 500})['id'], 'porridge')
        self.assertEqual(cooking.dish_for({'flour': 500})['id'], 'flatbread')

    def test_a_cooked_meal_spends_fuel_and_gives_full_energy(self):
        w = world('cook-split-1', brush=6000)
        people.advance(w, 8 * HOUR)  # through the 07:00 meal
        need = sum(materials.meal_need(w['people'][p]['need']) for p in FAMILY)
        self.assertEqual(w['stocks']['oren-home']['brush'], 6000 - cooking.data()['fuel']['g_per_meal'])
        self.assertEqual(sum(w['people'][p]['today_kcal'] for p in FAMILY), need)
        cooked = [d for d in w['decisions'] if d['decision'] == 'cooked porridge' and d['household'] == 'oren-home']
        self.assertEqual(len(cooked), 1)
        people.validate(w)  # every gram, millilitre and piece accounted for

    def test_without_fuel_grain_is_soaked_and_counts_half(self):
        w = world('cook-split-1')
        w['stocks']['oren-home']['brush'] = 0  # the woodpile is gone
        w['ledger']['consumed']['brush'] = w['ledger']['consumed'].get('brush', 0) + 15000
        before = w['stocks']['oren-home']['barley']
        people.advance(w, 8 * HOUR)
        need = sum(materials.meal_need(w['people'][p]['need']) for p in FAMILY)
        got = sum(w['people'][p]['today_kcal'] for p in FAMILY)
        self.assertEqual(got, need)  # fed in full, but it took twice the barley
        self.assertGreaterEqual(before - w['stocks']['oren-home']['barley'], 2 * materials.grams_for_kcal('barley', need) - 2)
        self.assertTrue(any(d['decision'].startswith('ate soaked grain') for d in w['decisions']))
        people.validate(w)

    def test_staples_must_be_cooked_under_the_strict_profile(self):
        w = world('cook-required-1')
        w['stocks']['oren-home']['brush'] = 0
        w['ledger']['consumed']['brush'] = w['ledger']['consumed'].get('brush', 0) + 15000
        before = w['stocks']['oren-home']['barley']
        people.advance(w, 8 * HOUR)
        self.assertEqual(w['stocks']['oren-home']['barley'], before)
        self.assertEqual(sum(w['people'][p]['today_kcal'] for p in FAMILY), 0)

    def test_raw_meat_cannot_be_eaten_uncooked_even_with_the_split(self):
        value, cook = cooking.plan({'rules': {'cooking': 'cook-split-1'}, 'stocks': {'h': {}}}, 'h', [], 7)
        self.assertIsNone(cook)
        self.assertEqual(value['fresh_meat'], 0)
        self.assertEqual(value['barley'], 50)
        self.assertEqual(value['flour'], 50)

    def test_a_household_low_on_fuel_gathers_more(self):
        w = world('cook-split-1', brush=1500)
        people.advance(w, DAY)
        self.assertTrue(any(d['decision'] == 'gathers fuel today' for d in w['decisions']))
        self.assertGreater(w['stocks']['oren-home']['brush'], 1500)
        people.validate(w)

    def test_cooking_runs_a_month_conserved_and_replayable(self):
        a, b = world('cook-split-1'), world('cook-split-1')
        people.advance(a, 30 * DAY)
        people.advance(b, 30 * DAY)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        self.assertGreater(sum(a['cooked'].values()), 0)

    def test_the_baker_makes_pies_only_under_a_cooking_profile(self):
        def baker_world(profile):
            w = world(profile)
            w['people']['oren']['job'] = 'baker'
            w['layout']['buildings']['bakehouse'] = {'type': 'bakehouse', 'condition': 10000}
            stock = {'flour': 20000, 'butter': 3000, 'fresh_meat': 8000, 'onions': 2000, 'brush': 30000, 'bread': 200000}
            for m, q in stock.items():
                w['stocks']['oren-home'][m] = w['stocks']['oren-home'].get(m, 0) + q
                w['ledger']['opening'][m] = w['ledger']['opening'].get(m, 0) + q
            production.craft_hour(w, 'oren')
            people.validate(w)
            return w
        self.assertEqual(baker_world('cook-split-1')['stocks']['oren-home'].get('meat_pie', 0), 10000)
        self.assertEqual(baker_world('raw-1')['stocks']['oren-home'].get('meat_pie', 0), 0)


if __name__ == '__main__':
    unittest.main()
