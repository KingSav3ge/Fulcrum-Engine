"""Detail by distance: settlements far from the player live in daily summary (C1.5, provisional)."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import copy
import unittest

import people
import region
import region_settlement as RS
import settlement_gen

DAY = 86400


class DailySummaryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cast = settlement_gen.generate('ds', 30)
        cast['rules'] = {'labour': 'labour-1', 'cooking': 'cook-split-1', 'economy': 'trade-1', 'plots': 'plots-2'}
        cls.w = people.build(cast)

    def test_blocks_cover_the_waking_day(self):
        routine = people.jobs()['routine']
        awake = routine['sleep'][0] - routine['sleep'][1]
        for job in people.jobs()['jobs']:
            blocks = people._summary_blocks({'job': job}, routine)
            self.assertEqual(sum(h for _, h in blocks), awake, job)
            self.assertTrue(all(not people._in_hours(a, routine['sleep']) for a, _ in blocks), job)

    def test_a_summary_month_runs_conserves_and_does_the_work(self):
        full, summ = copy.deepcopy(self.w), copy.deepcopy(self.w)
        summ['detail'] = 'daily_summary'
        people.advance(full, 30 * DAY)
        people.advance(summ, 30 * DAY)  # validate inside checks every stock is conserved
        self.assertEqual(people.HOUR, 3600)
        self.assertEqual(people.production.HOUR, 3600)
        for m in ('firewood', 'brush', 'timber'):
            a, b = full['ledger']['produced'].get(m, 0), summ['ledger']['produced'].get(m, 0)
            if a:
                self.assertTrue(a // 2 <= b <= a * 2, (m, a, b))
        self.assertEqual(sum(not p['alive'] for p in summ['people'].values()) > 5, False)

    def test_far_settlements_are_summarised_near_ones_not(self):
        r = region.generate('ds-r', 'hundred', kind='vale')
        n = r['side_cells']
        a, b = n // 4 * n + 1, (n - 2) * n + n - 2
        places = {'a': (settlement_gen.generate('ds-a', 6), a), 'b': (settlement_gen.generate('ds-b', 6), b)}
        rw = RS.found_all(r, places)
        spec = RS.data()['detail']
        saved = spec['full_detail_within_km']
        spec['full_detail_within_km'] = 5  # a hundred is only 10 km across
        try:
            RS.set_focus(rw, a)
        finally:
            spec['full_detail_within_km'] = saved
        self.assertNotIn('detail', rw['places']['a']['world'])
        self.assertEqual(rw['places']['b']['world']['detail'], 'daily_summary')
        self.assertTrue(any(x['kind'] == 'detail set' for x in rw['places']['b']['records']))
        RS.advance_all(rw, 3)
        RS.set_focus(rw, None)
        self.assertNotIn('detail', rw['places']['b']['world'])


if __name__ == '__main__':
    unittest.main()
