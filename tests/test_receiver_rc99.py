"""rc93-rc99: speed fixes + simple Mapping screen + theme polish (registry RAM cache, partial IPTV refresh, async ID status)."""
import os
from pathlib import Path
import sys
import tempfile
import time
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'source/receiver/rc99'
PLUGIN = BASE / 'EPGManager'


def _load():
    for name in list(sys.modules):
        if name == 'EPGManager' or name.startswith('EPGManager.'):
            del sys.modules[name]
    pkg = types.ModuleType('EPGManager')
    pkg.__path__ = [str(PLUGIN)]
    sys.modules['EPGManager'] = pkg
    import EPGManager.core.channel_registry as registry
    import EPGManager.core.channel_mapper as mapper
    return registry, mapper


def _iptv(n, host='example.invalid'):
    return '#SERVICE 4097:0:1:%X:0:0:0:0:0:0:http%%3a//%s/%d:Chan %d\n#DESCRIPTION Chan %d\n' % (n, host, n, n, n)


class PartialIptvRefresh(unittest.TestCase):
    def setUp(self):
        self.registry, self.mapper = _load()
        self.tmp = tempfile.mkdtemp()
        with open(os.path.join(self.tmp, 'bouquets.tv'), 'w') as fh:
            fh.write('#NAME Bouquets (TV)\n'
                     '#SERVICE 1:7:1:0:0:0:0:0:0:0:FROM BOUQUET "userbouquet.a.tv" ORDER BY bouquet\n'
                     '#SERVICE 1:7:1:0:0:0:0:0:0:0:FROM BOUQUET "userbouquet.live.tv" ORDER BY bouquet\n')
        self._write('userbouquet.a.tv', '#NAME Big list\n' + ''.join(_iptv(i) for i in range(1, 40)))
        self._write('userbouquet.live.tv', '#NAME Live\n' + _iptv(100) + _iptv(101))
        self.path = os.path.join(self.tmp, 'iptv_registry.json')

    def _write(self, name, text, bump=0):
        p = os.path.join(self.tmp, name)
        with open(p, 'w') as fh:
            fh.write(text)
        if bump:
            st = os.stat(p)
            os.utime(p, (st.st_atime, st.st_mtime + bump))

    def load(self):
        return self.registry.load_iptv_registry(self.tmp, path=self.path)

    def test_full_then_cached(self):
        rows, rebuilt = self.load()
        self.assertTrue(rebuilt)
        self.assertEqual(len(rows), 41)
        rows2, rebuilt2 = self.load()
        self.assertFalse(rebuilt2)
        self.assertEqual(len(rows2), 41)

    def test_rewrite_with_same_channels_does_not_rewrite_registry(self):
        self.load()
        before = os.stat(self.path).st_mtime_ns
        self._write('userbouquet.live.tv', '#NAME Live\n' + _iptv(100) + _iptv(101), bump=5)
        calls = []
        orig = self.mapper.scan_bouquets
        self.mapper.scan_bouquets = lambda *a, **k: calls.append(1) or orig(*a, **k)
        try:
            rows, _ = self.load()
        finally:
            self.mapper.scan_bouquets = orig
        self.assertEqual(calls, [], 'full rescan must not run')
        self.assertEqual(len(rows), 41)
        self.assertEqual(os.stat(self.path).st_mtime_ns, before)
        # The new signature is remembered: the next call is a plain cache hit.
        _rows, rebuilt = self.load()
        self.assertFalse(rebuilt)

    def test_changed_channels_update_only_that_bouquet(self):
        self.load()
        self._write('userbouquet.live.tv', '#NAME Live\n' + _iptv(100) + _iptv(102) + _iptv(103), bump=5)
        rows, rebuilt = self.load()
        self.assertTrue(rebuilt)
        live = sorted(r['name'] for r in rows if r['bouquet_file'] == 'userbouquet.live.tv')
        self.assertEqual(live, ['Chan 100', 'Chan 102', 'Chan 103'])
        self.assertEqual(len(rows), 39 + 3)
        # Written to disk: a fresh process reads the same rows.
        self.registry._REGISTRY_MEM.clear()
        rows2, rebuilt2 = self.load()
        self.assertFalse(rebuilt2)
        self.assertEqual(len(rows2), 42)

    def test_changed_files_helper(self):
        old = [['/e/a.tv', 1, 10], ['/e/b.tv', 1, 10], ['/e/gone.tv', 1, 1]]
        new = [['/e/a.tv', 1, 10], ['/e/b.tv', 2, 10], ['/e/new.tv', 1, 1]]
        self.assertEqual(self.registry.changed_bouquet_files(old, new), ['b.tv', 'gone.tv', 'new.tv'])

    def test_many_changes_fall_back_to_full_scan(self):
        cached = {'version': 4, 'services': [], 'signature': [['/x/%d.tv' % i, 1, 1] for i in range(30)]}
        sig = [['/x/%d.tv' % i, 2, 1] for i in range(30)]
        self.assertIsNone(self.registry._iptv_partial_refresh(self.tmp, cached, sig, self.path))


