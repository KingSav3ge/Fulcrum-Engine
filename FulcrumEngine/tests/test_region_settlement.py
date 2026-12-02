"""A settlement placed in its region (region-settle-1, stage R3, provisional)."""
import copy
import unittest

import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)

import people
import region
import region_settlement as RS
import settlement_gen


def _totals(r, cells, key):
    return sum(r['cells'][i].get(key, 0) for i in cells)


class RegionSettlementTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.region = region.generate('r3-test', 'hundred', kind='vale')
        cls.cast = settlement_gen.generate('r3-test', 18)
        n = cls.region['side_cells']
        cls.site = (n // 2) * n + n // 2

    def fresh(self, **kw):
        return RS.found(copy.deepcopy(self.region), copy.deepcopy(self.cast), self.site, **kw)

    def test_old_profiles_take_from_unlimited_land(self):
        w = people.build(copy.deepcopy(self.cast))
        self.assertNotIn('land', w)
        self.assertEqual(people.land_take(w, 'timber', 5000), 5000)

    def test_what_is_taken_leaves_the_regions_cells_exactly(self):
        rs = self.fresh()
        r = rs['region']
        timber0 = _totals(r, rs['reach'], 'timber_g')
        RS.advance(rs, 40)
        people.validate(rs['world'])
        self.assertEqual(rs['region']['day'], 40)
        # timber grows only at the year's end, so over 40 days the cells lose exactly what was felled
        felled = sum(rs['drawn'].get(m, 0) for m in ('timber', 'wattle', 'bark'))
        self.assertGreater(felled, 0)
        self.assertEqual(_totals(r, rs['reach'], 'timber_g'), timber0 - felled)
        self.assertEqual(rs['world']['ledger']['produced']['timber'] + rs['world']['ledger']['produced'].get('wattle', 0)
                         + rs['world']['ledger']['produced'].get('bark', 0), felled)

    def test_nothing_can_be_taken_when_none_is_left_within_reach(self):
        rs = self.fresh()
        for i in rs['reach']:
            rs['region']['cells'][i]['timber_g'] = 0
        RS._open_day(rs)
        w = rs['world']
        self.assertEqual(people.land_take(w, 'timber', 40000), 0)
        RS.advance(rs, 3)
        self.assertNotIn('timber', w['ledger']['produced'])
        self.assertTrue(any(x['kind'] == 'nothing left within reach' for x in rs['records']))
        rs['world']['land']['left']['stone'] = 100
        self.assertEqual(people.land_take(w, 'stone', 150, whole=True), 0)  # all or nothing
        self.assertEqual(rs['world']['land']['left']['stone'], 100)

    def test_wild_food_follows_the_months_of_the_land_within_reach(self):
        rs = self.fresh()
        self.assertEqual(rs['world']['areas']['woods']['capacity_g'], 0)  # nothing to gather in January
        RS.advance(rs, 250)  # September, the richest month
        self.assertGreater(rs['world']['areas']['woods']['capacity_g'], 0)
        self.assertEqual(rs['world']['areas']['village']['capacity_g'], 0)

    def test_pasture_is_limited_to_the_grazing_within_reach(self):
        rs = self.fresh()
        rec = next(x for x in rs['records'] if x['kind'] == 'common pasture set')
        self.assertEqual(rs['world']['pasture_m2'], min(rec['asked_m2'], rec['grazing_m2']))

    def test_harvests_follow_the_regions_growth_unless_fixed(self):
        rs = self.fresh()
        self.assertEqual(rs['world']['conditions']['harvest_percent'], region.growth_index(rs['region']))
        prof = RS.data()['profiles'][RS.found.__kwdefaults__['profile']]
        saved = prof['harvest_rule']
        try:
            prof['harvest_rule'] = 'fixed'
            rs = self.fresh()
            self.assertEqual(rs['world']['conditions']['harvest_percent'], 100)
        finally:
            prof['harvest_rule'] = saved

    def test_a_scenario_can_set_the_years_weather(self):
        r = copy.deepcopy(self.region)
        r['forced_year_kinds'] = {'0': 'bad_dry'}
        rs = RS.found(r, copy.deepcopy(self.cast), self.site)
        RS.advance(rs, 2)
        self.assertEqual(r['weather']['year_kind'], 'bad_dry')
        self.assertTrue(any(x['kind'] == 'year began' and 'set by the scenario' in x['reason'] for x in r['records']))

    def test_a_settlement_can_choose_its_own_site(self):
        r = copy.deepcopy(self.region)
        rs = RS.found(r, copy.deepcopy(self.cast))
        rec = next(x for x in rs['records'] if x['kind'] == 'site chosen')
        self.assertEqual(rec['cell'], rs['site'])
        c = r['cells'][rs['site']]
        n = r['side_cells']
        near = [r['cells'][(c['y'] + dy) * n + c['x'] + dx] for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                if 0 <= c['x'] + dx < n and 0 <= c['y'] + dy < n]
        self.assertTrue(any(x.get('river_m') or x.get('mere') for x in near))
        again, _ = RS.choose_site(r, len(self.cast['people']), [{'cell': rs['site'], 'people': len(self.cast['people'])}])
        self.assertNotEqual(again, rs['site'])  # the founding rule keeps the next one away

    def test_the_same_settlement_in_the_same_region_runs_the_same(self):
        a, b = self.fresh(), self.fresh()
        RS.advance(a, 20)
        RS.advance(b, 20)
        self.assertEqual(a['drawn'], b['drawn'])
        self.assertEqual(a['world']['stocks'], b['world']['stocks'])


if __name__ == '__main__':
    unittest.main()
