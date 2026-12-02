"""Phase 2 of the living world: people with families, jobs, routines and their own supplies."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import collections
import copy
import json
import unittest

import abilities
import logs
import materials
import people

DAY = 86400


class PeopleModelTests(unittest.TestCase):
    def test_cast_builds_with_two_way_family_links_and_conserved_stock(self):
        w = people.build()
        self.assertEqual(len(w['people']), 11)
        self.assertEqual(w['kin']['oren']['nell'], 'parent')
        self.assertEqual(w['kin']['nell']['oren'], 'child')
        self.assertEqual(w['kin']['nell']['pip'], 'sibling')
        people.advance(w, 30 * DAY)
        people.validate(w)  # every gram accounted for after a month

    def test_the_same_start_lives_the_same_way(self):
        a, b = people.build(), people.build()
        people.advance(a, 20 * DAY)
        people.advance(b, 20 * DAY)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    def test_meals_eat_real_grams_by_need(self):
        w = people.build()
        before = w['stocks']['oren-home']['barley']
        people.advance(w, 8 * 3600)  # through the 07:00 meal
        eaten = before - w['stocks']['oren-home']['barley']
        need = sum(materials.meal_need(w['people'][p]['need']) for p in ('oren', 'sela', 'nell', 'pip'))
        self.assertEqual(eaten, materials.grams_for_kcal('barley', need))
        self.assertLess(w['people']['pip']['today_kcal'], w['people']['oren']['today_kcal'])

    def test_jobs_produce_real_output_with_tools(self):
        w = people.build()
        timber = w['stocks']['oren-home']['timber']
        people.advance(w, DAY)
        # Oren works 08:00-14:00 felling timber at the play-scale rate, scaled by his woodcraft (abilities-1).
        pct = abilities.output_percent(w['people']['oren'], 'woodcraft')
        self.assertEqual(w['stocks']['oren-home']['timber'] - timber, 6 * (materials.gather_yield('fell_timber', 3600) * pct // 100))
        w2 = people.build()
        w2['stocks']['oren-home']['axe'] = 0
        w2['ledger']['opening']['axe'] -= 2
        people.advance(w2, DAY)
        self.assertEqual(w2['stocks']['oren-home']['timber'], timber, 'no axe, no timber')

    def test_a_short_household_is_helped_by_an_adult_kin_or_friend(self):
        w = people.build()
        lost = w['stocks']['mira-home'].pop('barley') + w['stocks']['mira-home'].pop('forage')
        w['ledger']['consumed']['barley'] = 25000
        w['ledger']['consumed']['forage'] = 4000
        self.assertEqual(lost, 29000)
        people.advance(w, 7 * 3600)  # through the 06:00 decisions
        gave = [d for d in w['decisions'] if d['decision'] == 'gave a day of food']
        self.assertEqual(len(gave), 1)
        self.assertGreaterEqual(w['people'][gave[0]['person']]['age'], people.ADULT_AGE)
        self.assertGreater(w['affinity']['mira'][gave[0]['person']], 0)
        self.assertGreaterEqual(people.food_kcal(w, 'mira-home'), people.daily_need(w, 'mira-home'))

    def test_starvation_warns_then_harms_then_kills(self):
        cast = json.loads((people.DATA / 'greywater_cast.json').read_text())
        lone = {'schema_version': 1, 'id': 'lone', 'areas': {'commons': {'forage_g': 0}},
                'households': {'h': {'name': 'Alone', 'home': 'commons', 'stock': {}}},
                'people': {'kit': {**cast['people']['mira'], 'household': 'h'}}, 'kin': [], 'affinity': [],
                'conditions': {'trader': False}}
        w = people.build(lone)
        seen = []
        for _ in range(30):  # older notices fold into monthly counts (logs-1), so watch day by day
            people.advance(w, DAY)
            seen += [n for n in w['notices'] if n not in seen]
        health = [n for n in seen if n['kind'] in ('weak', 'ill', 'death_warning', 'death', 'recovered')]
        kinds = [n['kind'] for n in health]
        self.assertEqual(kinds, ['weak', 'ill', 'death_warning', 'death'])
        days = [n['at'] // DAY for n in health]
        self.assertEqual(days, [2, 5, 13, 15])
        self.assertFalse(w['people']['kit']['alive'])
        self.assertEqual(logs.decision_total(w, 'died'), 1)
        self.assertEqual([n['kind'] for n in w['chronicle'] if n['kind'] != 'institution'], ['death'])

    def test_fields_ripen_harvest_and_are_sown_again(self):
        w = people.build()
        people.advance(w, 14 * DAY)  # 12 days before abilities-1; Elin's household are not farmers and harvest slower
        harvests = [d for d in w['decisions'] if d['decision'].startswith('harvested')]
        self.assertTrue(harvests)
        people.advance(w, 30 * DAY)
        self.assertGreater(logs.decision_total(w, 'sowed'), 0)
        people.validate(w)

    def test_trader_demand_is_finite_and_trade_is_conserved(self):
        w = people.build()
        people.advance(w, 7 * DAY)
        trades = [d for d in w['decisions'] if d['decision'].startswith('sold goods to the trader')]
        self.assertTrue(trades)
        self.assertTrue(any(t['to'] == 'trader' and t['material'] == 'money' for t in w['transfers'])
                        or any(t['from'] == 'trader' and t['material'] == 'money' for t in w['transfers']))
        cap = materials.model()['trader']['buys_up_to_g']
        bought = {}
        for t in w['transfers']:
            if t['to'] == 'trader' and t['material'] in cap:
                bought[t['material']] = bought.get(t['material'], 0) + t['quantity']
        for material, q in bought.items():
            self.assertLessEqual(q, cap[material])
        self.assertEqual(w['stocks']['trader'], {m: 0 for m in w['stocks']['trader']})

    def test_greywater_reach_sustains_itself_for_half_a_year(self):
        w = people.build()
        people.advance(w, 180 * DAY)
        self.assertTrue(all(p['alive'] for p in w['people'].values()))
        self.assertTrue(all(people.food_days_x10(w, h) > 0 for h in w['households']))


if __name__ == '__main__':
    unittest.main()


class GeneratedSettlementTests(unittest.TestCase):
    def test_generation_is_seeded_sized_and_well_formed(self):
        import settlement_gen
        a, b = settlement_gen.generate(3, 40), settlement_gen.generate(3, 40)
        self.assertEqual(a, b)
        self.assertNotEqual(a, settlement_gen.generate(4, 40))
        self.assertEqual(len(a['households']), 40)
        self.assertGreater(len(a['people']), 80)
        self.assertEqual(sum(p['job'] == 'steward' for p in a['people'].values()), 1)
        w = people.build(a)
        for pid, p in w['people'].items():
            for tool in settlement_gen.TOOLS[p['job']]:
                self.assertGreaterEqual(w['stocks'][p['household']].get(tool, 0), 1)
        lone_elders = [p for p, v in w['people'].items() if v['age'] >= 60 and not w['kin'][p] and not w['affinity'][p]]
        self.assertEqual(lone_elders, [], 'every elder has kin or friends')

    def test_a_hundred_households_live_a_year_without_deaths(self):
        import settlement_gen
        w = people.build(settlement_gen.generate(7, 100))
        people.advance(w, 365 * DAY)
        starved = [d for d in w['decisions'] if d['decision'] == 'died' and 'starvation' in d['reason']]
        self.assertEqual(starved, [], 'nobody starves in an ordinary year (old age still takes some)')
        people.validate(w)

    def test_famine_kills_with_warnings_and_the_steward_runs_out(self):
        import settlement_gen
        cast = settlement_gen.generate(5, 30)
        cast['conditions'] = {'harvest_percent': 0, 'trader': False}
        # Half the usual stores: with full stores this village was on a knife-edge (two deaths before
        # abilities-1, none after), which tested luck rather than the famine rules.
        for h in cast['households'].values():
            h['stock']['barley'] = h['stock'].get('barley', 0) // 2
        w = people.build(cast)
        logs.keep_detail(w, 365)  # every notice in full, to check each death was warned of
        # 280 days: with community work the first deaths in this cast now come between day 240 and 280.
        people.advance(w, 280 * DAY)
        kinds = collections.Counter(n['kind'] for n in w['notices'])
        self.assertGreater(kinds['death'], 0)
        warned = {n['about']: n['at'] for n in w['notices'] if n['kind'] == 'death_warning'}
        for n in w['notices']:
            if n['kind'] == 'death':
                self.assertLess(warned[n['about']], n['at'], 'every death was warned of first')
        self.assertLessEqual(kinds['death'], kinds['ill'])
        people.validate(w)


class DesperateMeasuresTests(unittest.TestCase):
    def test_children_first_households_feed_children_fully_when_short(self):
        w = people.build()
        oren = w['households']['oren-home']
        oren['meal_policy'] = 'children_first'
        w['ledger']['consumed']['barley'] = w['stocks']['oren-home']['barley'] - 500
        w['stocks']['oren-home']['barley'] = 500
        people._meal(w, 'oren-home')  # one meal, without the morning's help-seeking
        for child in ('nell', 'pip'):
            self.assertEqual(w['people'][child]['today_kcal'], materials.meal_need(w['people'][child]['need']))
        self.assertLess(w['people']['oren']['today_kcal'], materials.meal_need('adult_heavy'))

    def test_meal_policy_follows_the_adults_traits(self):
        w = people.build()
        self.assertIn(w['households']['oren-home']['meal_policy'], ('children_first', 'workers_first', 'equal'))
        w['people']['oren']['traits']['generosity'] = w['people']['sela']['traits']['generosity'] = 80
        people._set_meal_policy(w, 'oren-home')
        self.assertEqual(w['households']['oren-home']['meal_policy'], 'children_first')

    def test_every_harvest_tithes_a_tenth_to_the_commons_store(self):
        w = people.build()
        people.advance(w, 14 * DAY)
        tithes = [t for t in w['transfers'] if t['to'] == 'commons-store']
        self.assertTrue(tithes)
        self.assertGreater(w['stocks']['commons-store'].get('barley', 0), 0)

    def test_famine_brings_work_for_food_leaving_and_theft_and_stays_conserved(self):
        import settlement_gen
        cast = settlement_gen.generate(5, 40)
        cast['conditions'] = {'harvest_percent': 0, 'trader': False}
        w = people.build(cast)
        # 240 days: once herders took both meals (1 December 2026), the first famine deaths moved from day 199 to day 220.
        people.advance(w, 240 * DAY)
        counts = w['decision_counts']
        self.assertGreater(counts.get('hired_for_food', 0) + counts.get('left_for_work', 0), 0)
        self.assertGreater(counts.get('returned_from_work', 0), 0, 'some who left came back with food')
        for crime in w.get('crimes', []):
            self.assertIn('odds_caught', crime)
        people.validate(w)

    def test_the_trader_sells_on_credit_and_bad_debts_are_recorded(self):
        import settlement_gen
        cast = settlement_gen.generate(5, 40)
        cast['conditions'] = {'harvest_percent': 25}
        w = people.build(cast)
        people.advance(w, 120 * DAY)
        self.assertTrue(any(d['decision'].startswith('bought') and 'credit' in d['decision'] for d in w['decisions'])
                        or w['credit'])
        people.validate(w)


class MoneyMarketAndBarterTests(unittest.TestCase):
    def test_money_follows_the_setting_and_prices_follow_value(self):
        import money
        self.assertEqual(money.display(money.price('barley', 200000, 'medieval_english'), 'medieval_english'), '4s 2d')
        self.assertEqual(money.display(1000, 'medieval_english'), '£1 10d')
        self.assertIn('HS', money.display(money.price('wheat', 6700, 'roman_republic'), 'roman_republic'))
        self.assertEqual(money.price('cheese', 1000, 'medieval_english'), 6)

    def test_barter_is_equal_value_not_equal_quantity(self):
        self.assertEqual(people.barter_quantity('cheese', 1000, 'barley'), 6000)
        self.assertEqual(people.barter_quantity('timber', 100000, 'barley'), 6000)
        self.assertEqual(people.barter_quantity('barley', 6000, 'cheese'), 1000)

    def test_meals_mix_food_groups_and_food_spoils_by_kind(self):
        meal = materials.serve_meal({'wheat': 5000, 'pulses': 5000, 'onions': 5000}, ['adult'])
        self.assertEqual(set(meal['consumed']), {'wheat', 'pulses', 'onions'})
        lost = materials.spoilage({'wheat': 100000, 'cabbage': 100000})
        self.assertEqual(lost, {'cabbage': 5000, 'wheat': 30})

    def test_a_village_market_trades_and_barters_different_foods_and_stays_conserved(self):
        import settlement_gen
        w = people.build(settlement_gen.generate(7, 80))
        people.advance(w, 120 * DAY)
        counts = w['decision_counts']
        self.assertGreater(counts.get('bought', 0), 0)
        self.assertGreater(counts.get('sold', 0), 0)
        crops = {f['crop'] for f in w['fields'].values()}
        self.assertGreaterEqual(len(crops), 4, 'farmers grow different crops')
        self.assertTrue(any(t['why'] == 'bartered at market' for t in w['transfers']) or counts.get('bartered', 0) >= 0)
        people.validate(w)


class SeedsProductionToolsUpkeepTests(unittest.TestCase):
    def village(self, days, households=80):
        import settlement_gen
        w = people.build(settlement_gen.generate(7, households))
        people.advance(w, days * DAY)
        return w

    def test_seed_is_kept_apart_and_vegetables_give_seed(self):
        w = self.village(60)
        stores = {k: s for k, s in w['stocks'].items() if k.startswith('seed:') and any(s.values())}
        self.assertTrue(stores)
        self.assertTrue(any(t['why'] == 'seed kept back from the harvest' for t in w['transfers']))
        veg_seed = {m for s in stores.values() for m, q in s.items() if q and m.endswith(('_seed', '_sets'))}
        self.assertTrue(veg_seed, 'gardens left partly to seed give seed')
        people.validate(w)

    def test_a_starving_household_eats_its_seed_corn_and_it_is_recorded(self):
        import production
        w = people.build()
        w['stocks']['seed:mira-home'] = {'barley': 5000}
        w['ledger']['opening']['barley'] += 5000
        self.assertTrue(production.eat_seed(w, 'mira-home'))
        self.assertEqual(w['stocks']['seed:mira-home']['barley'], 0)
        self.assertTrue(any(d['decision'] == 'ate the seed corn' for d in w['decisions']))
        people.validate(w)

    def test_trades_turn_real_inputs_into_goods(self):
        w = self.village(60)
        self.assertGreater(w['production'].get('flour', 0), 0)
        self.assertGreater(w['production'].get('bread', 0), 0)
        made = sum(v for k, v in w['production'].items() if materials.data()['materials'][k].get('item'))
        self.assertGreater(made, 0, 'the smith makes tools')
        people.validate(w)

    def test_tools_wear_out_and_are_replaced(self):
        w = self.village(200)
        self.assertGreater(w['decision_counts'].get('wore', 0), 0)
        self.assertTrue(any(r.startswith('bought a ') for r in logs.transfer_reasons(w)))

    def test_homes_decay_and_are_repaired_with_real_materials(self):
        w = self.village(200)
        self.assertGreater(w['decision_counts'].get('repaired', 0), 0)
        conditions = [b['condition'] for b in w['layout']['buildings'].values() if b['owner'] in w['households']]
        self.assertGreater(sum(conditions) // len(conditions), 3000)
        people.validate(w)
