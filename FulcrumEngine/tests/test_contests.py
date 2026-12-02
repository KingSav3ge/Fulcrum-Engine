"""Contests and injuries (proposal profiles contest-1-*; needs C5.1, C5.2; decision U2). Figures are provisional data."""
import _engine_path  # noqa: F401
import copy
import json
import unittest

import contests
import people

DAY = 86400


def world(profile='contest-1-grounded'):
    cast = json.loads((contests.DATA / 'greywater_cast.json').read_text())
    if profile:
        cast['rules'] = {'contests': profile}
    return people.build(cast)


class ContestTests(unittest.TestCase):
    def test_data_has_the_four_options(self):
        self.assertEqual(set(contests.data()['profiles']),
                         {'contest-1-forgiving', 'contest-1-grounded', 'contest-1-harsh', 'contest-1-intent'})

    def test_off_unless_selected(self):
        w = world(None)
        self.assertIsNone(contests.profile(w))
        before = copy.deepcopy(w)
        contests.day(w)
        self.assertEqual(before, w)

    def test_a_fight_is_resolved_without_changing_the_world_and_replays(self):
        w = world()
        before = copy.deepcopy(w)
        one = contests.fight(w, 'oren', 'jory', 'r1', weapons=('knife', None), intents=('hurt', 'subdue'))
        self.assertEqual(before, w)
        self.assertEqual(one, contests.fight(w, 'oren', 'jory', 'r1', weapons=('knife', None), intents=('hurt', 'subdue')))
        self.assertIn(one['end'], ('yielded', 'down', 'killed', 'separated'))
        for b in one['blows']:
            self.assertTrue(500 <= b['odds'] <= 9500)

    def test_different_requests_draw_differently(self):
        w = world()
        ends = {tuple((b['hit'], b.get('severity')) for b in contests.fight(w, 'oren', 'jory', f'r{i}')['blows'])
                for i in range(20)}
        self.assertGreater(len(ends), 5)

    def test_hunger_illness_and_pain_lower_scores(self):
        w = world()
        p = copy.deepcopy(w['people']['oren'])
        base = contests.score(p, 'strike')
        p['yesterday'] = 'hungry'
        self.assertEqual(contests.score(p, 'strike'), base - contests.data()['condition']['hungry'])
        p['injuries'] = [{'pain': 40, 'heal_left_x100': 500}]
        self.assertLess(contests.score(p, 'strike'), base - contests.data()['condition']['hungry'])

    def test_apply_writes_wounds_records_and_deaths(self):
        w = world('contest-1-harsh')
        for i in range(200):
            rec = contests.fight(w, 'oren', 'jory', f'k{i}', weapons=('axe', None), intents=('kill', 'subdue'))
            if rec['killed']:
                break
        self.assertTrue(rec['killed'], 'no killing in 200 harsh axe fights')
        contests.apply_fight(w, rec, witnesses=people.living(w, 'mira-home'))
        dead = rec['killed'][0]
        self.assertFalse(w['people'][dead]['alive'])
        self.assertTrue(w['people'][dead]['injuries'])
        self.assertTrue(any(d.get('kind') == 'fought' for d in w['decisions']))
        self.assertEqual(w['contests'][-1]['end'], 'killed')

    def test_wounds_reach_a_crisis_then_heal(self):
        w = world('contest-1-harsh')
        rec = next(r for r in (contests.fight(w, 'oren', 'jory', f'c{i}', weapons=('knife', 'knife'),
                                              intents=('hurt', 'hurt')) for i in range(200))
                   if not r['killed'] and any(not x['crisis_done'] for x in r['injuries']['oren'] + r['injuries']['jory']))
        contests.apply_fight(w, rec)
        for _ in range(130):
            w['seconds'] += DAY
            contests.day(w)
        for pid in ('oren', 'jory'):
            for inj in w['people'][pid].get('injuries', []):
                self.assertTrue(inj['crisis_done'])
                if w['people'][pid]['alive']:
                    self.assertEqual(inj['heal_left_x100'], 0)

    def test_a_healer_never_raises_the_odds_of_dying(self):
        for prof in contests.data()['profiles'].values():
            for sev in ('serious', 'critical'):
                inj = {'id': 'x', 'severity': sev, 'weapon': 'knife'}
                self.assertLessEqual(contests.crisis(prof, inj, True, 'd')['death_odds'],
                                     contests.crisis(prof, inj, False, 'd')['death_odds'])

    def test_options_are_ordered_by_deadliness(self):
        w = world()
        deaths = {}
        for name, prof in contests.data()['profiles'].items():
            n = 0
            for i in range(300):
                rec = contests.fight(w, 'oren', 'jory', f'o{i}', weapons=('knife', None), intents=('hurt', 'subdue'), prof=prof)
                n += bool(rec['killed'])
                for inj in rec['injuries']['jory']:
                    if not inj['crisis_done'] and not rec['killed']:
                        n += contests.crisis(prof, inj, False, inj['digest'])['dies']
            deaths[name] = n
        self.assertLessEqual(deaths['contest-1-forgiving'], deaths['contest-1-grounded'])
        self.assertLessEqual(deaths['contest-1-grounded'], deaths['contest-1-harsh'])
        self.assertLessEqual(deaths['contest-1-intent'], deaths['contest-1-grounded'])

    def test_killing_takes_intent_under_the_intent_option(self):
        w = world('contest-1-intent')
        for i in range(300):
            self.assertFalse(contests.fight(w, 'oren', 'jory', f'i{i}', weapons=('axe', 'knife'),
                                            intents=('hurt', 'hurt'))['killed'])

    def test_wounded_work_less(self):
        w = world()
        p = w['people']['oren']
        self.assertEqual(contests.work_percent(w, p), 100)
        p['injuries'] = [{'severity': 'serious', 'heal_left_x100': 100, 'pain': 40}]
        self.assertEqual(contests.work_percent(w, p), 35)


if __name__ == '__main__':
    unittest.main()
