"""The quick look-up of a household's fields gives the same answer as a full scan (speed work, C1.9)."""
import _engine_path  # noqa: F401  (puts FulcrumEngine/runtime on the import path)
import copy
import unittest

import people
import settlement_gen


def scan(w, hid):
    return [k for k, f in w['fields'].items() if f['household'] == hid]


class FieldsIndexTest(unittest.TestCase):
    def test_matches_a_full_scan_and_follows_new_fields(self):
        cast = settlement_gen.generate('fi', 30)
        cast['rules'] = {'plots': 'plots-2'}
        w = people.build(copy.deepcopy(cast))
        for hid in w['households']:
            self.assertEqual(people.fields_of(w, hid), scan(w, hid))
        hid = next(iter(w['households']))
        w['fields']['test:new'] = {'household': hid, 'area_m2': 10, 'crop': 'barley', 'state': 'empty'}
        self.assertIn('test:new', people.fields_of(w, hid))
        del w['fields']['test:new']
        self.assertEqual(people.fields_of(w, hid), scan(w, hid))

    def test_the_index_is_never_saved(self):
        w = people.build(settlement_gen.generate('fi', 12))
        people.fields_of(w, next(iter(w['households'])))
        people.validate(w)
        self.assertNotIn('_fields_by', w)


if __name__ == '__main__':
    unittest.main()
