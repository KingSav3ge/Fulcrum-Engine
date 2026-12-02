"""Home plots and settlement farms (profile plots-1, adopted by the user on 1 December 2026)."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import copy
import unittest

import animals
import people
import plots
import settlement_gen

DAY, HOUR = 86400, 3600


def village(households=40, seed='11', rules=True, extra=None):
    cast = settlement_gen.generate(seed, households)
    if rules:
        cast['rules'] = {'plots': 'plots-1', **(extra or {})}
    return cast


class HomePlotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cast = village()
        cls.w = people.build(copy.deepcopy(cls.cast))
        people.advance(cls.w, 20 * DAY)

    def test_without_the_profile_nothing_changes(self):
        cast = village(rules=False)
        w = people.build(copy.deepcopy(cast))
        self.assertNotIn('plots', w)
        self.assertFalse(any(f.get('plot') for f in w['fields'].values()))
        before = {h: dict(w['stocks'][h]) for h in w['households']}
        plain = people.build(copy.deepcopy(cast))
        self.assertEqual(before, {h: dict(plain['stocks'][h]) for h in plain['households']})
        people.advance(w, 3 * DAY)
        self.assertNotIn('plots', w)

    def test_every_home_gets_its_allowance(self):
        w = people.build(copy.deepcopy(self.cast))
        spec = plots.profile(w)
        for hid, home in w['plots']['homes'].items():
            allow = spec['allowances'][home['kind']]
            for animal in spec['home_animals']:
                self.assertGreaterEqual(w['stocks'][hid].get(animal, 0), allow[animal], (hid, animal))
            garden = sum(f['area_m2'] for f in w['fields'].values() if f['household'] == hid and f.get('plot'))
            self.assertEqual(garden, allow['garden_m2'])
            self.assertEqual(len(home['trees']), allow['apple_trees'])
            self.assertEqual(home['hives'], allow['hives'])

    def test_chores_are_done_mostly_by_people_at_home(self):
        s = self.w['plots']['stats']
        self.assertGreater(s.get('home_chore_hours', 0), s.get('worker_chore_hours', 0))
        self.assertGreater(s.get('chore_seconds', 0), 0)

    def test_animal_care_is_no_longer_free(self):
        self.assertFalse(plots.free_animal_care(self.w))
        cared = [h for h in self.w['households'] if self.w['herds'].get(h)]
        self.assertTrue(cared)

    def test_apples_and_honey_come_in_their_season_and_stock_is_conserved(self):
        w = people.build(copy.deepcopy(self.cast))
        w['seconds'] = 199 * DAY
        people.advance(w, 60 * DAY)
        self.assertGreater(w['ledger']['produced'].get('honey', 0), 0)
        self.assertGreater(w['ledger']['produced'].get('apples', 0), 0)
        people.validate(w)

    def test_cull_keeps_home_animals_to_the_allowance(self):
        w = people.build(copy.deepcopy(self.cast))
        hid = next(h for h, v in w['plots']['homes'].items() if v['kind'] == 'hovel')
        self.assertEqual(plots.herd_target(w, hid, 'hen'), plots.profile(w)['allowances']['hovel']['hen'])
        self.assertIsNone(plots.herd_target(w, hid, 'sheep'))


class SettlementFarmTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = people.build(village(households=60, seed='7'))
        people.advance(cls.w, 70 * DAY)

    def test_a_village_starts_with_a_farm(self):
        w = self.w
        farm = w['plots']['farm']
        self.assertEqual(w['layout']['tier'], 'village')
        self.assertEqual(sum(f['area_m2'] for f in w['fields'].values() if f['household'] == farm['account']), 2500)
        self.assertIn('pig', w['herds'][farm['account']])

    def test_workers_are_hired_and_paid_in_money_from_the_treasury(self):
        w = self.w
        farm = w['plots']['farm']
        self.assertEqual(len(farm['workers']), sum(farm['slots'].values()))
        wages = [t for t in w['transfers'] if t['why'] == 'wages for work on the settlement farm']
        self.assertTrue(wages)
        self.assertTrue(all(t['material'] == 'money' and t['from'] in ('treasury', 'settlement-farm') for t in wages))
        self.assertGreater(w['plots']['stats'].get('farm_wages_g', 0), 0)
        self.assertGreater(w['plots']['stats'].get('farm_hours', 0), 0)

    def test_the_farm_harvests_and_resows_its_field(self):
        field = self.w['fields']['settlement-farm:field1']
        self.assertGreater(field['sown_at'], 0)  # harvested, then sown again from its own seed
        self.assertGreater(self.w['stocks']['settlement-farm'].get('wheat', 0) + self.w['plots']['stats'].get('farm_to_treasury', 0), 0)

    def test_a_hamlet_has_no_farm(self):
        w = people.build(village(households=12, seed='5'))
        if w['layout']['tier'] == 'hamlet':
            self.assertIsNone(w['plots']['farm'])

    def test_the_council_grows_the_farm_when_the_treasury_can_pay(self):
        w = people.build(village(households=60, seed='7'))
        w['stocks']['treasury']['money'] = w['stocks']['treasury'].get('money', 0) + 10 ** 7
        w['ledger']['opening']['money'] += 10 ** 7
        member = next(p for p, v in w['people'].items() if v['age'] >= 30)
        w['people'][member]['traits']['diligence'] = 80
        props = plots.proposals(w, member)
        self.assertEqual(len(props), 1)
        plots.grow(w)
        self.assertEqual(sum(f['area_m2'] for f in w['fields'].values() if f['household'] == 'settlement-farm'), 3750)
        self.assertEqual(w['plots']['farm']['slots']['farmhand'], 3)
        people.advance(w, 2 * DAY)


if __name__ == '__main__':
    unittest.main()
