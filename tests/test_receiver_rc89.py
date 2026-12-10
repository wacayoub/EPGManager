"""rc89: redesigned home screen and cached official-map counts (no Enigma2)."""
import ast
import json
import os
from pathlib import Path
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'source/receiver/rc89/EPGManager'
MAIN = (PLUGIN / 'ui/main.py').read_text(encoding='utf-8')


def static_method(name, cls='EPGManagerMainScreen'):
    tree = ast.parse(MAIN)
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == cls:
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == name:
                    item.decorator_list = []
                    ns = {'time': time}
                    exec(compile(ast.Module(body=[item], type_ignores=[]), 'main', 'exec'), ns)
                    return ns[name]
    raise LookupError(name)


class CardState(unittest.TestCase):
    state = staticmethod(static_method('_card_state'))

    def test_a_few_channels_without_guide_is_still_good(self):
        self.assertEqual(self.state(1, 1, 98.5, 0), ('GOOD', 'good'))

    def test_low_coverage_is_partial(self):
        self.assertEqual(self.state(1, 1, 76.0, 0), ('PARTIAL', 'partial'))

    def test_missing_feed_in_a_group_is_partial(self):
        self.assertEqual(self.state(5, 6, 100.0, 0), ('PARTIAL', 'partial'))

    def test_stale_feed(self):
        self.assertEqual(self.state(3, 3, 95.0, 1), ('OLD FEED', 'old'))

    def test_offline_and_syncing(self):
        self.assertEqual(self.state(0, 1, 0.0, 0), ('OFFLINE', 'bad'))
        self.assertEqual(self.state(0, 1, 0.0, 0, True), ('SYNCING', 'partial'))


class Headline(unittest.TestCase):
    head = staticmethod(static_method('_headline'))

    def test_priorities(self):
        self.assertEqual(self.head(True, True, ['bad'])[1], 'partial')
        self.assertEqual(self.head(False, True, [])[1], 'bad')
        self.assertEqual(self.head(False, False, ['good', 'bad', 'bad']), ('● 2 sources offline', 'bad'))
        self.assertEqual(self.head(False, False, ['old', 'good']), ('● 1 feed out of date', 'old'))
        self.assertEqual(self.head(False, False, ['good', 'partial']), ('● All sources online', 'good'))


class NextImport(unittest.TestCase):
    nxt = staticmethod(static_method('_next_import'))

    def test_off(self):
        self.assertEqual(self.nxt(False, 13, 15, 0), ('OFF', 'Turn on in Settings'))

    def test_countdown_today_and_tomorrow(self):
        day = 1796860800  # 2026-12-10 00:00 UTC
        value, note = self.nxt(True, 13, 15, day + 11 * 3600 + 40 * 60)
        self.assertEqual(note, 'daily • in 1h 35m')
        self.assertEqual(value, time.strftime('%H:%M', time.localtime(day + 13 * 3600 + 15 * 60)))
        _value, note = self.nxt(True, 13, 15, day + 13 * 3600 + 15 * 60)
        self.assertEqual(note, 'daily • in 24h 00m')
        _value, note = self.nxt(True, 13, 15, day + 13 * 3600 + 10 * 60)
        self.assertEqual(note, 'daily • in 5m')

    def test_bad_time(self):
        self.assertEqual(self.nxt(True, 'x', 15, 0), ('—', 'time not set'))


class Layout(unittest.TestCase):
    def test_four_tiles_eight_cards_five_tabs(self):
        self.assertIn('range(4)', MAIN)
        for name in ('nav_overview', 'nav_sources', 'nav_mapping', 'nav_tools', 'settings_btn'):
            self.assertIn('name="%s"' % name, MAIN)
        self.assertEqual(MAIN.count('_source_card_skin('), 9)  # def + 8 cards

    def test_new_skin_name_ignores_old_external_skins(self):
        self.assertIn('self.skinName = ["EPGManagerHomeV2"]', MAIN)
        self.assertNotIn('mandatoryWidgets', MAIN)

    def test_every_direct_feed_has_a_card(self):
        for stem in ('morocco', 'bein', 'elcinema', 'osn', 'sport24', 'dubaiplus', 'aljazeera', 'alkass',
                     'tabie', 'tunisiatv', 'shahid', 'rotana', 'stctv', 'starzplay'):
            self.assertIn('"ext_epgscrapers_%s"' % stem, MAIN)

    def test_tools_menu_and_keys(self):
        for key in ('"info": self.open_tools', '"menu": self.open_settings', '"5": lambda: self._nav_open(4)'):
            self.assertIn(key, MAIN)
        for action in ('import', 'native_import', 'system', 'zero', 'duplicates', 'update', 'logs'):
            self.assertIn('"%s"' % action, MAIN)

    def test_mapping_totals_load_in_background(self):
        self.assertIn('threading.Thread(target=worker', MAIN)
        self.assertIn('int(time.time() // 60)', MAIN)

    def test_skin_positions_fit_1080p(self):
        import re
        for x, y, w, h in re.findall(r'position="(\d+),(\d+)" size="(\d+),(\d+)"', MAIN):
            self.assertLessEqual(int(x) + int(w), 1920)
            self.assertLessEqual(int(y) + int(h), 1080)


