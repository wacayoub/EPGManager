"""rc91: Live source cards open the status of their channel IDs (no Enigma2)."""
import ast
import os
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'source/receiver/rc91/EPGManager'
MAIN = (PLUGIN / 'ui/main.py').read_text(encoding='utf-8')
MONITOR = (PLUGIN / 'ui/id_monitor.py').read_text(encoding='utf-8')


def method(source, cls, name):
    for node in ast.parse(source).body:
        if isinstance(node, ast.ClassDef) and node.name == cls:
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == name:
                    item.decorator_list = []
                    ns = {}
                    exec(compile(ast.Module(body=[item], type_ignores=[]), cls, 'exec'), ns)
                    return ns[name]
    raise LookupError(name)


class CardFocus(unittest.TestCase):
    move = staticmethod(method(MAIN, 'EPGManagerMainScreen', 'card_move'))

    def test_down_from_tabs_enters_first_card(self):
        self.assertEqual(self.move(0, 'down'), 1)

    def test_rows_and_columns(self):
        self.assertEqual(self.move(2, 'down'), 6)
        self.assertEqual(self.move(6, 'down'), 6)
        self.assertEqual(self.move(6, 'up'), 2)
        self.assertEqual(self.move(3, 'up'), 0)
        self.assertEqual(self.move(4, 'right'), 1)
        self.assertEqual(self.move(5, 'left'), 8)
        self.assertEqual(self.move(7, 'right'), 8)

    def test_left_right_on_tabs_do_not_enter_cards(self):
        self.assertEqual(self.move(0, 'left'), 0)
        self.assertEqual(self.move(0, 'right'), 0)

    def test_focus_frame_surrounds_card(self):
        bars = method(MAIN, 'EPGManagerMainScreen', 'focus_bars')(40, 404, 440, 244)
        self.assertEqual(bars[0], (35, 399, 450, 5))
        self.assertEqual(bars[1], (35, 648, 450, 5))
        self.assertEqual(bars[3], (480, 399, 5, 254))
        for side in 'tblr':
            self.assertIn('card_focus_%s' % side, MAIN)

    def test_keys_wired(self):
        for text in ('"up": self._move_up', '"down": self._move_down', '"ok": self._ok',
                     '"cancel": self._back', 'source_ids=ids, title=title'):
            self.assertIn(text, MAIN)


class IdStatus(unittest.TestCase):
    status = staticmethod(method(MONITOR, 'DirectIdMonitorScreen', 'status_text'))

    @classmethod
    def setUpClass(cls):
        import ast as _ast
        ns = {}
        tree = _ast.parse(MONITOR)
        keep = [n for n in tree.body if (isinstance(n, _ast.Assign) and any(getattr(t, 'id', '') in ('_REASONS', '_REASONS_SHORT') for t in n.targets))
                or (isinstance(n, _ast.FunctionDef) and n.name == 'reason_text')]
        exec(compile(_ast.Module(body=keep, type_ignores=[]), 'mon', 'exec'), ns)
        cls.status.__globals__['reason_text'] = ns['reason_text']
    counts = staticmethod(method(MONITOR, 'DirectIdMonitorScreen', 'counts_text'))

    def test_plain_words(self):
        dead = self.status({'name': 'Qatar TV', 'id': 'QatarTV.qa', 'source_label': 'ElCinema',
                            '_health': 'NO_EPG', 'map_state': 'NO EPG', 'reason': 'no future programmes'})
        self.assertIn('Not working', dead)
        self.assertIn('ID: QatarTV.qa', dead)
        self.assertIn('Reason from the feed check: no future programmes.', dead)
        code = self.status({'_health': 'NO_EPG', 'reason': 'ZERO_FUTURE_EPG'})
        self.assertIn('no programmes after now', code)
        self.assertEqual(self.status.__globals__['reason_text']('ZERO_FUTURE_EPG', short=True), 'no programmes after now')
        ok = self.status({'name': 'beIN 1', 'id': 'b1', '_health': 'OK', 'map_state': 'MAPPED',
                          'future_programmes': 40, 'future_hours': 72, 'reason': 'x'})
        self.assertIn('Working: 40 programmes, guide for the next 72 hours.', ok)
        self.assertIn('Used by your channels.', ok)
        self.assertNotIn('Reason', ok)
        self.assertIn('Not yet confirmed', self.status({'_health': 'WARNING', 'future_hours': 3}))
        self.assertIn('Not checked yet', self.status({}))
        self.assertIn('Not linked', self.status({'_health': 'OK', 'map_state': 'UNMAPPED'}))

    def test_counts(self):
        rows = [{'_health': h} for h in ('OK', 'OK', 'WARNING', 'NO_EPG', 'UNKNOWN')]
        self.assertEqual(self.counts(rows),
                         '5 IDs  •  3 working  •  1 not working  •  1 not checked')

    def test_source_filter_and_problem_toggle(self):
        self.assertIn('if wanted and sid not in wanted:', MONITOR)
        self.assertIn('"yellow":self._toggle_problems', MONITOR)
        self.assertIn('"ok":self._details', MONITOR)
        self.assertIn('not in ("OK", "WARNING")]', MONITOR)
        self.assertIn('EPGManagerIdStatusV2', MONITOR)


class Rc91Package(unittest.TestCase):
    def test_version_strings(self):
        self.assertIn('__version__ = "2026.12.20-rc91"', (PLUGIN / 'version.py').read_text(encoding='utf-8'))
        self.assertIn('Version: 2026.12.20-rc91', (PLUGIN.parent / 'CONTROL/control').read_text(encoding='utf-8'))

    def test_manifest_matches_files(self):
        listed = set((PLUGIN / 'PACKAGE_MANIFEST.txt').read_text(encoding='utf-8').split())
        files = set(str(p.relative_to(PLUGIN)).replace(os.sep, '/') for p in PLUGIN.rglob('*')
                    if p.is_file() and '__pycache__' not in p.parts)
        self.assertEqual(listed, files)


if __name__ == '__main__':
    unittest.main()
