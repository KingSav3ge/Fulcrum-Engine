"""Regions on their own (profile region-1, stage R1; needs C1.6, C1.7, C1.8 and C5.4)."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import copy
import json
import unittest

import people
import region
import settlement_gen

YEAR = 365


class RegionGenerationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = region.generate('11', 'hundred')

    def test_same_seed_gives_the_same_region_and_the_same_years(self):
        a, b = region.generate('11', 'hundred'), region.generate('11', 'hundred')
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        region.advance(a, 400)
        region.advance(b, 400)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        self.assertNotEqual(json.dumps(region.generate('12', 'hundred')['cells']), json.dumps(a['cells']))

    def test_only_the_opt_in_profile_makes_a_region(self):
        self.assertEqual(region.profiles(), ['region-1'])
        with self.assertRaises(AssertionError):
            region.generate('11', 'hundred', profile='region-0')
        w = people.build(settlement_gen.generate('11', 8))
        self.assertNotIn('region', w)  # current play is unchanged

    def test_every_size_has_its_real_area_in_whole_square_metres(self):
        for size, spec in region.data()['sizes'].items():
            r = self.r if size == 'hundred' else region.generate('11', size)
            self.assertEqual(len(r['cells']), spec['km2'])
            for cell in r['cells']:
                self.assertEqual(sum(cell['cover'].values()), r['cell_m2'])
                self.assertTrue(all(type(v) is int and v > 0 for v in cell['cover'].values()))
            self.assertEqual(sum(region.totals(r)['cover_m2'].values()), spec['km2'] * 1_000_000)

    def test_the_regions_kind_sets_its_mix_of_land(self):
        for kind, spec in region.data()['kinds'].items():
            shares = {}
            for seed in '12345':  # each region varies around its kind's mix; on average it matches
                cover = region.totals(region.generate(seed, 'hundred', kind=kind))['cover_m2']
                land = sum(v for k, v in cover.items() if k != 'water')
                for k in spec['cover_weight']:
                    shares.setdefault(k, []).append(1000 * cover[k] // land)
            weights = spec['cover_weight']
            for k, w in weights.items():
                self.assertAlmostEqual(sum(shares[k]) // 5, 1000 * w // sum(weights.values()), delta=50, msg=(kind, k))
            self.assertGreater(max(shares['woodland']) - min(shares['woodland']), 10, kind)

    def test_resources_vary_by_site(self):
        cells = self.r['cells']
        self.assertGreater(len({c['elevation_m'] for c in cells}), 20)
        self.assertTrue(any(c.get('river_m') for c in cells))
        woods = [c['cover'].get('woodland', 0) for c in cells]
        self.assertGreater(max(woods), 3 * max(1, min(woods)))
        have = {k for c in cells for k in c.get('deposits', {})}
        self.assertLessEqual(have, {'stone', 'clay', 'iron', 'peat'})
        self.assertTrue({'stone', 'peat'} <= have)
        self.assertFalse(all('clay' in c.get('deposits', {}) for c in cells))

    def test_a_site_reports_land_stocks_and_the_animals_usually_there(self):
        i = max(range(len(self.r['cells'])), key=lambda i: self.r['cells'][i]['cover'].get('woodland', 0))
        s = region.site(self.r, i)
        self.assertGreater(s['timber_g'], 0)
        self.assertIn('red_deer', s['animals_usually_here'])
        r = copy.deepcopy(self.r)
        self.assertEqual(region.wild_food_g(r, r['cells'][i], month=0), 0)
        self.assertGreater(region.wild_food_g(r, r['cells'][i], month=8), 0)

    def test_save_is_small(self):
        self.assertLess(len(json.dumps(self.r)), 120_000)


class RegionYearsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.start = region.generate('3', 'hundred')
        cls.r = copy.deepcopy(cls.start)
        region.advance(cls.r, 10 * YEAR)

    def test_ten_empty_years_wildlife_settles_between_a_quarter_and_one_and_a_half_capacity(self):
        self.assertEqual(len(self.r['history']), 10)
        for key, s in self.r['wildlife'].items():
            cap = s['capacity_milli'] // 1000
            if cap < 2:
                continue
            ends = [h['wildlife'][key]['end'] for h in self.r['history']]
            self.assertGreaterEqual(min(ends) * 4, cap, key)
            self.assertLessEqual(max(ends) * 2, cap * 3, key)

    def test_finite_deposits_stay_put_and_regrowing_stocks_stay_within_the_land(self):
        a, b = region.totals(self.start), region.totals(self.r)
        self.assertEqual(a['deposits_g'], b['deposits_g'])
        tim = region.data()['renewables']['timber']['max_g_per_m2']
        fish = region.data()['renewables']['fish']['max_g_per_m2_of_water']
        for cell in self.r['cells']:
            self.assertLessEqual(cell.get('timber_g', 0), cell['cover'].get('woodland', 0) * tim)
            self.assertLessEqual(cell.get('fish_g', 0), cell['cover'].get('water', 0) * fish)
            self.assertTrue(all(type(cell.get(k, 0)) is int for k in ('timber_g', 'deadwood_g', 'fish_g')))
        self.assertTrue(all(type(s['count']) is int and s['count'] >= 0 for s in self.r['wildlife'].values()))

    def test_fish_and_timber_regrow_after_being_taken(self):
        r = copy.deepcopy(self.r)
        for cell in r['cells']:
            if 'fish_g' in cell:
                cell['fish_g'] //= 4
            if 'timber_g' in cell:
                cell['timber_g'] //= 2
        before = region.totals(r)
        region.advance(r, 2 * YEAR)
        after = region.totals(r)
        self.assertGreater(after['fish_g'], before['fish_g'] * 3 // 2)
        self.assertGreater(after['timber_g'], before['timber_g'])

    def test_the_salt_spring_never_holds_more_than_a_years_flow(self):
        r = region.generate('3', 'march', kind='vale')
        while 'salt_spring' not in r:
            r = region.generate(str(int(r['seed']) + 1), 'march', kind='vale')
        spring = r['salt_spring']
        spring['stock_g'] = 0
        region.advance(r, YEAR + 1)
        self.assertEqual(spring['stock_g'], spring['flow_g_per_year'])

    def test_too_many_animals_for_the_land_die_back_and_a_few_grow(self):
        r = copy.deepcopy(self.r)
        deer = r['wildlife']['red_deer']
        cap = deer['capacity_milli'] // 1000
        deer['count'] = cap * 3
        hare = r['wildlife']['hare']
        hare['count'] = 6
        region.advance(r, 3 * YEAR)
        self.assertLess(deer['count'], cap * 3 // 2)
        self.assertGreater(hare['count'], 60)
        lean = sum(h['wildlife']['red_deer']['died_winter_hunger'] for h in r['history'][-3:])
        self.assertGreater(lean, 0)

    def test_hunters_without_prey_go_hungry(self):
        r = copy.deepcopy(self.r)
        for key in ('red_deer', 'roe_deer', 'wild_boar', 'hare', 'wildfowl'):
            r['wildlife'][key]['count'] = 0
            r['wildlife'][key]['capacity_milli'] = 0
        wolves = r['wildlife']['wolf']
        wolves['count'] = 20
        region.advance(r, YEAR)
        self.assertLess(wolves['count'], 20)
        self.assertGreater(r['history'][-1]['wildlife']['wolf']['died_hungry_hunting'], 0)

    def test_every_year_and_species_is_recorded_with_its_reason(self):
        kinds = {rec['kind'] for rec in self.r['records']}
        self.assertTrue({'year began', 'year ended', 'wildlife year'} <= kinds)
        self.assertTrue(all(rec['reason'] for rec in self.r['records']))
        self.assertLessEqual(len(self.r['records']), region.data()['profiles']['region-1']['records_kept'])
        last = [rec for rec in self.r['records'] if rec['kind'] == 'wildlife year' and rec['species'] == 'red_deer'][-1]
        self.assertIn('born', last['reason'])
        self.assertEqual(region.calendar_date(self.r), {'year': 11, 'month': 'January', 'day': 1, 'season': 'winter'})


class WeatherTests(unittest.TestCase):
    def test_weather_replays_and_bad_years_grow_less(self):
        def year(kind, n):
            state = {'anomaly_dc': 0, 'soil_water_dmm': 600}
            return [region.weather_day(state, 'test', n * YEAR + d, kind) for d in range(YEAR)]
        self.assertEqual(year('ordinary', 1), year('ordinary', 1))
        growth = {k: sum(sum(d['growth_permille'] for d in year(k, n)) for n in range(6))
                  for k in ('good', 'ordinary', 'bad_dry', 'bad_wet')}
        self.assertGreater(growth['good'], growth['ordinary'])
        self.assertGreater(growth['ordinary'], growth['bad_wet'])
        self.assertGreater(growth['bad_wet'], growth['bad_dry'])
        days = year('ordinary', 2)
        self.assertEqual(sum(d['growth_permille'] for d in days[:31]) < sum(d['growth_permille'] for d in days[181:212]), True)

    def test_each_year_has_a_kind_drawn_once(self):
        r = region.generate('9', 'dale')
        region.advance(r, 3 * YEAR)
        kinds = [h['year_kind'] for h in r['history']]
        self.assertEqual(kinds, [region._year_kind(region._digest(r), y) for y in range(3)])
        self.assertTrue(all(k in region.data()['weather']['year_kinds'] for k in kinds))


if __name__ == '__main__':
    unittest.main()
