"""User-adopted rise-needs-1: hunger, fatigue, steward relief and upkeep obligation.

See engine/NEEDS_AND_RELIEF_RULES.md. Fictional, uncalibrated rules.
"""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import unittest
from core_world import CoreWorld
from irgs_reference import InvalidEvent
from settlement_setup import initialize, preview, NEEDS_PROFILE
from settlement_runtime import execute


def choices(**overrides):
    c = dict(template_id='R00', founder_name='Ari', household_name='Ari household',
             settlement_name='Willow Camp', region_name='Greywater Reach', date_label='Spring, Year 1',
             company='solo', permission='held', supplies='basic')
    c.update(overrides)
    return c


class _NeedsHelpers:
    def world(self, **overrides):
        c = choices(**overrides)
        return initialize(c, preview(c)['review_digest'], 'needs-fixture')

    def act(self, w, action):
        return execute(w, f'action-{w.s["clock"] + 1}', 'founder', action, 'explicit-fixture-request')

    def rejected(self, w, action):
        before = w.save()
        with self.assertRaises(InvalidEvent):
            self.act(w, action)
        self.assertEqual(w.save(), before, 'a rejected attempt commits nothing')

    def last_text(self, w):
        records = w.s['settlement_receipts']['founder']
        return [r['text'] for k, r in records.items() if not k.endswith(':inspection')][-1]

    def until_shortfall(self, w, household='founder-home'):
        seen = {k for k, a in w.s['provision']['assessments'].items() if a['deficit'] > 0}
        for _ in range(200):
            self.act(w, 'wait_hour')
            fresh = {k for k, a in w.s['provision']['assessments'].items()
                     if a['deficit'] > 0 and a['household'] == household} - seen
            if fresh:
                return
        self.fail('no shortfall occurred')


