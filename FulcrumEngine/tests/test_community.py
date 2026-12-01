"""Livestock, growth, construction, the handyman and community institutions."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import collections
import unittest

import animals
import buildings
import people
import settlement_gen

DAY = 86400


_RUNS = {}


def village(days, households=80, seed=7):
    """A simulated settlement; deterministic, so runs are shared between tests (which only read them)."""
    key = (days, households, seed)
    if key not in _RUNS:
        w = people.build(settlement_gen.generate(seed, households))
        if days:
            people.advance(w, days * DAY)
        _RUNS[key] = w
    return _RUNS[key]


class LivestockTests(unittest.TestCase):
    def test_herds_are_counted_stock_with_known_ages(self):
        w = village(0)
        animals.validate(w)
        heads = sum(len(h['born']) for herds in w['herds'].values() for h in herds.values())
        self.assertGreater(heads, 100)

    def test_animals_give_milk_eggs_wool_meat_and_breed(self):
        w = village(365)
        for product in ('milk', 'eggs', 'wool', 'fresh_meat'):
            self.assertGreater(w['produced_animal'].get(product, 0), 0, product)
        self.assertGreater(w['decision_counts'].get('slaughtered', 0), 0)
        people.validate(w)

    def test_herds_stay_within_bounds_over_a_year(self):
        w = village(365)
        counts = collections.Counter()
        for herds in w['herds'].values():
            for kind, h in herds.items():
                counts[kind] += len(h['born'])
        self.assertLess(counts['hen'], 800)
        self.assertGreater(counts['sheep'], 100)


class GrowthAndBuildingTests(unittest.TestCase):
    def test_population_changes_at_a_plausible_rate(self):
        w = village(3 * 365)
        start = len(settlement_gen.generate(7, 80)['people'])
        alive = sum(p['alive'] for p in w['people'].values())
        self.assertLess(abs(alive - start) * 100 // start, 15, 'under 5% a year either way')
        kinds = {n['kind'] for n in w['notices']}
        self.assertTrue({'birth', 'death', 'marriage'} <= kinds)
        people.validate(w)

    def test_new_couples_get_land_and_build_homes_from_real_materials(self):
        w = village(3 * 365)
        homes = [p for p in w['projects'].values() if p['type'] == 'hovel']
        self.assertTrue(homes)
        self.assertTrue(any(p['status'] == 'done' for p in homes))
        new = [h for h, v in w['households'].items() if v.get('founded_at')]
        self.assertTrue(new)
        self.assertTrue(all(any(f['household'] == h for f in w['fields'].values()) for h in new))


class HandymanAndCouncilTests(unittest.TestCase):
    def test_the_handyman_repairs_for_pay(self):
        w = village(365)
        paid = [t for t in w['transfers'] if t['why'] == 'paid the handyman']
        self.assertTrue(paid or w['decision_counts'].get('repaired', 0))

    def test_institutions_grow_with_the_settlement(self):
        for households, title, seats in ((12, 'headman', 0), (80, 'village chief', 3), (300, 'mayor', 6)):
            w = village(20, households)
            g = w['governance']
            self.assertEqual(g['title'], title, households)
            self.assertEqual(len(g['council']), seats, households)
            self.assertNotIn(w['people'][g['leader']]['household'],
                             {w['people'][c]['household'] for c in g['council']})

    def test_the_council_meets_proposes_and_decides_with_minutes(self):
        w = village(365)
        minutes = w['governance']['minutes']
        self.assertGreaterEqual(len(minutes), 3)
        proposals = [p for m in minutes for p in m['proposals']]
        self.assertTrue(proposals)
        self.assertTrue(all(p['decision'] for p in proposals))
        self.assertTrue(any(p['decision'].startswith('approved') for p in proposals))

    def test_the_treasury_collects_market_tolls(self):
        w = village(365)
        self.assertTrue(any(t['why'] == 'market toll' for t in w['transfers']))

    def test_new_building_types_are_in_the_catalogue(self):
        for kind in ('handyman_yard', 'dairy', 'henhouse', 'pigsty', 'stable', 'moot_hall', 'schoolroom',
                     'almshouse', 'watch_house', 'healers_cottage', 'warehouse', 'shepherds_hut'):
            self.assertIn(kind, buildings.data()['buildings'])


if __name__ == '__main__':
    unittest.main()
