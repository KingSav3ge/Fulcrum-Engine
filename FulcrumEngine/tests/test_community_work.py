"""Bounded logs (logs-1) and community work: the monthly work day and paid labourers (workday-1, labour-hire-1)."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import json
import unittest

import community
import construction
import logs
import people
import production
import settlement_gen

DAY = 86400
_RUNS = {}


def village(days, households=80, seed=7):
    key = (days, households, seed)
    if key not in _RUNS:
        w = people.build(settlement_gen.generate(seed, households))
        people.advance(w, days * DAY)
        _RUNS[key] = w
    return _RUNS[key]


class BoundedLogTests(unittest.TestCase):
    def test_only_recent_days_are_kept_in_full(self):
        w = village(120)
        window = logs.data()['detail_days'] * DAY
        for name in ('transfers', 'decisions', 'notices'):
            if name != 'notices':  # a quiet week can have no notices at all
                self.assertTrue(w[name], name)
            self.assertTrue(all(e['at'] >= w['seconds'] - window for e in w[name]), name)
        self.assertGreaterEqual(len(w['history']['months']), 3)

    def test_summaries_keep_every_quantity(self):
        """Folding loses no quantity: a fresh world with full detail gives the same totals."""
        cast = settlement_gen.generate(3, 20)
        full, rolled = people.build(cast), people.build(cast)
        logs.keep_detail(full, 1000)
        people.advance(full, 60 * DAY)
        people.advance(rolled, 60 * DAY)
        self.assertEqual(full['ledger'], rolled['ledger'])
        self.assertTrue(rolled['history']['months'])
        for why in {t['why'] for t in full['transfers']}:
            want = (sum(t['quantity'] for t in full['transfers'] if t['why'] == why),
                    sum(1 for t in full['transfers'] if t['why'] == why))
            self.assertEqual(logs.transfer_total(rolled, why), want, why)
        self.assertEqual(sum(1 for d in full['decisions']),
                         len(rolled['decisions']) + sum(sum(m['decisions'].values())
                                                        for m in rolled['history']['months'].values()))

    def test_births_deaths_and_marriages_stay_in_the_chronicle(self):
        w = village(365)
        kinds = {n['kind'] for n in w['chronicle']}
        self.assertTrue({'birth', 'death', 'institution'} <= kinds, kinds)
        self.assertTrue(all(n['kind'] in logs.data()['chronicle_kinds'] for n in w['chronicle']))

    def test_a_year_saves_small(self):
        w = village(365)
        self.assertLess(len(json.dumps(w)), 1_500_000)

    def test_an_older_save_without_history_still_runs(self):
        w = people.build(settlement_gen.generate(3, 10))
        del w['history'], w['chronicle']
        people.advance(w, 10 * DAY)
        self.assertIn('months', w['history'])


class CommunityWorkTests(unittest.TestCase):
    def test_the_leader_calls_a_monthly_work_day(self):
        w = village(365)
        spec = production.data()['community_work']
        self.assertEqual(spec['work_day_every_days'], 30)
        self.assertGreaterEqual(logs.decision_total(w, 'called_work_day'), 2)  # only when work is waiting

    def test_community_buildings_are_kept_up(self):
        """Buildings whose upkeep materials can be had stay above the repair line, give or take a month's decay."""
        w = village(365)
        u = production.data()['upkeep']
        kept = [b for b in w['layout']['buildings'].values() if b['owner'] == 'community' and 'unrepairable_until' not in b]
        self.assertTrue(kept)
        floor = production.data()['community_work']['repair_below'] - 31 * u['decay_per_day']
        self.assertTrue(all(b['condition'] >= floor for b in kept), sorted(b['condition'] for b in kept))

    def test_a_repair_spends_real_materials_from_the_treasury(self):
        w = people.build(settlement_gen.generate(7, 40))
        key = next(k for k, b in w['layout']['buildings'].items() if b['owner'] == 'community'
                   and b['type'] in ('barn', 'byre', 'granary', 'stewards_house'))
        w['layout']['buildings'][key]['condition'] = 2000
        before = dict(w['ledger']['consumed'])
        worker = next(p for p, v in w['people'].items() if v['age'] >= 20 and v['need'] in ('adult', 'adult_heavy'))
        while key not in w['community_repairs'] and w['layout']['buildings'][key]['condition'] == 2000:
            self.assertTrue(community.work_hour(w, worker))
        while key in w['community_repairs']:
            community.work_hour(w, worker)
        self.assertGreater(w['layout']['buildings'][key]['condition'], 9000)
        self.assertGreater(w['ledger']['consumed'].get('thatch', 0), before.get('thatch', 0))
        people.validate(w)

    def test_labourers_are_paid_from_the_treasury_and_projects_finish(self):
        w = people.build(settlement_gen.generate(7, 60))
        people.advance(w, 2 * DAY)
        key = construction.start(w, 'byre', 'community', 'a test')
        w['stocks']['treasury']['money'] = w['stocks']['treasury'].get('money', 0) + 50000
        w['ledger']['produced']['money'] = w['ledger']['produced'].get('money', 0) + 50000
        people.advance(w, 25 * DAY)
        self.assertEqual(w['projects'][key]['status'], 'done')
        self.assertGreater(logs.transfer_total(w, 'paid for community labour', 'money')[1], 0)
        self.assertEqual(logs.transfer_total(w, 'paid for community labour'),
                         logs.transfer_total(w, 'paid for community labour', 'money'), 'wages are paid in money only')
        self.assertGreater(logs.decision_total(w, 'hired_community_labour'), 0)
        people.validate(w)

    def test_lime_is_burned_from_gathered_stone_and_fuel(self):
        w = people.build(settlement_gen.generate(7, 20))
        household = next(iter(w['households']))
        spec = production.data()['local_supply']['lime']
        before = dict(w['ledger']['consumed'])
        labour = production._gather_for_into(w, household, 'treasury', 'lime', 10000)
        self.assertEqual(w['stocks']['treasury'].get('lime'), 10000)
        self.assertEqual(w['ledger']['consumed'].get('stone', 0) - before.get('stone', 0), 10 * spec['inputs_g_per_kg']['stone'])
        self.assertEqual(w['ledger']['consumed'].get('brush', 0) - before.get('brush', 0), 10 * spec['inputs_g_per_kg']['brush'])
        self.assertGreater(labour, 10 * spec['labour_seconds_per_kg'])
        people.validate(w)

    def test_gravel_is_dug_and_lead_comes_from_the_trader(self):
        w = village(365, 120)
        kinds = {b['type'] for b in w['layout']['buildings'].values() if b['owner'] == 'community'}
        self.assertTrue({'parish_church', 'market_place'} <= kinds)
        self.assertGreater(logs.transfer_total(w, 'the treasury bought materials for community repairs', 'lead')[0], 0)
        stuck = [b['type'] for b in w['layout']['buildings'].values() if b['owner'] == 'community' and b['condition'] < 5000]
        self.assertEqual(stuck, [])

    def test_no_labourers_when_the_work_day_keeps_up(self):
        w = people.build(settlement_gen.generate(7, 40))
        for b in w['layout']['buildings'].values():
            b['condition'] = 9000
        w['stocks']['treasury']['money'] = 10000
        w['ledger']['produced']['money'] = w['ledger']['produced'].get('money', 0) + 10000
        people.advance(w, 10 * DAY)
        self.assertEqual(logs.transfer_total(w, 'paid for community labour'), (0, 0))


if __name__ == '__main__':
    unittest.main()
