"""carrier-4 and carrier-4b (PROPOSED, 4 December 2026, not adopted): trade beyond the duchy kept nearly balanced,
or cheap bulky goods kept at home, and carriers that stop buying goods their cart is already full of."""
import _engine_path  # noqa: F401
import copy
import unittest

import materials
import region
import region_settlement as RS
import region_trade as T
import settlement_gen


class Carrier4Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r = region.generate('c4', 'hundred', kind='vale')
        n = r['side_cells']
        cells = (2 * n + 2, (n - 3) * n + n - 3)
        casts = [settlement_gen.generate('c4-a', 14), settlement_gen.generate('c4-b', 10)]
        for c in casts:
            c['rules'] = {'labour': 'labour-1', 'cooking': 'cook-split-1', 'economy': 'trade-2', 'plots': 'plots-2'}
        r['settlements'] = [{'id': 'a', 'name': 'Ash', 'level': 'town', 'cell': cells[0], 'people': 50,
                             'x': cells[0] % n, 'y': cells[0] // n},
                            {'id': 'b', 'name': 'Bur', 'level': 'small village', 'cell': cells[1], 'people': 40,
                             'x': cells[1] % n, 'y': cells[1] // n}]
        cls.rw = RS.found_all(r, {'a': (casts[0], cells[0]), 'b': (casts[1], cells[1])}, profile='region-settle-5')

    def _carrier(self, profile, **stock):
        rw = copy.deepcopy(self.rw)
        T.start(rw, profile)
        c = rw['trade']['carriers']['a']
        c['stock'] = {'money': 0, **stock}
        c['ledger']['opening'] = dict(c['stock'])
        return rw, c

    def test_outside_buyers_take_nothing_until_the_carrier_spends(self):
        rw, c = self._carrier('carrier-4', timber=1_000_000_000)
        rw['region'].setdefault('weather', {})['year_kind'] = 'ordinary'
        spec = T.data()['profiles']['carrier-4']
        purse = materials.data()['trader']['purse_coins'] * c['scale'] * spec['balance_abroad']['purse_visits']
        T._abroad(rw, 'a', spec)
        self.assertLessEqual(c['stats']['coin_in_from_abroad'], purse)
        self.assertGreater(c['stock'].get('timber', 0), 0)  # the rest stays in the cart
        T.validate(rw)

    def test_balance_room_grows_with_spending(self):
        rw, c = self._carrier('carrier-4', timber=1_000_000_000)
        spec = T.data()['profiles']['carrier-4']
        rw['region'].setdefault('weather', {})['year_kind'] = 'ordinary'
        c['balance_year'], c['balance_sold'], c['balance_spent'] = 0, 0, 10_000
        T._abroad(rw, 'a', spec)
        purse = materials.data()['trader']['purse_coins'] * c['scale'] * spec['balance_abroad']['purse_visits']
        self.assertLessEqual(c['stats']['coin_in_from_abroad'], 10_500 + purse)
        self.assertGreater(c['stats']['coin_in_from_abroad'], 10_000)

    def test_the_limit_lifts_in_poor_and_bad_years(self):
        rw, c = self._carrier('carrier-4', timber=1_000_000_000)
        spec = T.data()['profiles']['carrier-4']
        rw['region'].setdefault('weather', {})['year_kind'] = 'bad_wet'
        T._abroad(rw, 'a', spec)
        self.assertEqual(c['stock'].get('timber', 0), 0)
        self.assertIsNone(T._cart_room(rw, c, spec, 'b'))

    def test_carrier_3_has_no_balance(self):
        rw, c = self._carrier('carrier-3', timber=1_000_000_000)
        T._abroad(rw, 'a', T.data()['profiles']['carrier-3'])
        self.assertEqual(c['stock'].get('timber', 0), 0)

    def test_4b_keeps_thatch_and_wattle_home(self):
        rw, c = self._carrier('carrier-4b', timber=1_000_000, thatch=1_000_000, wattle=1_000_000)
        T._abroad(rw, 'a', T.data()['profiles']['carrier-4b'])
        self.assertEqual(c['stock'].get('timber', 0), 0)
        self.assertEqual(c['stock']['thatch'], 1_000_000)
        self.assertEqual(c['stock']['wattle'], 1_000_000)

    def test_a_full_cart_buys_no_more(self):
        rw, c = self._carrier('carrier-4', timber=10 ** 10)
        rw['region'].setdefault('weather', {})['year_kind'] = 'good'
        spec = T.data()['profiles']['carrier-4']
        room = T._cart_room(rw, c, spec, 'b')
        self.assertEqual(room['timber'], 0)
        self.assertGreater(room['thatch'], 0)
        self.assertNotIn('barley', room)
        self.assertIsNone(T._cart_room(rw, c, T.data()['profiles']['carrier-3'], 'b'))

    def test_newcomers_stay_a_year_under_region_settle_5(self):
        import region_migration as M
        self.assertEqual(M.spec(self.rw)['newcomers']['grace_days'], 365)

    def test_a_place_takes_only_so_many_newcomers_a_year(self):
        import region_migration as M
        rw = copy.deepcopy(self.rw)
        w = rw['places']['b']['world']
        alive = M._alive(w)
        self.assertTrue(M._can_absorb(rw, 'b', w, 0, 10))
        M._arrived(rw, 'b', alive // 10 + 1)
        self.assertFalse(M._can_absorb(rw, 'b', w, 0, 10))
        rw['region']['day'] += 365
        self.assertTrue(M._can_absorb(rw, 'b', w, 0, 10))  # a year on, the count starts again
        s = M.spec(rw)
        rw['migration']['feeds']['b'] = 10 ** 6
        M._arrived(rw, 'b', alive)
        self.assertNotIn('b', M._destinations(rw, 'a', s, {}))


if __name__ == '__main__':
    unittest.main()


class ReliefWorkTest(unittest.TestCase):
    def test_hungry_able_households_are_hired_and_paid(self):
        import community
        import people
        rw = copy.deepcopy(Carrier4Test.rw) if hasattr(Carrier4Test, 'rw') else None
        if rw is None:
            Carrier4Test.setUpClass()
            rw = copy.deepcopy(Carrier4Test.rw)
        w = rw['places']['a']['world']
        self.assertEqual(w['relief_work']['below_food_days'], 5)
        leader = w['governance'].get('leader') or next(
            q for q, v in sorted(w['people'].items()) if v['alive'] and v['need'] in ('adult', 'adult_heavy'))
        hid = next(h for h in sorted(w['households']) if w['households'][h]['auto'] and people.living(w, h)
                   and community._candidate(w, h) and leader not in people.living(w, h))
        for m in list(w['stocks'][hid]):  # empty the larder: they are hungry
            if materials.data()['materials'].get(m, {}).get('food'):
                people._consume(w, hid, m, w['stocks'][hid][m])
        people._produce(w, 'treasury', 'money', 1000)
        coin = sum(s.get('money', 0) for s in w['stocks'].values())
        community._relief(w, leader)
        worker = community._candidate(w, hid)
        self.assertEqual(w['community_today'].get(worker), 'relief')
        before = w['stocks'][hid].get('money', 0)
        w['community_hours'][worker] = 8 * 3600
        community.pay_labourers(w)
        self.assertGreater(w['stocks'][hid].get('money', 0), before)
        self.assertEqual(sum(s.get('money', 0) for s in w['stocks'].values()), coin)

    def test_earlier_profiles_have_no_relief_work(self):
        self.assertNotIn('relief_work', RS.data()['profiles']['region-settle-4'])
