"""Free text, engine side (proposal profile freetext-1; need C6.3). Figures are provisional data."""
import _engine_path  # noqa: F401
import copy
import json
import unittest

import contests
import freetext
import people


def world(rules=None):
    cast = json.loads((contests.DATA / 'greywater_cast.json').read_text())
    cast['rules'] = {'freetext': 'freetext-1', 'contests': 'contest-1-grounded'} if rules is None else rules
    return people.build(cast)


PUNCH = '"You thieving rat!" I punch Jory in the mouth, sending his teeth flying across the room'


class ParseTests(unittest.TestCase):
    def test_speech_attempt_and_hope_are_split(self):
        w = world()
        i = freetext.parse(w, 'oren', PUNCH)
        self.assertEqual(i['speech'], [{'words': 'You thieving rat!', 'to': 'jory'}])
        self.assertEqual([(a['verb'], a['target'], a['instrument']) for a in i['actions']], [('strike', 'jory', None)])
        self.assertEqual(i['hopes'], ['sending his teeth flying across the room'])

    def test_weapons_intent_and_stealth(self):
        w = world()
        a = freetext.parse(w, 'oren', 'I creep up from behind and stab Jory with my knife to kill him')['actions'][0]
        self.assertEqual((a['verb'], a['instrument'], a['intent'], a['sneak']), ('strike', 'knife', 'kill', True))

    def test_several_clauses(self):
        w = world()
        i = freetext.parse(w, 'oren', 'I shove Jory, then I run away')
        self.assertEqual([a['verb'] for a in i['actions']], ['shove', 'flee'])


class ReviewTests(unittest.TestCase):
    def test_risky_needs_confirming_and_nothing_changes_without_it(self):
        w = world()
        before = copy.deepcopy(w)
        i = freetext.parse(w, 'oren', PUNCH)
        out = freetext.resolve(w, i, 'r1')
        self.assertEqual(out['status'], 'confirm')
        self.assertFalse(out['committed'])
        self.assertTrue(out['warnings'])
        before.setdefault('freetext', {}).setdefault('done', {})
        self.assertEqual(before, w)

    def test_absent_target_and_missing_weapon_are_rejected(self):
        w = world()
        w['people']['jory']['location'] = 'woods'
        i = freetext.parse(w, 'oren', 'I punch Jory')
        self.assertEqual(freetext.review(w, i)['status'], 'clarify')  # Jory is not here, so the name is not recognised
        i['actions'][0]['target'] = 'jory'
        i['actions'][0]['confidence'] = 90
        self.assertEqual(freetext.review(w, i)['actions'][0]['reason'], 'They are not here.')
        w['people']['jory']['location'] = w['people']['oren']['location']
        self.assertIn('no spear', freetext.review(w, freetext.parse(w, 'oren', 'I strike Jory with a spear'))['actions'][0]['reason'])

    def test_unclear_gets_one_question(self):
        w = world()
        out = freetext.review(w, freetext.parse(w, 'oren', 'I punch him'))
        self.assertEqual(out['status'], 'clarify')
        self.assertEqual(out['question'], 'Who do you want to strike?')


class ResolveTests(unittest.TestCase):
    def test_hopes_are_never_facts_and_speech_always_happens(self):
        w = world()
        out = freetext.resolve(w, freetext.parse(w, 'oren', PUNCH), 'r1', confirmed=True)
        self.assertTrue(out['committed'])
        self.assertEqual(out['said'][0]['words'], 'You thieving rat!')
        self.assertIn('jory', out['said'][0]['heard_by'])
        self.assertEqual(out['hopes'], [{'text': 'sending his teeth flying across the room', 'status': 'intended, not fact'}])
        facts = json.dumps(out['attempts'])
        self.assertNotIn('teeth', facts)

    def test_a_request_resolves_once_and_replays(self):
        w = world()
        twin = copy.deepcopy(w)
        i = freetext.parse(w, 'oren', 'I stab Jory with my knife')
        one = freetext.resolve(w, i, 'r2', confirmed=True)
        decisions = len(w['decisions'])
        self.assertIs(freetext.resolve(w, i, 'r2', confirmed=True), one)
        self.assertEqual(len(w['decisions']), decisions)
        self.assertEqual(freetext.resolve(twin, i, 'r2', confirmed=True), one)

    def test_a_punch_is_too_quick_to_stop_but_drawing_a_knife_is_not(self):
        w = world()
        punch = freetext.resolve(w, freetext.parse(w, 'oren', 'I punch Jory'), 'p', confirmed=True)
        self.assertFalse(any(f['fact'] == 'stepped_in' for f in punch['attempts'][0]['facts']))
        w = world()
        stab = freetext.resolve(w, freetext.parse(w, 'oren', 'I stab Jory with my knife'), 's', confirmed=True)
        self.assertTrue(any(f['fact'] == 'stepped_in' for f in stab['attempts'][0]['facts']))

    def test_distance_decides_who_can_step_in(self):
        w = world()
        i = freetext.parse(w, 'oren', 'I stab Jory with my knife')
        i['positions'] = {q: 30 for q in freetext.present(w, 'oren')}
        out = freetext.resolve(w, i, 'far', confirmed=True)
        self.assertFalse(any(f['fact'] == 'stepped_in' for f in out['attempts'][0]['facts']))

    def test_words_contests_and_belief(self):
        w = world()
        believed = None
        for n in range(40):
            out = freetext.resolve(w, freetext.parse(w, 'oren', f'I lie to Mira that the granary is empty ({n})'), f'd{n}')
            fact = out['attempts'][0]['facts'][0]['fact']
            self.assertIn(fact, ('believed', 'saw_through'))
            if fact == 'believed':
                believed = n
                break
        self.assertIsNotNone(believed)
        self.assertEqual(w['knowledge']['mira'][-1]['from'], 'oren')
        self.assertFalse(w['knowledge']['mira'][-1]['verified'])

    def test_unsimulated_verbs_are_recorded_without_effect(self):
        w = world()
        i = {'schema': 'fulcrum-interpretation-1', 'actor': 'oren', 'text': 'I build a wall', 'speech': [],
             'actions': [{'verb': 'build', 'target': None, 'confidence': 90}], 'hopes': []}
        stocks = copy.deepcopy(w['stocks'])
        out = freetext.resolve(w, i, 'b')
        self.assertEqual(out['attempts'][0]['status'], 'not_simulated')
        self.assertEqual(stocks, w['stocks'])

    def test_off_unless_selected(self):
        w = world({})
        with self.assertRaises(AssertionError):
            freetext.resolve(w, freetext.parse(w, 'oren', 'I punch Jory'), 'x', confirmed=True)