class RegistryMemory(unittest.TestCase):
    def setUp(self):
        self.registry, _ = _load()

    def test_cache_follows_file_revision(self):
        fd, path = tempfile.mkstemp(suffix='.json')
        os.write(fd, b'{"a": 1}'); os.close(fd)
        self.assertEqual(self.registry.read_registry_cached(path), {'a': 1})
        with open(path, 'w') as fh:
            fh.write('{"a": 22}')
        st = os.stat(path)
        os.utime(path, (st.st_atime, st.st_mtime + 3))
        self.assertEqual(self.registry.read_registry_cached(path), {'a': 22})

    def test_release_only_when_memory_is_short(self):
        self.registry._REGISTRY_MEM['x'] = (1, {})
        self.registry._mem_available_mb = lambda: 900
        self.assertFalse(self.registry.release_memory())
        self.assertIn('x', self.registry._REGISTRY_MEM)
        self.registry._mem_available_mb = lambda: 120
        self.assertTrue(self.registry.release_memory())
        self.assertEqual(self.registry._REGISTRY_MEM, {})

    def test_live_refs_side_file(self):
        tmp = tempfile.mkdtemp()
        reg = os.path.join(tmp, 'reg.json'); side = os.path.join(tmp, 'refs.json')
        ref = '4097:0:1:1:0:0:0:0:0:0:http%3a//example.invalid/1:A'
        with open(reg, 'w') as fh:
            fh.write('{"services": [{"ref": "%s"}]}' % ref)
        refs = self.registry.live_canonical_refs((reg,), side)
        self.assertEqual(len(refs), 1)
        self.assertTrue(os.path.exists(side))
        # A new process reads the side file, not the registry.
        self.registry._REFS_MEM.clear(); self.registry._REGISTRY_MEM.clear()
        calls = []
        orig = self.registry.read_registry_cached
        self.registry.read_registry_cached = lambda p: calls.append(p) or orig(p)
        try:
            self.assertEqual(self.registry.live_canonical_refs((reg,), side), refs)
            self.assertEqual(calls, [])
            with open(reg, 'w') as fh:
                fh.write('{"services": [{"ref": "%s"}, {"ref": "%s"}]}' % (ref, ref.replace('/1:A', '/2:B')))
            st = os.stat(reg); os.utime(reg, (st.st_atime, st.st_mtime + 3))
            self.assertEqual(len(self.registry.live_canonical_refs((reg,), side)), 2)
            self.assertEqual(calls, [reg])
        finally:
            self.registry.read_registry_cached = orig

    def test_live_refs_rereads_only_the_changed_registry(self):
        tmp = tempfile.mkdtemp()
        sat = os.path.join(tmp, 'sat.json'); iptv = os.path.join(tmp, 'iptv.json'); side = os.path.join(tmp, 'refs.json')
        with open(sat, 'w') as fh:
            fh.write('{"services": [{"ref": "1:0:1:1:2:3:0:0:0:0:"}]}')
        with open(iptv, 'w') as fh:
            fh.write('{"services": [{"ref": "4097:0:1:1:0:0:0:0:0:0:http%3a//example.invalid/1:A"}]}')
        self.assertEqual(len(self.registry.live_canonical_refs((sat, iptv), side)), 2)
        self.registry._REFS_MEM.clear(); self.registry._REGISTRY_MEM.clear()
        st = os.stat(sat); os.utime(sat, (st.st_atime, st.st_mtime + 3))
        calls = []
        orig = self.registry.read_registry_cached
        self.registry.read_registry_cached = lambda p: calls.append(p) or orig(p)
        try:
            self.assertEqual(len(self.registry.live_canonical_refs((sat, iptv), side)), 2)
        finally:
            self.registry.read_registry_cached = orig
        self.assertEqual(calls, [sat])

    def test_lamedb_rewrite_with_same_content_keeps_signature(self):
        tmp = tempfile.mkdtemp()
        db = os.path.join(tmp, 'lamedb')
        with open(db, 'w') as fh:
            fh.write('eDVB services /4/\ntransponders\nend\n')
        one = self.registry._content_signature([db])
        with open(db, 'w') as fh:
            fh.write('eDVB services /4/\ntransponders\nend\n')
        st = os.stat(db); os.utime(db, (st.st_atime, st.st_mtime + 30))
        self.assertEqual(self.registry._content_signature([db]), one)
        with open(db, 'w') as fh:
            fh.write('eDVB services /4/\ntransponders\nX\nend\n')
        self.assertNotEqual(self.registry._content_signature([db]), one)

    def test_canonical_cache_holds_large_receivers(self):
        self.assertGreaterEqual(self.registry._CANON_CACHE_MAX, 200000)


