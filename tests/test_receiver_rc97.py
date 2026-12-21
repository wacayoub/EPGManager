"""rc93-rc97: speed fixes + simple Mapping screen + theme polish (registry RAM cache, partial IPTV refresh, async ID status)."""
import os
from pathlib import Path
import sys
import tempfile
import time
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'source/receiver/rc97'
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
        self.assertIn('__version__ = "2026.12.21-rc97"', self.text('version.py'))
        self.assertIn('Version: 2026.12.21-rc97', (BASE / 'CONTROL/control').read_text(encoding='utf-8'))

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


class StatusBadges(unittest.TestCase):
    def test_warning_badges_are_solid(self):
        src = (PLUGIN / 'ui/main.py').read_text(encoding='utf-8')
        body = src[src.index('    def _set_card('):src.index('    def _direct_card(')]
        self.assertIn('self._set_fg("card%d_status" % idx, theme.BG)', body)
        self.assertIn('self._set_bg("card%d_status" % idx, color)', body)
        self.assertIn('theme.BADGE_BG', body)

    def test_badge_fits_and_uses_skin_safe_font(self):
        src = (PLUGIN / 'ui/main.py').read_text(encoding='utf-8')
        self.assertIn('size="150,34" font="Regular;19"', src)
        self.assertNotIn('"Bold;', src)


if __name__ == '__main__':
    unittest.main()
