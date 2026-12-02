"""Home plots by circumstance, and a farm that pays only from its own purse (plots-2, provisional)."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import copy
import unittest

import people
import plots
import settlement_gen

DAY = 86400


def village(households=40, seed='11', profile='plots-2'):
    cast = settlement_gen.generate(seed, households)
    cast['rules'] = {'plots': profile}
    return cast


class LimitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = plots.data()['profiles']['plots-2']
        cls.allow = cls.spec['allowances']['longhouse']

    def lim(self, **kw):
        args = dict(wealth='comfortable', able=3, level='hamlet', site=None)
        args.update(kw)
        return plots.limits(self.spec, self.allow, **args)

    def test_the_allowance_is_the_upper_limit(self):
        out, why = self.lim()
        self.assertEqual(out, self.allow)
        self.assertEqual(why, [])
        for kw in ({'wealth': 'poor'}, {'able': 1}, {'level': 'town'}, {'site': {'woodland_permille': 0}},
                   {'short_days': 30}, {'hay_short': True}):
            out, why = self.lim(**kw)
            self.assertTrue(why, kw)
            self.assertTrue(all(out[k] <= self.allow[k] for k in self.allow), kw)

    def test_each_circumstance_cuts_what_it_should(self):
        self.assertEqual(self.lim(wealth='poor')[0]['hen'], self.allow['hen'] // 2)
        self.assertEqual(self.lim(wealth='poor')[0]['garden_m2'], self.allow['garden_m2'])  # gardens are not cut by wealth
        self.assertEqual(self.lim(able=1)[0]['pig'], self.allow['pig'] // 2)
        self.assertEqual(self.lim(able=1)[0]['hen'], self.allow['hen'])
        self.assertEqual(self.lim(level='town')[0]['garden_m2'], self.allow['garden_m2'] * 7 // 10)
        self.assertEqual(self.lim(site={'woodland_permille': 10})[0]['hives'], 0)
        self.assertEqual(self.lim(site={'woodland_permille': 10})[0]['pig'], 0)
        self.assertEqual(self.lim(site={'woodland_permille': 400})[0]['hives'], self.allow['hives'])
        self.assertEqual(self.lim(short_days=14)[0]['cow'], self.allow['cow'] // 2)
        self.assertEqual(self.lim(short_days=13)[0]['cow'], self.allow['cow'])
        self.assertEqual(self.lim(hay_short=True)[0]['goat'], self.allow['goat'] // 2)

    def test_every_home_keeps_at_least_one_garden_bed(self):
        out, _ = plots.limits(self.spec, self.spec['allowances']['hovel'], wealth='poor', able=1, level='city')
        self.assertEqual(out['garden_m2'], self.spec['garden_bed_m2'])

    def test_plots_1_is_unchanged(self):
        spec = plots.data()['profiles']['plots-1']
        out, why = plots.limits(spec, spec['allowances']['hovel'], wealth='poor', able=0, level='city')
        self.assertEqual((out, why), (spec['allowances']['hovel'], []))


class WorldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cast = village()
        cls.w = people.build(copy.deepcopy(cls.cast))

    def test_homes_start_with_what_their_circumstances_allow(self):
        w = self.w
        spec = plots.profile(w)
        poor = [h for h, v in w['households'].items() if v.get('wealth_class') == 'poor']
        self.assertTrue(poor)
        for hid, home in w['plots']['homes'].items():
            allow = spec['allowances'][home['kind']]
            self.assertTrue(all(home['limits'][k] <= allow[k] for k in allow))
            self.assertLessEqual(len(home['trees']), home['limits']['apple_trees'])
            garden = sum(f['area_m2'] for f in w['fields'].values() if f['household'] == hid and f.get('plot'))
            self.assertEqual(garden, home['limits']['garden_m2'])
        self.assertTrue(any(w['plots']['homes'][h]['limits_why'] for h in poor))

    def test_a_household_that_cannot_feed_its_animals_keeps_fewer(self):
        import materials
        w = copy.deepcopy(self.w)
        hid = next(h for h, home in w['plots']['homes'].items() if home['limits'].get('hen', 0) >= 2)
        before = w['plots']['homes'][hid]['limits']['hen']
        for m, q in list(w['stocks'][hid].items()):  # its food goes elsewhere (conserved)
            if q and 'food' in materials.data()['materials'][m]:
                people._move(w, hid, 'trader', m, q, 'test: the household loses its food')
        w['plots']['homes'][hid]['short_days'] = 40
        w['seconds'] = 30 * DAY  # a review day
        plots._review_limits(w, plots.profile(w))
        self.assertLess(w['plots']['homes'][hid]['limits']['hen'], before)
        self.assertTrue(any('short of food' in why for why in w['plots']['homes'][hid]['limits_why']))
        people.validate(w)

    def test_the_farm_pays_only_from_its_own_purse(self):
        w = copy.deepcopy(self.w)
        farm = w['plots']['farm']
        if not farm:
            self.skipTest('no settlement farm in this cast')
        purse = farm['account']
        if w['stocks'][purse].get('money'):
            people._move(w, purse, 'treasury', 'money', w['stocks'][purse]['money'], 'test: the purse is empty')
        self.assertGreater(w['stocks']['treasury'].get('money', 0), 0)
        treasury = w['stocks']['treasury']['money']
        hid = next(iter(w['households']))
        farm['owed'][hid] = 6000
        plots.day_end(w)
        self.assertEqual(w['stocks']['treasury']['money'], treasury)
        self.assertEqual(farm['owed'][hid], 6000)
        people.validate(w)

    def test_the_farm_hires_only_what_its_purse_can_pay(self):
        w = copy.deepcopy(self.w)
        farm = w['plots']['farm']
        if not farm:
            self.skipTest('no settlement farm in this cast')
        farm['workers'] = {}
        purse = farm['account']
        people._move(w, purse, 'treasury', 'money', w['stocks'][purse]['money'], 'test: the purse is empty')
        plots._hire(w, farm, plots._farm_spec(w))
        self.assertEqual(farm['workers'], {})
        people._move(w, 'treasury', purse, 'money', plots._wage_coins(w, 1, 30), 'test: a month of one wage')
        plots._hire(w, farm, plots._farm_spec(w))
        self.assertLessEqual(len(farm['workers']), 1)

    def test_a_month_runs_and_conserves(self):
        w = copy.deepcopy(self.w)
        people.advance(w, 31 * DAY)
        people.validate(w)
        missing = sorted({d['decision'] for d in w['decisions'] if 'kind' not in d})
        self.assertEqual(missing, [], 'every plots decision names its kind')


if __name__ == '__main__':
    unittest.main()