class Wiring(unittest.TestCase):
    def text(self, rel):
        return (PLUGIN / rel).read_text(encoding='utf-8')

    def test_first_use_check_runs_in_worker(self):
        src = self.text('core/first_use_remote_mapping.py')
        head, worker = src.split('def ensure_async', 1)[1].split('def worker():', 1)
        self.assertNotIn('not needs_bootstrap()', head)
        self.assertIn('if not force and not needs_bootstrap():', worker)

    def test_id_status_loads_in_thread(self):
        src = self.text('ui/id_monitor.py')
        self.assertIn('threading.Thread(target=worker, daemon=True).start()', src)
        self.assertIn('self.onLayoutFinish.append(self._load)', src)
        self.assertIn('def _compute(self):', src)
        self.assertIn('if wanted and sid not in wanted:', src.split('def _map_states', 1)[1].split('def _load', 1)[0])

    def test_mapping_suggestions_async(self):
        src = self.text('ui/channel_mapping.py')
        self.assertIn('def _start_suggest_job', src)
        self.assertIn('finding EPG matches', src)

    def test_version(self):
        self.assertIn('__version__ = "2026.12.22-rc99"', self.text('version.py'))
        self.assertIn('Version: 2026.12.22-rc99', (BASE / 'CONTROL/control').read_text(encoding='utf-8'))

    def test_manifest_matches_files(self):
        listed = set(self.text('PACKAGE_MANIFEST.txt').split())
        files = set(str(p.relative_to(PLUGIN)).replace(os.sep, '/') for p in PLUGIN.rglob('*')
                    if p.is_file() and '__pycache__' not in p.parts)
        self.assertEqual(listed, files)


