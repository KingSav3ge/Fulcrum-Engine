"""Several settlements in one region: roads, the leader rule and carriers (stage R4, provisional)."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import copy
import unittest

import people
import region
import region_roads
import region_settlement as RS
import region_trade
import region_trails
import settlement_gen


def _place(r, x, y):
    return y * r['side_cells'] + x


class R4Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r = region.generate('r4-test', 'march', kind='vale')
        region_trails.make(r)
        n = r['side_cells']
        spots = {'t1': (5, 5, 'town', 900), 'v1': (12, 6, 'large village', 300), 'h1': (6, 14, 'hamlet', 30)}
        r['settlements'] = [{'id': k, 'name': k.upper(), 'level': lv, 'people': ppl, 'x': x, 'y': y,
                             'cell': _place(r, x, y)} for k, (x, y, lv, ppl) in spots.items()]
        region_roads.make(r, r['settlements'])
        cls.r = r
        cls.casts = {'t1': settlement_gen.generate('r4-t1', 20), 'v1': settlement_gen.generate('r4-v1', 10),
                     'h1': settlement_gen.generate('r4-h1', 4)}
        assert n > 14

    def world(self):
        r = copy.deepcopy(self.r)
        places = {sid: (copy.deepcopy(self.casts[sid]), s['cell']) for sid, s in
                  ((s['id'], s) for s in r['settlements'])}
        return RS.found_all(r, places)

    def test_roads_join_every_settlement_to_a_larger_one(self):
        links = {(x['from'], x['to']) for x in self.r['roads']}
        self.assertIn(('h1', 'v1') if ('h1', 'v1') in links else ('h1', 't1'), links)
        self.assertIn(('t1', 'v1'), links)
        for road in self.r['roads']:
            self.assertGreater(road['km'], 0)
            self.assertGreater(road['hours'], road['km'] / 10)  # never faster than 10 km an hour
            a = next(s for s in self.r['settlements'] if s['id'] == road['from'])
            self.assertEqual(road['cells'][0], a['cell'])

    def test_the_leader_is_two_levels_ahead_or_none(self):
        s = [{'id': 'a', 'name': 'A', 'people': 900}, {'id': 'b', 'name': 'B', 'people': 300}]
        self.assertIsNone(region_roads.leader(s)[0])  # a town and a large village: one level apart
        s[1]['people'] = 150  # a small village: two levels below a town
        self.assertEqual(region_roads.leader(s)[0], 'a')
        s.append({'id': 'c', 'name': 'C', 'people': 2500})  # a city, one level above the town
        self.assertIsNone(region_roads.leader(s)[0])
        s[0]['people'] = 400  # the town shrinks to a large village: the city is two levels ahead of all
        self.assertEqual(region_roads.leader(s)[0], 'c')

    def test_settlements_never_share_land(self):
        rw = self.world()
        seen = set()
        for rs in rw['places'].values():
            self.assertFalse(seen & set(rs['reach']))
            seen |= set(rs['reach'])

    def test_carriers_conserve_goods_and_coin(self):
        rw = self.world()
        region_trade.start(rw)
        self.assertEqual(set(rw['trade']['circuits']), {'t1'})
        self.assertEqual(rw['trade']['circuits']['t1'][0], 't1')
        region_trade.advance(rw, 15)
        region_trade.validate(rw)
        c = rw['trade']['carriers']['t1']
        self.assertEqual(c['stats']['visits'], 2 * 3)  # two weekly rounds of three settlements
        for rs in rw['places'].values():
            self.assertNotIn('carrier_in', rs['world'])
            self.assertNotIn('carrier_out', rs['world'])

    def test_without_carriers_the_old_trader_is_unchanged(self):
        w = people.build(copy.deepcopy(self.casts['h1']))
        self.assertNotIn('carrier_in', w)
        people.advance(w, 7 * 86400)
        self.assertGreater(w['ledger']['produced'].get('money', 0), 0)  # the old trader brings his own purse


if __name__ == '__main__':
    unittest.main()
