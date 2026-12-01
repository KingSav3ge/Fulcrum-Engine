"""Building catalogue: recipes, homes by wealth, settlement layouts and roads."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import collections
import copy
import random
import unittest

import buildings
import materials
import settlement_gen


class BuildingCatalogueTests(unittest.TestCase):
    def test_catalogue_validates_against_the_material_model(self):
        catalogue = buildings.data()
        self.assertGreaterEqual(len(catalogue['buildings']), 30)
        broken = copy.deepcopy(catalogue)
        broken['buildings']['smithy']['materials_g']['unobtainium'] = 5
        with self.assertRaises(AssertionError):
            buildings.validate(broken)
        for category in buildings.CATEGORIES:
            self.assertTrue(any(b['category'] == category for b in catalogue['buildings'].values()))

    def test_costs_include_fittings_labour_and_tools(self):
        smithy = buildings.cost('smithy')
        self.assertEqual(smithy['fittings'], {'anvil': 1, 'bellows': 1})
        self.assertEqual(smithy['materials_g']['stone'], 4000000)
        self.assertIn('axe', smithy['tools'])
        self.assertEqual(materials.item('anvil')['materials_g'], {'iron': 70000})
        self.assertEqual(buildings.road_cost('track', 250)['materials_g'], {'gravel': 15000000})
        self.assertEqual(buildings.road_cost('paved', 100)['labour_seconds'], 1500 * 3600)

    def test_homes_follow_wealth_and_household_size(self):
        self.assertEqual(buildings.affluence(0), 'poor')
        self.assertEqual(buildings.affluence(700000), 'comfortable')
        self.assertEqual(buildings.home_for('poor', 3), 'hovel')
        self.assertEqual(buildings.home_for('modest', 4), 'cottage')
        self.assertEqual(buildings.home_for('comfortable', 7), 'longhouse')
        self.assertEqual(buildings.home_for('wealthy', 5), 'timber_house')
        self.assertEqual(buildings.value({'barley': 1000, 'axe': 1}), 1000 + 15000)

    def test_settlement_tiers_have_their_required_buildings_and_roads(self):
        for households, tier in ((12, 'hamlet'), (80, 'village'), (400, 'town')):
            cast = settlement_gen.generate(9, households)
            layout = cast['layout']
            self.assertEqual(layout['tier'], tier)
            kinds = collections.Counter(b['type'] for b in layout['buildings'].values())
            for required in buildings.data()['settlement_tiers'][tier]['requires']:
                self.assertGreaterEqual(kinds[required], 1, (tier, required))
            homes = [b for b in layout['buildings'].values() if buildings.building(b['type'])['category'] == 'home']
            self.assertEqual(len(homes), households)
            self.assertTrue(all(h['home_building'] in layout['buildings'] for h in cast['households'].values()))
            self.assertTrue(set(layout['roads']) <= set(buildings.data()['roads']))

    def test_a_village_has_a_spread_of_homes(self):
        cast = settlement_gen.generate(9, 80)
        kinds = collections.Counter(b['type'] for b in cast['layout']['buildings'].values())
        self.assertGreater(kinds['hovel'], 0)
        self.assertGreater(kinds['cottage'], 0)
        self.assertGreater(kinds['longhouse'] + kinds['timber_house'], 0)

    def test_layout_totals_are_whole_base_units(self):
        totals = buildings.totals(settlement_gen.generate(9, 80)['layout'])
        self.assertTrue(all(type(g) is int and g > 0 for g in totals['materials_g'].values()))
        self.assertGreater(totals['labour_seconds'], 0)


if __name__ == '__main__':
    unittest.main()
