"""Player-local measurement units: display and entry in each player's own units."""
import _engine_path  # noqa: F401
import unittest
from decimal import Decimal

import materials
import measures as M

CA = {'preset': 'canadian'}
SACK = {'custom_units': {'sack': {'kind': 'mass', 'per': '50000', 'one': 'sack', 'many': 'sacks'}}}


class MeasureTests(unittest.TestCase):
    def test_data_validates_and_presets_cover_every_kind(self):
        self.assertEqual(set(M.presets()), {'metric', 'canadian', 'us', 'imperial'})
        for key in M.presets():
            M.resolve({'preset': key})

    def test_metric_default_is_exact(self):
        self.assertEqual(M.display('mass', 715), '0.715 kg')
        self.assertEqual(M.display('mass', 2500001), '2.500001 t')
        self.assertEqual(M.display('volume', 500), '0.5 l')
        self.assertEqual(M.display('count', 1), '1 piece')
        self.assertEqual(materials.display('barley', 715), '0.715 kg')

    def test_mixed_units_and_size_bands(self):
        self.assertEqual(M.display('mass', 2354, CA), '5 lb 3.03 oz')
        self.assertEqual(M.display('mass', Decimal('453.59237'), CA), '1 lb')
        self.assertEqual(M.display('length', Decimal('1.778'), CA), '5 ft 10 in')
        self.assertEqual(M.display('length', 5000, CA), '5 km')
        self.assertEqual(M.display('volume', 500, CA), '500 ml')
        self.assertEqual(M.display('mass', 80000, {'preset': 'imperial'}), '12 st 8.37 lb')
        self.assertEqual(M.display('count', 30, {'units': {'count': ['dozen', 'piece']}}), '2 doz 6 pieces')

    def test_rounding_carries_into_the_larger_unit(self):
        # 15.9999 oz rounds to 16 oz at two places: shown as a whole pound
        self.assertEqual(M.display('mass', Decimal('453.59')), '0.45359 kg')
        self.assertEqual(M.display('mass', Decimal('453.59'), CA), '1 lb')

    def test_player_names_custom_units_and_style(self):
        self.assertEqual(M.display('mass', 1000, {**CA, 'names': {'lb': 'lbs'}}), '2 lbs 3.27 oz')
        self.assertEqual(M.display('mass', 2000, {**CA, 'style': 'name'}), '4 pounds 6.55 ounces')
        self.assertEqual(M.display('mass', 100000, {**SACK, 'units': {'mass': ['sack', 'kg']}}), '2 sacks')
        self.assertEqual(M.display('mass', 125000, {**SACK, 'units': {'mass': ['sack', 'kg']}}), '2 sacks 25 kg')
        self.assertEqual(M.display('mass', 1000, {**CA, 'decimals': 0}), '2 lb 3 oz')

    def test_bad_settings_are_refused(self):
        for bad in ({'preset': 'martian'}, {'units': {'mass': ['oz', 'lb']}}, {'units': {'mass': ['km']}},
                    {'names': {'parsec': 'p'}}, {'custom_units': {'kg': {'kind': 'mass', 'per': '1', 'one': 'x', 'many': 'x'}}},
                    {'decimals': 9}, {'units': {'length': [{'below': '10', 'units': ['m']}, {'below': '5', 'units': ['km']}, {'units': ['km']}]}}):
            with self.assertRaises(AssertionError, msg=bad):
                M.resolve(bad)

    def test_parsing_what_a_player_types(self):
        self.assertEqual(M.parse('mass', '5 lb 3 oz', CA), Decimal('2353.010419375'))
        self.assertEqual(M.parse('length', '5 ft 10 in'), Decimal('1.778'))
        self.assertEqual(M.parse('mass', '2,5'), Decimal('2500'))      # bare number: the first unit (kg)
        self.assertEqual(M.parse('mass', '3 pounds'), 3 * Decimal('453.59237'))
        self.assertEqual(M.parse('volume', '2 fl oz', {'preset': 'us'}), 2 * Decimal('29.5735295625'))
        self.assertEqual(M.parse('volume', '2 fl oz', {'preset': 'imperial', 'units': {'volume': ['fl_oz_imp']}}),
                         2 * Decimal('28.4130625'))
        self.assertEqual(M.parse('mass', '2 lbs', {**CA, 'names': {'lb': 'lbs'}}), 2 * Decimal('453.59237'))
        with self.assertRaises(AssertionError):
            M.parse('mass', '5 km')

    def test_typed_amounts_become_whole_base_units(self):
        self.assertEqual(M.to_stock('mass', '5 lb 3 oz', CA), (2353, Decimal('-0.010419375')))
        self.assertEqual(M.to_stock('mass', '3 sacks', SACK), (150000, Decimal(0)))
        with self.assertRaises(AssertionError):
            M.to_stock('length', '3 km')


if __name__ == '__main__':
    unittest.main()
