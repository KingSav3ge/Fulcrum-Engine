"""What a region can support (profile region-1, stage R2; needs C1.8 and U7)."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import math
import unittest

import materials
import region
import region_support as S
import settlement_gen


class RegionSupportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = region.generate('4', 'hundred', kind='vale')
        cls.rep = S.report(cls.r)

    def test_needs_and_yields_come_from_the_people_model(self):
        need = materials.data()['daily_need_kcal']
        cast = settlement_gen.generate('region-support-mix', S.spec()['need_mix_households'])
        people = list(cast['people'].values())
        self.assertEqual(S.mean_need_kcal(), sum(need[p['need']] for p in people) // len(people))
        crops = materials.data()['crops']
        self.assertTrue(all(crops[c]['real_yield_x'] > 1 for c, _ in settlement_gen.CROPS))
        self.assertGreater(S.grain_kcal_per_m2(), 0)

    def test_the_land_feeds_more_when_cleared_and_less_in_a_drought(self):
        found, cleared, drought = self.rep['as_found'], self.rep['cleared'], self.rep['drought_year']
        self.assertGreater(found['people'], 0)
        self.assertGreaterEqual(cleared['people'], found['people'])
        self.assertLess(cleared['woodland_m2'], found['woodland_m2'])
        self.assertEqual(cleared['arable_m2'] - found['arable_m2'], found['woodland_m2'] - cleared['woodland_m2'])
        self.assertLess(drought['people'], found['people'])
        self.assertEqual(found['people'], min(found['by_food'], found['by_fuel']))
        self.assertEqual(sum(found['food_share_permille'].values()) // 10, 99)

    def test_clearing_keeps_the_woodland_share(self):
        covers = S.land(self.r, 'cleared')
        wood = sum(c.get('woodland', 0) for c in covers)
        keep = len(self.r['cells']) * self.r['cell_m2'] * S.spec()['cleared']['keep_woodland_permille'] // 1000
        self.assertGreaterEqual(wood, keep)
        self.assertTrue(all(sum(c.values()) == self.r['cell_m2'] for c in covers))
        self.assertEqual(S.land(self.r), [c['cover'] for c in self.r['cells']])  # the region itself is untouched

    def test_the_founding_rule_keeps_5_km_and_larger_settlements_push_others_further(self):
        sp = S.spec()['sites']
        self.assertEqual(sp['min_spacing_km'], 5)
        self.assertEqual(sp['start_spacing_km'], 10)
        side = 1000
        for grown in (False, True):
            found = S.sites(self.r, grown=grown)
            self.assertTrue(found)
            for i, a in enumerate(found):
                for b in found[i + 1:]:
                    dist = math.hypot(a['x'] - b['x'], a['y'] - b['y']) * side
                    self.assertGreaterEqual(dist + 1, max(5000, a['claim_radius_m'] + b['claim_radius_m']) if grown else 5000)
                self.assertEqual(a['level'], S.level_of(a['people']))
        per = S._land_per_person(self.r, [S.cell_supply(self.r, i, c['cover']) for i, c in enumerate(self.r['cells'])])
        self.assertLess(S.claim_radius_m(self.r, 50, per), S.claim_radius_m(self.r, 2000, per))
        town = {'cell': 0, 'people': 3000}
        far = max(range(len(self.r['cells'])), key=lambda i: self.r['cells'][i]['x'] + self.r['cells'][i]['y'])
        near = next(i for i, c in enumerate(self.r['cells']) if (c['x'], c['y']) == (5, 0))
        self.assertTrue(S.may_found(self.r, [{'cell': 0, 'people': 30}], near, per))
        self.assertFalse(S.may_found(self.r, [town], near, per))  # 5 km is not enough beside a town
        self.assertFalse(S.may_found(self.r, [{'cell': 0, 'people': 30}], near - 1, per))  # 4 km is too close
        self.assertTrue(S.may_found(self.r, [town], far, per))

    def test_levels_are_the_users_five(self):
        self.assertEqual([n for n, _ in S.levels()], ['hamlet', 'small village', 'large village', 'town', 'city'])
        self.assertEqual(S.level_of(50), 'hamlet')
        self.assertEqual(S.level_of(51), 'small village')
        self.assertEqual(S.level_of(5000), 'city')

    def test_the_report_is_the_same_for_the_same_seed(self):
        self.assertEqual(S.report(region.generate('4', 'hundred', kind='vale')), self.rep)
        self.assertGreaterEqual(self.rep['cap'], self.rep['grown']['count'])
        self.assertEqual(sum(self.rep['grown']['levels'].values()), self.rep['grown']['count'])


if __name__ == '__main__':
    unittest.main()
