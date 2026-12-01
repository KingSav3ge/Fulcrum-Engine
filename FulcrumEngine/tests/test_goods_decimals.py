"""C1.1: declared precision per material, exact decimals, wear as fractions of items."""
import _engine_path  # noqa: F401
import copy
import unittest
from decimal import Decimal
from fractions import Fraction

import goods
import materials as m
import people
import production

HOUR, DAY = 3600, 86400


class PrecisionTests(unittest.TestCase):
    def test_every_material_declares_a_precision_matching_its_kind(self):
        for key, mat in m.data()['materials'].items():
            self.assertEqual(m.PRECISIONS[mat['precision']][0], mat['kind'], key)

    def test_precision_is_validated(self):
        data = m.model()
        broken = copy.deepcopy(data)
        broken['materials']['barley']['precision'] = 'ml'
        with self.assertRaises(AssertionError):
            m.validate(broken)
        broken = copy.deepcopy(data)
        del broken['materials']['barley']['precision']
        with self.assertRaises(AssertionError):
            m.validate(broken)
        broken = copy.deepcopy(data)
        broken['materials']['salt']['precision'] = 'mg'  # declared but not adoptable until recipes convert
        with self.assertRaises(AssertionError):
            m.validate(broken)

    def test_amounts_are_exact_decimals(self):
        self.assertEqual(m.amount('barley', 715), (Decimal('0.715'), 'kg'))
        self.assertEqual(m.amount('milk', 1250), (Decimal('1.25'), 'l'))
        self.assertEqual(m.amount('axe', 3), (Decimal(3), 'piece'))
        self.assertEqual(m.amount_record('barley', 78755)['amount'], '78.755')
        with self.assertRaises(AssertionError):
            m.amount('barley', 1.5)
        # every base unit survives the round trip from text
        for q in (1, 7, 999, 1001, 123456789):
            self.assertEqual(Decimal(m.amount_record('barley', q)['amount']) * 1000, q)

    def test_items_with_wear(self):
        self.assertEqual(m.display_items('sickle', 2, Decimal('0.38')), '1.62 pieces')
        self.assertEqual(m.display_items('sickle', 1, Decimal('0')), '1 piece')


class WearTests(unittest.TestCase):
    def setUp(self):
        self.w = people.build()
        self.h = next(h for h in self.w['households'] if self.w['stocks'][h].get('axe', 0) >= 1)

    def test_wear_is_an_exact_fraction_of_the_item_in_use(self):
        w, h = self.w, self.h
        life = m.data()['items']['axe']['wear_hours']
        w['tool_wear'].setdefault(h, {})['axe'] = 0
        production.wear(w, h, ['axe'], 3 * HOUR)
        self.assertEqual(production.tool_worn(w, h, 'axe'), Fraction(3, life))
        record = goods.item_record(w, h, 'axe')
        whole = w['stocks'][h]['axe']
        self.assertEqual(Decimal(record['remaining']), whole - Decimal(3) / life)
        self.assertEqual(record['whole'], whole)

    def test_wearing_out_still_consumes_a_whole_item(self):
        w, h = self.w, self.h
        life = m.data()['items']['axe']['wear_hours']
        before = w['stocks'][h]['axe']
        w['tool_wear'].setdefault(h, {})['axe'] = 0
        production.wear(w, h, ['axe'], life * HOUR)
        self.assertEqual(w['stocks'][h]['axe'], before - 1)
        self.assertEqual(production.tool_worn(w, h, 'axe'), 0)
        people.validate(w)

    def test_views_after_living_days_stay_conserved(self):
        w = self.w
        people.advance(w, 5 * DAY)
        for account in w['stocks']:
            for material, record in goods.stock_view(w, account).items():
                self.assertEqual(record['base'], w['stocks'][account][material])
        ledger = goods.ledger_view(w)
        self.assertEqual(set(ledger), {'opening', 'produced', 'consumed'})
        for b in w['layout'].get('buildings', {}).values():
            self.assertTrue(Decimal(0) <= Decimal(goods.building_condition(b)) <= 1)


if __name__ == '__main__':
    unittest.main()
