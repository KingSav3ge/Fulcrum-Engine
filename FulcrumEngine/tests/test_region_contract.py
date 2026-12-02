"""The empty-region contract (empty-region-1, proposed): initialization, rejections, unknowns, replay, restore."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import copy
import json
import unittest

import region
import region_contract as C

REQ = {'contract': 'empty-region-1', 'seed': 'contract-test', 'size': 'dale', 'kind': 'vale'}


class ContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.made = C.initialize(dict(REQ))

    def test_same_request_same_state_so_retry_cannot_duplicate(self):
        again = C.initialize(dict(REQ))
        self.assertEqual(self.made['status'], 'initialized')
        self.assertEqual(again['digest'], self.made['digest'])
        self.assertEqual(again['region'], self.made['region'])
        self.assertNotEqual(C.initialize({**REQ, 'seed': 'other'})['digest'], self.made['digest'])

    def test_bad_requests_are_rejected_with_a_code(self):
        cases = {'unknown_contract': {**REQ, 'contract': 'empty-region-0'}, 'unknown_field': {**REQ, 'people': 5},
                 'bad_seed': {**REQ, 'seed': ''}, 'unknown_size': {**REQ, 'size': 'county'},
                 'unknown_kind': {**REQ, 'kind': 'desert'}, 'unknown_profile': {**REQ, 'profile': 'region-9'}}
        for code, req in cases.items():
            out = C.initialize(req)
            self.assertEqual((out['status'], out['code']), ('rejected', code), code)
            self.assertNotIn('region', out)
        self.assertEqual(C.initialize({**REQ, 'seed': 7})['code'], 'bad_seed')

    def test_initial_state_is_empty_and_the_land_is_one_partition(self):
        r = self.made['region']
        self.assertEqual((r['day'], r['settlements']), (0, []))
        v = C.describe(r)
        self.assertTrue(v['land']['partition_holds'])
        for c in r['cells']:
            self.assertEqual(sum(c['cover'].values()), r['cell_m2'])

    def test_unknowns_are_null_not_zero_and_absent_is_a_true_zero(self):
        v = C.describe(self.made['region'])
        for k, dep in v['deposits'].items():
            self.assertIsNone(dep['accessible_stock_g'])
            self.assertEqual(dep['accessible_stock_basis'], 'unknown')
            self.assertEqual(dep['occurrence_basis'], 'absent' if dep['occurrence_g'] == 0 else 'model_provisional')
        for k, a in v['wildlife'].items():
            self.assertEqual(a['capacity_basis'], 'model_provisional')  # authored limit, not evidence
            self.assertEqual(a['capacity_research_gap'], 'R1-061')
            self.assertEqual(a['count_basis'], 'state')
        gaps = {u['research_gap'] for u in v['unknowns']}
        self.assertTrue({'R1-059', 'R1-064', 'R1-065'} <= gaps)

    def test_eligibility_is_not_growth(self):
        r = copy.deepcopy(self.made['region'])
        v = C.describe(r)
        self.assertNotIn(0, v['seasons']['wild_food_eligible_months'])  # nothing offered in January
        self.assertEqual(v['seasons']['wild_food_offered_g_this_month'], 0)
        region.advance(r, 250)
        self.assertGreater(C.describe(r)['seasons']['wild_food_offered_g_this_month'], 0)

    def test_restore_then_advance_matches_the_original(self):
        r = copy.deepcopy(self.made['region'])
        region.advance(r, 40)
        saved = json.dumps(r)
        back = C.restore(saved, expected_digest=C.digest(r))
        self.assertEqual(back['status'], 'initialized')
        region.advance(r, 60)
        region.advance(back['region'], 60)
        self.assertEqual(C.digest(back['region']), C.digest(r))

    def test_corrupt_saves_are_rejected(self):
        r = copy.deepcopy(self.made['region'])
        self.assertEqual(C.restore('{not json')['code'], 'corrupt_state')
        self.assertEqual(C.restore(json.dumps(r), expected_digest='0' * 64)['code'], 'corrupt_state')
        r['cells'][0]['cover']['woodland'] += 1
        self.assertEqual(C.restore(r)['code'], 'corrupt_state')
        r = copy.deepcopy(self.made['region'])
        r['cells'][0]['timber_g'] = -5
        self.assertEqual(C.restore(r)['code'], 'corrupt_state')
        r = copy.deepcopy(self.made['region'])
        del r['weather']
        self.assertEqual(C.restore(r)['code'], 'corrupt_state')


if __name__ == '__main__':
    unittest.main()
