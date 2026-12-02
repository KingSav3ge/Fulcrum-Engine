"""region-settle-2: the user's rules of 2 December 2026 (straw thatch, moving wood prices, need-based felling,
migration) and plots-2's seasonal farm hiring."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import copy
import unittest

import materials
import people
import plots
import region
import region_migration as M
import region_settlement as RS
import settlement_gen

DAY = 86400


class RegionSettle2Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = region.generate('rs2', 'hundred', kind='vale')
        n = cls.r['side_cells']
        cls.cells = (2 * n + 2, (n - 3) * n + n - 3)
        cast_a = settlement_gen.generate('rs2-a', 12)
        cast_b = settlement_gen.generate('rs2-b', 12)
        for c in (cast_a, cast_b):
            c['rules'] = {'labour': 'labour-1', 'cooking': 'cook-split-1', 'economy': 'trade-1'}
        cls.rw = RS.found_all(copy.deepcopy(cls.r), {'a': (cast_a, cls.cells[0]), 'b': (cast_b, cls.cells[1])})

    def fresh(self):
        return copy.deepcopy(self.rw)

    def test_the_default_profile_carries_the_rules(self):
        rw = self.fresh()
        w = rw['places']['a']['world']
        self.assertEqual(rw['places']['a']['profile'], 'region-settle-3')  # region-settle-2 plus newcomers' grace
        self.assertIn('straw_thatch', w)
        self.assertIn('wood_trade', w)
        self.assertIn('migration', rw)

    def test_wood_prices_fall_as_more_is_sold(self):
        w = self.fresh()['places']['a']['world']
        base = people._wood_price_percent(w, 'timber', 80)
        self.assertEqual(base, 80)
        people._wood_sold(w, 'timber', w['wood_trade']['usual_g_per_month'] * w.get('trader_scale', 1) + 3_000_000)
        self.assertEqual(people._wood_price_percent(w, 'timber', 80), 80 * 70 // 100)
        people._wood_sold(w, 'timber', 50_000_000)
        self.assertEqual(people._wood_price_percent(w, 'timber', 80), 80 * w['wood_trade']['floor_percent'] // 100)
        self.assertEqual(people._wood_price_percent(w, 'barley', 80), 80)  # only wood
        w['seconds'] += 30 * DAY
        self.assertEqual(people._wood_price_percent(w, 'timber', 80), 80)  # a new month

    def test_felling_stops_at_need(self):
        w = self.fresh()['places']['a']['world']
        hid = next(iter(w['households']))
        t = materials.data()['trader']
        target = t['keep_g']['timber'] + t['buys_up_to_g']['timber']
        have = w['stocks'][hid].get('timber', 0)
        if have < target:
            people._produce(w, hid, 'timber', target - have)
        self.assertTrue(people._felled_enough(w, hid, 'timber'))
        del w['wood_trade']
        self.assertFalse(people._felled_enough(w, hid, 'timber'))

    def test_a_hungry_household_moves_with_its_goods_and_books_balance(self):
        rw = self.fresh()
        ws, wd = rw['places']['a']['world'], rw['places']['b']['world']
        tied = M._tied(ws)
        hid = next(h for h in sorted(ws['households']) if people.living(ws, h) and not tied & set(people.living(ws, h)))
        members = people.living(ws, hid)
        coins = ws['stocks'][hid].get('money', 0)
        before = len(wd['households'])
        M._move_household(rw, 'a', 'b', hid, 'test')
        people.validate(ws)
        people.validate(wd)
        self.assertEqual(people.living(ws, hid), [])
        self.assertTrue(all(ws['people'][p]['moved_to'] == 'b' for p in members))
        self.assertEqual(len(wd['households']), before + 1)
        new = max(wd['households'], key=lambda h: wd['households'][h].get('founded_at', -1))
        self.assertEqual(len(people.living(wd, new)), len(members))
        self.assertEqual(wd['stocks'][new].get('money', 0), coins)
        self.assertEqual(rw['migration']['carried'].get('money', 0), coins)

    def test_a_young_adult_leaves_with_a_portion(self):
        rw = self.fresh()
        ws, wd = rw['places']['a']['world'], rw['places']['b']['world']
        pid = next(p for p in sorted(ws['people']) if ws['people'][p]['alive'] and 16 <= ws['people'][p]['age'] <= 25
                   and len(people.living(ws, ws['people'][p]['household'])) >= 2 and p not in M._tied(ws))
        alive_b = sum(p['alive'] for p in wd['people'].values())
        M._move_young(rw, 'a', 'b', pid, M.spec(rw))
        people.validate(ws)
        people.validate(wd)
        self.assertFalse(ws['people'][pid]['alive'])
        self.assertEqual(sum(p['alive'] for p in wd['people'].values()), alive_b + 1)

    def test_hungry_households_move_after_the_set_days(self):
        rw = self.fresh()
        ws = rw['places']['a']['world']
        s = M.spec(rw)
        tied = M._tied(ws)
        hid = next(h for h in sorted(ws['households']) if people.living(ws, h) and not tied & set(people.living(ws, h)))
        for m in list(materials.foods(ws['stocks'][hid])):
            people._consume(ws, hid, m, ws['stocks'][hid][m])
        rw['migration']['short_run']['a'] = {hid: s['hungry']['short_days'] - 1}
        rw['migration']['feeds']['b'] = 10 ** 6
        M.advance(rw)
        self.assertEqual(people.living(ws, hid), [])
        RS.advance_all(rw, 2)  # both settlements carry on after the move
        for rs in rw['places'].values():
            people.validate(rs['world'])
        self.assertEqual(rw['migration']['moves'][-1]['kind'], 'hungry household')

    def test_a_month_runs_and_conserves(self):
        rw = self.fresh()
        RS.advance_all(rw, 20)
        for rs in rw['places'].values():
            people.validate(rs['world'])


class SeasonalFarmTest(unittest.TestCase):
    def test_farmhands_only_while_fields_wait(self):
        cast = settlement_gen.generate('11', 40)
        cast['rules'] = {'plots': 'plots-2'}
        w = people.build(cast)
        farm = w['plots']['farm']
        if not farm:
            self.skipTest('no settlement farm in this cast')
        account = farm['account']
        for k in people.fields_of(w, account):
            w['fields'][k].update(state='growing', sown_at=w['seconds'])
        hand = next(p for p, v in sorted(w['people'].items()) if v['alive'] and 16 <= v['age'] < 60 and p not in farm['workers'])
        farm['workers'][hand] = 'farmhand'
        plots.morning(w)
        self.assertFalse([p for p, r in farm['workers'].items() if r == 'farmhand'])
        self.assertTrue(any(d.get('kind') == 'farm_let_go' and d['person'] == hand for d in w['decisions']))
        people.validate(w)


if __name__ == '__main__':
    unittest.main()