class NeedsReliefTests(_NeedsHelpers, unittest.TestCase):
    def test_without_profile_behaviour_and_review_are_unchanged(self):
        c = choices()
        review = preview(c)
        self.assertNotIn('needs_setup', review)
        w = self.world()
        self.assertNotIn('needs', w.s)
        self.assertNotIn('steward-store', w.s['stocks'])
        for action in ('feed_household', 'rest', 'request_relief'):
            self.rejected(w, action)
        with self.assertRaises(ValueError):
            preview(choices(needs_profile='rise-needs-0'))

    def test_profile_is_reviewed_and_relief_store_is_conserved_existing_stock(self):
        review = preview(choices(needs_profile=NEEDS_PROFILE))
        self.assertEqual(review['needs_setup']['id'], NEEDS_PROFILE)
        self.assertNotEqual(review['review_digest'], preview(choices())['review_digest'])
        w = self.world(needs_profile=NEEDS_PROFILE)
        self.assertEqual(w.s['stocks']['steward-store'], {'grain': 8})
        self.assertEqual(w.s['opening_stock']['grain'], 12 + 4 + 8)
        self.assertEqual(set(w.s['needs']), {'founder', 'oren'})

    def test_hunger_blocks_work_relief_is_lent_once_and_feeding_restores(self):
        w = self.world(needs_profile=NEEDS_PROFILE)
        self.act(w, 'request_relief')  # Elin's recorded refusal: there is no shortfall yet
        self.assertIn('only after a recorded provision shortfall', self.last_text(w))
        self.assertEqual(w.s['stocks']['steward-store']['grain'], 8)
        self.until_shortfall(w)
        self.assertTrue(w.s['needs']['founder']['hungry'])
        self.assertEqual(w.s['stocks']['founder-home']['grain'], 2, 'seed grain is protected')
        self.rejected(w, 'feed_household')  # only seed grain remains
        self.act(w, 'request_relief')
        self.assertEqual(w.s['stocks']['founder-home']['grain'], 4)
        self.assertEqual(w.s['stocks']['steward-store']['grain'], 6)
        [obligation] = w.s['relief_obligations'].values()
        self.assertEqual((obligation['owed_seconds'], obligation['status']), (3600, 'open'))
        self.act(w, 'request_relief')
        self.assertIn('already given relief', self.last_text(w))
        self.assertEqual(w.s['stocks']['steward-store']['grain'], 6)
        self.act(w, 'walk_clearing'); self.act(w, 'found')
        self.rejected(w, 'build')  # hungry people cannot start work
        self.act(w, 'feed_household')
        self.assertFalse(w.s['needs']['founder']['hungry'])
        self.assertEqual(w.s['stocks']['founder-home']['grain'], 3)
        w2 = CoreWorld.load(w.save())
        self.assertEqual(w2.s, w.s, 'needs and obligations persist across save and load')

    def test_upkeep_discharges_obligation_and_fatigue_holds_work_until_rest(self):
        w = self.world(needs_profile=NEEDS_PROFILE, company='sibling')
        self.act(w, 'walk_clearing'); self.act(w, 'found'); self.act(w, 'build')
        while w.s['projects']['shelter']['status'] == 'active':
            self.act(w, 'wait_hour')  # returns early at Oren's repair boundary
        self.assertEqual(w.s['projects']['shelter']['status'], 'complete')
        self.assertEqual(w.s['needs']['founder']['worked_since_rest'], 3600)

        def relief_and_feed():
            self.until_shortfall(w)
            self.act(w, 'walk_commons'); self.act(w, 'request_relief'); self.act(w, 'walk_clearing')
            self.act(w, 'feed_household')
            self.assertFalse(w.s['needs']['founder']['hungry'] or w.s['needs']['rowan']['hungry'])

        relief_and_feed()
        first = next(k for k, o in w.s['relief_obligations'].items() if o['status'] == 'open')
        self.assertEqual(w.s['relief_obligations'][first]['owed_seconds'], 7200, '4 portions owe 2 hours')
        for _ in range(2):
            self.act(w, 'path_upkeep')
            while any(p['status'] == 'active' for p in w.s['projects'].values() if p['kind'] == 'upkeep'):
                self.act(w, 'wait_hour')
        self.assertEqual(w.s['relief_obligations'][first]['status'], 'discharged')
        self.assertEqual(w.s['needs']['founder']['worked_since_rest'], 3 * 3600)
        self.rejected(w, 'path_upkeep')  # nothing is owed

        relief_and_feed()
        self.act(w, 'path_upkeep')
        while any(p['status'] == 'active' for p in w.s['projects'].values() if p['kind'] == 'upkeep'):
            self.act(w, 'wait_hour')
        held = [p for p in w.s['projects'].values() if p['kind'] == 'upkeep' and p['status'] == 'held']
        self.assertEqual(len(held), 0, 'a full hour completes exactly at the 4-hour limit')
        self.assertEqual(w.s['needs']['founder']['worked_since_rest'], 14400)
        self.rejected(w, 'path_upkeep')  # tired
        self.act(w, 'rest')
        self.assertIn('rest for 2 hours in your shelter', self.last_text(w))
        self.assertEqual(w.s['needs']['founder']['worked_since_rest'], 0)
        if w.s['needs']['founder']['hungry']:
            self.act(w, 'feed_household')
        self.act(w, 'path_upkeep')
        while any(p['status'] == 'active' for p in w.s['projects'].values() if p['kind'] == 'upkeep'):
            self.act(w, 'wait_hour')
        self.assertFalse(any(o['status'] == 'open' for o in w.s['relief_obligations'].values()))

    def test_no_relief_decision_when_elin_is_player_controlled(self):
        w = self.world(needs_profile=NEEDS_PROFILE)
        self.until_shortfall(w)
        w.s['player_actor_ids'].append('elin')  # synthetic changed-control fixture
        w = CoreWorld.load(w.save())
        self.rejected(w, 'request_relief')
        self.assertEqual(w.s['stocks']['steward-store']['grain'], 8)
        self.assertEqual(w.s['relief_obligations'], {})

    def test_fatigue_holds_a_project_mid_hour_and_rest_lets_it_resume(self):
        w = self.world(needs_profile=NEEDS_PROFILE)
        w.s['needs']['founder']['worked_since_rest'] = 14400 - 600  # direct fixture state
        self.act(w, 'walk_clearing'); self.act(w, 'found'); self.act(w, 'build')
        self.act(w, 'wait_hour')
        shelter = w.s['projects']['shelter']
        self.assertEqual((shelter['status'], shelter['worked']), ('held', 600))
        self.act(w, 'pause')
        self.rejected(w, 'resume')
        self.act(w, 'rest')
        self.assertIn('rest for 4 hours without shelter', self.last_text(w))
        self.act(w, 'resume')
        self.assertEqual(w.s['projects']['shelter']['status'], 'active')


if __name__ == '__main__':
    unittest.main()


