"""region-settle-3: newcomers get help first (user, 2 December 2026). A household that has just moved in is not
counted toward moving on again for its first grace days; region-settle-2 keeps its old meaning."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import copy
import unittest

import materials
import people
import region
import region_migration as M
import region_settlement as RS
import settlement_gen


class NewcomersTest(unittest.TestCase):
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

    def _moved_in(self, rw):
        """Move a household from a to b, empty its larder, and make it hungry long enough to move again."""
        ws, wd = rw['places']['a']['world'], rw['places']['b']['world']
        tied = M._tied(ws)
        hid = next(h for h in sorted(ws['households']) if people.living(ws, h) and not tied & set(people.living(ws, h)))
        M._move_household(rw, 'a', 'b', hid, 'test')
        new = max(wd['households'], key=lambda h: wd['households'][h].get('founded_at', -1))
        for m in list(materials.foods(wd['stocks'][new])):
            people._consume(wd, new, m, wd['stocks'][new][m])
        rw['migration']['short_run']['b'] = {new: M.spec(rw)['hungry']['short_days'] - 1}
        rw['migration']['feeds']['a'] = 10 ** 6
        return wd, new

    def test_the_default_profile_has_the_grace(self):
        self.assertEqual(self.rw['places']['a']['profile'], 'region-settle-3')
        self.assertEqual(M.spec(self.rw)['newcomers']['grace_days'], 90)

    def test_a_newcomer_does_not_move_on_within_the_grace(self):
        rw = copy.deepcopy(self.rw)
        wd, new = self._moved_in(rw)
        self.assertEqual(rw['migration']['arrived']['b'][new], rw['region']['day'])
        M.advance(rw)
        self.assertTrue(people.living(wd, new))
        self.assertNotIn(new, rw['migration']['short_run']['b'])  # those days count as fed

    def test_after_the_grace_the_usual_rule_applies(self):
        rw = copy.deepcopy(self.rw)
        wd, new = self._moved_in(rw)
        rw['migration']['arrived']['b'][new] -= M.spec(rw)['newcomers']['grace_days']
        M.advance(rw)
        self.assertEqual(people.living(wd, new), [])

    def test_region_settle_2_keeps_its_meaning(self):
        rw = copy.deepcopy(self.rw)
        for rs in rw['places'].values():
            rs['profile'] = 'region-settle-2'
        wd, new = self._moved_in(rw)
        self.assertNotIn('arrived', rw['migration'])
        M.advance(rw)
        self.assertEqual(people.living(wd, new), [])  # under the old rule it moves straight on


if __name__ == '__main__':
    unittest.main()
