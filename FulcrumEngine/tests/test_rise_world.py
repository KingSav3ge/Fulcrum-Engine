"""rise-world-1 (PROVISIONAL, 2 December 2026): The Rise of... You on the living duchy."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import copy
import os
import tempfile
import unittest

import people
import region_trade
import rise_world as R

OPTIONS = {'founder_name': 'Aldith', 'company': 'sibling', 'city_people': 0, 'seed': 'test-rise'}


class RiseWorldTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = R.new_game(OPTIONS)

    def g(self):
        return copy.deepcopy(self.game)

    def test_start(self):
        g = self.g()
        rw = g['rw']
        self.assertIn(R.REACH_SID, rw['places'])
        reach = rw['places'][R.REACH_SID]['world']
        names = [p['name'] for p in reach['people'].values()]
        self.assertEqual(names.count('Elin'), 1)  # the authored steward, and no namesake
        self.assertEqual(reach['people']['elin']['job'], 'steward')
        self.assertTrue(60 <= len(reach['people']) <= 150)
        home = rw['places'][R.PLAYER_SID]['world']
        self.assertTrue(home['people']['founder']['player'])
        self.assertEqual(R.household(g)['projects'][0]['type'], 'hovel')
        self.assertLessEqual(R._km(rw['region'], rw['places'][R.PLAYER_SID]['site'], rw['places'][R.REACH_SID]['site']), 30)
        self.assertTrue(any(f['kind'] == 'grant' for f in R.what_happened(g, 0)))
        self.assertIsNotNone(R._road_hours(rw['region'], R.PLAYER_SID, R.REACH_SID))

    def test_waiting_moves_the_whole_duchy(self):
        g = self.g()
        r = R.command(g, 'w', 'wait', hours=30)
        self.assertTrue(r['committed'])
        self.assertEqual(g['rw']['region']['day'], 1)
        days = {rs['world']['seconds'] // 86400 for sid, rs in g['rw']['places'].items() if sid != R.PLAYER_SID}
        self.assertEqual(days, {1})
        self.assertEqual(g['rw']['places'][R.PLAYER_SID]['world']['seconds'], 30 * 3600)
        region_trade.validate(g['rw'])

    def test_visit_speak_and_return(self):
        g = self.g()
        self.assertTrue(R.command(g, 'g1', 'go', to=R.REACH_SID)['result']['moved'])
        here = {p['name'] for p in R.people(g)['here']}
        self.assertIn('Elin', here)
        r = R.command(g, 'a1', 'act', text='"Good day, Steward Elin."')
        self.assertTrue(r['committed'])
        self.assertTrue(any(f['kind'] == 'said' for f in R.what_happened(g, 0)))
        self.assertTrue(R.command(g, 'g2', 'go', to=R.PLAYER_SID)['result']['moved'])
        home = g['rw']['places'][R.PLAYER_SID]['world']
        self.assertNotIn('founder', home['away'])
        for rs in g['rw']['places'].values():
            people.validate(rs['world'])

    def test_a_request_is_played_once_and_a_failure_changes_nothing(self):
        g = self.g()
        first = R.command(g, 'w', 'wait', hours=2)
        again = R.command(g, 'w', 'wait', hours=2)
        self.assertEqual(first, again)
        self.assertEqual(g['rw']['places'][R.PLAYER_SID]['world']['seconds'], 2 * 3600)
        before = R._digest(g)
        bad = R.command(g, 'x', 'act', text='', interpretation={'actions': [{'verb': 'no-such-verb'}]})
        self.assertFalse(bad['committed'])
        self.assertEqual(R._digest(g), before)
        self.assertEqual(len(g['log']), 1)

    def test_replay_and_save(self):
        g = self.g()
        R.command(g, 'w1', 'wait', hours=26)
        R.command(g, 'r1', 'routine', follow=True)
        R.command(g, 'w2', 'wait', hours=5)
        again = R.replay(OPTIONS, g['log'])
        self.assertEqual(R._digest(again), R._digest(g))
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'save.json.gz')
            R.save(g, path)
            back = R.load(path)
        self.assertEqual(R._digest(back), R._digest(g))
        self.assertTrue(R.command(back, 'w3', 'wait', hours=1)['committed'])

    def test_a_save_keeps_one_shared_region(self):
        """Every place shares the game's region map; a save writes it once and loading shares it again, so a
        loaded game plays on exactly as the unsaved one (fix of 3 December 2026). Older saves, which wrote a copy
        per place, load to the same game."""
        g = self.g()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'save.json.gz')
            R.save(g, path)
            self.assertTrue(all(rs['region'] is g['rw']['region'] for rs in g['rw']['places'].values()))
            raw = R.gzip.open(path, 'rt', encoding='utf-8').read()
            self.assertEqual(raw.count('"cell_m2"'), 1)
            back = R.load(path)
            old = os.path.join(d, 'old.json.gz')
            with R.gzip.open(old, 'wt', encoding='utf-8') as f:
                R.json.dump(g, f)  # the format before the fix: the region once per place
            older = R.load(old)
        for loaded in (back, older):
            self.assertTrue(all(rs['region'] is loaded['rw']['region'] for rs in loaded['rw']['places'].values()))
        a = R.command(g, 'w1', 'wait', hours=30)
        b = R.command(back, 'w1', 'wait', hours=30)
        c = R.command(older, 'w1', 'wait', hours=30)
        self.assertEqual(a['digest'], b['digest'])
        self.assertEqual(a['digest'], c['digest'])

    def test_asking_greywater_for_help(self):
        g = self.g()
        self.assertFalse(R.command(g, 'k0', 'ask_help')['result']['asked'])  # ask in person
        R.command(g, 'g1', 'go', to=R.REACH_SID)
        r = R.command(g, 'k1', 'ask_help')
        self.assertTrue(r['committed'])
        self.assertTrue(r['result']['asked'])
        self.assertTrue(any('council of' in f['text'] for f in R.what_happened(g, 0)))
        self.assertFalse(R.command(g, 'k2', 'ask_help')['result']['asked'])  # not again so soon

    def test_views(self):
        g = self.g()
        m = R.map_view(g)
        self.assertTrue(any(s['id'] == R.REACH_SID for s in m['settlements']))
        self.assertIn('goods', R.market(g))
        self.assertIn('treasury', R.council(g))


if __name__ == '__main__':
    unittest.main()