class StewardAndFordTests(_NeedsHelpers, unittest.TestCase):
    """rise-needs-2: steward inspection (A4-G06) and ford crossing (A4-G07)."""
    PROFILE = 'rise-needs-2'

    def owe_upkeep(self, **overrides):
        w = self.world(needs_profile=self.PROFILE, **overrides)
        self.until_shortfall(w)
        self.act(w, 'request_relief')
        [key] = w.s['relief_obligations']
        return w, key

    def debt(self, w, key):
        return w.s['relief_obligations'][key]  # Core replaces state on each commit; always re-read

    def test_original_profile_has_neither_rule(self):
        w = self.world(needs_profile=NEEDS_PROFILE)
        self.assertNotIn('steward_inspection', w.s)
        self.assertNotIn('ford_seconds', w.s['needs_rules'])
        self.rejected(w, 'ford_timber')

    def test_overdue_upkeep_suspends_dwelling_then_upkeep_restores_it(self):
        w, key = self.owe_upkeep()
        self.act(w, 'walk_clearing'); self.act(w, 'found'); self.act(w, 'feed_household')
        grant = lambda: w.s['grants']['founding']
        for _ in range(120):
            if grant().get('suspended_rights'):
                break
            if w.s['needs']['founder']['hungry'] and w.s['stocks']['founder-home']['grain'] > 2:
                self.act(w, 'feed_household')
            self.act(w, 'wait_hour')
        self.assertEqual(grant()['suspended_rights'], ['temporary_dwelling'])
        self.assertGreater(w.s['elapsed_time']['seconds'] - self.debt(w, key)['created_at'], 172800)
        self.assertIn('suspends your temporary-dwelling right', ' '.join(r['text'] for r in w.s['settlement_receipts']['founder'].values()))
        # Synthetic fixture: overdue debt leaves the household without grain (a gap in the
        # adopted rules, reported separately). Add conserved grain so upkeep can be tested.
        w.s['stocks']['founder-home']['grain'] += 3; w.s['opening_stock']['grain'] += 3
        if w.s['stock_accounts']['founder-home']['site'] != w.s['actors']['founder']['current']['location']:
            self.act(w, 'walk_clearing')
        self.act(w, 'feed_household')
        self.rejected(w, 'build')  # suspended right
        self.act(w, 'path_upkeep')
        while any(p['status'] == 'active' for p in w.s['projects'].values() if p['kind'] == 'upkeep'):
            self.act(w, 'wait_hour')
        self.assertEqual(self.debt(w, key)['status'], 'discharged')
        self.assertEqual(grant()['suspended_rights'], [])
        self.assertTrue(any('restores your temporary-dwelling right' in r['text'] for r in w.s['settlement_receipts']['founder'].values()))

    def test_fed_and_rested_crossing_delivers_and_credits_upkeep(self):
        w, key = self.owe_upkeep()
        self.act(w, 'walk_clearing'); self.act(w, 'found'); self.act(w, 'feed_household')
        before = w.s['stocks']['founder-home']['timber']
        self.act(w, 'ford_timber')
        self.assertEqual(w.s['stocks']['founder-home']['timber'], before - 1)
        self.assertEqual(w.s['stocks']['steward-store'].get('timber'), 1)
        self.assertEqual(self.debt(w, key)['status'], 'discharged')  # 2 grain owed 1 hour
        self.assertEqual(w.s['actors']['founder']['current']['location'], 'commons')
        w2 = CoreWorld.load(w.save()); self.assertEqual(w2.s, w.s)

    def test_hungry_crossing_loses_the_bundle_and_soaks_the_founder(self):
        w, key = self.owe_upkeep()
        self.act(w, 'walk_clearing'); self.act(w, 'found')
        self.assertTrue(w.s['needs']['founder']['hungry'])
        before = w.s['stocks']['founder-home']['timber']
        self.act(w, 'ford_timber')
        self.assertEqual(w.s['stocks']['founder-home']['timber'], before - 1)
        self.assertNotIn('timber', w.s['stocks']['steward-store'])
        self.assertEqual(self.debt(w, key)['status'], 'open')
        self.assertTrue(any(f['purpose'] == 'swept away at the ford' for f in w.s['material_flows'].values()))
        self.act(w, 'walk_clearing'); self.act(w, 'feed_household')
        self.rejected(w, 'build')  # still soaked
        self.act(w, 'wait_hour')
        self.act(w, 'build')
        self.assertEqual(w.s['projects']['shelter']['status'], 'active')