class SimpleMapping(unittest.TestCase):
    def text(self, rel):
        return (PLUGIN / rel).read_text(encoding='utf-8')

    @staticmethod
    def _method(src, name):
        start = src.index('    def %s(' % name)
        rest = src[start + 10:]
        ends = [i for i in (rest.find('\n    def '), rest.find('\n    @')) if i >= 0]
        return src[start:start + 10 + min(ends or [len(rest)])].rstrip()

    def test_shared_logic_is_identical_to_advanced_screen(self):
        engine = self.text('core/simple_mapping_engine.py')
        advanced = self.text('ui/channel_mapping.py')
        for name in ('_cross_source_suggestion_candidates', '_mapping_info_rank', '_ref_lookup_keys',
                     '_mapping_infos_for_ref', '_primary_mapping_info_for_ref', '_guide_strength',
                     '_single_owner_source_item', '_rebuild_mapping_cache', '_auto_allowed_source_ids',
                     '_trusted_local_auto_source_ids', '_source_label', '_refresh_ignored_ref_keys'):
            self.assertEqual(self._method(engine, name), self._method(advanced, name), name)

    def test_mapping_tab_opens_simple_screen(self):
        src = self.text('ui/main.py').split('def open_channel_mapping', 1)[1].split('\n    def ', 1)[0]
        self.assertIn('SimpleMappingScreen', src)
        self.assertIn('ChannelMappingScreen', src)  # fallback

    def test_heavy_work_only_in_worker(self):
        src = self.text('ui/simple_mapping.py')
        worker = src.split('def _worker(self):', 1)[1].split('\n    def ', 1)[0]
        self.assertIn('self.engine.matches(', worker)
        self.assertEqual(src.count('self.engine.matches('), 1)
        self.assertIn('self.engine.load()', worker)
        self.assertIn('ChannelList.entry(r, 46) for r in rows', worker)

    def test_provider_countries_cached_and_copied(self):
        _load()
        from EPGManager.core import programme_feed_policy as pfp
        one = pfp.provider_countries('beIN Sports MENA')
        one.add('XX')
        self.assertNotIn('XX', pfp.provider_countries('beIN Sports MENA'))
        pfp._PROVIDER_COUNTRIES_CACHE.clear()
        self.assertEqual(pfp.provider_countries('beIN Sports MENA'), one - {'XX'})

    def test_identity_aliases_not_restatted_every_call(self):
        _load()
        from EPGManager.core import channel_identity_resolver as cir
        cir._load()
        calls = []
        real = cir._signature
        cir._signature = lambda path: calls.append(path) or real(path)
        try:
            for _ in range(50):
                cir._load()
        finally:
            cir._signature = real
        self.assertEqual(calls, [])

    def test_two_step_owners(self):
        src = self.text('ui/simple_mapping.py')
        self.assertIn('self.engine.refine_owners()', src)
        self.assertIn('self._submit("exact", None)', src)
        eng = self.text('core/simple_mapping_engine.py')
        self.assertIn('self._load_owners_fast(snap)', eng.split('def load(', 1)[1].split('\n    def ', 1)[0])

    def test_owner_overlay(self):
        _load()
        from EPGManager.core.simple_mapping_engine import MappingEngine
        e = MappingEngine()
        ref = '1:0:19:1:2:3:4:0:0:0:'
        e._mapped_info_by_ref = {ref: [{'source_id': 'a', 'channel_id': 'x', 'mode': 'srp'}]}
        svc = {'ref': ref, 'name': 'X'}
        self.assertEqual(e.owner(svc)['channel_id'], 'x')
        e._set_owner([ref], {'source_id': 'b', 'channel_id': 'y', 'mode': 'manual'})
        self.assertEqual(e.owner(svc)['channel_id'], 'y')
        e._blocked = set(e._ref_lookup_keys(ref))
        self.assertIsNone(e.owner(svc))
        self.assertTrue(e.is_blocked(ref))


class ThemePolish(unittest.TestCase):
    def text(self, rel):
        return (PLUGIN / rel).read_text(encoding='utf-8')

    def test_rule_is_soft_and_text_readable(self):
        src = self.text('ui/theme.py')
        self.assertIn('RULE = "#3A5A6E"', src)
        self.assertNotIn('#DCE6F2', src)
        self.assertIn('DIM_TEXT = "#B3C6D2"', src)
        self.assertIn('LIST_SELECTED_IDLE', src)

    def test_selection_stays_visible_in_inactive_columns(self):
        src = self.text('ui/simple_mapping.py')
        body = src[src.index('    def set_focus('):src.index('    def current_index(')]
        self.assertIn('setBackgroundColorSelected', body)
        self.assertIn('LIST_SELECTED_IDLE_INT', body)
        # The colour path keeps selection enabled; the fallback is the old rule.
        self.assertLess(body.index('setSelectionEnable(1)'), body.index('setSelectionEnable(1 if on else 0)'))

    def test_titles_use_one_separator(self):
        for p in (PLUGIN / 'ui').glob('*.py'):
            self.assertNotIn('EPG MANAGER  \u2022', p.read_text(encoding='utf-8'), p.name)


