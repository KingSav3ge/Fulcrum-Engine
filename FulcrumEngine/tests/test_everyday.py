"""Everyday verbs for free text (freetext-2 in rise-world-2, PROVISIONAL, 3 December 2026)."""
import _engine_path  # noqa: F401
import copy
import unittest

import everyday
import freetext
import region_trade
import rise_world as R

OPTIONS = {'founder_name': 'Aldith', 'company': 'family', 'city_people': 0, 'seed': 'test-everyday'}


def morning(g, hour=7):
    """Wait until the given hour of the current or next day."""
    now = R.household(g)['hour']
    R.command(g, f'to-{hour}-{len(g["log"])}', 'wait', hours=(hour - now) % 24 or 24)


class EverydayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = R.new_game(OPTIONS)

    def g(self):
        return copy.deepcopy(self.game)

    def act(self, g, text, rid=None):
        return R.command(g, rid or f'act-{len(g["log"])}-{text}', 'act', text=text)

    def home(self, g):
        return g['rw']['places'][R.PLAYER_SID]['world']

    # -------------------------------------------------- never a silent no-op

    def test_profile_and_rules(self):
        g = self.g()
        self.assertEqual(g['profile'], 'rise-world-2')
        self.assertEqual(self.home(g)['rules']['freetext'], 'freetext-2')
        self.assertTrue(everyday.enabled(self.home(g)))

    def test_unrecognised_asks_and_changes_nothing(self):
        g = self.g()
        before = (self.home(g)['seconds'], R._digest(g))
        for text in ('I juggle three apples', '', 'I gather'):
            r = self.act(g, text)
            self.assertFalse(r['committed'], text)
            self.assertEqual(r['result']['status'], 'clarify', text)
            self.assertTrue(r['result']['question'], text)
        self.assertEqual((self.home(g)['seconds'], R._digest(g)), before)

    def test_unknown_clause_beside_a_known_one_is_asked_about(self):
        g = self.g()
        morning(g)
        r = self.act(g, 'I gather firewood and juggle')
        # 'juggle' follows 'and' but is not a verb phrase, so the clause is one gathering action
        self.assertTrue(r['committed'])
        r = self.act(g, 'I gather firewood. I juggle.')
        self.assertFalse(r['committed'])
        self.assertIn('juggle', r['result']['question'])

    def test_work_at_night_asks_first(self):
        g = self.g()  # the game starts at midnight
        r = self.act(g, 'I gather firewood')
        self.assertFalse(r['committed'])
        self.assertIn('dark', r['result']['question'])

    def test_verbs_the_world_cannot_play_say_so(self):
        g = self.g()
        morning(g)
        interp = {'schema': 'fulcrum-interpretation-1', 'actor': 'founder', 'text': 'I give Hale a cow',
                  'speech': [], 'hopes': [], 'actions': [{'verb': 'give', 'target': 'company1', 'confidence': 90}]}
        r = R.command(g, 'give', 'act', text=interp['text'], interpretation=interp)
        self.assertFalse(r['committed'])
        self.assertIn('cannot play', r['result']['reason'])

    # -------------------------------------------------- gather, water, rest

    def test_gather_firewood_takes_time_and_brings_brush_home(self):
        g = self.g()
        morning(g)
        w = self.home(g)
        brush0, t0 = w['stocks']['founder-home'].get('brush', 0), w['seconds']
        r = self.act(g, 'I gather firewood at the edge of the woods')
        self.assertTrue(r['committed'])
        a = r['result']['attempts'][0]
        self.assertEqual((a['verb'], a['what'], a['status']), ('gather', 'brush', 'done'))
        f = a['facts'][0]
        self.assertEqual(f['hours'], 1)  # E1 (user, 3 December 2026): one hour at a time
        self.assertGreater(f['grams'], 0)
        self.assertEqual(w['seconds'] - t0, f['hours'] * 3600)
        # cooking burnt some brush at the 7 o'clock meal? no: the meal was before; the gain is all there
        self.assertGreaterEqual(w['stocks']['founder-home']['brush'], brush0 + f['grams'] - 10000)
        self.assertTrue(any('gathered' in k['text'] for k in R.what_happened(g, 0) if k['kind'] == 'attempt'))

    def test_hours_and_until(self):
        g = self.g()
        morning(g, 8)
        r = self.act(g, 'I chop timber for 2 hours')
        self.assertEqual(r['result']['attempts'][0]['facts'][0]['hours'], 2)
        r = self.act(g, 'I dig earth until noon')
        self.assertEqual(R.household(g)['hour'], 12)
        r = self.act(g, 'I rest until evening')
        self.assertEqual(R.household(g)['hour'], 18)

    def test_tools_are_needed(self):
        g = self.g()
        morning(g)
        r = self.act(g, 'I cut wattle')
        self.assertFalse(r['committed'])
        self.assertIn('billhook', r['result']['reason'])

    def test_fetch_water_stores_water_and_cooking_uses_it(self):
        g = self.g()
        morning(g)
        w = self.home(g)
        t0, before = w['seconds'], w['stocks']['founder-home'].get('water', 0)
        r = self.act(g, 'I fetch water from the stream for 2 hours')
        f = r['result']['attempts'][0]['facts'][0]
        self.assertEqual((f['fact'], f['stored'], f['hours']), ('fetched_water', 80000, 2))  # 2 trips of 20 l an hour
        self.assertEqual(w['seconds'] - t0, 2 * 3600)
        stored = w['stocks']['founder-home']['water']
        self.assertGreaterEqual(stored, before + 80000 - 5000)
        self.act(g, 'I cook supper')
        self.assertLess(w['stocks']['founder-home']['water'], stored)  # the pot took stored water

    def test_households_fetch_water_when_low(self):
        g = self.g()
        R.command(g, 'two-days', 'wait', days=2)
        reach = g['rw']['places'][R.REACH_SID]['world']
        self.assertTrue(any(d.get('kind') == 'fetched_water' for d in reach['decisions']))
        self.assertTrue(any(reach['stocks'][h].get('water', 0) > 0 for h in reach['households']))

    def test_without_water_1_nothing_is_stored(self):
        import cooking
        g = self.g()
        morning(g)
        w = self.home(g)
        del w['rules']['water']
        self.assertIsNone(cooking.water_rule(w))
        r = self.act(g, 'I fetch water')
        self.assertEqual(r['result']['attempts'][0]['facts'][0]['stored'], 0)

    def test_rest_until_morning_crosses_the_night(self):
        g = self.g()
        morning(g, 21)
        r = self.act(g, 'I rest until morning')
        self.assertTrue(r['committed'])
        self.assertEqual(R.household(g)['hour'], 6)

    # -------------------------------------------------- building and the fields

    def test_work_on_the_hovel(self):
        g = self.g()
        morning(g)
        r = self.act(g, 'I work on the hovel')
        a = r['result']['attempts'][0]
        self.assertEqual(a['verb'], 'build')
        f = a['facts'][0]
        self.assertEqual(f['type'], 'hovel')
        if a['status'] == 'stopped':  # the founder's household starts without a billhook for the wattle
            self.assertIn('wattle', f['stopped_because'])
        self.assertEqual(self.act(g, 'I work on the house for 1 hour')['result']['attempts'][0]['verb'], 'build')
        r = self.act(g, 'I build a church')
        self.assertFalse(r['committed'])
        self.assertIn('not building', r['result']['reason'])

    def test_field_work(self):
        g = self.g()
        morning(g)
        r = self.act(g, 'I harvest the barley')
        self.assertFalse(r['committed'])
        self.assertIn('ripe', r['result']['reason'])
        r = self.act(g, 'I tend the field for 2 hours')
        self.assertEqual(r['result']['attempts'][0]['status'], 'done')
        w = self.home(g)
        field = next(f for f in w['fields'].values() if f['household'] == 'founder-home')
        self.assertGreater(field['tended'], 0)
        # make the field ripe: the harvest then brings in grain
        field['state'] = 'ripe'
        field['harvest_worked'] = field['harvest_needed'] - 2 * 3600  # all but the last two hours
        barley0 = w['stocks']['founder-home']['barley']
        r = self.act(g, 'I harvest the barley until it is done')
        a = r['result']['attempts'][0]
        self.assertEqual(a['status'], 'finished')
        self.assertEqual(field['state'], 'empty')
        self.assertGreater(w['stocks']['founder-home']['barley'], barley0 - 20000)
        morning(g)
        r = self.act(g, 'I sow the field until it is done')
        self.assertIn(r['result']['attempts'][0]['status'], ('finished', 'done'))

    # -------------------------------------------------- meals

    def test_cook_and_eat(self):
        g = self.g()
        morning(g, 9)
        r = self.act(g, 'I cook supper')
        f = r['result']['attempts'][0]['facts'][0]
        self.assertEqual(f['cooked_by'], 'founder')
        self.assertEqual(R.household(g)['hour'], 19)  # the 18 o'clock meal has been eaten
        r = self.act(g, 'I eat')
        self.assertEqual(r['result']['attempts'][0]['facts'][0]['fact'], 'meal')
        self.assertEqual(R.household(g)['hour'], 8)

    # -------------------------------------------------- the carrier

    def test_buy_and_sell_with_the_carrier(self):
        g = self.g()
        morning(g, 8)
        r = self.act(g, 'I buy 20 kg of barley')
        self.assertFalse(r['committed'])
        self.assertIn('carrier', r['result']['reason'])
        self.act(g, 'I chop timber for 4 hours')
        w = self.home(g)
        day = w['seconds'] // 86400
        R.command(g, 'to-visit', 'wait', hours=(6 - day % 7) * 24 + (10 - R.household(g)['hour']))
        self.assertTrue(R.carrier_context(g)['here'])
        money0 = w['stocks']['founder-home']['money']
        hub = R._hub_of(g, R.PLAYER_SID)
        r = self.act(g, 'I buy 20 kg of barley and buy a billhook')
        self.assertEqual([a['status'] for a in r['result']['attempts']], ['done', 'done'])
        self.assertEqual(w['stocks']['founder-home']['billhook'], 1)
        spent = sum(a['facts'][0]['coins'] for a in r['result']['attempts'])
        self.assertGreater(spent, 0)  # (the household's own routine also trades with the carrier at 10:00)
        timber = w['stocks']['founder-home'].get('timber', 0)
        self.assertGreater(timber, 0)
        r = self.act(g, 'I sell all the timber')
        a = r['result']['attempts'][0]
        self.assertEqual(a['status'], 'done')
        self.assertGreater(a['facts'][0]['coins'], 0)
        r = self.act(g, 'I sell 5 kg of brush')
        self.assertIn('does not buy', r['result']['reason'])
        r = self.act(g, 'I buy some salt')
        self.assertEqual(r['result']['status'], 'clarify')
        region_trade.validate(g['rw'])

    def test_the_carrier_calls_once_at_the_players_place(self):
        import people
        g = self.g()
        w = self.home(g)
        day = w['seconds'] // 86400
        R.command(g, 'to-visit', 'wait', hours=(6 - day % 7) * 24 + 9)
        calls = []
        real = people._trader

        def counting(world):
            if world is w:
                calls.append('carrier_in' in world)
            return real(world)
        people._trader = counting
        try:
            R.command(g, 'visit-day', 'wait', hours=24)
        finally:
            people._trader = real
        self.assertEqual(calls, [True])  # once, at 10:00, and it was the region's carrier
        self.assertNotIn('carrier_called', w)
        region_trade.validate(g['rw'])

    # -------------------------------------------------- integrity

    def test_replay_gives_the_same_game(self):
        g = self.g()
        morning(g)
        self.act(g, 'I gather firewood for 2 hours, then cook supper')
        self.act(g, 'I tend the field for 1 hour')
        again = R.replay(OPTIONS, g['log'])
        self.assertEqual(R._digest(again), R._digest(g))

    def test_a_retry_plays_once(self):
        g = self.g()
        morning(g)
        r1 = self.act(g, 'I gather firewood', rid='same')
        t = self.home(g)['seconds']
        r2 = self.act(g, 'I gather firewood', rid='same')
        self.assertEqual(r1, r2)
        self.assertEqual(self.home(g)['seconds'], t)


