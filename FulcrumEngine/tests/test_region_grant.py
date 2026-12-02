"""The player's grant within the region's cap (R5 preparation, provisional)."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import copy
import unittest

import region
import region_grant as G
import region_support as S


class GrantTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = region.generate('grant-test', 'hundred', kind='vale')

    def test_best_free_site_is_offered_and_recorded(self):
        r = copy.deepcopy(self.r)
        out = G.grant(r, [])
        self.assertTrue(out['granted'])
        self.assertEqual(out['people'], S.spec()['sites']['founded_people'])
        self.assertTrue(G.lawful(r, [], out['cell'])[0])
        self.assertEqual(r['records'][-1]['kind'], 'grant made')

    def test_a_place_too_close_is_refused_with_the_reason(self):
        r = copy.deepcopy(self.r)
        first = G.grant(r, [])['cell']
        town = [{'cell': first, 'people': 600}]
        n = r['side_cells']
        near = first + 1 if (first + 1) % n else first - 1
        out = G.grant(r, town, near)
        self.assertFalse(out['granted'])
        self.assertIn('too close', out['reason'])
        self.assertEqual(r['records'][-1]['kind'], 'grant refused')

    def test_the_cap_refuses_every_grant_once_full(self):
        r = copy.deepcopy(self.r)
        placed = []
        while True:
            out = G.grant(r, placed)
            if not out['granted']:
                break
            placed.append({'cell': out['cell'], 'people': out['people']})
        self.assertGreaterEqual(len(placed), 1)
        self.assertEqual(G.room(r, placed), 0)
        self.assertIn('cap', out['reason'])

    def test_start_spacing_rule_keeps_ten_km(self):
        r = copy.deepcopy(self.r)
        a = G.grant(r, [], rule='start_spacing')['cell']
        n = r['side_cells']
        b = G.grant(r, [{'cell': a, 'people': 30}], rule='start_spacing')
        if b['granted']:
            d2 = (a % n - b['cell'] % n) ** 2 + (a // n - b['cell'] // n) ** 2
            self.assertGreaterEqual(d2, 100)


if __name__ == '__main__':
    unittest.main()
