"""Settlements founded during play get distinct names from the duchy's place-name parts (bug fix, 4 December 2026:
every founding used to be called "New City")."""
import _engine_path  # noqa: F401
import unittest

import duchy
import region_growth as G


class PlaceNameTest(unittest.TestCase):
    def test_duchy_parts_and_no_repeats(self):
        parts = duchy.plan('first-duchy')['place_names']
        r = {'day': 2920, 'duchy': {'id': 'first-duchy', 'name': 'x'},
             'settlements': [{'id': 'city-site', 'name': 'the City'}]}
        made = []
        for i in range(1, 8):
            name = G._new_place_name(r, 'city-site', f'f{i}')
            self.assertNotIn('New', name)
            self.assertTrue(any(name.startswith(a) for a in parts['first']), name)
            self.assertTrue(any(name.endswith(b) for b in parts['last']), name)
            self.assertNotIn(name, made)
            made.append(name)
            r['settlements'].append({'id': f'f{i}', 'name': name})
        self.assertEqual(made[0], G._new_place_name({**r, 'settlements': r['settlements'][:1]}, 'city-site', 'f1'))

    def test_without_parts_names_still_differ(self):
        r = {'day': 1, 'settlements': [{'id': 'a', 'name': 'Ash'}, {'id': 'f1', 'name': 'New Ash'}]}
        orig = G._place_name_parts
        G._place_name_parts = lambda r_: {}
        try:
            self.assertEqual(G._new_place_name(r, 'a', 'f2'), 'New Ash 2')
        finally:
            G._place_name_parts = orig


if __name__ == '__main__':
    unittest.main()
