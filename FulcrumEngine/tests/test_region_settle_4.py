"""region-settle-4, carrier-2 and trade-2 (PROVISIONAL, 2 December 2026): the fixes found by the 25-year duchy
run and the recommended options on its cards. Earlier profiles keep their meaning."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import copy
import unittest

import economy
import materials
import people
import region
import region_growth as G
import region_migration as M
import region_settlement as RS
import region_trade as T
import settlement_gen


def _totals(w):
    out = {}
    for stock in w['stocks'].values():
        for m, q in stock.items():
            out[m] = out.get(m, 0) + q
    return out


class Settle4Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = region.generate('rs4', 'hundred', kind='vale')
        n = cls.r['side_cells']
        cls.cells = (2 * n + 2, (n - 3) * n + n - 3)
        casts = [settlement_gen.generate('rs4-a', 14), settlement_gen.generate('rs4-b', 10)]
        for c in casts:
            c['rules'] = {'labour': 'labour-1', 'cooking': 'cook-split-1', 'economy': 'trade-2', 'plots': 'plots-2'}
        r = copy.deepcopy(cls.r)
        r['settlements'] = [{'id': 'a', 'name': 'Ash', 'level': 'small village', 'cell': cls.cells[0], 'people': 50,
                             'x': cls.cells[0] % n, 'y': cls.cells[0] // n},
                            {'id': 'b', 'name': 'Bur', 'level': 'small village', 'cell': cls.cells[1], 'people': 40,
                             'x': cls.cells[1] % n, 'y': cls.cells[1] // n}]
        cls.rw = RS.found_all(r, {'a': (casts[0], cls.cells[0]), 'b': (casts[1], cls.cells[1])},
                              profile='region-settle-4')

    def _free_household(self, w):
        tied = M._tied(w)
        return next(h for h in sorted(w['households']) if people.living(w, h) and not tied & set(people.living(w, h))
                    and w.get('herds', {}).get(h))

    def test_profile_and_flags(self):
        rs = self.rw['places']['a']
        self.assertEqual(rs['profile'], 'region-settle-4')
        self.assertTrue(rs['world']['classify_new_households'])
        self.assertIn('unfilled', rs['world']['labour'])
        self.assertTrue(economy.profile(rs['world'])['trader_buys_grain']['enabled'])

    def test_movers_take_their_animals_and_all_is_conserved(self):
        rw = copy.deepcopy(self.rw)
        ws, wd = rw['places']['a']['world'], rw['places']['b']['world']
        hid = self._free_household(ws)
        beasts = {k: len(v['born']) for k, v in ws['herds'][hid].items() if v['born']}
        before = {m: _totals(ws).get(m, 0) + _totals(wd).get(m, 0) for m in set(_totals(ws)) | set(_totals(wd))}
        M._move_household(rw, 'a', 'b', hid, 'test')
        new = max(wd['households'], key=lambda h: wd['households'][h].get('founded_at', -1))
        self.assertEqual({k: len(v['born']) for k, v in wd['herds'][new].items()}, beasts)
        self.assertNotIn(hid, ws.get('herds', {}))
        after = {m: _totals(ws).get(m, 0) + _totals(wd).get(m, 0) for m in before}
        self.assertEqual(before, after)
        people.validate(ws)
        people.validate(wd)

    def test_same_day_movers_are_counted_together(self):
        rw = copy.deepcopy(self.rw)
        s = M.spec(rw)
        wd = rw['places']['b']['world']
        rw['migration']['feeds']['b'] = M._alive(wd) + 3
        self.assertEqual(M._destinations(rw, 'a', s, {}), ['b'])
        self.assertEqual(M._destinations(rw, 'a', s, {'b': 3}), [])

    def test_work_counts_as_room(self):
        rw = copy.deepcopy(self.rw)
        s = M.spec(rw)
        wd = rw['places']['b']['world']
        rw['migration']['feeds']['b'] = 0
        self.assertEqual(M._destinations(rw, 'a', s), [])
        day = wd['seconds'] // 86400
        wd['labour']['unfilled'] = {str(day): (M._alive(wd) + 1) * 30 // 4 + 30}
        self.assertEqual(M._destinations(rw, 'a', s), ['b'])

    def test_a_wedding_household_takes_the_grooms_class(self):
        import demography
        rw = copy.deepcopy(self.rw)
        w = rw['places']['a']['world']
        single = [p for p, v in w['people'].items() if v['alive'] and 16 <= v['age'] <= 60]  # any adults will do for the test
        man = next(p for p in single if w['people'][p]['sex'] == 'm')
        bride = next(p for p in single if w['people'][p]['sex'] == 'f' and w['people'][p]['household'] != w['people'][man]['household']
                     and p not in w['kin'][man])
        cls = w['households'][w['people'][man]['household']].get('wealth_class', 'poor')
        demography._wed(w, man, bride)
        self.assertEqual(w['households'][w['people'][man]['household']]['wealth_class'], cls)

    def test_hamlet_due_goes_to_the_treasury(self):
        rw = copy.deepcopy(self.rw)
        w = rw['places']['b']['world']
        has_market = any(b['type'] == 'market' for b in w['layout']['buildings'].values())
        before = w['stocks']['treasury'].get('money', 0)
        coin = sum(s.get('money', 0) for s in w['stocks'].values())
        G._hamlet_due(rw, RS.data()['profiles']['region-settle-4']['hamlet_due'])
        payers = sum(1 for h, v in w['households'].items() if v['auto'] and people.living(w, h) and w['stocks'][h].get('money', 0) >= 0)
        if has_market:
            self.assertEqual(w['stocks']['treasury'].get('money', 0), before)
        else:
            self.assertGreater(w['stocks']['treasury'].get('money', 0), before)
            self.assertLessEqual(w['stocks']['treasury'].get('money', 0) - before, payers)
        self.assertEqual(sum(s.get('money', 0) for s in w['stocks'].values()), coin)

    def test_founding_moves_people_goods_and_animals(self):
        rw = copy.deepcopy(self.rw)
        ws = rw['places']['a']['world']
        tied = M._tied(ws)
        hids = [h for h in sorted(ws['households']) if people.living(ws, h) and not tied & set(people.living(ws, h))][:3]
        count = sum(len(people.living(ws, h)) for h in hids)
        goods = {}
        for h in hids:
            for acct in (h, 'seed:' + h):
                for m, q in ws['stocks'].get(acct, {}).items():
                    goods[m] = goods.get(m, 0) + q
        rw['region']['day'] = 365  # founding happens at a year's start
        new = G.found_from(rw, 'a', hids)
        if new is None:
            self.skipTest('no lawful site in this small region')
        wn = rw['places'][new]['world']
        self.assertEqual(sum(1 for p in wn['people'].values() if p['alive']), count)
        got = _totals(wn)
        for m, q in goods.items():
            self.assertEqual(got.get(m, 0), q, m)  # nothing added from nowhere, nothing lost
        self.assertTrue(any(s['id'] == new for s in rw['region']['settlements']))
        self.assertTrue(any(road['from'] == new for road in rw['region']['roads']))
        self.assertFalse(set(rw['places'][new]['reach']) & set(rw['places']['a']['reach']))
        people.validate(ws)
        people.validate(wn)

    def test_founders_are_the_best_fed_and_the_hungry_stay(self):
        rw = copy.deepcopy(self.rw)
        prof = G._profile(rw)
        spec = prof['founding']
        self.assertEqual(spec['founders_from'], 'best_fed')
        w = rw['places']['a']['world']
        rw['region']['day'] = 365
        rw['migration']['feeds']['a'] = 0  # pretend the land is full
        tied = M._tied(w)
        free = [h for h in sorted(w['households']) if w['households'][h]['auto'] and people.living(w, h)
                and not tied & set(people.living(w, h))]
        hungry, fed = free[:5], free[5:]
        for h in hungry:  # leave them a little grain only
            for m in list(w['stocks'][h]):
                if materials.data()['materials'].get(m, {}).get('food'):
                    w['stocks'][h][m] = 0
        for h in fed:
            w['stocks'][h]['barley'] = w['stocks'][h].get('barley', 0) + 200_000
        w['ledger'] = w.get('ledger', {})
        calls = []
        orig, orig_permitted = G.found_from, G.permitted
        G.found_from = lambda rw_, sid, hids, prof_=None: calls.append((sid, list(hids)))
        G.permitted = lambda rw_, sid, n: True  # the largest settlement's vote is tested on its own
        try:
            G._founding(rw, prof)
        finally:
            G.found_from, G.permitted = orig, orig_permitted
        self.assertEqual(len(calls), 1)
        self.assertFalse(set(calls[0][1]) & set(hungry))
        self.assertEqual(len(calls[0][1]), spec['founders'])

    def test_a_new_settlement_takes_no_newcomers_in_its_first_year(self):
        rw = copy.deepcopy(self.rw)
        s = M.spec(rw)
        rw['migration']['feeds']['b'] = 10 ** 6
        self.assertEqual(M._destinations(rw, 'a', s), ['b'])
        meta = next(m for m in rw['region']['settlements'] if m['id'] == 'b')
        meta['founded_day'] = rw['region']['day']
        self.assertEqual(M._destinations(rw, 'a', s), [])
        rw['region']['day'] += 365
        self.assertEqual(M._destinations(rw, 'a', s), ['b'])

    def test_a_council_votes_and_sponsors_a_new_settlement(self):
        rw = copy.deepcopy(self.rw)
        spec = G._sponsor_spec(rw)
        self.assertIsNotNone(spec)
        ws, wb = rw['places']['a']['world'], rw['places']['b']['world']
        before = {m: _totals(ws).get(m, 0) + _totals(wb).get(m, 0) for m in set(_totals(ws)) | set(_totals(wb))}
        import governance
        governance.election(ws, 'test')
        g = ws['governance']
        for m in (g['council'] or [g['leader']]):
            ws['people'][m]['traits'].update(generosity=80, caution=20)
        people._produce(ws, 'commons-store', 'barley', 2_000_000)
        people._produce(ws, 'treasury', 'money', 10_000)
        before = {m: _totals(ws).get(m, 0) + _totals(wb).get(m, 0) for m in set(_totals(ws)) | set(_totals(wb))}
        given = G.sponsor(rw, 'a', 'b', 'test')
        self.assertTrue(given)
        self.assertGreater(given.get('money', 0), 0)
        after = {m: _totals(ws).get(m, 0) + _totals(wb).get(m, 0) for m in before}
        self.assertEqual(before, after)  # nothing made or lost, only moved
        self.assertIn('a>b', rw['growth']['sponsors'])
        coin_a = ws['stocks']['treasury']['money']
        G._monthly_help(rw, spec)
        self.assertLess(ws['stocks']['treasury']['money'], coin_a)
        for m in (g['council'] or [g['leader']]):  # a cautious council stops the help
            ws['people'][m]['traits'].update(generosity=10, caution=90)
        for m, q in list(ws['stocks']['commons-store'].items()):
            if q:
                people._consume(ws, 'commons-store', m, q)
        G._monthly_help(rw, spec)
        self.assertEqual(rw['growth']['sponsors']['a>b']['months_left'], 0)
        people.validate(ws)
        people.validate(wb)

    def test_a_cautious_council_says_no_and_asking_again_soon_is_refused(self):
        rw = copy.deepcopy(self.rw)
        ws = rw['places']['a']['world']
        import governance
        governance.election(ws, 'test')
        g = ws['governance']
        for m in (g['council'] or [g['leader']]):
            ws['people'][m]['traits'].update(generosity=10, caution=90)
        for m, q in list(ws['stocks']['commons-store'].items()):
            if q:
                people._consume(ws, 'commons-store', m, q)
        first = G.ask(rw, 'a', 'b', 'the founder')
        self.assertTrue(first['asked'])
        self.assertFalse(first['helped'])
        self.assertFalse(G.ask(rw, 'a', 'b', 'the founder')['asked'])

    def test_the_largest_settlements_council_grants_permission(self):
        import governance
        rw = copy.deepcopy(self.rw)
        big = G._largest(rw)
        w = rw['places'][big]['world']
        governance.election(w, 'test')
        g = w['governance']
        for m in (g['council'] or [g['leader']]):
            w['people'][m]['traits'].update(generosity=10, caution=90)
        self.assertFalse(G.permitted(rw, 'b', 5))
        for m in (g['council'] or [g['leader']]):
            w['people'][m]['traits'].update(generosity=90, caution=10)
        self.assertTrue(G.permitted(rw, 'b', 5))
        self.assertEqual([p['passed'] for p in rw['growth']['permissions']], [False, True])

    def test_two_givers_share_the_start_up_food(self):
        import governance
        rw = copy.deepcopy(self.rw)
        spec = G._sponsor_spec(rw)
        for sid in ('a', 'b'):
            w = rw['places'][sid]['world']
            governance.election(w, 'test')
            g = w['governance']
            for m in (g['council'] or [g['leader']]):
                w['people'][m]['traits'].update(generosity=90, caution=10)
            people._produce(w, 'commons-store', 'barley', 50_000_000)
        wb = rw['places']['b']['world']
        need = sum(people.daily_need(wb, h) for h in G._households(wb))
        G.sponsor(rw, 'a', 'b', 'test', share=2)
        self.assertLessEqual(rw['growth']['startup_kcal']['b'], need * spec['startup']['food_days'] + 4000)
        before = rw['growth']['startup_kcal']['b']
        self.assertIsNotNone(G.sponsor(rw, 'a', 'b', 'test again', share=2))
        self.assertEqual(rw['growth']['startup_kcal']['b'], before)  # the founders already have their 60 days

    def test_relevel_raises_levels_and_redraws_carriers(self):
        rw = copy.deepcopy(self.rw)
        import region_support as S
        r = rw['region']
        r['settlements'][0]['level'] = 'hamlet'
        G.relevel(rw)
        self.assertEqual(r['settlements'][0]['level'], S.level_of(M._alive(rw['places']['a']['world'])))
        r['settlements'][0]['level'] = 'town'
        G.relevel(rw)
        self.assertEqual(r['settlements'][0]['level'], 'town')  # levels never fall back

    def test_earlier_profile_has_none_of_it(self):
        rw = copy.deepcopy(self.rw)
        for rs in rw['places'].values():
            rs['profile'] = 'region-settle-3'
        self.assertEqual(G._profile(rw).get('founding'), None)
        self.assertNotIn('movers', M.spec(rw))


class Carrier2Test(unittest.TestCase):
    def test_outside_price_falls_with_the_years_sales(self):
        drop = T.data()['profiles']['carrier-2']['abroad_price_drop']
        t = 1_000_000
        self.assertEqual(T._dropping_pay(1000, 5 * t, 0, drop), 1000)
        self.assertEqual(T._dropping_pay(1000, 5 * t, 10 * t, drop), 900)
        self.assertEqual(T._dropping_pay(1000, 10 * t, 5 * t, drop), 950)  # half at full price, half at 90%
        self.assertEqual(T._dropping_pay(1000, t, 500 * t, drop), 200)     # never below the floor

    def test_carrier_offers_no_more_than_outside_buyers_pay(self):
        spec = T.data()['profiles']['carrier-2']
        rw = {'region': {'day': 400}}
        c = {'sold_year': 1, 'sold_g': {'timber': 25_000_000, 'charcoal': 1_000}}
        self.assertEqual(T._outside_pays(rw, c, spec), {'timber': 80 * 80 // 100})  # 2 whole steps of 10 t: 80%
        c['sold_year'] = 0  # last year's sales no longer count
        self.assertEqual(T._outside_pays(rw, c, spec), {})
        self.assertFalse(spec['sell_food_abroad'])
        self.assertEqual(T._outside_pays(rw, {'sold_year': 1, 'sold_g': {'timber': 10 ** 9}}, T.data()['profiles']['carrier-1']), {})

    def test_carrier_3_cuts_prices_on_food_that_does_not_sell(self):
        spec = T.data()['profiles']['carrier-3']
        c = {'unsold_visits': {'wheat': 4, 'barley': 6, 'pulses': 20}}
        self.assertEqual(T._unsold_percent(c, spec), {'barley': 80, 'pulses': 50})
        self.assertEqual(T._unsold_percent(c, T.data()['profiles']['carrier-2']), {})

    def test_carrier_3_gentler_drop_and_bad_year_cap(self):
        spec = T.data()['profiles']['carrier-3']
        self.assertEqual(spec['abroad_price_drop']['per_t'], 50)
        self.assertEqual(spec['abroad_price_drop']['floor_percent'], 50)
        self.assertEqual(spec['import_food_cap']['by_year_kind']['poor_dry'], 2)
        self.assertIsNone(spec['import_food_cap']['by_year_kind']['bad_wet'])
        self.assertEqual(T._dropping_pay(1000, 10 ** 6, 10 ** 9, spec['abroad_price_drop']), 500)

    def test_carrier_1_is_unchanged(self):
        spec = T.data()['profiles']['carrier-1']
        self.assertNotIn('abroad_price_drop', spec)
        self.assertNotIn('import_food_cap', spec)
        self.assertEqual(spec['keep_food_visits'], 2)


if __name__ == '__main__':
    unittest.main()
