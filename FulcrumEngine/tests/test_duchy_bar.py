"""The proposed release pass/fail bars (data/release_bar.json, 4 December 2026) and tools/duchy_bar.py."""
import _engine_path  # noqa: F401
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('duchy_bar', ROOT / 'tools' / 'duchy_bar.py')
bar_tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bar_tool)


def _year(n, kind, alive, hunger, poor, c0, c1):
    return {'year': n, 'total': {'year_kind': kind, 'alive': alive, 'deaths_hunger': hunger, 'deaths_other': 0,
                                 'births': 0, 'moved_in': 0, 'moved_out': 0, 'poor_short_percent': poor,
                                 'coin_start': c0, 'coin_end': c1}}


class DuchyBarTest(unittest.TestCase):
    def setUp(self):
        self.spec = json.loads(bar_tool.BAR.read_text(encoding='utf-8'))
        self.ordinary = self.spec['ordinary_year_kinds']

    def test_data(self):
        self.assertIsNone(self.spec['chosen'])  # the user's to choose
        self.assertIn(self.spec['recommended'], self.spec['bars'])

    def test_a_calm_run_passes_every_bar(self):
        ys = [_year(i, 'ordinary', 1000, 0, 5, 100, 102) for i in range(1, 4)]
        for key, bar in self.spec['bars'].items():
            self.assertEqual(bar_tool.check(bar, ys, self.ordinary), [], key)

    def test_a_famine_year_fails(self):
        ys = [_year(1, 'ordinary', 1000, 0, 5, 100, 100), _year(2, 'bad_wet', 1000, 30, 20, 100, 100)]
        self.assertTrue(bar_tool.check(self.spec['bars']['A'], ys, self.ordinary))
        fails = bar_tool.check(self.spec['bars']['B'], ys, self.ordinary)
        self.assertTrue(any('hunger' in f for f in fails) and any('short' in f for f in fails))

    def test_coin_fall_and_growth(self):
        ys = [_year(1, 'ordinary', 1000, 0, 5, 100, 85), _year(2, 'ordinary', 1000, 0, 5, 85, 300)]
        fails = bar_tool.check(self.spec['bars']['B'], ys, self.ordinary)
        self.assertTrue(any('fell' in f for f in fails) and any('grew' in f for f in fails))
        self.assertEqual(bar_tool.check(self.spec['bars']['A'], ys, self.ordinary), [])


if __name__ == '__main__':
    unittest.main()
