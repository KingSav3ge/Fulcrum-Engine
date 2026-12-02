"""The first duchy: mixed country, flora, rivers, animal trails and placed settlements (profile region-1)."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import math
import unittest

import duchy
import region
import region_support as S


class FirstDuchyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = duchy.build('first-duchy')
        cls.plan = duchy.plan('first-duchy')

    def test_it_is_120_km_square_of_mixed_country(self):
        self.assertEqual(self.r['side_cells'], 120)
        self.assertEqual(self.r['kind'], 'mixed')
        cover = region.totals(self.r)['cover_m2']
        self.assertEqual(sum(cover.values()), 14_400 * 1_000_000)
        for k in ('arable', 'pasture', 'woodland', 'heath_moor', 'marsh', 'rock'):
            self.assertGreater(cover[k], 14_400 * 1_000_000 // 100, k)
        heights = [c['elevation_m'] for c in self.r['cells']]
        self.assertGreater(max(heights) - min(heights), 300)

    def test_rivers_run_downhill_to_the_border_without_loops(self):
        cells = {(c['x'], c['y']): c for c in self.r['cells']}
        rivers = [c for c in self.r['cells'] if c.get('river_m')]
        self.assertGreater(max(c['river_m'] for c in rivers), 30)
        for c in rivers[::50]:
            seen = set()
            here = c
            while here.get('flows_to'):
                key = (here['x'], here['y'])
                self.assertNotIn(key, seen)
                seen.add(key)
                nxt = cells[tuple(here['flows_to'])]
                self.assertLessEqual(max(abs(nxt['x'] - here['x']), abs(nxt['y'] - here['y'])), 1)
                here = nxt

    def test_every_kind_of_land_has_its_plants(self):
        for c in self.r['cells'][::97]:
            for cover, community in c.get('flora', {}).items():
                self.assertIn(cover, c['cover'])
                self.assertTrue(region.flora_label(community))
        ids = {v for c in self.r['cells'] for v in c.get('flora', {}).values()}
        self.assertTrue({'birch_pine', 'heather_moor', 'oak_ash_hazel', 'reed_fen'} <= ids)

    def test_animal_trails_are_unbroken_and_include_seasonal_routes(self):
        n = self.r['side_cells']
        paths = self.r['trails']['paths']
        kinds = {p['kind'] for p in paths}
        self.assertTrue({'to water', 'between feeding grounds', 'seasonal (red deer)'} <= kinds)
        for p in paths[::20]:
            for a, b in zip(p['cells'], p['cells'][1:]):
                self.assertLessEqual(max(abs(a % n - b % n), abs(a // n - b // n)), 1)

    def test_the_settlements_are_the_ones_asked_for(self):
        counts = {}
        for s in self.r['settlements']:
            counts[s['level']] = counts.get(s['level'], 0) + 1
        self.assertEqual(counts, {'city site': 1, 'town': 2, 'large village': 3, 'small village': 5, 'hamlet': 12})
        for s in self.r['settlements']:
            if not s.get('reserved'):
                self.assertEqual(S.level_of(s['people']), s['level'])
                self.assertGreaterEqual(s['land_feeds_people'], s['people'])
                self.assertGreaterEqual(s['households'], 1)

    def test_the_city_site_is_central_on_a_river_and_empty(self):
        city = next(s for s in self.r['settlements'] if s.get('reserved'))
        mid = (self.r['side_cells'] - 1) / 2
        self.assertLessEqual(math.hypot(city['x'] - mid, city['y'] - mid), self.plan['city_site']['within_km_of_centre'])
        self.assertGreaterEqual(city['river_m'], self.plan['city_site']['min_river_m'])
        self.assertIsNone(city['name'])
        self.assertNotIn('households', city)

    def test_the_founding_rule_holds_for_every_pair(self):
        ss = self.r['settlements']
        for i, a in enumerate(ss):
            for b in ss[i + 1:]:
                dist = math.hypot(a['x'] - b['x'], a['y'] - b['y']) * 1000
                self.assertGreaterEqual(dist + 1, max(5000, a['claim_radius_m'] + b['claim_radius_m']), (a['id'], b['id']))
                # the starting settlements stand 10 km apart (user, 2 December 2026); this duchy has room for it
                self.assertGreaterEqual(dist + 1, 10000, (a['id'], b['id']))
        towns = [s for s in ss if s['level'] in ('town', 'city site')]
        for i, a in enumerate(towns):
            for b in towns[i + 1:]:
                self.assertGreaterEqual(math.hypot(a['x'] - b['x'], a['y'] - b['y']), self.plan['town_spacing_km'])

    def test_a_settlement_can_be_peopled_for_play(self):
        hamlet = next(s for s in self.r['settlements'] if s['level'] == 'hamlet')
        cast = duchy.cast(self.r, hamlet['id'])
        self.assertEqual(len(cast['households']), hamlet['households'])
        self.assertEqual(cast['name'], hamlet['name'])

    def test_the_same_plan_gives_the_same_duchy(self):
        again = duchy.build('first-duchy')
        self.assertEqual(again['settlements'], self.r['settlements'])
        self.assertEqual(again['trails'], self.r['trails'])


if __name__ == '__main__':
    unittest.main()