class EverydayParserTest(unittest.TestCase):
    W = {'people': {'f': {'name': 'You', 'location': 'x', 'alive': True},
                    'j': {'name': 'Jory Smith', 'location': 'x', 'alive': True}},
         'away': {}, 'rules': {'freetext': 'freetext-2', 'contests': 'contest-1-grounded'}}

    def parse(self, text):
        return freetext.parse(self.W, 'f', text)

    def test_readings(self):
        cases = {
            'I gather firewood at the edge of the woods': ('gather', {'what': 'brush'}),
            'I chop timber for 3 hours': ('gather', {'what': 'timber', 'hours': 3}),
            'I go foraging in the reeds until noon': ('gather', {'what': 'forage', 'area': 'reedbed', 'until': 12}),
            'I fetch water': ('fetch_water', {}),
            'I work on the hovel until it is done': ('build', {'project': 'hovel', 'until': 'done'}),
            'I sow the field': ('sow', {}),
            'I weed the barley': ('tend', {}),
            'I reap the barley': ('harvest', {}),
            'I cook supper': ('cook', {}),
            'I eat': ('eat', {}),
            'I buy 20 kg of barley from the carrier': ('buy', {'what': 'barley', 'quantity': 20000}),
            'I buy two sickles': ('buy', {'what': 'sickle', 'quantity': 2}),
            'I sell all the timber': ('sell', {'what': 'timber', 'all': True}),
            'I rest until morning': ('rest', {'until': 6}),
        }
        for text, (verb, fields) in cases.items():
            a = self.parse(text)['actions']
            self.assertEqual(len(a), 1, text)
            self.assertEqual(a[0]['verb'], verb, text)
            for k, v in fields.items():
                self.assertEqual(a[0].get(k), v, (text, k))

    def test_several_clauses(self):
        a = self.parse('I cut thatch, then cook supper')['actions']
        self.assertEqual([x['verb'] for x in a], ['gather', 'cook'])
        a = self.parse('I fetch water and cook')['actions']
        self.assertEqual([x['verb'] for x in a], ['fetch_water', 'cook'])

    def test_blows_stay_blows(self):
        a = self.parse('I cut Jory with my knife')['actions']
        self.assertEqual((a[0]['verb'], a[0]['target']), ('strike', 'j'))
        a = self.parse('I punch Jory')['actions']
        self.assertEqual(a[0]['verb'], 'strike')

    def test_speech_with_its_framing_is_speech(self):
        interp = self.parse('I say "We will build before the frost" to Jory')
        self.assertEqual(interp['unrecognised'], [])
        self.assertEqual(interp['actions'], [])
        self.assertEqual(interp['speech'], [{'words': 'We will build before the frost', 'to': 'j'}])
        rv = freetext.review(self.W, interp)
        self.assertEqual(rv['status'], 'ready')
        self.assertEqual(self.parse('I whisper "Run"')['unrecognised'], [])
        self.assertEqual(self.parse('I say to Jory')['unrecognised'], ['I say to Jory'])  # no words: ask

    def test_freetext_1_keeps_its_meaning(self):
        w = copy.deepcopy(self.W)
        w['rules']['freetext'] = 'freetext-1'
        interp = freetext.parse(w, 'f', 'I gather firewood at the edge of the woods')
        self.assertEqual(interp['actions'], [])
        self.assertNotIn('unrecognised', interp)


if __name__ == '__main__':
    unittest.main()