class OfficialCountsCache(unittest.TestCase):
    def setUp(self):
        src = (PLUGIN / 'core/srp_channel_map.py').read_text(encoding='utf-8')
        tree = ast.parse(src)
        fns = [n for n in tree.body if isinstance(n, ast.FunctionDef)
               and n.name in ('_cached_official_counts', '_read_json', '_write_json')]
        self.tmp = tempfile.mkdtemp()
        self.calls = []
        reg = os.path.join(self.tmp, 'sat.json')
        Path(reg).write_text(json.dumps({'services': [{'ref': '1:0:1:1:1:1:0:0:0:0:'}]}), encoding='utf-8')
        self.map = os.path.join(self.tmp, 'rytec.channels.xml')
        Path(self.map).write_text('<channels/>', encoding='utf-8')

        class Registry(object):
            SAT_PATH = reg
            IPTV_PATH = os.path.join(self.tmp, 'missing.json')

            @staticmethod
            def canonical_service_ref(ref):
                return ref

        def parse(path):
            self.calls.append(path)
            return {'id.ma': ['1:0:1:1:1:1:0:0:0:0:']}

        self.ns = {'os': os, 'json': json, 'channel_registry': Registry, 'parse_channels_xml': parse,
                   '_OFFICIAL_COUNTS': {}, 'OFFICIAL_COUNTS_PATH': os.path.join(self.tmp, 'counts.json'),
                   'log': type('L', (), {'debug': staticmethod(lambda *a, **k: None)})}
        exec(compile(ast.Module(body=fns, type_ignores=[]), 'srp', 'exec'), self.ns)

    def test_counts_survive_a_gui_restart(self):
        first = self.ns['_cached_official_counts'](self.map)
        self.assertEqual(first['channels'], 1)
        self.ns['_OFFICIAL_COUNTS'].clear()          # new GUI session
        self.assertEqual(self.ns['_cached_official_counts'](self.map), first)
        self.assertEqual(len(self.calls), 1)

    def test_changed_registry_is_recounted(self):
        self.ns['_cached_official_counts'](self.map)
        self.ns['_OFFICIAL_COUNTS'].clear()
        os.utime(self.map, (1, 1))
        self.ns['_cached_official_counts'](self.map)
        self.assertEqual(len(self.calls), 2)


class HomeWording(unittest.TestCase):
    def test_single_problem_is_named(self):
        head = static_method('_headline')
        self.assertEqual(head(False, False, ['good', 'old'], ['beIN', 'Rotana / STC']),
                         ('● Rotana / STC feed is out of date', 'old'))
        self.assertEqual(head(False, False, ['bad'], ['OSN']), ('● OSN is offline', 'bad'))

    def test_health_ignores_optional_system_check_warnings(self):
        state = static_method('_health_state')
        self.assertEqual(state(True, True, 'PASS', 0), ('GOOD', 'good'))
        self.assertEqual(state(True, True, 'UNKNOWN', 0), ('GOOD', 'good'))
        self.assertEqual(state(False, True, 'PASS', 0), ('FAILED', 'bad'))
        self.assertEqual(state(True, True, 'FAIL', 0), ('CHECK', 'partial'))
        self.assertEqual(state(True, True, 'PASS', 2), ('CHECK', 'partial'))
        self.assertEqual(state(True, False, '', 0), ('NO IMPORT', 'partial'))

    def test_ready_line(self):
        ready = static_method('_ready_detail')
        self.assertEqual(ready({'message': 'EPG import completed; skipped unavailable: Tabie QMC'}, {}),
                         'Last run skipped: Tabie QMC')
        self.assertEqual(ready({}, {'failed_events': 0}), 'Last import finished with no errors')
        self.assertEqual(ready({}, {'failed_events': 12}), '12 programmes could not be imported')
        self.assertEqual(ready({}, {}), 'Press YELLOW to import the guide now')

    def test_import_note_says_today(self):
        note = static_method('_import_note')
        self.assertEqual(note({'timestamp': time.time()})[:len('programmes • today ')], 'programmes • today ')
        self.assertTrue(note({'timestamp': time.time() - 86400}).startswith('programmes • yesterday '))
        self.assertEqual(note({}), 'No import yet')

    def test_duration(self):
        dur = static_method('_duration')
        self.assertEqual(dur(310.6), '5m 10s')
        self.assertEqual(dur(42), '42s')
        self.assertEqual(dur(None), '')


class Rc89Package(unittest.TestCase):
    def test_version_strings(self):
        self.assertIn('__version__ = "2026.12.10-rc89"', (PLUGIN / 'version.py').read_text(encoding='utf-8'))
        self.assertIn('Version: 2026.12.10-rc89', (PLUGIN.parent / 'CONTROL/control').read_text(encoding='utf-8'))

    def test_manifest_matches_files_and_drops_old_changelogs(self):
        listed = set((PLUGIN / 'PACKAGE_MANIFEST.txt').read_text(encoding='utf-8').split())
        files = set(str(p.relative_to(PLUGIN)).replace(os.sep, '/') for p in PLUGIN.rglob('*')
                    if p.is_file() and '__pycache__' not in p.parts)
        self.assertEqual(listed, files)
        self.assertEqual([f for f in files if f.startswith('CHANGELOG')], ['CHANGELOG-rc89.txt'])


if __name__ == '__main__':
    unittest.main()