class SimpleHome(unittest.TestCase):
    """The pure helpers are run from the source: main.py needs Enigma2."""
    SRC = (PLUGIN / 'ui/main.py').read_text(encoding='utf-8')

    def helper(self, name):
        import textwrap
        start = self.SRC.index('    def %s(' % name)
        rest = self.SRC[start + 8:]
        ends = [i for i in (rest.find('\n    def '), rest.find('\n    @')) if i >= 0]
        ns = {}
        exec(textwrap.dedent(self.SRC[start:start + 8 + min(ends)]), ns)
        return ns[name]

    def test_menu_and_line_keys(self):
        move = self.helper('card_move')
        self.assertEqual(move(0, 'right', 8, 5), 5)
        self.assertEqual(move(0, 'left', 8), 0)
        self.assertEqual(move(3, 'left', 8), 0)
        self.assertEqual(move(3, 'right', 8), 3)
        self.assertEqual(move(8, 'down', 8), 1)
        self.assertEqual(move(1, 'up', 8), 8)
        self.assertEqual(move(4, 'down', 8), 5)
        self.assertEqual(move(4, 'up', 8), 3)

    def test_headline(self):
        head = self.helper('_headline')
        names = ['A', 'B', 'C']
        self.assertEqual(head(False, False, ['good'] * 3, names), ('All sources are up to date', 'good'))
        self.assertEqual(head(False, False, ['good', 'old', 'good'], names), ('B is out of date', 'old'))
        self.assertEqual(head(False, False, ['old', 'old', 'bad'], names), ('C is offline', 'bad'))
        self.assertEqual(head(False, False, ['old', 'old', 'good'], names)[0], '2 sources are out of date')
        self.assertEqual(head(False, True, ['good'] * 3, names)[1], 'bad')

    def test_headline_detail_names_sources(self):
        detail = self.helper('_headline_detail')
        text = detail(['old', 'partial', 'old'], ['A', 'B', 'C'], 7)
        self.assertEqual(text, 'Out of date: A, C.  Partial: B.  7 channels have no guide at the source')
        self.assertEqual(detail(['good'], ['A'], 0), '')

    def test_highlight_is_between_line_and_text(self):
        for name in ('row_focus', 'row_mark'):
            line = [l for l in self.SRC.splitlines() if '<widget name="%s"' % name in l][0]
            self.assertIn('zPosition="1"', line)
        rows = self.SRC.split('def _row_skin(', 1)[1].split("% {", 1)[0]
        for line in rows.splitlines():
            if '<widget' in line:
                self.assertRegex(line, 'zPosition="[23]"')

    def test_repair_line(self):
        state = self.helper('_repair_state')
        self.assertEqual(state({}, False)[0], 'Off')
        self.assertEqual(state({}, True)[0], 'Not yet')
        self.assertEqual(state({}, True, True)[0], 'Working')
        self.assertEqual(state({'ok': True, 'ts': 1, 'fixed_total': 1200}, True), ('Good', 'good', '1,200 channels repaired'))
        self.assertEqual(state({'ok': False, 'ts': 1}, True)[0], 'Check')

    def test_menu_is_short(self):
        self.assertIn('self.skinName = ["EPGManagerHomeV4"]', self.SRC)
        self.assertIn('_NAV_NAMES = ("nav_update", "nav_guide", "nav_channels", "nav_more")', self.SRC)
        for gone in ('url_repair', 'open_zero_epg', 'settings_btn'):
            self.assertNotIn(gone, self.SRC)


