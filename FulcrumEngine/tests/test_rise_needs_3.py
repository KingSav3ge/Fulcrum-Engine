"""User-adopted rise-needs-3: foraging, Oren's own working day, his offers and his memory.

See docs/engine/NEEDS_AND_RELIEF_RULES.md. Fictional, uncalibrated rules.
"""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import unittest
from core_world import CoreWorld
from settlement_setup import preview
from test_needs_relief import _NeedsHelpers, choices

PROFILE = 'rise-needs-3'
DAY = 86400


class RiseNeeds3Tests(_NeedsHelpers, unittest.TestCase):
    def w3(self, **overrides):
        return self.world(needs_profile=PROFILE, **overrides)

    def wait_until(self, w, seconds):
        while w.s['elapsed_time']['seconds'] < seconds:
            self.act(w, 'wait_hour')

    def texts(self, w):
        return ' '.join(r['text'] for r in w.s['settlement_receipts']['founder'].values())

    def deal(self, w):
        [(key, deal)] = [(k, d) for k, d in w.s['oren_deals'].items()
                         if d['status'] in ('offered', 'open', 'lapsed')]
        return key, deal

    def offered(self):
        """A shortfall, then Oren's next working day brings an offer; answer it at the commons."""
        w = self.w3()
        self.until_shortfall(w)
        for _ in range(60):
            if any(d['status'] == 'offered' for d in w.s['oren_deals'].values()):
                break
            self.act(w, 'wait_hour')
        self.assertEqual(self.deal(w)[1]['status'], 'offered')
        self.act(w, 'inspect')  # the founder is at the commons with Oren and hears the offer
        self.assertTrue(self.deal(w)[1]['told'])
        return w

    def test_profile_is_reviewed_and_earlier_profiles_are_unchanged(self):
        review = preview(choices(needs_profile=PROFILE))
        self.assertIn('Forage', review['needs_setup']['summary'])
        self.assertIn('Oren remembers', review['needs_setup']['summary'])
        w = self.w3()
        self.assertEqual(w.s['stocks']['wild-store'], {'grain': 6})
        self.assertEqual(w.s['stocks']['oren-home']['grain'], 24)
        self.assertEqual(w.s['projects']['oren-repair']['duration'], 43200)
        for older in ('rise-needs-2', 'rise-needs-1'):
            o = self.world(needs_profile=older)
            self.assertNotIn('oren_routine', o.s)
            self.assertEqual(o.s['stocks']['oren-home']['grain'], 4)
            self.assertEqual(o.s['projects']['oren-repair']['duration'], 1800)
            for action in ('forage', 'accept_deal', 'oren_work'):
                self.rejected(o, action)

    def test_oren_works_four_hours_a_day_and_finishes_in_three_days(self):
        w = self.w3()
        repair = lambda: w.s['projects']['oren-repair']
        self.wait_until(w, 28800)
        self.assertEqual(repair()['worked'], 0)
        self.wait_until(w, 28800 + 14400)
        self.assertEqual(repair()['worked'], 14400)
        self.assertEqual(repair()['status'], 'held')
        self.wait_until(w, DAY + 28800 - 3600)
        self.assertEqual(repair()['worked'], 14400, 'no work outside his day')
        self.wait_until(w, 2 * DAY + 28800 + 14400)
        self.assertEqual(repair()['status'], 'complete')
        self.assertIn('oren-repair', w.s['assets'])
        self.assertEqual(CoreWorld.load(w.save()).s, w.s)

    def test_foraging_breaks_the_hunger_and_debt_deadlock(self):
        w = self.w3()
        self.until_shortfall(w)
        self.act(w, 'request_relief')
        self.act(w, 'walk_clearing'); self.act(w, 'found')
        # Eat everything spare, then keep waiting: the household ends hungry with no free grain.
        for _ in range(80):
            free = w.s['stocks']['founder-home']['grain'] - 2
            if w.s['needs']['founder']['hungry'] and free <= 0:
                break
            if w.s['needs']['founder']['hungry']:
                self.act(w, 'feed_household')
            self.act(w, 'wait_hour')
        self.assertTrue(w.s['needs']['founder']['hungry'])
        self.rejected(w, 'path_upkeep')     # hungry: cannot work
        self.rejected(w, 'feed_household')  # nothing to eat
        if w.s['needs']['founder']['worked_since_rest'] >= 14400:
            self.act(w, 'rest')
        wild = w.s['stocks']['wild-store']['grain']
        self.act(w, 'forage')  # allowed while hungry
        self.assertEqual(w.s['stocks']['wild-store']['grain'], wild - 1)
        self.act(w, 'feed_household')
        self.assertFalse(w.s['needs']['founder']['hungry'])
        self.act(w, 'path_upkeep')
        self.assertTrue(any(p['kind'] == 'upkeep' and p['status'] == 'active' for p in w.s['projects'].values()))

    def test_wild_store_is_finite(self):
        w = self.w3()
        self.act(w, 'walk_clearing'); self.act(w, 'found')
        for _ in range(6):
            if w.s['needs']['founder']['worked_since_rest'] >= 14400 - 3600:
                self.act(w, 'rest')
            self.act(w, 'forage')
        self.assertEqual(w.s['stocks']['wild-store']['grain'], 0)
        self.rejected(w, 'forage')
        self.assertIn('foraged out', self.texts(w))

    def test_oren_offers_after_a_shortfall_and_a_kept_deal_settles(self):
        w = self.offered()
        self.assertIn('Oren offers you 2 grain portions', self.texts(w))
        before = w.s['stocks']['founder-home']['grain'], w.s['stocks']['oren-home']['grain']
        self.act(w, 'accept_deal')
        self.assertEqual(w.s['stocks']['founder-home']['grain'], before[0] + 2)
        self.assertEqual(w.s['stocks']['oren-home']['grain'], before[1] - 2)
        key, deal = self.deal(w)
        self.assertEqual((deal['status'], deal['due_at'] - deal['accepted_at']), ('open', DAY))
        if w.s['needs']['founder']['hungry']:
            self.act(w, 'feed_household')
        repair_before = w.s['projects']['oren-repair']['worked']
        for _ in range(2):
            self.act(w, 'oren_work')
            while any(p['status'] == 'active' for p in w.s['projects'].values() if p['kind'] == 'labour'):
                self.act(w, 'wait_hour')
        self.assertEqual(w.s['oren_deals'][key]['status'], 'settled')
        repair = w.s['projects']['oren-repair']
        self.assertEqual(repair['worked'], min(repair['duration'], repair_before + 7200))
        self.assertIn('Oren thanks you', self.texts(w))

    def test_a_lapsed_deal_is_remembered_until_the_work_is_done(self):
        w = self.offered()
        self.act(w, 'accept_deal')
        key, deal = self.deal(w)
        self.wait_until(w, deal['due_at'])
        self.assertEqual(w.s['oren_deals'][key]['status'], 'lapsed')
        self.assertIn('He will remember it', self.texts(w))
        # No new offers while the lapse stands, however hungry the household gets.
        self.wait_until(w, w.s['elapsed_time']['seconds'] + DAY)
        self.assertEqual(len(w.s['oren_deals']), 1)
        if w.s['needs']['founder']['hungry']:
            if w.s['stocks']['founder-home']['grain'] - 2 <= 0:
                w.s['stocks']['founder-home']['grain'] += 2; w.s['opening_stock']['grain'] += 2  # synthetic food
            self.act(w, 'feed_household')
        if w.s['needs']['founder']['worked_since_rest'] >= 14400 - 7200:
            self.act(w, 'rest')
        for _ in range(2):
            if w.s['needs']['founder']['hungry']:
                w.s['stocks']['founder-home']['grain'] += 1; w.s['opening_stock']['grain'] += 1
                self.act(w, 'feed_household')
            self.act(w, 'oren_work')
            while any(p['status'] == 'active' for p in w.s['projects'].values() if p['kind'] == 'labour'):
                self.act(w, 'wait_hour')
        self.assertEqual(w.s['oren_deals'][key]['status'], 'settled_late')
        self.assertIn('no longer holds the lapse against you', self.texts(w))

    def test_work_for_oren_advances_his_unfinished_repair(self):
        w = self.w3(company='sibling')
        self.until_shortfall(w)
        for _ in range(40):
            if w.s['oren_deals']:
                break
            self.act(w, 'wait_hour')
        self.act(w, 'inspect')
        self.act(w, 'accept_deal')
        if w.s['needs']['founder']['hungry']:
            self.act(w, 'feed_household')
        if w.s['needs']['founder']['worked_since_rest'] >= 14400 - 3600:
            self.act(w, 'rest')
        before = w.s['projects']['oren-repair']['worked']
        self.assertLess(before, 43200)
        self.act(w, 'oren_work')
        while any(p['status'] == 'active' for p in w.s['projects'].values() if p['kind'] == 'labour'):
            self.act(w, 'wait_hour')
        self.assertGreaterEqual(w.s['projects']['oren-repair']['worked'], before + 3600)

    def test_declining_changes_nothing(self):
        w = self.offered()
        before = dict(w.s['stocks']['founder-home']), dict(w.s['stocks']['oren-home'])
        self.act(w, 'decline_deal')
        self.assertEqual((w.s['stocks']['founder-home'], w.s['stocks']['oren-home']), before)
        self.rejected(w, 'oren_work')


if __name__ == '__main__':
    unittest.main()
