"""The labour market (profile labour-1): day labourers, servants, money wages and care (needs C3.2, C3.13)."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import json
import unittest

import labour
import materials
import money
import people
import settlement_gen

DAY, HOUR = 86400, 3600


def town(households=40, seed='11', rules=True):
    cast = settlement_gen.generate(seed, households)
    if rules:
        cast['rules'] = {'labour': 'labour-1'}
    return people.build(cast)


class LabourMarketTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = town()
        people.advance(cls.w, 60 * DAY)

    def test_without_the_profile_nothing_changes(self):
        w = town(rules=False)
        self.assertNotIn('labour', w)
        people.advance(w, 5 * DAY)
        self.assertNotIn('labour', w)
        self.assertFalse(any('idle_hours' in p for p in w['people'].values()))

    def test_day_labourers_are_hired_paid_in_money_and_stock_is_conserved(self):
        stats = self.w['labour']['stats']
        self.assertGreater(stats.get('day_hires', 0), 0)
        self.assertGreater(stats.get('day_wages_g', 0), 0)
        wages = [t for t in self.w['transfers'] if 'labourer' in t['why'] or 'servant' in t['why']]
        self.assertTrue(wages)
        self.assertTrue(all(t['material'] == 'money' for t in wages))  # user rule: wages in currency, never food
        people.validate(self.w)

    def test_every_hire_is_recorded_with_its_reason(self):
        hires = [d for d in self.w['decisions'] if d['decision'] == 'hired a day labourer']
        self.assertTrue(hires)
        self.assertTrue(all(d['reason'].startswith('labour-1:') and 'worker' in d for d in hires))

    def test_better_off_households_keep_unmarried_servants_from_poor_households(self):
        servants = self.w['labour']['servants']
        self.assertTrue(servants)
        spec = labour.profile(self.w)['servants']['per_wealth_class']
        per = {}
        for person, s in servants.items():
            per[s['employer']] = per.get(s['employer'], 0) + 1
            self.assertEqual(self.w['households'][self.w['people'][person]['household']]['wealth_class'], 'poor')
            self.assertFalse(labour._married(self.w, person))
        for employer, n in per.items():
            self.assertLessEqual(n, spec[self.w['households'][employer]['wealth_class']])

    def test_servants_eat_at_their_masters_table(self):
        person, s = next(iter(self.w['labour']['servants'].items()))
        self.assertIn(person, labour.diners(self.w, s['employer']))
        self.assertNotIn(person, labour.diners(self.w, self.w['people'][person]['household']))

    def test_wages_are_paid_only_in_money_and_a_shortfall_stays_owed(self):
        w = town(households=12, seed='3')
        rich = max(w['households'], key=lambda h: w['stocks'][h].get('money', 0))
        poor = min(w['households'], key=lambda h: w['stocks'][h].get('money', 0))
        base = money.currency(w['currency'])['base_per_kg_barley']
        food_before = {k: v for k, v in w['stocks'][rich].items() if k != 'money'}
        left = labour.settle(w, rich, poor, 6500, 'a day labourer\'s wages')
        self.assertEqual(left, 6500 - 6500 * base // 1000 * 1000 // base)  # a fraction of a coin carries over
        self.assertEqual({k: v for k, v in w['stocks'][rich].items() if k != 'money'}, food_before)
        w['stocks'][rich]['money'], w['stocks'][poor]['money'] = 0, w['stocks'][poor].get('money', 0) + w['stocks'][rich].get('money', 0)
        self.assertEqual(labour.settle(w, rich, poor, 6000, 'a day labourer\'s wages'), 6000)  # no cash: still owed
        self.assertFalse(labour._can_pay(w, rich, 6000))
        people.validate(w)

    def test_households_with_no_able_adult_are_provided_for(self):
        w = town(households=60, seed='7')
        alone = [h for h in w['households'] if people.living(w, h) and not people._able(w, h)]
        self.assertTrue(alone)
        for h in alone:
            for food in materials.foods(w['stocks'][h]):
                w['stocks'][h][food] = 0
        w['ledger']['opening'] = {}
        for stock in w['stocks'].values():
            for m, q in stock.items():
                w['ledger']['opening'][m] = w['ledger']['opening'].get(m, 0) + q
        w['stocks']['commons-store']['barley'] = 10 ** 7
        w['ledger']['opening']['barley'] = w['ledger']['opening'].get('barley', 0) + 10 ** 7
        labour.care(w)
        for h in alone:
            self.assertGreaterEqual(people.food_days_x10(w, h), 110, h)
        kinds = {d['decision'] for d in w['decisions']}
        self.assertTrue(kinds & {'provided for kin who cannot work', 'gave a supplement from the commons store'})
        people.validate(w)

    def test_the_labour_market_replays_the_same_way(self):
        a, b = town(households=15, seed='5'), town(households=15, seed='5')
        people.advance(a, 20 * DAY)
        people.advance(b, 20 * DAY)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    def test_herders_eat_both_meals(self):
        w = town(households=40, seed='11', rules=False)
        people.advance(w, 10 * DAY)
        herders = [p for p in w['people'].values() if p['alive'] and p['job'] == 'herder']
        self.assertTrue(herders)
        self.assertTrue(all(p['yesterday'] == 'fed' for p in herders))


if __name__ == '__main__':
    unittest.main()
