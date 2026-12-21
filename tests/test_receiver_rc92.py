"""rc92: GUIDE tab (no Enigma2)."""
import importlib.util
import os
from pathlib import Path
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'source/receiver/rc92/EPGManager'
spec = importlib.util.spec_from_file_location('guide_data_rc92', PLUGIN / 'core/guide_data.py')
gd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gd)
MAIN = (PLUGIN / 'ui/main.py').read_text(encoding='utf-8')
GUIDE = (PLUGIN / 'ui/guide.py').read_text(encoding='utf-8')


def at(y, mo, d, h, mi=0):
    return int(time.mktime((y, mo, d, h, mi, 0, 0, 0, -1)))


class Days(unittest.TestCase):
    def test_today_starts_now_and_next_days_at_midnight(self):
        now = at(2026, 12, 20, 23, 30)
        self.assertEqual(gd.day_bounds(now, 0), (now, at(2026, 12, 21, 0)))
        self.assertEqual(gd.day_bounds(now, 1), (at(2026, 12, 21, 0), at(2026, 12, 22, 0)))
        self.assertEqual(gd.day_bounds(now, 6)[1], at(2026, 12, 27, 0))

    def test_labels(self):
        labels = gd.day_labels(at(2026, 12, 20, 10))
        self.assertEqual(labels[0], 'Today 20')
        self.assertEqual(labels[1], 'Mon 21')
        self.assertEqual(len(labels), 7)


class Rows(unittest.TestCase):
    def setUp(self):
        self.now = at(2026, 12, 20, 23, 30)
        b = at(2026, 12, 20, 23, 20)
        self.events = [
            (3, b + 3300, 2700, 'Al Tufah Al Haram', 'S5 E59', 'Six months have passed.'),
            (1, at(2026, 12, 20, 22, 0), 3600, 'Finished show', '', ''),
            (2, b, 3300, 'Sharab Al Toot', 'S2 E107', 'S2 E107 Giray comes to the family home.'),
            (2, b, 3300, 'Sharab Al Toot', 'S2 E107', 'duplicate'),
            (9, b + 9000, 0, 'Zero length', '', ''),
            (10, at(2026, 12, 21, 0, 30), 1800, 'Tomorrow', '', ''),
        ]

    def test_today_rows(self):
        start, end = gd.day_bounds(self.now, 0)
        rows = gd.rows_for_day(self.events, start, end, self.now)
        self.assertEqual([r['title'] for r in rows], ['Sharab Al Toot'])
        self.assertTrue(rows[0]['now'])
        self.assertEqual(rows[0]['left'], 2700)
        self.assertEqual(gd.first_row(rows), 0)

    def test_programme_across_midnight_starts_next_day(self):
        start, end = gd.day_bounds(self.now, 1)
        rows = gd.rows_for_day(self.events, start, end, self.now)
        self.assertEqual([r['title'] for r in rows], ['Sharab Al Toot', 'Al Tufah Al Haram', 'Tomorrow'])
        self.assertEqual(gd.first_row(rows[1:]), 0)

    def test_texts(self):
        start, end = gd.day_bounds(self.now, 0)
        row = gd.rows_for_day(self.events, start, end, self.now)[0]
        self.assertEqual(gd.detail_text(row), 'S2 E107 Giray comes to the family home.')
        self.assertIn('on now, 45 min left', gd.meta_text(row, self.now))
        self.assertIn('23:20 - 00:15', gd.meta_text(row, self.now))
        self.assertEqual(gd.duration_text(5400), '1h30')
        self.assertEqual(gd.duration_text(3600), '1h')
        self.assertEqual(gd.detail_text({'short': '', 'extended': ''}), 'No description for this programme.')

    def test_bad_events_are_skipped(self):
        self.assertEqual(gd.rows_for_day([None, ('x',), (1, 'a', 3)], 0, 2 ** 31, 0), [])


class Wiring(unittest.TestCase):
    def test_six_tabs_with_guide_second(self):
        self.assertIn('"nav_overview", "nav_guide", "nav_sources", "nav_mapping", "nav_tools", "settings_btn"', MAIN)
        self.assertIn('self._force_refresh, self.open_guide, self.open_sources', MAIN)
        self.assertIn('"6": lambda: self._nav_open(5)', MAIN)
        self.assertIn('Label("2  GUIDE")', MAIN)

    def test_guide_keys(self):
        for text in ('"nextService": self._next_channel', '"left": self._prev_day', '"timerAdd": self._record',
                     '"yellow": self._remind', '"blue": self._watch', 'self.skinName = ["EPGManagerGuideV2"]',
                     'getPiconName', 'lookupEvent(["IBDTSE"'):
            self.assertIn(text, GUIDE)


class Rc92Package(unittest.TestCase):
    def test_version_strings(self):
        self.assertIn('__version__ = "2026.12.21-rc92"', (PLUGIN / 'version.py').read_text(encoding='utf-8'))
        self.assertIn('Version: 2026.12.21-rc92', (PLUGIN.parent / 'CONTROL/control').read_text(encoding='utf-8'))

    def test_manifest_matches_files(self):
        listed = set((PLUGIN / 'PACKAGE_MANIFEST.txt').read_text(encoding='utf-8').split())
        files = set(str(p.relative_to(PLUGIN)).replace(os.sep, '/') for p in PLUGIN.rglob('*')
                    if p.is_file() and '__pycache__' not in p.parts)
        self.assertEqual(listed, files)


if __name__ == '__main__':
    unittest.main()
