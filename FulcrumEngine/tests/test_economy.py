"""Trade rules for a steady state that lasts years (draft profile trade-1, need C3.13), and explicit decision kinds."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import copy
import unittest
from unittest import mock

import demography
import economy
import logs
import materials
import people
import settlement_gen

DAY = 86400


def village(households=40, seed='11', economy_rule='trade-1'):
    cast = settlement_gen.generate(seed, households)
    cast['rules'] = {'labour': 'labour-1'}
    if economy_rule:
        cast['rules']['economy'] = economy_rule
    return people.build(cast)


def bought_from_trader(w, material):
    return logs.transfer_total(w, 'bought from the trader', material)[0]


class ThriftyBuyingTests(unittest.TestCase):
    def test_cheapest_energy_comes_first(self):
        order = economy.coins_per_kcal_order(None, ['cheese', 'salt_pork', 'barley', 'rye', 'dried_fish', 'oats'])
        self.assertEqual(order[:3], ['oats', 'rye', 'barley'])
        self.assertLess(order.index('barley'), order.index('cheese'))

    def test_without_the_profile_nothing_changes(self):
        w = village(economy_rule=None)
        self.assertIsNone(economy.profile(w))
        self.assertFalse(economy.thrifty(w))
        keep, wants = economy.trader_terms(w, {'timber': 1}, {'timber': 2}, 3)
        self.assertEqual((keep, wants), ({'timber': 1}, {'timber': 6}))

    def test_an_unknown_profile_is_refused(self):
        cast = settlement_gen.generate('11', 20)
        cast['rules'] = {'economy': 'no-such-profile'}
        with self.assertRaises(AssertionError):
            people.build(cast)

    def test_short_households_buy_grain_not_cheese_from_the_trader(self):
        before = village(economy_rule=None)
        after = village()
        people.advance(before, 120 * DAY)
        people.advance(after, 120 * DAY)
        self.assertGreater(bought_from_trader(before, 'cheese'), 0, 'freshest-first buying took cheese first')
        self.assertLess(bought_from_trader(after, 'cheese'), bought_from_trader(before, 'cheese'))
        grain = sum(bought_from_trader(after, m) for m in ('barley', 'rye', 'oats', 'wheat'))
        self.assertGreater(grain, 0)
        people.validate(after)

    def test_the_trader_flows_are_counted_both_ways(self):
        w = village()
        people.advance(w, 30 * DAY)
        flows = w['trade_flows']
        self.assertGreater(flows['to_village'], 0)
        self.assertEqual(flows['to_village'], logs.transfer_total(w, 'sold to the trader', 'money')[0])


class TraderBuysGoodsTests(unittest.TestCase):
    def test_the_option_lets_the_trader_buy_wool_above_what_a_household_keeps(self):
        d = copy.deepcopy(economy.data())
        d['profiles']['trade-1']['trader_buys']['enabled'] = True
        with mock.patch.object(economy, 'data', lambda: d):
            w = village()
            h = next(iter(w['households']))
            people._produce(w, h, 'wool', 20000)
            spec = materials.data()['trader']
            keep, wants = economy.trader_terms(w, spec['keep_g'], spec['buys_up_to_g'], w['trader_scale'])
            self.assertEqual(keep['wool'], 5000)
            self.assertEqual(wants['wool'], 3000 * w['trader_scale'])
            people._trader(w)
            self.assertLess(w['stocks'][h].get('wool', 0), 20000)
            self.assertGreaterEqual(w['stocks'][h].get('wool', 0), 5000, 'the household keeps its own share')
            people.validate(w)

    def test_the_option_is_off_in_the_draft(self):
        w = village()
        keep, wants = economy.trader_terms(w, {}, {}, 1)
        self.assertNotIn('wool', wants)
        self.assertIsNone(economy.grain_terms(w, 1))


class HeirlessCoinTests(unittest.TestCase):
    def _lonely(self, w):
        for h, v in w['households'].items():
            members = v['members']
            if all(w['people'][o]['household'] == h for m in members for o in w['kin'][m]):
                if w['stocks'][h].get('money', 0):
                    return h
        h = next(h for h, v in w['households'].items() if all(not w['kin'][m] for m in v['members']))
        people._produce(w, h, 'money', 50)
        return h

    def _die_out(self, w, h):
        for m in w['households'][h]['members']:
            w['people'][m].update(alive=False, health='dead')
        demography._settle_estate(w, h)

    def test_heirless_coin_goes_to_the_treasury_under_the_profile(self):
        w = village()
        h = self._lonely(w)
        coins, treasury = w['stocks'][h]['money'], w['stocks']['treasury'].get('money', 0)
        self._die_out(w, h)
        self.assertEqual(w['stocks']['treasury'].get('money', 0), treasury + coins)
        self.assertEqual(w['stocks']['commons-store'].get('money', 0), 0)
        people.validate(w)

    def test_without_the_profile_it_goes_to_the_commons_store_as_before(self):
        w = village(economy_rule=None)
        h = self._lonely(w)
        coins = w['stocks'][h]['money']
        self._die_out(w, h)
        self.assertEqual(w['stocks']['commons-store'].get('money', 0), coins)


class DecisionKindTests(unittest.TestCase):
    def test_every_decision_carries_an_explicit_kind(self):
        w = village(households=30)
        people.advance(w, 40 * DAY)
        self.assertTrue(w['decisions'])
        missing = sorted({d['decision'] for d in w['decisions'] if 'kind' not in d})
        self.assertEqual(missing, [], 'every engine decision names its kind')
        for word in ('the', 'was', 'household', 'could', 'came', 'took', 'left', 'gave'):
            self.assertNotIn(word, w['decision_counts'])
        for month in w['history']['months'].values():
            self.assertFalse({'the', 'was', 'household'} & set(month['decisions']))

    def test_old_records_without_a_kind_fall_back_to_the_first_word(self):
        self.assertEqual(logs.decision_kind({'decision': 'sowed 2 kg of rye'}), 'sowed')
        self.assertEqual(logs.decision_kind({'decision': 'the reeve decided: x', 'kind': 'council_decided'}), 'council_decided')

    def test_a_decision_without_a_kind_falls_back_but_is_visible(self):
        w = village(households=20)
        people._record(w, 'someone', 'did a thing', 'no reason')
        self.assertNotIn('kind', w['decisions'][-1])
        self.assertEqual(w['decision_counts']['did'], 1)


if __name__ == '__main__':
    unittest.main()