class ProvisionalChoiceTests(unittest.TestCase):
    """U2 and F1 to F4 are built with the recommended options, provisionally (2 Dec 2026)."""

    def setUp(self):
        self.saved = dict(freetext.data()['choices'])

    def tearDown(self):
        freetext.data()['choices'].update(self.saved)

    def test_free_text_alone_uses_the_provisional_contests_profile(self):
        w = world({'freetext': 'freetext-1'})
        self.assertEqual(contests.profile_name(w), contests.data()['provisional_profile'])
        self.assertTrue(freetext.enabled(w))
        out = freetext.resolve(w, freetext.parse(w, 'oren', 'I punch Jory'), 'p', confirmed=True)
        self.assertEqual(out['rules']['contests'], 'contest-1-grounded')
        self.assertIsNone(contests.profile(world({})))

    def test_f1_words_by_default_bands_or_odds_on_request(self):
        w = world()
        i = freetext.parse(w, 'oren', 'I punch Jory')
        self.assertNotIn('risk', freetext.review(w, i)['actions'][0])
        freetext.data()['choices']['F1_risk_shown'] = 'band'
        self.assertIn(freetext.review(w, i)['actions'][0]['risk'], ('unlikely', 'doubtful', 'even', 'likely', 'very likely'))
        freetext.data()['choices']['F1_risk_shown'] = 'odds'
        self.assertIsInstance(freetext.review(w, i)['actions'][0]['risk'], int)

    def test_f2_a_stopped_attempt_halts_the_rest_of_the_turn(self):
        for n in range(30):
            w = world()
            out = freetext.resolve(w, freetext.parse(w, 'oren', 'I stab Jory with my knife, then I threaten Mira'),
                                   f's{n}', confirmed=True)
            if out['attempts'][0]['status'] == 'stopped':
                self.assertEqual(out['attempts'][1]['status'], 'not_reached')
                break
        else:
            self.fail('never stopped')
        freetext.data()['choices']['F2_turn'] = 'one_action'
        w = world()
        out = freetext.resolve(w, freetext.parse(w, 'oren', 'I threaten Jory, then I persuade Mira'), 'o', confirmed=True)
        self.assertEqual(out['attempts'][1]['status'], 'not_this_turn')

    def test_f3_respond_once_by_default_or_fight_to_the_end(self):
        w = world()
        out = freetext.resolve(w, freetext.parse(w, 'oren', 'I punch Jory'), 'f', confirmed=True)
        self.assertTrue({'hit_back', 'backed_away'} & {f['fact'] for f in out['attempts'][0]['facts']})
        freetext.data()['choices']['F3_after_blow'] = 'fight_to_end'
        w = world()
        out = freetext.resolve(w, freetext.parse(w, 'oren', 'I punch Jory'), 'f', confirmed=True)
        self.assertIn('fought_on', {f['fact'] for f in out['attempts'][0]['facts']})
        freetext.data()['choices']['F3_after_blow'] = 'player_chooses'
        w = world()
        out = freetext.resolve(w, freetext.parse(w, 'oren', 'I punch Jory'), 'f', confirmed=True)
        self.assertTrue(any(f.get('fight_offered') for f in out['attempts'][0]['facts']))

    def test_f4_nobody_steps_in_when_switched_off(self):
        freetext.data()['choices']['F4_bystanders'] = 'nobody'
        w = world()
        out = freetext.resolve(w, freetext.parse(w, 'oren', 'I stab Jory with my knife'), 'n', confirmed=True)
        self.assertFalse(any(f['fact'] in ('stepped_in', 'shouted') for f in out['attempts'][0]['facts']))


if __name__ == '__main__':
    unittest.main()