class AutoFix(unittest.TestCase):
    def setUp(self):
        _load()
        import EPGManager.core.auto_fix as auto_fix
        import EPGManager.core.mapping_store as mapping_store
        self.fix = auto_fix
        self.dir = tempfile.mkdtemp()
        self.store = mapping_store.MappingStore(os.path.join(self.dir, 'map.json'))
        self.paths = [os.path.join(self.dir, n) for n in ('state', 'undo', 'off')]

    ROW = {'_precision_auto': True, '_precision_confidence': 950, '_suggestion_active': True, '_guide_label': '7d guide',
           '_guide_class': 0, '_guide_hours': 160, 'source_id': 'src', 'channel_id': 'Mbc1', 'display_name': 'MBC1'}

    def test_pick_needs_every_proof(self):
        self.assertEqual(self.fix.pick([self.ROW])[0], 'fix')
        for change in ({'_precision_auto': False}, {'_precision_confidence': 800}, {'_suggestion_active': False},
                       {'_guide_label': ''}, {'_guide_hours': 2}):
            self.assertEqual(self.fix.pick([dict(self.ROW, **change)])[0], 'review', change)
        self.assertEqual(self.fix.pick([dict(self.ROW, _guide_class=3)])[0], 'none')
        self.assertEqual(self.fix.pick([dict(self.ROW, _suggestion_current=True)])[0], 'none')
        self.assertEqual(self.fix.pick([])[0], 'none')

    def test_arabic_place(self):
        def ok(label, name, orbital=None):
            group = {'kind': 'bouquet' if orbital is None else 'sat', 'label': label}
            return self.fix.arabic_place(group, {'name': name, 'orbital': orbital})
        for label, name in (('AR | KIDS 4K', 'CARTOON NETWORK HD'), ('pTV ARABIC', 'DISCOVERY'), ('pTV SPORTS AR', 'ALKASS 1'),
                            ('MAGHR\u00c8BINES (DZ/MA/TN)', 'FRANCE 24'), ('Favourites', 'MBC 1 HD'), ('Favourites', 'Rotana Cinema'),
                            ('AR | EGYPT', 'ON E HD')):
            self.assertTrue(ok(label, name), (label, name))
        for label, name in (('MY MALAYSIA', 'CNN'), ('FR | BEIN', 'BEIN MOVIES 1'), ('pTV TURKEY', 'BEIN MOVIES 1'),
                            ('CANADA ( CA )', 'CBC'), ('Favourites', 'DISCOVERY HD'), ('KR KOREA', 'MBC HD'),
                            ('AR | EGYPT', 'ONE HD')):
            self.assertFalse(ok(label, name), (label, name))
        self.assertTrue(ok('7.0W', 'NAT GEO', -7.0))
        self.assertFalse(ok('19.2E', 'TLC', 19.2))
        self.assertTrue(ok('42.0E', 'AL JAZEERA', 42.0))

    def refs(self, cid):
        return (self.store._data['mappings'].get('src::' + cid) or {}).get('refs') or []

    def test_apply_keeps_the_choices_of_the_user_and_undo(self):
        r = ['1:0:19:%X:1:1:1:0:0:0:' % i for i in range(1, 8)]
        self.store.set('src', 'manual', [r[0]], mode='manual')
        self.store.set('src', 'dead', [r[1], r[2]], mode='auto')
        self.store.block_ref(r[3])
        rec = {'source_id': 'src', 'channel_id': 'Good', 'display_name': 'Good', 'confidence': 950}
        added, count = self.fix.apply(self.store, [dict(rec, refs=[r[0], r[1], r[3], r[4]]),
                                                   dict(rec, channel_id='manual', refs=[r[5]])])
        self.assertEqual(count, 2)
        self.assertEqual(sorted(self.refs('good')), sorted([r[1], r[4]]))
        self.assertEqual(self.refs('manual'), [r[0]])
        self.assertEqual(self.refs('dead'), [r[2]])
        self.fix._write(self.paths[1], {'added': added})
        self.fix._write(self.paths[0], {'fixed_total': 2, 'signature': 'x'})
        self.assertEqual(self.fix.undo(self.store, *self.paths), 2)
        self.assertEqual(self.refs('good'), [])
        self.assertEqual(self.refs('manual'), [r[0]])
        self.assertFalse(self.fix.enabled(self.paths[2]))
        self.assertTrue(self.fix.set_enabled(True, self.paths[2]))

    def test_second_run_changes_nothing(self):
        ref = '4097:0:1:7:0:0:0:0:0:0:http%3a//example.invalid/7:MBC 1'
        rec = {'source_id': 'src', 'channel_id': 'Mbc1', 'display_name': 'MBC1', 'confidence': 950, 'refs': [ref]}
        self.assertEqual(self.fix.apply(self.store, [rec])[1], 1)
        self.assertEqual(self.fix.apply(self.store, [rec]), ({}, 0))
        import EPGManager.core.simple_mapping_engine as sme
        engine = sme.MappingEngine()
        engine.store = self.store
        engine._auto_allowed_source_ids = lambda: {'src'}
        self.assertEqual(engine.owner({'ref': ref})['channel_id'], 'mbc1')
        engine._saved_auto = None
        engine._auto_allowed_source_ids = lambda: set()
        self.assertIsNone(engine.owner({'ref': ref}))

    def test_analyse(self):
        row, store = self.ROW, self.store

        class Engine(object):
            groups = [{'kind': 'bouquet', 'key': 'a', 'label': 'AR | MBC'}, {'kind': 'bouquet', 'key': 'b', 'label': 'DE | TV'}]
            data = {'a': [('MBC 1', 1), ('MBC 1', 2), ('MBC 1', 1), ('Dead', 3), ('Owned', 4)], 'b': [('Discovery', 5)]}

            def __init__(self):
                self.store = store

            def services(self, g):
                return [{'name': n, 'ref': '1:0:19:%X:1:1:1:0:0:0:' % i} for n, i in self.data[g['key']]]

            def is_blocked(self, ref):
                return False

            def owner(self, s):
                return {'Dead': {'source_id': 's', 'channel_id': 'dead'}, 'Owned': {'source_id': 's', 'channel_id': 'x'}}.get(s['name'])

            def _guide_strength(self, sid, cid):
                return (3, 0, True) if cid == 'dead' else (0, 100, True)

            def matches(self, s, limit=8):
                return [dict(row)]
        report, records = self.fix.analyse(Engine())
        self.assertEqual((report['channels'], report['with_guide'], report['dead'], report['fix'], report['none']), (5, 1, 1, 3, 1))
        self.assertEqual(len(records), 1)
        self.assertEqual(len(records[0]['refs']), 3)

    def test_live_index(self):
        index = {'_format': 2, 'rows': [{'source_id': 'on', 'channel_id': 'a'}, {'source_id': 'off', 'channel_id': 'a'},
                                        {'source_id': 'on', 'channel_id': 'dead'}], 'buckets': {'x': [0, 1, 2], 'y': [1]}}
        out = self.fix.live_index(index, {'on'}, lambda s, c: (3, 0, True) if c == 'dead' else (0, 90, True))
        self.assertEqual(out['buckets'], {'x': [0]})

    def test_identity_lookup(self):
        import EPGManager.core.smartmatch_ai as ai
        rows = [{'id': 'A', 'aliases': ['Al Jazeera']}, {'id': 'B', 'aliases': ['Al Jazeera Documentary', 'M6']}]
        ai.identities = lambda: rows
        self.assertEqual(ai.identify('AL JAZEERA HD')['id'], 'A')
        self.assertEqual(ai.identify('Al Jazeera Documentary')['id'], 'B')
        self.assertEqual(ai.identify('X Al Jazeera')['id'], 'A')
        self.assertIsNone(ai.identify('M6 Boutique'))
        self.assertIsNone(ai.identify(''))


if __name__ == '__main__':
    unittest.main()
