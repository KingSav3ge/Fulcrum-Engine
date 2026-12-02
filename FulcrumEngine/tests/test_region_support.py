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

    def test_sites_are_spaced_have_water_and_share_the_land(self):
        levels = S.spec()['level_options']['A']['levels']
        for km in S.spec()['sites']['spacing_options_km'].values():
            found = S.sites(self.r, km, levels)
            self.assertTrue(found)
            for i, a in enumerate(found):
                for b in found[i + 1:]:
                    self.assertGreaterEqual(math.hypot(a['x'] - b['x'], a['y'] - b['y']), km)
                self.assertGreaterEqual(a['people'], S.spec()['sites']['min_people'])
                self.assertEqual(a['level'], next(n for n, top in levels if a['people'] <= top))
            self.assertLessEqual(sum(f['territory_km2'] for f in found), 100)
            self.assertLessEqual(sum(f['people'] for f in found), self.rep['as_found']['people'])
        wide = len(S.sites(self.r, 5, levels))
        close = len(S.sites(self.r, 2, levels))
        self.assertLess(wide, close)

    def test_the_report_is_the_same_for_the_same_seed(self):
        self.assertEqual(S.report(region.generate('4', 'hundred', kind='vale')), self.rep)
        counts = {k: v['count'] for k, v in self.rep['sites'].items()}
        self.assertEqual(set(counts), set(S.spec()['sites']['spacing_options_km']))


if __name__ == '__main__':
    unittest.main()
