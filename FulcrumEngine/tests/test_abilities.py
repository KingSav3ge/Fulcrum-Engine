"""Stats, skills and traits (rule abilities-1; needs C2.1 to C2.3). Figures are provisional data."""
import _engine_path  # noqa: F401
import json
import unittest

import abilities
import people
import settlement_gen

DAY, HOUR = 86400, 3600


class AbilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = people.build(settlement_gen.generate(7, 40))

    def test_everyone_has_every_stat_trait_and_valid_skills(self):
        d = abilities.data()
        for p in self.w['people'].values():
            self.assertEqual(set(p['stats']), set(d['stats']))
            self.assertEqual(set(p['traits']), set(d['traits']))
            self.assertTrue(all(0 <= v <= 100 for v in list(p['stats'].values()) + list(p['skills'].values())))
        self.assertEqual(len(d['skills']), 22)
        self.assertEqual(len(d['traits']), 13)

    def test_the_same_cast_gives_the_same_people(self):
        again = people.build(settlement_gen.generate(7, 40))
        for pid in self.w['people']:
            for k in ('stats', 'potential', 'skills', 'traits'):
                self.assertEqual(self.w['people'][pid][k], again['people'][pid][k])

    def test_authored_values_are_kept(self):
        cast = json.loads((abilities.DATA / 'greywater_cast.json').read_text())
        cast['people']['oren']['skills'] = {'woodcraft': 33}
        cast['people']['oren']['stats'] = {'strength': 90}
        w = people.build(cast)
        self.assertEqual(w['people']['oren']['skills'], {'woodcraft': 33})
        self.assertEqual(w['people']['oren']['stats']['strength'], 90)
        self.assertEqual(w['people']['oren']['traits']['generosity'], 45)  # authored trait kept
        self.assertIn('honesty', w['people']['oren']['traits'])            # new trait filled in

    def test_children_are_weaker_than_adults_and_experienced_workers_are_more_skilled(self):
        ps = self.w['people'].values()
        kids = [p['stats']['strength'] for p in ps if p['age'] < 10]
        adults = [p['stats']['strength'] for p in ps if 20 <= p['age'] <= 35]
        self.assertLess(sum(kids) / len(kids), sum(adults) / len(adults) * 0.7)
        farmers = [p for p in ps if p['job'] == 'farmer' and p['age'] >= 16]
        young = [p['skills']['farming'] for p in farmers if p['age'] < 22]
        old = [p['skills']['farming'] for p in farmers if p['age'] > 35]
        self.assertLess(sum(young) / len(young), sum(old) / len(old))

    def test_output_follows_skill_and_the_average_worker_is_near_normal(self):
        p = {'skills': {'farming': 0}, 'stats': {s: 50 for s in abilities.data()['stats']}}
        novice = abilities.output_percent(p, 'farming')
        p['skills']['farming'] = 100
        master = abilities.output_percent(p, 'farming')
        self.assertLess(novice, 70)
        self.assertGreater(master, 115)
        vals = [abilities.output_percent(p, s) for p in self.w['people'].values() if p['age'] >= 13
                for s in abilities._job_skills().get(p['job'], [])]
        self.assertTrue(95 <= sum(vals) / len(vals) <= 105, sum(vals) / len(vals))

    def test_practice_raises_skill_with_rising_cost(self):
        costs = abilities._point_cost()
        self.assertLess(costs[0], costs[50])
        self.assertEqual(abilities.skill_after(costs[0] + costs[1] - 1), (1, costs[1] - 1))
        w = people.build()
        oren = w['people']['oren']
        before = oren['skills'].get('smithing', 0)
        abilities.practice(w, 'oren', 'smithing', 400 * HOUR)
        self.assertGreater(oren['skills']['smithing'], before)

    def test_quick_learners_learn_faster(self):
        slow = {'stats': {'wits': 20}, 'traits': {'curiosity': 20, 'patience': 20, 'ambition': 20}}
        quick = {'stats': {'wits': 80}, 'traits': {'curiosity': 80, 'patience': 80, 'ambition': 80}}
        self.assertLess(abilities.learn_percent(slow), abilities.learn_percent(quick))

    def test_unused_skills_fade_to_a_floor(self):
        w = people.build()
        p = w['people']['bram']
        level = p['skills']['thatching']
        p['learning']['thatching']['last_used'] = -400
        abilities._rust(w, 'bram', p)
        L = abilities.data()['learning']
        self.assertEqual(p['skills']['thatching'], level - (400 - L['disuse_after_days']) // L['disuse_days_per_point'])
        p['learning']['thatching']['last_used'] = -40000
        abilities._rust(w, 'bram', p)
        self.assertEqual(p['skills']['thatching'], level * L['disuse_floor_percent_of_peak'] // 100)

    def test_hunger_wears_strength_down_and_food_builds_it_back(self):
        w = people.build()
        p = w['people']['jory']
        start = p['stats']['strength']
        for _ in range(4):
            p['week_starving'] = 7
            abilities._drift(w, 'jory', p)
        low = p['stats']['strength']
        self.assertLess(low, start)
        for _ in range(30):
            abilities._drift(w, 'jory', p)
        self.assertGreater(p['stats']['strength'], low)

    def test_babies_inherit_from_both_parents(self):
        w = people.build()
        w['people']['oren']['potential'] = {s: 90 for s in abilities.data()['stats']}
        w['people']['sela']['potential'] = {s: 90 for s in abilities.data()['stats']}
        w['people']['oren']['traits']['honesty'] = w['people']['sela']['traits']['honesty'] = 95
        w['people']['baby'] = {'name': 'Baby', 'age': 0, 'sex': 'f', 'job': 'child', 'need': 'small_child',
                               'traits': {}, 'household': 'oren-home', 'alive': True, 'health': 'well'}
        w['kin']['baby'] = {}
        abilities.newborn(w, 'baby', 'sela', 'oren')
        baby = w['people']['baby']
        self.assertGreater(sum(baby['potential'].values()) / len(baby['potential']), 65)
        self.assertGreater(baby['traits']['honesty'], 60)
        self.assertLess(baby['stats']['strength'], 30)  # a newborn, whatever the potential

    def test_a_year_lives_with_learning_and_stays_conserved(self):
        w = people.build(settlement_gen.generate(3, 20))
        before = {pid: dict(p['skills']) for pid, p in w['people'].items()}
        people.advance(w, 120 * DAY)
        gained = sum(1 for pid, p in w['people'].items() if pid in before and p['alive']
                     and any(v > before[pid].get(s, 0) for s, v in p['skills'].items()))
        self.assertGreater(gained, 10)
        people.validate(w)

    def test_describe_gives_labels_and_bands(self):
        pid = next(iter(self.w['people']))
        view = abilities.describe(self.w, pid)
        self.assertEqual(len(view['stats']), 8)
        self.assertTrue(all('band' in r for r in view['stats'] + view['skills']))


if __name__ == '__main__':
    unittest.main()
