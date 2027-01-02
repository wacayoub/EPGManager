"""rc93-rc125: speed fixes + My channels + theme polish (registry RAM cache, partial IPTV refresh, async ID status)."""
import os
from pathlib import Path
import sys
import tempfile
import time
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'source/receiver/rc125'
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

    def test_a_channel_of_a_source_is_read_in_the_background(self):
        self.assertIn('self.worker.submit("schedule", lambda: guide_now.schedule(', self.text('ui/source_channel.py'))
        self.assertIn('self.worker.submit("details", work', self.text('ui/sources.py'))

    def test_version(self):
        self.assertIn('__version__ = "2027.01.02-rc125"', self.text('version.py'))
        self.assertIn('Version: 2027.01.02-rc125', (BASE / 'CONTROL/control').read_text(encoding='utf-8'))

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

    def test_mapping_tab_opens_simple_screen(self):
        src = self.text('ui/main.py').split('def open_channel_mapping', 1)[1].split('\n    def ', 1)[0]
        self.assertIn('SatellitesScreen', src)
        self.assertNotIn('ChannelMappingScreen', src)

    def test_heavy_work_only_in_worker(self):
        src = self.text('ui/satellite_channels.py')
        self.assertEqual(src.count('engine.matches('), 1)
        self.assertIn('self.worker.submit("matches", lambda: (ref, engine.matches(', src)
        self.assertIn('self.worker.submit("load", self._load, 0)', self.text('ui/satellites.py'))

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
        src = self.text('ui/satellites.py')
        self.assertIn('self.engine.refine_owners()', src)
        self.assertIn('self.worker.submit("exact", self._exact, 4)', src)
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
        self.assertIn('RULE = "#4A4F5A"', src)
        self.assertNotIn('#DCE6F2', src)
        self.assertIn('DIM_TEXT = "#B0B5BF"', src)
        self.assertIn('LIST_SELECTED_IDLE', src)

    def test_titles_use_one_separator(self):
        for p in (PLUGIN / 'ui').glob('*.py'):
            self.assertNotIn('EPG MANAGER  \u2022', p.read_text(encoding='utf-8'), p.name)


class RightPicon(unittest.TestCase):
    """rc125: the numbers of a channel can carry the logo of another one."""
    @staticmethod
    def png(path, box, filters=(0,)):
        import struct
        import zlib
        wide, high, raw = 44, 24, b''
        last = bytearray(wide * 4)
        for y in range(high):
            line = bytearray()
            for x in range(wide):
                line += bytes((200, 10, 10, 255 if box[0] <= x < box[2] and box[1] <= y < box[3] else 0))
            kind = filters[y % len(filters)]
            left = lambda i: line[i - 4] if i >= 4 else 0
            corner = lambda i: last[i - 4] if i >= 4 else 0

            def guess(i):
                a, b, c = left(i), last[i], corner(i)
                p = a + b - c
                return min((abs(p - a), 0, a), (abs(p - b), 1, b), (abs(p - c), 2, c))[2]
            minus = {0: lambda i: 0, 1: left, 2: lambda i: last[i], 3: lambda i: (left(i) + last[i]) >> 1, 4: guess}[kind]
            raw += bytes((kind,)) + bytes((line[i] - minus(i)) & 255 for i in range(len(line)))
            last = line
        chunk = lambda name, body: struct.pack('>I', len(body)) + name + body + struct.pack('>I', zlib.crc32(name + body))
        path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', wide, high, 8, 6, 0, 0, 0)) +
                         chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))

    def setUp(self):
        import tempfile
        _load()
        from EPGManager.core import picon_shape
        self.shape = picon_shape
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(picon_shape._CHECKED.clear)
        picon_shape._CHECKED.clear()
        self.root = Path(folder.name)
        (self.root / 'picon/logos').mkdir(parents=True)
        self.numbered = str(self.root / 'picon/1_0_1.png')
        self.named = str(self.root / 'picon/logos/beinseries2.png')

    def test_every_kind_of_line_is_read(self):
        one, two = self.root / 'a.png', self.root / 'b.png'
        self.png(one, (4, 4, 30, 20))
        self.png(two, (4, 4, 30, 20), (0, 1, 2, 3, 4))
        self.assertEqual(self.shape.grid(str(one)), self.shape.grid(str(two)))
        self.assertAlmostEqual(self.shape.alike(self.shape.grid(str(one)), self.shape.grid(str(two))), 1.0)
        (self.root / 'c.png').write_bytes(b'not a picture')
        self.assertIsNone(self.shape.grid(str(self.root / 'c.png')))

    def test_a_logo_of_another_channel_is_replaced(self):
        self.png(Path(self.numbered), (0, 0, 12, 24))
        self.png(Path(self.named), (20, 6, 44, 18))
        self.assertEqual(self.shape.known(self.numbered, 'beIN SERIES 2 HD'), self.numbered)
        self.assertEqual(self.shape.check(self.numbered, 'beIN SERIES 2 HD', (str(self.root),)).replace('\\', '/'), self.named.replace('\\', '/'))
        self.assertEqual(self.shape.known(self.numbered, 'beIN SERIES 2 HD').replace('\\', '/'), self.named.replace('\\', '/'))

    def test_the_same_logo_and_short_names_stay(self):
        self.png(Path(self.numbered), (4, 4, 40, 20))
        self.png(Path(self.named), (5, 4, 40, 19))
        self.assertEqual(self.shape.check(self.numbered, 'beIN SERIES 2', (str(self.root),)), self.numbered)
        for name in ('NTV', 'SBC HD', 'Red TV', '', None):
            self.assertEqual(self.shape.file_names(name), [], name)

    def test_missing_or_broken_picture(self):
        self.png(Path(self.named), (5, 4, 40, 19))
        Path(self.numbered).write_bytes(b'\x89PNG\r\n\x1a\nbroken')
        self.assertEqual(self.shape.check(self.numbered, 'beIN SERIES 2', (str(self.root),)), self.numbered)
        self.assertEqual(self.shape.check('', 'beIN SERIES 2', (str(self.root),)).replace('\\', '/'), self.named.replace('\\', '/'))


class SimpleHome(unittest.TestCase):
    """The pure helpers are run from the source: main.py needs Enigma2."""
    SRC = (PLUGIN / 'ui/main.py').read_text(encoding='utf-8')

    def helper(self, name):
        import textwrap
        start = self.SRC.index('    def %s(' % name)
        rest = self.SRC[start + 8:]
        ends = [i for i in (rest.find('\n    def '), rest.find('\n    @')) if i >= 0]
        ns = {'T': lambda text: text, 'num': '{:,}'.format, 'i18n': None}
        exec(textwrap.dedent(self.SRC[start:start + 8 + min(ends)]), ns)
        return ns[name]

    def test_headline(self):
        head, now = self.helper('_headline'), 1000000000
        good = {'ok': True, 'timestamp': now - 3600}
        self.assertEqual(head(False, good, False, 3924, now), ('3,924', 'channels with a guide', 'good'))
        self.assertEqual(head(True, good, False, 1, now)[0], 'Updating')
        self.assertEqual(head(False, {}, False, 0, now)[1], 'load your guide')
        self.assertEqual(head(False, dict(good, ok=False), False, 1, now)[2], 'bad')
        self.assertEqual(head(False, good, True, 1, now)[2], 'bad')
        self.assertEqual(head(False, dict(good, timestamp=now - 3 * 86400), False, 1, now)[1], '3 days old')

    def test_status_line(self):
        line = self.helper('_status')
        self.assertEqual(line([], [], True, '13:15'), 'Everything is up to date.  Next update at 13:15.')
        self.assertIn('see Settings', line([], [], True, ''))
        self.assertIn('repair is off', line([], [], False, '13:15'))
        self.assertEqual(line(['A', 'B', 'C', 'D'], ['E'], True, '13:15'), 'Offline: E.  Late: A, B, C +1.  Next update at 13:15.')

    def test_last_update_in_calendar_days(self):
        import time
        when = self.helper('_updated')
        when.__globals__['time'] = time
        noon = time.mktime((2026, 12, 24, 12, 0, 0, 0, 0, -1))
        self.assertEqual(when(noon - 2 * 3600, noon), 'Updated 10:00')
        self.assertEqual(when(noon - 14 * 3600, noon), 'Updated yesterday')
        self.assertEqual(when(noon - 37 * 3600, noon), '2 days ago')

    def test_real_logo_comes_from_the_receiver(self):
        _load()
        from EPGManager.core import source_logo
        rows = {'ext_epgscrapers_osn::mbc1.ae@sd': {'refs': ['4097:0:1:A:B:C:D:0:0:0:x', '1:0:19:1:2:3:4:0:0:0:']}}
        disk = {'/media/hdd/piconProv/BEIN.png', '/picon/1_0_1_1_2_3_4_0_0_0.png'}
        find = lambda name: source_logo.find('ext_epgscrapers_' + name, lambda: rows, exists=disk.__contains__)
        self.assertEqual(find('bein'), '/media/hdd/piconProv/BEIN.png')
        self.assertEqual(find('shahid'), '/picon/1_0_1_1_2_3_4_0_0_0.png')
        self.assertEqual(find('osn'), '')
        self.assertEqual(find('elcinema'), '')

    def test_ring(self):
        ring = self.helper('_ring_words')
        self.assertEqual(ring({}, 79, 20), (79, 'of IDs have a guide'))
        self.assertEqual(ring({'running': True, 'percent': 72}, 79, 20), (72, 'Updating'))
        self.assertEqual(ring({}, 0, 0), (0, 'No data yet'))
        self.assertEqual([self.helper('_minutes')(x) for x in (0, 20, 1241)], ['', '1 min', '21 min'])

    def test_every_button_has_its_result(self):
        panel = self.helper('_panel')
        panel.__globals__.update(dict(zip(('UPDATE', 'CHANNELS', 'SOURCES', 'SETTINGS'), range(4))), __version__='1-rc9',
                                 i18n=types.SimpleNamespace(NAMES={'fr': 'Fran\u00e7ais'}, current=lambda: 'fr'))
        page = types.SimpleNamespace(_status=self.helper('_status'), _data={
            'head': ('3,924', 'channels with a guide', 'good'), 'channels': 3924, 'running': False, 'imp': {'sources': 56, 'imported_events': 500},
            'took': '21 min', 'updated': 'Updated 13:36', 'next': '13:15', 'days': 7, 'late': [], 'offline': ['A'], 'progress': '', 'ids': (79, 20),
            'repair': True, 'fixed': 12, 'found': {'right': 5, 'check': 1, 'without': 3}})
        views = [panel(page, i) for i in range(4)]
        self.assertEqual([v[0] for v in views], ['Offline: A.', '5 satellite channels with the right guide', '56 guide sources used', 'Settings'])
        self.assertEqual([f[0] for f in views[1][2]], [1, 3, '', 12])
        self.assertEqual([v[3] for v in views], [None, (5, 1, 3), (79, 0, 20), None])
        self.assertIn('Offline: A.', views[2][1])
        self.assertEqual(views[0][1], 'Next update at 13:15.')
        self.assertTrue(all(len(v[2]) <= 4 for v in views))
        page._data['found'] = {}
        self.assertEqual(panel(page, 1)[2], [])
        page._data.update(running=True, progress='Downloading', head=('Updating', 'your guide', 'good'))
        self.assertEqual(panel(page, 0)[:2], ('Updating your guide', 'Downloading'))
        self.assertEqual(panel(page, 3)[0], 'Settings')

    def test_facts_of_a_channel(self):
        _load()
        from EPGManager.core import channel_info as info
        rows = info.real([(1000, 600, 'A'), (1600, 600, 'B'), (2200, 600, 'No schedule available'), (100, 50, 'old')], 1300)
        self.assertEqual([r[2] for r in rows][:2], ['A', 'B'])
        here, after = info.split(rows, 1300)
        self.assertEqual((here[2], after[2], info.part(here, 1300)), ('A', 'B', 0.5))
        self.assertEqual(info.split([(2000, 2500, 'C')], 1300), (None, (2000, 2500, 'C')))
        self.assertEqual(info.frequency({'frequency': 11747000, 'polarization': 1, 'symbol_rate': 27500000}), '11747 V 27500')
        self.assertEqual(info.frequency({}), '')

    def test_results_are_counted_after_a_change_and_every_day(self):
        _load()
        import tempfile
        from EPGManager.core import home_results as res
        self.assertTrue(res.due({}, 0, 100))
        self.assertTrue(res.due({'made': 100}, 200, 300))
        self.assertFalse(res.due({'made': 100}, 50, 300))
        self.assertTrue(res.due({'made': 100}, 50, 100 + 86401))
        path = os.path.join(tempfile.mkdtemp(), 'r.json')
        res.save({'right': 3}, path)
        self.assertEqual(res.load(path)['right'], 3)

    def test_bar_of_the_states(self):
        src = (PLUGIN / 'ui/cinema.py').read_text(encoding='utf-8')
        ns = {}
        exec(src[src.index('def shares('):src.index('def state_bar_skin(')], ns)
        shares = ns['shares']
        self.assertEqual(shares(400, 50, 25, 100), (200, 100))
        self.assertEqual(shares(400, 0, 1, 900), (0, 6))
        self.assertEqual(sum(shares(400, 999, 1, 1000)), 400)
        self.assertEqual(shares(400, 0, 0, 0), (0, 0))

    def test_channels_without_a_guide_are_red(self):
        src = (PLUGIN / 'ui/cinema.py').read_text(encoding='utf-8')
        painted = []
        ns = {'theme': type('T', (), {'WHITE': 'w', 'GUIDE_NONE': 'red', 'PROGRESS_TRACK': 'grey'}),
              'color': lambda _s, name, _v, back: painted.append((name, back)), 'place': lambda *_a: None, 'width': lambda *_a: None}
        exec(src[src.index('def shares('):src.index('def state_bar_skin(')] + src[src.index('def state_bar('):src.index('def ease(')], ns)
        screen = dict(('b_' + p, type('W', (), {'show': lambda s: None, 'hide': lambda s: None})()) for p in ('good', 'check'))
        ns['state_bar'](screen, 'b', 0, 0, 100, 8, (1, 1, 5))
        ns['state_bar'](screen, 'b', 0, 0, 100, 8, (0, 0, 0))
        self.assertEqual(painted, [('b_all', 'red'), ('b_all', 'grey')])
        self.assertIn('("bad", "none", "sign_none", theme.GUIDE_NONE)', (PLUGIN / 'ui/satellites.py').read_text(encoding='utf-8'))

    def test_movement_follows_the_clock(self):
        src = (PLUGIN / 'ui/cinema.py').read_text(encoding='utf-8')
        ns = {}
        exec(src[src.index('def ease('):src.index('class Motion(')], ns)
        self.assertEqual((ns['ease'](0), ns['ease'](1), ns['ease'](5)), (0.0, 1.0, 1.0))
        self.assertGreater(ns['ease'](0.5), 0.5)

    def test_channels_of_a_source(self):
        _load()
        from EPGManager.core import source_details as d
        refs = d.mapped('a', {'a::X.fr': {'refs': ['1', '2']}, 'a::y.fr': {'refs': ['3']}, 'ab::x.fr': {'refs': ['4']}})
        self.assertEqual(refs, {'x.fr': ['1', '2'], 'y.fr': ['3']})
        rows = d.listing([], {'x.fr': 'Ex', 'q.fr': 'Q 10', 'r.fr': 'Q 2'}, refs)
        self.assertEqual([(r['id'], r['name'], len(r['refs']), r['on']) for r in rows],
                         [('x.fr', 'Ex', 2, None), ('y.fr', 'y', 1, None), ('r.fr', 'Q 2', 0, None), ('q.fr', 'Q 10', 0, None)])
        self.assertEqual([d.readable('Bein.Drama.qa@sd'), d.readable('5'), d.readable('laayoune')], ['Bein Drama', '5', 'laayoune'])
        self.assertEqual([d.tidy(x) for x in ('beINSPORTS1EN', 'beINDRAMA', 'beIN 4K', 'TF1', None)], ['beIN SPORTS 1 EN', 'beIN DRAMA', 'beIN 4K', 'TF1', ''])
        self.assertEqual(d.usual([('a', 5), ('', 0), ('b', 7), ('c', 7)]), 'b')
        self.assertEqual(d.usual([('', 0)]), '')
        self.assertEqual([d.initials(x) for x in ('STC TV', 'ElCinema', 'Shahid / MBC', '')], ['ST', 'EL', 'SM', ''])

    def test_columns_and_flags(self):
        _load()
        import re
        from EPGManager.core import list_country, source_board, source_catalog
        src = (PLUGIN / 'ui/sources.py').read_text(encoding='utf-8')
        ns = {'re': re, 'source_board': source_board}
        exec(src[src.index('TIPS = '):src.index('SIGNS = ')], ns)
        exec(src[src.index('FLAGS = {'):src.index('class GuideSourcesScreen')], ns)
        self.assertEqual(ns['columns']([('France', ['a'], 1, 2)], []), [('France', ['a'])])
        self.assertEqual(ns['columns']([('France', ['a'], 1, 2)], [('b', 5, [])])[0], ('Suggestions', ['b']))
        self.assertEqual([ns['two_lines'](x) for x in ('Shahid / MBC', 'Germany/Austria/Switzerland Sport/Movies', 'x' * 40)],
                         ['Shahid / MBC', 'Germany/Austria/\nSwitzerland Sport/Movies', 'x' * 40])
        files = (PLUGIN / 'PACKAGE_MANIFEST.txt').read_text(encoding='utf-8').split()
        names = {x[0] for x in list_country.COUNTRIES.values()} | {source_board.group_of(x) for x in source_catalog.all_sources()} | {'Suggestions'}
        for art in [ns['flag_of'](n) for n in names] + ['switch_on', 'switch_off', 'country', 'country_on', 'country_idle', 'source', 'source_on', 'source_idle', 'panel', 'show', 'show_on', 'hour', 'hour_on']:
            self.assertIn('icons/cinema/%s.png' % art, files)
            self.assertTrue((PLUGIN / 'icons/cinema' / (art + '.png')).exists(), art)

    def test_ids_and_round_meter(self):
        _load()
        from EPGManager.core import source_board
        rows = {'a': {'channels': 99, 'active_channels': 79}, 'b': {'channels': 5, 'active_channels': 9}, 'c': {}}
        self.assertEqual(source_board.counts(rows), (84, 20))
        self.assertEqual(source_board.counts(rows, ('a',)), (79, 20))
        self.assertEqual(source_board.counts(None), (0, 0))
        dial = source_board.dial
        self.assertEqual([dial(16, 16, 25), dial(96, 97, 25), dial(1, 269, 25), dial(0, 0, 25)], [(25, 100), (24, 98), (1, 1), (0, 0)])

    def test_card_lines(self):
        lines = self.helper('_card_lines')
        data = {'head': ('8,050', 'channels with a guide', 'good'), 'found': {'right': 647, 'check': 96, 'without': 12}, 'running': False,
                'imp': {'ok': True}, 'updated': 'Updated 13:55', 'on': 58, 'total': 113, 'late': [], 'offline': [], 'next': '13:15',
                'repair': True, 'percent': 45}
        self.assertEqual(lines(data), [('Updated 13:55', False), ('96 to check', False), ('58 of 113 on', False), ('Next update at 13:15', False)])
        bad = lines(dict(data, head=('The update', 'did not finish', 'bad'), late=['A'], next='', found={}))
        self.assertEqual([alert for _line, alert in bad], [True, False, True, True])
        self.assertEqual(bad[0][0], 'The update did not finish')
        self.assertEqual(lines(dict(data, running=True))[0], ('Updating   45%', False))
        self.assertTrue(lines(dict(data, repair=False))[3][1])

    def test_menu(self):
        self.assertIn('BUTTONS = ("Update now", "My channels", "Guide sources", "Settings")', self.SRC)
        for gone in ('open_guide', 'open_tools', 'undo_repairs'):
            self.assertNotIn(gone, self.SRC)
        repaired = (PLUGIN / 'ui/repaired.py').read_text(encoding='utf-8')
        self.assertIn('"yellow": self.undo_repairs', repaired)
        check = (PLUGIN / 'ui/system_check.py').read_text(encoding='utf-8')
        self.assertIn('"blue": self.open_logs', check)
        for name in (PLUGIN / 'ui').glob('*.py'):
            self.assertNotIn('Screens.ChoiceBox', name.read_text(encoding='utf-8'), name)


class CinemaMenu(unittest.TestCase):
    SRC = (PLUGIN / 'ui/cinema.py').read_text(encoding='utf-8')

    def func(self, name):
        start = self.SRC.index('def %s(' % name)
        ns = {'T': lambda text: text, 'num': '{:,}'.format, 'i18n': None}
        exec(self.SRC[start:self.SRC.index('\n\n\n', start)], ns)
        return ns[name]

    def test_choices_answer_like_choicebox(self):
        split = self.func('split_choice')
        self.assertEqual(split(('A', 'a')), ('A', '', ('A', 'a')))
        self.assertEqual(split(('A', 'a', 'why')), ('A', 'why', ('A', 'a')))

    def test_window_follows_the_cursor(self):
        window = self.func('window')
        self.assertEqual(window(0, 0, 8, 20), 0)
        self.assertEqual(window(8, 0, 8, 20), 1)
        self.assertEqual(window(19, 0, 8, 20), 12)
        self.assertEqual(window(3, 12, 8, 20), 3)

    def test_art_is_packaged(self):
        files = (PLUGIN / 'PACKAGE_MANIFEST.txt').read_text(encoding='utf-8').split()
        for name in ('scrim', 'card0', 'card3', 'card_on', 'details', 'pointer', 'alert', 'percent', 'reel', 'dial0', 'dial30', 'row', 'row_on', 'setting', 'setting_on'):
            self.assertIn('icons/cinema/%s.png' % name, files)
            self.assertTrue((PLUGIN / 'icons/cinema' / (name + '.png')).exists())

    def test_receiver_check_in_plain_words(self):
        import textwrap
        src = (PLUGIN / 'ui/system_check.py').read_text(encoding='utf-8')
        ns = {'T': lambda text: text, 'num': '{:,}'.format, 'i18n': None}
        exec(textwrap.dedent(src[src.index('    def plain_rows('):src.index('    def _paint(')]), ns)
        rows = ns['plain_rows']({'mapped_refs': 1000, 'duplicate_owner_refs': 0, 'checks': [
            {'name': 'A', 'source_id': 'a', 'status': 'WARN'}, {'name': 'B', 'source_id': 'b', 'status': 'FAIL'},
            {'name': 'TIMEZONE / NOW', 'status': 'PASS'}]})
        self.assertEqual([r[2] for r in rows], ['Good', 'Late', 'Good', 'Good', 'Good'])
        self.assertIn('1 of 2 guide sources', rows[0][0])
        self.assertIn('B sends no', rows[1][0])
        self.assertEqual(ns['plain_rows']({}), [])

    def test_every_setting_is_explained(self):
        src = (PLUGIN / 'ui/settings.py').read_text(encoding='utf-8')
        ns = {'T': lambda text: text, 'num': '{:,}'.format, 'i18n': None}
        import textwrap
        exec(textwrap.dedent(src[src.index('    TEXTS = {'):src.index('    _ALL_FIELDS = (')]), ns)
        self.assertEqual(set(ns['SETTINGS'] + ns['ACTIONS']), set(ns['TEXTS']))
        self.assertLessEqual(len(ns['SETTINGS'] + ns['ACTIONS']), 14)
        for key in ns['ACTIONS']:
            self.assertIn('key == "%s"' % key, src)
        body = textwrap.dedent(src[src.index('    def in_words('):src.index('    def list_rows(self)')]).replace('@classmethod\n', '')
        exec('def _local_clock(v): return "%02d:%02d" % tuple(v)\n' + body, ns)
        cls = types.SimpleNamespace()
        changed, shown = ns['next_value'], ns['in_words']
        self.assertEqual(changed(cls, 'native_import_time', [0, 0], -1), [23, 55])
        self.assertEqual(changed(cls, 'epg_days', 14, 1), 14)
        self.assertIs(changed(cls, 'auto_fix', True, 1), False)
        self.assertEqual(shown(cls, 'epg_days', 1), '1 day')
        for gone in ('performance_mode', 'native_clear_before_import', 'good_guide'):
            self.assertNotIn(gone, src)


class SameChannel(unittest.TestCase):
    def test_compare(self):
        _load()
        from EPGManager.core.same_channel import compare, key
        for name, guide, want in (
                ('MBC 1 4K', 'MBC1', 'same'), ('MYHD MBC MAX HD', 'MBC MAX', 'same'), ('MBC MASER 2 LQ', 'MBC Masr2', 'same'),
                ('beIN SPORTS 1 ENGLISH RAW', 'beINSPORTS1EN', 'same'), ('ALKASS 1 HD', 'Al Kass One', 'same'),
                ('AD SPORTS 3 HD', 'Abu Dhabi Sports 3', 'same'), ('ROTANA + HD', 'Rotana + HD', 'same'),
                ('MA ARRIYADIA HD2', 'Arryadia HD2', 'same'), ('MBC DRAMA+ HD', 'MBC Drama', 'other'),
                ('\u0643\u0644\u0628\u0634 2', 'MBC Masr2', 'other'), ('BEIN MOVIES 2 UHD', 'beINMOVIES1', 'other'),
                ('Disney+ 3 4K', 'Disney Channel', 'other'), ('MBC MAX HD +6H', 'MBC MAX', 'other'),
                ('AL JAZEERA ENG', 'Al Jazeera', 'other'), ('UK AL JAZEERA', 'Al Jazeera', 'ask'),
                ('MT AL JAZEERA - ENGLISH', 'Al Jazeera English', 'same'), ('MBC Drama+ 4K', '\u0625\u0645 \u0628\u064a \u0633\u064a \u062f\u0631\u0627\u0645\u0627', 'other'),
                ('AL JAZEERA DOC', 'Al Jazeera', 'ask'), ('MBC MASR DRAMA 4K', 'MBC Masr', 'ask'), ('', 'MBC1', 'ask')):
            self.assertEqual(compare(name, guide), want, (name, guide))
        self.assertEqual(key('MBC 1 HD'), key('MBC1 4K'))
        self.assertNotEqual(key('MBC 1'), key('MBC 2'))


class Choose(unittest.TestCase):
    def setUp(self):
        _load()
        import EPGManager.core.auto_fix as auto_fix
        import EPGManager.core.mapping_store as mapping_store
        self.fix, self.dir = auto_fix, tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'choose')
        self.store = mapping_store.MappingStore(os.path.join(self.dir, 'map.json'))
        self.refs = ['1:0:19:%X:1:1:1:0:0:0:' % i for i in range(1, 5)]
        found = {}
        row = {'source_id': 'src', 'channel_id': 'Jaz', 'display_name': 'Al Jazeera', '_guide_hours': 72.0}
        for name, ref in zip(('JAZ DOC HD', 'JAZ DOC 4K', 'OTHER'), self.refs):
            auto_fix.add_question(found, {'name': name, 'ref': ref}, {'label': 'AR', 'kind': 'bouquet'}, dict(row), lambda s: 'Source')
        auto_fix._write(self.path, {'ask': list(found.values()), 'no': []})

    def test_one_question_for_one_name(self):
        ask = self.fix.questions(self.path)
        self.assertEqual([len(q['refs']) for q in ask], [2, 1])
        self.assertEqual(ask[0]['choices'], [['src', 'Jaz', 'Al Jazeera', 'Source', 72]])
        self.assertEqual(os.stat(self.path).st_mode & 0o077 if os.name != 'nt' else 0, 0)

    def test_settled_elsewhere(self):
        self.store.set('src', 'mine', [self.refs[0], self.refs[2]], mode='manual')
        ask = self.fix.open_questions(self.path, self.store)
        self.assertEqual([q['refs'] for q in ask], [[self.refs[1]]])

    def test_no_is_remembered(self):
        first = self.fix.open_questions(self.path, self.store)[0]
        self.assertEqual(self.fix.answer(first, None, self.path), 1)
        row = {'source_id': 'src', 'channel_id': 'JAZ'}
        self.assertIn(self.fix.refusal('jaz doc fhd', row), self.fix.refused(self.path))
        self.assertNotIn(self.fix.refusal('OTHER', row), self.fix.refused(self.path))


    def test_very_likely_and_one_undo(self):
        fix = self.fix
        likely = lambda name, *guides: (fix.very_likely({'name': name, 'choices': [['s', 'c', g, 'S', 1] for g in guides]}) or [None] * 3)[2]
        self.assertEqual(likely('Al Kass 5 4K (LIVE EVENT ONLY)', 'Al Kass 6', 'Al Kass 5'), 'Al Kass 5')
        self.assertEqual(likely('ARRABIAA ATHAQAFIA HD', 'Attaqafia / Arrabiaa'), 'Attaqafia / Arrabiaa')
        self.assertEqual(likely('MT AL JAZEERA ARABIC', 'Al Jazeera'), 'Al Jazeera')
        for name, guide in (('Al Jazeera Live', 'Al Jazeera'), ('MBC MASR DRAMA 4K', 'MBC Masr'), ('AL JAZEERA BALKANS', 'Al Jazeera'),
                            ('US AL JAZEERA HD', 'Al Jazeera'), ('BEIN NAT GEO HD', 'Nat. Geo.'), ('GOBX MBC MASR 1 HD', 'MBC MASR 2')):
            self.assertIsNone(likely(name, guide), name)

    def test_accept_many_is_taken_back_as_it_was(self):
        import copy
        fix, store = self.fix, self.store
        import EPGManager.core.mapping_store as mapping_store
        import EPGManager.core.simple_mapping_engine as engine
        import EPGManager.core.source_preferences as preferences

        class Sources(object):
            now = ['a']
            def selected_catalogue_ids(self): return list(Sources.now)
            def set_selected_catalogue_ids(self, rows, save=False): Sources.now = list(rows)

        class Engine(object):
            def __init__(self, _config): pass
            def _activate_source(self, sid): Sources.now = Sources.now + [sid] if sid not in Sources.now else Sources.now
        store.sync_generated_assignment = lambda job: []
        store.set('src', 'jaz', ['1:0:19:99:1:1:1:0:0:0:'], mode='auto', display_name='Al Jazeera')
        before, asked = copy.deepcopy(store.all()), fix.questions(self.path)
        old = mapping_store.MappingStore, engine.MappingEngine, preferences.SourcePreferences
        mapping_store.MappingStore, engine.MappingEngine, preferences.SourcePreferences = (lambda *_a: store), Engine, Sources
        try:
            receipt = fix.accept_many([(q, q['choices'][0]) for q in fix.open_questions(self.path, store)], self.path)
            self.assertEqual((fix.accepted(receipt), receipt['failed'], fix.questions(self.path)), (2, 0, []))
            self.assertTrue(fix.can_take_back(receipt, store))
            self.assertFalse(fix.can_take_back(None, store))
            self.assertEqual(len(store.get('src', 'jaz')['refs']), 4)
            self.assertEqual(Sources.now, ['a', 'src'])
            self.assertEqual(fix.take_back(receipt, self.path, store), 2)
            self.assertEqual(Sources.now, ['a'])
        finally:
            mapping_store.MappingStore, engine.MappingEngine, preferences.SourcePreferences = old
        self.assertEqual(store.all(), before)
        self.assertEqual(fix.questions(self.path), asked)


    def test_one_press_can_always_be_undone(self):
        q = lambda i: ({'name': 'c%d' % i}, ['s', 'g%d' % (i // 2), 'n', 'S', 1])
        groups = self.fix.accept_groups(q(i) for i in range(60))
        self.assertEqual((len(groups), [len(g) for _c, g in groups[:2]]), (self.fix.MAX_ACCEPT, [2, 2]))


class GuideNow(unittest.TestCase):
    XML = ('<tv><channel id="A.x"/><programme start="20260101100000 +0100" stop="20260101110000 +0100" channel="A.x"><title lang="ar">Tom &amp;\n Jerry</title></programme>'
           '<programme channel="A.x" start="20260101100000 +0000" stop="20260101120000 +0000"><title>News</title></programme>'
           '<programme start="20260103100000 +0000" stop="20260103120000 +0000" channel="A.x"><title>Far</title></programme></tv>')

    def setUp(self):
        _load()
        from EPGManager.core import guide_now
        self.g = guide_now
        self.t = guide_now.stamp('20260101093000 +0000')

    def test_reads_now_and_next_in_pieces(self):
        g = self.g
        self.assertEqual(g.stamp('20260101103000 +0100'), self.t)
        self.assertEqual(g.stamp('bad'), 0)
        for size in (7, 100, 5000):
            table = g.collect([self.XML[i:i + size] for i in range(0, len(self.XML), size)], self.t)
            self.assertEqual([r[2] for r in table['a.x']], ['Tom & Jerry', 'News'])

    def test_words(self):
        g = self.g
        self.assertEqual(g.words('s', 'A.x', self.t), ('', ''))          # never read
        g._TABLES['s'] = (time.time(), g.collect([self.XML], self.t))
        sentence, title = g.words('s', 'A.X', self.t)
        self.assertEqual(title, 'Tom & Jerry')
        self.assertIn(g.clock(self.t + 1800), sentence)
        self.assertEqual(g.words('s', 'other', self.t)[1], '')
        self.assertTrue(g.same_title('Tom & Jerry', 'TOM & JERRY!'))
        self.assertFalse(g.same_title('', ''))
        self.assertFalse(g.same_title('News', 'News at ten'))

    def test_gzip_download_in_pieces(self):
        import gzip, io
        data = gzip.compress(self.XML.encode('utf-8'))
        self.assertEqual(''.join(self.g._texts(io.BytesIO(data), 'x.xml.gz')), self.XML)
        self.g.MAX_BYTES, old = 10, self.g.MAX_BYTES
        try:
            self.assertRaises(ValueError, list, self.g._texts(io.BytesIO(data), 'x.xml.gz'))
        finally:
            self.g.MAX_BYTES = old


def _functions(path, *names):
    """Plain functions and constants of a screen, without Enigma2."""
    import ast
    tree = ast.parse((PLUGIN / path).read_text(encoding='utf-8'))
    keep = [n for n in tree.body if (isinstance(n, ast.FunctionDef) and n.name in names) or
            (isinstance(n, ast.Assign) and all(isinstance(t, ast.Name) and t.id in names for t in n.targets))]
    return compile(ast.Module(keep, []), path, 'exec')


class WebSearch(unittest.TestCase):
    TEXT = """202612241136

-- epg_ripper_AE1 --
1.Baghdad.ae
MBC.2.ae
-- epg_ripper_LU1 --
Duna.TV.HD.lu
-- epg_ripper_HU1 --
Duna.hu
Duna.World.hu
A&amp;E.hu
-- epg_ripper_DUMMY_CHANNELS --
Duna.dummy
""".splitlines()

    def setUp(self):
        _load()
        from EPGManager.core import external_sources, source_catalog, web_search
        self.web, self.sources, self.catalog = web_search, external_sources, source_catalog
        self.table = web_search.parse(self.TEXT)

    def test_find_by_name(self):
        find = lambda name: self.web.find(name, self.table)
        self.assertEqual(find('DUNA TV'), [('LU1', 'Duna.TV.HD.lu'), ('HU1', 'Duna.hu')])
        self.assertEqual(find('Baghdad 1'), [('AE1', '1.Baghdad.ae')])
        self.assertEqual(find('A&E HD'), [('HU1', 'A&E.hu')])
        self.assertEqual((find('MBC 3'), find('TV 2'), find('')), ([], [], []))

    def test_search_with_words(self):
        self.assertEqual([c for _f, c in self.web.search('duna', self.table)], ['Duna.hu', 'Duna.TV.HD.lu', 'Duna.World.hu'])
        self.assertEqual(self.web.search('duna 2', self.table), [])
        self.assertEqual(self.web.search('  ', self.table), [])

    def test_names(self):
        self.assertEqual([self.web.label(c) for c in ('LU1', 'TR3', 'BEIN1')], ['Luxembourg', 'Turkey 3', 'BEIN'])
        self.assertEqual([self.web.name_of_id(x) for x in ('Abu.Dhabi.HD.ae', 'en:.Zee.TV.ae')], ['Abu Dhabi HD', 'Zee TV'])

    def test_a_guide_becomes_a_source_that_is_never_used_alone(self):
        import json, tempfile
        path = os.path.join(tempfile.mkdtemp(), 'web.json')

        class Answer(object):
            headers = {'Content-Length': '5000'}
            __enter__ = lambda self: self
            __exit__ = lambda self, *_a: None
        opened, before = self.web._open, list(self.sources.SOURCES)
        self.web._open = lambda *_a: Answer()
        try:
            source = self.web.add('LU1', path)
            self.assertIn(source['id'], self.catalog.by_mapping_id())
            self.assertEqual(json.load(open(path)), {'LU1': 'Luxembourg'})
            self.assertEqual(self.web.item('LU1', self.web.saved(path)['LU1']), source)
            self.assertIs(self.web.add('LU1', path), source)
            self.assertTrue(self.web.is_web(source['id']))
            self.assertEqual(self.web.add('FR1', path)['id'], 'ext_epgshare_france')      # it was in the catalogue
            Answer.headers = {'Content-Length': str(60 * 1024 * 1024)}
            self.assertRaises(self.web.TooBig, self.web.add, 'HU1', path)
            self.assertEqual(list(self.web.saved(path)), ['LU1'])
        finally:
            self.web._open = opened
            self.sources.SOURCES[:] = before
            self.sources.BY_ID.pop('ext_epgshare_web_lu1', None)
            self.catalog._ALL_SOURCES_CACHE = None
        core = BASE / 'EPGManager/core'
        from EPGManager.core import simple_mapping_engine
        engine = type('E', (), {'auto_selected_source_ids': {'ext_epgscrapers_osn', source['id']},
                                '_trusted_local_auto_source_ids': lambda self: {'local'}})()
        self.assertEqual(simple_mapping_engine.MappingEngine._auto_allowed_source_ids(engine), {'ext_epgscrapers_osn', 'local'})
        self.assertIn('if refs and not item.get("web")', (core / 'srp_channel_map.py').read_text(encoding='utf-8'))
        from EPGManager.core import srp_master_engine
        self.assertEqual(srp_master_engine._match_row({'web': True}, {}, [], {}, {}), ([], '', 0))

    def test_order_and_green_key(self):
        from EPGManager.core import guide_now
        ns = {'guide_now': guide_now}
        exec(_functions('ui/satellite_channels.py', 'sure', 'web_lines', 'best_of', 'WEB_LINES'), ns)
        row = lambda sid, cid: {'source_id': sid, 'channel_id': cid, '_web': sid}
        found = [row('a', '1'), row('a', '2'), row('b', '3'), row('on', '4')]
        lines = ns['web_lines'](found, [{'source_id': 'B', 'channel_id': '3'}], {'on'})
        self.assertEqual([e['channel_id'] for e in lines], ['4', '1', '2'])
        words = lambda sid, cid: ('', {'2': 'The News'}.get(cid, ''))
        best = ns['best_of']
        self.assertIsNone(best(lines, 'Film', words))
        self.assertEqual(best(lines, 'The News', words)['channel_id'], '2')
        self.assertEqual(best(lines[:1], '', words)['channel_id'], '4')
        self.assertEqual(best(lines + [{'channel_id': 'x', '_precision_grade': 'SAFE'}], '', words)['channel_id'], 'x')
        self.assertEqual(best([{'channel_id': 'x', '_precision_grade': 'REVIEW'}] + lines[:1], '', words)['channel_id'], '4')
        self.assertEqual(best([{'channel_id': 'x', '_precision_grade': 'REVIEW'}], '', words)['channel_id'], 'x')


class SeveralChannels(unittest.TestCase):
    def test_one_guide_for_all_and_one_undo(self):
        _load()
        import tempfile, threading
        from EPGManager.core import mapping_store, simple_mapping_engine as sme
        engine = sme.MappingEngine.__new__(sme.MappingEngine)
        engine.store = mapping_store.MappingStore(os.path.join(tempfile.mkdtemp(), 'map.json'))
        engine._lock, engine._blocked, engine._local_changes, engine._mapped_info_by_ref, engine._ref_keys_cache = threading.RLock(), set(), [], {}, {}
        engine._activate_source = engine._sync_generated = lambda *_a: None
        engine.source_label = lambda sid: sid
        refs = ['1:0:1:%X:66:FF22:DE80000:0:0:0:' % n for n in (4, 5, 6)]
        channels = [{'ref': r, 'name': 'Al Ahly'} for r in refs]
        first = engine.assign(channels[0], {'source_id': 'old', 'channel_id': 'a.eg', 'display_name': 'A'})
        before = dict(engine.store.all())
        info = engine.assign_many(channels, {'source_id': 'ext_x', 'channel_id': 'Ahly.eg', 'display_name': 'Ahly'})
        self.assertEqual(engine.store.all()['ext_x::ahly.eg']['refs'], refs)
        self.assertNotIn('old::a.eg', engine.store.all())
        self.assertEqual([engine.owner(c)['channel_id'] for c in channels], ['Ahly.eg'] * 3)
        self.assertTrue(engine.take_back(channels, [first, None, None], info['_history']))
        self.assertEqual(engine.store.all(), before)
        self.assertEqual([bool(engine.owner(c)) for c in channels], [True, False, False])
        self.assertFalse(engine.take_back(channels, [None] * 3, info['_history']))
        self.assertIsNone(engine.assign_many([], {'source_id': 'x', 'channel_id': 'y'}))

    def test_only_the_selected_channels(self):
        from EPGManager.core import guide_check
        ns = {'guide_check': guide_check}
        exec(_functions('ui/satellite_channels.py', 'seen', 'WITHOUT', 'PROBLEMS_FIRST'), ns)
        rows = [{'name': n, '_state': s, '_picked': p} for n, s, p in (('A', 'none', True), ('B', 'ok', False), ('C', 'empty', True), ('D', 'off', False))]
        self.assertEqual([r['name'] for r in ns['seen'](rows, 'without')], ['A', 'C', 'D'])
        self.assertEqual([r['name'] for r in ns['seen'](rows, 'picked')], ['A', 'C'])
        self.assertEqual([r['name'] for r in ns['seen'](rows, 'ok')], ['B'])


class MissingGuides(unittest.TestCase):
    def setUp(self):
        _load()
        from EPGManager.core import missing_guides
        self.m = missing_guides

    def test_place_name_and_country(self):
        m, sat, lst = self.m, {'kind': 'sat', 'label': '19.2E'}, lambda label: {'kind': 'bouquet', 'label': label}
        self.assertEqual(m.place_of({'kind': 'sat'}, {'name': 'Nile TV', 'orbital': -7.0}), m.ARAB)
        self.assertEqual(m.place_of(sat, {'name': 'ZDF', 'orbital': 19.2}), '')
        self.assertEqual([m.place_of(lst(x), {'name': 'X News'}) for x in ('PL ROZRYWKA', 'MY MALAYSIA', 'UK | SPORTS')], ['PL', 'MY', 'GB'])
        self.assertEqual(m.search_name(lst('PL DZIECI'), 'PL DA VINCI'), 'DA VINCI')
        self.assertEqual(m.search_name(lst('PL DZIECI'), 'PLUS TV'), 'PLUS TV')
        self.assertEqual(m.search_name(sat, 'DE LUXE'), 'DE LUXE')
        self.assertEqual([m.fits('PL', ['PL']), m.fits('PL', ['CZ']), m.fits('', ['CZ']), m.fits('', ['EG']), m.fits(m.ARAB, ['AE']), m.fits(m.ARAB, ['FR'])],
                         [True, False, None, False, True, False])

    def test_only_what_leaves_no_doubt_is_sure(self):
        row = lambda sid, cid, **k: dict({'source_id': sid, 'channel_id': cid, 'display_name': cid.split('.')[0], '_precision_grade': 'SAFE'}, **k)
        lands = {'pl': ['PL'], 'pl2': ['PL'], 'cz': ['CZ'], 'ae': ['AE'], 'none': []}.get
        sure = lambda *a, **k: [(g['source_id'], g['_sure']) for g in self.m.decide(*a, **k)]
        both = [row('cz', 'Polsat.cz'), row('pl', 'Polsat.pl')]
        self.assertEqual(sure('POLSAT HD', 'PL', both, lands), [('pl', True)])             # the list tells the country
        self.assertEqual(sure('POLSAT HD', '', both, lands), [('cz', False), ('pl', False)])
        self.assertEqual(sure('POLSAT HD', '', [row('pl', 'Polsat.pl'), row('pl2', 'Polsat.pl')], lands), [('pl', True), ('pl2', True)])
        self.assertEqual(sure('Nile TV', self.m.ARAB, [row('pl', 'Nile TV.pl'), row('ae', 'Nile TV.ae')], lands), [('ae', True), ('pl', False)])
        self.assertEqual(sure('POLSAT', 'PL', [row('pl', 'Polsat.pl', _guide_class=3), row('pl2', 'Polsat.pl', _precision_grade='NO EPG')], lands), [])
        self.assertEqual(sure('POLSAT 2', 'PL', [row('pl', 'Polsat.pl')], lands), [])
        self.assertEqual(sure('POLSAT', '', [row('none', 'Polsat.x')], lands), [('none', False)])

    def test_analyse(self):
        from EPGManager.core import web_search
        guide = {'source_id': 'pl', 'channel_id': 'Polsat.pl', 'display_name': 'Polsat', '_precision_grade': 'SAFE', '_guide_label': 'x'}

        class Engine(object):
            asked = []
            def matches(self, service, limit=12):
                self.asked.append(service['name'])
                return [dict(guide)] if service['name'].startswith('POLSAT') else []
            _source_by_id = lambda self, sid: {'countries': ['PL']}
        group = {'kind': 'bouquet', 'label': 'PL ROZRYWKA'}
        jobs = [(group, {'ref': r, 'name': n, '_state': s, '_owner': None}) for r, n, s in (
            ('1', 'PL POLSAT', 'none'), ('2', 'PL POLSAT', 'none'), ('2', 'PL POLSAT', 'none'), ('3', 'PL POLSAT HD', 'off'), ('4', 'PL OTHER', 'none'))]
        real, self.m.auto_fix.refused = self.m.auto_fix.refused, lambda: set()
        seen = []
        try:
            rows = self.m.analyse(Engine(), jobs, lambda *n: seen.append(n))
            self.assertEqual(self.m.analyse(Engine(), jobs, None, lambda: True), [])
        finally:
            self.m.auto_fix.refused = real
        self.assertEqual([(r['name'], len(r['channels']), r['on']) for r in rows], [('POLSAT', 2, True), ('POLSAT HD', 1, False)])
        self.assertEqual(Engine.asked, ['POLSAT', 'POLSAT HD', 'OTHER'])
        self.assertEqual(seen[-1], (5, 5, 3))
        self.assertEqual(self.m.totals(rows), (2, 1))
        rows = [{'guides': [{'source_id': 'dead'}, {'source_id': 'web', '_web': 'PL1'}]}, {'guides': [{'source_id': 'dead'}]}]
        self.assertEqual(self.m.without_dead_sources(rows, lambda _items: {'dead'}), [{'guides': [{'source_id': 'web', '_web': 'PL1'}]}])

    def test_one_write_and_one_undo(self):
        import copy, tempfile
        from EPGManager.core import mapping_store
        store = mapping_store.MappingStore(os.path.join(tempfile.mkdtemp(), 'map.json'))
        refs = ['1:0:1:%X:66:FF22:DE80000:0:0:0:' % n for n in range(4, 9)]
        store.assign_exclusive('old', 'a', refs[:2], display_name='A')
        store.assign_exclusive('ext_x', 'b.pl', refs[4:], display_name='B')
        store._data['blocked_refs'] = [refs[2], refs[3]]
        before = copy.deepcopy((store.all(), store._data['blocked_refs']))
        writes, real = [], store._save
        store._save = lambda: (writes.append(1), real())
        done = store.assign_batch([('EXT_X', 'B.pl', 'B', refs[1:3]), ('ext_y', 'c', 'C', refs[:1])])
        self.assertEqual(len(writes), 1)
        self.assertEqual(store.all()['ext_x::b.pl']['refs'], [refs[4], refs[1], refs[2]])
        self.assertEqual(store.all()['ext_y::c']['mode'], 'manual')
        self.assertNotIn('old::a', store.all())
        self.assertEqual(store._data['blocked_refs'], [refs[3]])
        self.assertEqual(store.last_history_id(), done)
        self.assertTrue(store.undo_last())
        self.assertEqual((store.all(), sorted(store._data['blocked_refs'])), (before[0], sorted(before[1])))
        self.assertIsNone(store.assign_batch([]))

    def test_nothing_heavy_on_the_remote(self):
        src = (PLUGIN / 'ui/missing_guides.py').read_text(encoding='utf-8')
        for job in ('self.worker.submit("missing", self._search', 'self.worker.submit("missing_save", lambda', 'self.worker.submit("missing_undo", lambda'):
            self.assertIn(job, src)
        self.assertIn('"green": self.find_missing', (PLUGIN / 'ui/satellites.py').read_text(encoding='utf-8'))
        self.assertIn('T("Find the missing guides"), "find"', (PLUGIN / 'ui/satellite_channels.py').read_text(encoding='utf-8'))


class Doctor(unittest.TestCase):
    """rc125: guides that are empty, off, or of another channel."""
    def setUp(self):
        _load()
        from EPGManager.core import doctor, guide_check, id_quality, missing_guides
        self.d, self.check, self.quality, self.missing = doctor, guide_check, id_quality, missing_guides
        self.real = (guide_check.CONFIRMED_PATH, missing_guides.auto_fix.refused, missing_guides.auto_fix.ask_sources)
        guide_check.CONFIRMED_PATH = os.path.join(tempfile.mkdtemp(), 'confirmed.json')
        missing_guides.auto_fix.refused = lambda: set()
        missing_guides.auto_fix.ask_sources = lambda items: set()

    def tearDown(self):
        self.check.CONFIRMED_PATH, self.missing.auto_fix.refused, self.missing.auto_fix.ask_sources = self.real

    @staticmethod
    def owner(cid, mode='auto-repair', sid='on', shown=''):
        return {'source_id': sid, 'channel_id': cid, 'mode': mode, 'display_name': shown or cid}

    def test_an_id_the_source_took_out_is_empty(self):
        now = time.time()
        data = {'id_monitor_checked': int(now), 'id_monitor': {'bein': [{'id': 'A.qa', 'future_programmes': 9, 'future_hours': 60}], 'osn': []}}
        ask = lambda sid, cid: self.quality.strength(sid, cid, data=data, now=now)
        self.assertEqual(ask('ext_epgscrapers_bein', 'a.QA')[::2], (self.quality.STRONG, True))
        self.assertEqual(ask('ext_epgscrapers_bein', 'gone.qa'), (self.quality.EMPTY, 0.0, True))
        self.assertEqual(ask('ext_epgscrapers_osn', 'gone.qa')[2], False)         # no list of this source: nobody knows
        self.assertEqual(ask('ext_rytec_iptv', 'gone.qa')[2], False)
        data['id_monitor_checked'] = int(now - 3 * 86400)
        self.assertEqual(ask('ext_epgscrapers_bein', 'gone.qa')[2], False)        # an old list proves nothing

    def test_bein_sports_4k_is_a_channel_of_its_own(self):
        same = self.check.same_name
        self.assertFalse(same('beIN SPORTS 4K', 'beIN Sports HD', 'beIN.Sports.HD.ae'))
        self.assertTrue(same('beIN SPORTS 4K', 'beIN SPORTS 4K', 'x'))
        self.assertTrue(same('beIN SPORTS HD', 'beIN Sports HD', 'beIN.Sports.HD.ae'))
        self.assertTrue(same('beIN SPORTS 1 4K', 'beIN SPORTS 1', 'beINSports1.qa@MENA'))

    def test_why(self):
        fine, empty, on = (0, 60.0, True), (3, 0.0, True), {'on'}
        why = lambda name, owner, strength=fine: self.d.why(name, owner, strength, on)
        self.assertEqual(why('MBC 2 HD', self.owner('MBC2.ae')), '')
        self.assertEqual(why('MBC 2 HD', self.owner('MBC2.ae'), empty), 'empty')
        self.assertEqual(why('MBC 2 HD', self.owner('MBC2.ae', sid='old')), 'off')
        self.assertEqual(why('MBC 2 HD', self.owner('MBC4.ae')), 'wrong')
        self.assertEqual(why('MBC 2 HD', self.owner('MBC4.ae', 'manual')), 'mine')
        self.assertEqual(why('MBC 2 HD', self.owner('stctv.0a1b2c')), '')         # a number says nothing
        self.check.confirm('MBC 2 HD', self.owner('MBC4.ae'))
        self.assertEqual(why('MBC 2 HD', self.owner('MBC4.ae')), '')

    def engine(self):
        owners = {'1': self.owner('MBC2.ae'), '2': self.owner('MBC2.ae', 'manual'), '3': self.owner('Dead.ae', 'manual'),
                  '4': self.owner('MBC2.ae'), '7': self.owner('Dead.ae'), '8': self.owner('polsat.pl')}
        names = {'1': 'MBC 2 HD', '2': 'POLSAT', '3': 'POLSAT', '4': 'POLSAT', '5': 'POLSAT', '6': 'POLSAT', '7': 'NOTHING', '8': 'PL POLSAT'}

        class Store(object):
            _canonical_ref_key = staticmethod(lambda ref: ref)
            is_ignored = lambda self, ref: False
            all_readonly = lambda self: {'old::Polsat.pl': {'refs': ['5', '6'], 'mode': 'manual'}, 'on::MBC2.ae': {'refs': ['1']}}

        class Preferences(object):
            selected_mapping_ids = lambda self: ['on']

        class Engine(object):
            store, source_preferences, groups = Store(), Preferences(), [{'kind': 'bouquet', 'label': 'PL ROZRYWKA'}]
            services = lambda self, group: [{'ref': r, 'name': n} for r, n in sorted(names.items())] + [{'ref': '1', 'name': 'MBC 2 HD'}]
            owner = lambda self, service: owners.get(service['ref'])
            is_blocked = lambda self, ref: ref == '6'
            _auto_allowed_source_ids = lambda self: {'on'}
            _guide_strength = lambda self, sid, cid: (3, 0.0, True) if cid == 'Dead.ae' else (0, 60.0, True)
            _source_by_id = lambda self, sid: {'countries': ['PL']}

            def matches(self, service, limit=12):
                row = {'channel_id': 'Polsat.pl', 'display_name': 'Polsat', '_precision_grade': 'SAFE', '_guide_label': 'x'}
                return [dict(row, source_id='sleeps'), dict(row, source_id='on', _suggestion_active=True)] if service['name'] == 'POLSAT' else []
        return Engine()

    def test_examine(self):
        rows, numbers = self.d.examine(self.engine())
        self.assertEqual([(r['why'], r['on'], [c['ref'] for c in r['channels']]) for r in rows],
                         [('wrong', True, ['4']), ('empty', True, ['3']), ('off', True, ['5']), ('mine', False, ['2'])])
        self.assertTrue(all(g['source_id'] == 'on' for r in rows for g in r['guides']))      # never a source that is off
        self.assertEqual(numbers, {'checked': 7, 'sick': 5, 'without': 1})                 # 6 was removed by the user
        self.assertEqual(self.d.examine(self.engine(), stopped=lambda: True), ([], {'checked': 0, 'sick': 0, 'without': 0}))

    def test_the_daily_repair_changes_a_wrong_guide_of_its_own(self):
        fix, engine = self.missing.auto_fix, self.engine()
        row = {'source_id': 'on', 'channel_id': 'Polsat.pl', 'display_name': 'Polsat', '_precision_grade': 'SAFE', '_precision_auto': True,
               '_precision_confidence': 980, '_guide_label': '3d', '_guide_hours': 60, '_guide_class': 0, '_suggestion_active': True}
        engine.matches = lambda service, limit=12: [dict(row)]
        engine.groups = [{'kind': 'sat', 'label': '7.0W', 'key': 'x'}]
        engine.services = lambda group: [{'ref': r, 'name': 'POLSAT', 'orbital': -7.0} for r in '124']
        report, records = fix.analyse(engine, 3, None)
        self.assertEqual((report['wrong'], report['with_guide']), (2, 1))                # 2 is the choice of the user
        self.assertEqual([sorted(r['refs']) for r in records], [['1', '4']])
        engine.matches = lambda service, limit=12: []
        self.assertEqual((fix.analyse(engine, 3, None)[0]['with_guide']), 3)             # nothing better: it stays

    def test_the_new_satellite_logos(self):
        from EPGManager.core import satellite_names
        for degrees, name in ((52.5, 'yahsat'), (52.0, 'turkmenalem'), (51.5, 'belintersat'), (-24.5, 'alcomsat')):
            self.assertTrue(satellite_names.logo(degrees).endswith(name + '.png'), name)
        self.assertEqual(satellite_names.name(-24.5, ''), 'Alcomsat 1')


class SatellitePages(unittest.TestCase):
    def setUp(self):
        _load()
        from EPGManager.core import guide_check, satellite_names, source_logo
        self.check, self.names, self.logo = guide_check, satellite_names, source_logo
        self.ns = {'guide_check': guide_check}
        exec(_functions('ui/satellites.py', 'tally', 'in_order'), self.ns)
        exec(_functions('ui/satellite_channels.py', 'WITHOUT', 'seen', 'jump', 'guide_lines', 'LETTERS', 'PROBLEMS_FIRST'), self.ns)

    def test_logo_and_name_of_a_satellite(self):
        have = {'/media/hdd/piconSat/70W.png', '/media/hdd/piconSat/08W.PNG'}
        logo = lambda o: self.names.logo(o, exists=have.__contains__)
        self.assertEqual((logo(-7.0), logo(-0.8), logo(26.0), logo(None)),
                         ('/media/hdd/piconSat/70W.png', '/media/hdd/piconSat/08W.PNG', '', ''))
        ours = self.names.logo(-7.0).replace('\\', '/')
        self.assertTrue(ours.endswith('/icons/satellites/nilesat.png'), ours)
        for name in self.names.OPERATORS:
            with open(str(PLUGIN / 'icons/satellites' / (name + '.png')), 'rb') as f:
                head = f.read(26)
            self.assertEqual((head[16:24], head[25]), (b'\0\0\0\xb0\0\0\0\x6a', 6), name)       # 176 x 106, transparent
        self.assertEqual(sum(len(p) for p in self.names.OPERATORS.values()), len(self.names.OPERATOR))
        self.assertEqual((self.names.name(-7.0), self.names.name(77.5), self.names.name(None, 'X')), ('Nilesat', '77.5\u00b0E', 'X'))
        self.assertEqual(self.names.position(-0.8), '0.8\u00b0W')

    def test_picon_of_a_channel(self):
        path = '/picon/1_0_1_4_66_FF22_DE80000_0_0_0.png'
        ref = '1:0:19:4:66:FF22:DE80000:0:0:0:'
        self.assertEqual(self.logo.picon(ref, exists={path}.__contains__), path)
        self.assertEqual(self.logo.picon('bad', exists={path}.__contains__), '')
        iptv = '4097:0:1:0:0:0:0:0:0:0:abc%3a//x:Name'
        self.assertTrue(self.logo.of_another('/picon/1_0_19_2201_1F86_E0_1040000_0_0_0.png', iptv))
        self.assertFalse(self.logo.of_another('/picon/tf1.png', iptv))
        self.assertFalse(self.logo.of_another(path, ref))
        self.assertEqual(self.logo.picon(iptv, exists={path}.__contains__), '')
        self.logo.learn({'s::c': {'refs': [iptv, ref]}})
        self.addCleanup(self.logo.learn, {})
        self.assertEqual(self.logo.picon(iptv + ' other', exists={path}.__contains__), path)

    def test_order_filter_and_letters(self):
        rows = [{'name': n, 'ref': n, '_state': s} for n, s in (('2M', 'ok'), ('Abu Dhabi', 'none'), ('Al Aoula', 'check'), ('BBC', 'empty'), ('MBC 1', 'off'))]
        seen, jump = self.ns['seen'], self.ns['jump']
        named = lambda found: [r['name'] for r in found]
        self.assertEqual(named(seen(rows, 'check')), ['Al Aoula', 'BBC'])
        self.assertEqual(named(seen(rows, 'missing')), ['Abu Dhabi', 'MBC 1'])
        self.assertEqual(named(seen(rows, '', 'mbc')), ['MBC 1'])
        self.assertEqual(named(seen(rows, problems_first=True)), ['BBC', 'Al Aoula', 'Abu Dhabi', 'MBC 1', '2M'])
        self.assertEqual([jump(rows, 0, 2), jump(rows, 1, 2), jump(rows, 3, 2), jump(rows, 0, 6), jump(rows, 4, 9), jump(rows, 4, 1)], [1, 3, 1, 4, 4, 0])
        self.assertEqual(self.ns['tally'](rows), (1, 2, 2))
        sats = [{'key': 'a', 'orbital': -7.0}, {'key': 'b', 'orbital': 13.0}, {'key': 'c', 'orbital': -30.0}]
        self.assertEqual([g['key'] for g in self.ns['in_order'](sats, {'b': (5, 1, 9)})], ['b', 'c', 'a'])

    def test_the_guide_in_use_comes_first(self):
        owner = {'source_id': 's', 'channel_id': 'X'}
        lines = self.ns['guide_lines'](owner, [{'source_id': 't', 'channel_id': 'y'}, {'source_id': 'S', 'channel_id': 'x', '_guide_label': '7d'}])
        self.assertEqual([(e['channel_id'], e['_used']) for e in lines], [('x', True), ('y', False)])
        self.assertEqual([e['_used'] for e in self.ns['guide_lines'](owner, [])], [True])
        self.assertEqual(self.ns['guide_lines'](None, []), [])

    def test_right_or_wrong_name(self):
        same = self.check.same_name
        for name, guide, cid in (('Al Arabiya HD', '\u0627\u0644\u0639\u0631\u0628\u064a\u0629', 'AlArabiya.ae@SD'),
                                 ('Hadramout TV', '\u062d\u0636\u0631\u0645\u0648\u062a', 'hadhramauttv.ye@sd'),
                                 ('Al Rayyan HD', 'alrayyantv.qa@sd', 'alrayyantv.qa@sd')):
            self.assertTrue(same(name, guide, cid), name)
        for name, guide in (('Saudi TV', 'AlSaudiya.sa@sd'), ('Tunisia Nat1 HD', 'ElWatania1.tn@SD'), ('Oman TV General HD', 'OmanTV.om@SD'),
                            ('Rotana Cinema EGY', 'rotanacinemaegypt.eg@sd'), ('KSA SPORTS 1', 'saudisports1.sa'), ('Alkass four HD', 'alkassfour.qa@sd'), ('Tunisia 2 HD', 'ElWatania2.tn@SD')):
            self.assertTrue(same(name, guide, guide), name)
        self.assertIsNot(same('Tunisia Nat2', 'ElWatania1.tn@SD', 'ElWatania1.tn@SD'), True)
        self.assertIsNot(same('Al Jazeera Live', 'Al Jazeera Arabe', 'aljazeeraarabe.nws'), True)
        self.assertIsNot(same('BBC News', 'BBC World', 'BBCArabic.uk@SD'), True)
        self.assertIs(same('TF1 SERIES FILMS', 'beIN SPORTS MAX 10', 'bein10max.fr'), False)
        self.assertIsNot(same('MBC 2', 'MBC 1', 'mbc1.ae@sd'), True)

    def test_links_that_cannot_be_right(self):
        no = self.check.impossible
        qatar = ('qatartelevision2.qa@sd', 'qatartelevision2.qa@sd')
        self.assertTrue(no('TV 2', *qatar))
        self.assertTrue(no('\u041d\u0422\u0412 (+2)', *qatar))
        self.assertTrue(no('Test 1', 'One TV', 'stctv.af9318087633'))
        for name, guide, cid in (('ONE TV', 'One TV', 'stctv.af'), ('FR: TF1', 'TF1', 'TF1.fr'), ('UK: 5 HD', 'Channel 5', 'Channel5.uk'),
                                 ('5 STAR', '5STAR', '5STAR.uk'), ('MBC 1', 'MBC 1', 'mbc1.ae@sd'), ('M6', 'M6', 'M6.fr')):
            self.assertFalse(no(name, guide, cid), name)
        self.assertFalse(no('Qatar TV 2', *qatar))
        self.assertFalse(no('\u041d\u0422\u0412', 'NTV.ru', 'NTV.ru'))
        self.assertFalse(no('TV 2', 'TV 2', 'tv2.dk'))
        self.assertFalse(no('', *qatar))

    def test_verdict(self):
        from EPGManager.core import guide_now
        c, now = self.check, int(time.time())
        c.CONFIRMED_PATH = os.path.join(tempfile.mkdtemp(), 'yes.json')
        self.addCleanup(guide_now._TABLES.clear)
        show = lambda title: [(now - 60, now + 600, title), (now + 600, now + 900, 'Next show')]
        guide_now._TABLES.update({'s': (now, {'x': show('Big Match Live')}), 't': (now, {'y': show('Big Match')})})
        owner = {'source_id': 's', 'channel_id': 'x', 'display_name': 'MBC 1', 'mode': 'auto'}
        other = [{'source_id': 't', 'channel_id': 'y', 'display_name': 'MBC1', '_suggestion_source_label': 'T'}]
        say = lambda name, on_air, rows=(): c.verdict(name, owner, c.state(name, owner), on_air, rows, now)
        self.assertEqual(say('MBC 1 HD', '', other), ('ok', 'Correct: T shows the same programme now.'))
        self.assertEqual(say('MBC 1 HD', 'Big Match Live')[1], 'Correct: the name and the programme match.')
        self.assertEqual(say('MBC 1 HD', 'Cooking today')[0], 'check')
        self.assertEqual(say('MBC 1 HD', 'Next show')[0], 'ok')          # the change of programme
        self.assertEqual(say('Dubai One', 'Big Match Live', other)[0], 'check')
        self.assertEqual(c.state('MBC 1', owner, (c.id_quality.EMPTY, 0, True)), 'empty')
        self.assertEqual(c.state('MBC 1', None), 'none')
        c.confirm('Dubai One', owner)
        self.assertEqual((c.state('Dubai One HD', owner), say('Dubai One', '')[1]), ('ok', 'You confirmed this guide.'))

    def test_worker_runs_the_latest_job_by_priority(self):
        from EPGManager.core.background import Worker
        import threading
        worker, gate, order = Worker(), threading.Event(), []
        self.addCleanup(worker.close)
        worker.submit('first', gate.wait, 0)
        time.sleep(0.05)
        worker.submit('late', lambda: order.append('late'), 9)
        worker.submit('soon', lambda: order.append('old'), 1)
        worker.submit('soon', lambda: order.append('soon'), 1)
        worker.submit('bad', lambda: 1 / 0, 2)
        gate.set()
        end = time.time() + 3
        while len(order) < 2 and time.time() < end:
            time.sleep(0.01)
        time.sleep(0.05)
        self.assertEqual(order, ['soon', 'late'])
        self.assertEqual(worker.take('bad', 'none'), {'bad': None})


class SourceChannels(unittest.TestCase):
    def setUp(self):
        _load()
        from EPGManager.core import guide_now, source_details
        self.d, self.now = source_details, guide_now

    def test_on_off_and_why(self):
        sid, stem = 'ext_epgscrapers_stctv', 'stctv'
        data = {'id_monitor': {stem: [{'id': 'N', 'name': 'Al Nahar 10', 'reason': 'ZERO_FUTURE_EPG'},
                                      {'id': 'x', 'name': 'Al Nahar 3', 'future_programmes': 9},
                                      {'id': 'm', 'name': 'Al Nahar 2', 'future_programmes': 9}],
                               'osn': [{'id': 'x', 'name': 'Al Nahar 10 HD', 'future_programmes': 5}]}}
        rows = self.d.listing(self.d.checked(sid, data, lambda s, c: 'NO_EPG' if c == 'N' else 'WARNING'), {'z': 'old'}, {'x': ['1'], 'n': ['2'], 'gone.qa': ['3']})
        self.assertEqual([(r['name'], r['on'], r['refs'], r['elsewhere']) for r in rows],
                         [('Al Nahar 3', True, ['1'], ''), ('Al Nahar 2', True, [], ''), ('Al Nahar 10', False, ['2'], 'OSN'), ('gone', False, ['3'], '')])
        self.assertIn('no longer at this source', self.d.why_off(rows[3]))
        self.assertIn('OSN has a guide', self.d.why_off(rows[2]))
        self.assertEqual(self.d.why_off({'on': None}), '')

    def test_programmes_of_one_channel(self):
        item = '<programme start="202612%02d120000 +0000" stop="202612%02d130000 +0000" channel="%s"><title>%s</title><desc>A &amp; B</desc></programme>'
        text = '<tv>' + item % (25, 25, 'A&amp;E.us', 'One') + item % (27, 27, 'a&amp;e.US', 'Three') + item % (26, 26, 'A&amp;E.us', 'Two') + \
            item % (26, 26, 'Other', 'No') + item % (20, 20, 'A&amp;E.us', 'Over') + '</tv>'
        now = self.now.stamp('20261225110000 +0000')
        rows = self.now.of_channel([text[i:i + 37] for i in range(0, len(text), 37)], 'A&E.us', now, 3600)
        self.assertEqual([r[2:] for r in rows], [('One', 'A & B'), ('Two', 'A & B'), ('Three', 'A & B')])
        self.assertEqual(rows[0][0], now + 7200)

    def test_next_and_previous_day(self):
        noon = time.mktime((2026, 12, 25, 12, 0, 0, 0, 0, -1))
        rows = [(noon + h * 3600, 0, '') for h in (0, 1, 24, 25, 48)]
        self.assertEqual([self.d.day(rows, *x) for x in ((1, 1), (3, 1), (4, 1), (3, -1), (0, -1))], [2, 4, 4, 0, 0])
        self.assertEqual(self.d.day([], 0, 1), 0)

    def test_picon_by_name(self):
        from EPGManager.core import picon_names as p, source_logo
        lines = 'eDVB services /4/\ntransponders\nend\nservices\n' + \
            '0064:00820000:0001:0002:2:0:0\nDubai One\np:X\n' + '0065:00820000:0001:0002:25:0:0\nDubai One HD\np:X\n' + \
            'bad\nname\np:\n' + '0066:00820000:0001:0002:1:0:0\nTunisia NAT 1\np:X\n' + 'end\nHave a lot of fun!'
        table = p.read(lines.split('\n'))
        self.assertEqual(table['dubai 1'], ['1:0:19:65:1:2:820000:0:0:0:', '1:0:2:64:1:2:820000:0:0:0:'])
        p._TABLE.clear(); p._FOUND.clear(); p._TABLE.update(table)
        disk = {'/media/usb/picon/1_0_19_65_1_2_820000_0_0_0.png': 1, '/picon/1_0_1_66_1_2_820000_0_0_0.png': 1}
        named = lambda *n: source_logo.named(*n, exists=disk.__contains__)
        for name in ('Dubai One', 'AE| DUBAI ONE FHD', 'Dubai One - Live', '\u062f\u0628\u064a \u0648\u0627\u0646'):
            self.assertIn('_65_', named(name), name)
        self.assertEqual((named('Dubai Two'), named(''), named('Dubai')), ('', '', ''))
        self.assertIn('_66_', source_logo.find('ext_epgscrapers_tunisiatv', dict, exists=disk.__contains__))
        self.assertIn('_65_', source_logo.picon('4097:0:1:0:0:0:0:0:0:0:', 'UAE: Dubai One', exists=disk.__contains__))
        self.assertTrue(source_logo.named('STARZPLAY Sports 1').endswith('starzplay.png'))
        self.assertEqual(source_logo.named('Zee Tamil', 'starzplay 12'), '')
        p._TABLE.clear(); p._FOUND.clear()

    def test_logos_of_the_plugin(self):
        from EPGManager.core import source_logo
        for name in ('stctv', 'elcinema', 'starzplay'):
            path = source_logo.find('ext_epgscrapers_' + name, dict)
            self.assertTrue(path.endswith(name + '.png') and os.path.isfile(path), path)


class FailureMessage(unittest.TestCase):
    def test_only_after_the_last_attempt(self):
        src = (PLUGIN / 'core/scheduler.py').read_text(encoding='utf-8')
        start = src.index('    def _record_failure(')
        import textwrap
        class Log(object):
            error = warning = exception = lambda *_a: None
        ns = {'time': time, 'log': Log()}
        exec(textwrap.dedent(src[start:src.index('    def _tick(', start)]), ns)
        told = []
        me = types.SimpleNamespace(_failed_attempts=0, _attempt_slot=1, on_failed=lambda: told.append(1))
        for want in (0, 0, 1):
            ns['_record_failure'](me, 'x')
            self.assertEqual(len(told), want)


class DaysOfGuide(unittest.TestCase):
    def test_far_events_are_not_loaded(self):
        _load()
        from EPGManager.core.direct_native_import import FirstWriteFlushProxy
        now = int(time.time())
        proxy = FirstWriteFlushProxy(None, False, 2)
        near, far = (now + 3600, 60, 'a'), (now + 5 * 86400, 60, 'b')
        self.assertEqual(list(proxy._near([near, far])), [near])
        self.assertEqual(proxy.too_far, 1)
        self.assertEqual(len(list(FirstWriteFlushProxy(None, False, 0)._near([near, far]))), 2)

    def test_no_schedule_is_not_a_programme(self):
        _load()
        from EPGManager.core.direct_native_import import FirstWriteFlushProxy
        proxy = FirstWriteFlushProxy(None, False, 0)
        real, fake = (1, 60, 'News'), (2, 60, ' \u062c\u062f\u0648\u0644 \u0627\u0644\u0628\u0631\u0627\u0645\u062c \u063a\u064a\u0631 \u0645\u062a\u0627\u062d')
        self.assertEqual(proxy._near([real, fake]), [real])
        self.assertEqual(proxy._near((fake,)), ())
        self.assertEqual(proxy._near(fake), ())
        self.assertEqual(proxy._near(real), real)


class Languages(unittest.TestCase):
    def setUp(self):
        _load()
        from EPGManager.core import i18n
        self.i18n = i18n
        self.addCleanup(i18n.use, 'en')

    def words(self, code):
        self.i18n.use(code)
        return self.i18n._CACHE['words']

    def test_same_texts_and_same_values(self):
        import re
        fr, ar = self.words('fr'), self.words('ar')
        self.assertEqual(set(fr), set(ar))
        self.assertGreater(len(fr), 250)
        marks = lambda t: re.findall(r'%(?:\.\d+)?[dsf]', t)
        for table in (fr, ar):
            for key, text in table.items():
                self.assertTrue(text.strip(), key)
                self.assertEqual(marks(key), marks(text), key)

    def test_choice_and_fallback(self):
        i18n, path = self.i18n, os.path.join(tempfile.mkdtemp(), 'lang')
        self.assertEqual(i18n.choice(path), '')
        i18n.set_choice('ar', path)
        self.assertEqual(i18n.choice(path), 'ar')
        i18n.set_choice('', path)
        self.assertEqual(i18n.choice(path), '')
        i18n.use('de')
        self.assertEqual((i18n.current(), i18n.T('Settings'), i18n.num(12345)), ('en', 'Settings', '12,345'))
        i18n.use('fr')
        self.assertEqual((i18n.T('Settings'), i18n.T('no such text'), i18n.num(12345)), ('R\u00e9glages', 'no such text', '12\u00a0345'))
        self.assertEqual(i18n.progress({'stage': 'NATIVE IMPORT', 'native': {'imported_events': 1000}}), 'Chargement du guide, 1\u00a0000 programmes')


class OldGuides(unittest.TestCase):
    def test_old_guide(self):
        _load()
        from EPGManager.core import source_board, source_fast_status as fast
        now, day = 1798100000, 86400
        self.assertTrue(fast.old_guide({'remote_updated': now - 57 * day, 'checked': now}))
        # Checked long ago, but the file was new at that moment.
        self.assertFalse(fast.old_guide({'remote_updated': now - 41 * day, 'checked': now - 40 * day}))
        self.assertFalse(fast.old_guide({'remote_updated': 0, 'checked': now}))
        self.assertFalse(fast.old_guide(None))
        row = {'x': {'remote_updated': now - 57 * day, 'checked': now, 'online': True}}
        self.assertEqual(source_board.health({'id': 'x'}, {}, row), ('Old guide', 'bad'))
        self.assertIn('is old', source_board.describe({'id': 'x'}, True, {}, row, {}))

    def test_a_useless_source_is_never_used(self):
        _load()
        from EPGManager.core import auto_fix

        class Store(object):
            _canonical_ref_key = staticmethod(lambda r: r)
            is_ignored = staticmethod(lambda r: False)

        class Engine(object):
            store = Store()
            groups = [{'kind': 'bouquet', 'label': 'PL | SPORT', 'key': 'p'}]
            is_blocked = staticmethod(lambda r: False)
            _guide_strength = staticmethod(lambda s, c: (0, None, False))
            services = staticmethod(lambda g: [{'ref': '1:0:1:%d:0:0:0:0:0:0:' % i, 'name': n} for i, n in enumerate(('A', 'B', 'C'))])
            owner = staticmethod(lambda s: {'A': {'source_id': 'old', 'channel_id': 'a', 'mode': 'auto'},
                                            'B': {'source_id': 'old', 'channel_id': 'b', 'mode': 'manual'}}.get(s['name']))
        foreign = lambda s, c: ('source_off', {'source_id': 'old', 'channel_id': 'c', 'display_name': 'C'}) if s['name'] == 'C' \
            else ('fix', {'source_id': 'new', 'channel_id': 'a', 'display_name': 'A'})
        report, records = auto_fix.analyse(Engine(), 3, None, foreign, 5, {'old'})
        self.assertEqual((report['with_guide'], report['dead'], report['fix'], report['advice']), (1, 1, 1, []))
        self.assertEqual(records[0]['source_id'], 'new')


class ForeignLists(unittest.TestCase):
    def setUp(self):
        _load()
        from EPGManager.core import auto_fix, list_country, source_board
        self.fix, self.lc, self.board = auto_fix, list_country, source_board

    def test_country_of_a_list(self):
        for label, code in (('FR | FRANCE HEVC VIP', 'FR'), ('pTV ITALY', 'IT'), ('Royaume-Uni', 'GB'), ('ALLEMANDES (Deutsch)', 'DE'),
                            ('AR | BEIN', ''), ('FRANCE ARABE', ''), ('MY MALAYSIA', 'MY'), ('OSN+', ''),
                            ('Scandinavie (Danemark Norway Sweden)', '')):
            self.assertEqual(self.lc.list_country(label), code, label)

    def test_same_name(self):
        for a, b, c in (('TF1 FHD', 'TF1', 'FR'), ('13EME RUE HD', '13\u00e8me RUE', 'FR'), ('ITALIA 1 HD', 'Italia Uno', 'IT'),
                        ('Sky Crime', 'Sky Crime - 414 - 128', 'IT'), ('RTL 2 HD', 'RTL II', 'DE'), ('SRF 2 HD', 'SRF zwei', 'CH'),
                        ('DE NAT GEO HD', 'National Geographic', 'DE'), ('NICK JR', 'Nick Junior', 'IT')):
            self.assertTrue(self.lc.same_name(a, b, c), (a, b))
        for a, b, c in (('DISNEY JUNIOR HD', 'Disney Channel', 'PT'), ('Ziggo Sport 2', 'Ziggo Sport 3', 'NL'), ('CANAL+ SPORT', 'CANAL+', 'FR'),
                        ('National Geographic Wild', 'National Geographic', 'FR'), ('NOW Rock', "Now 90's", 'GB'), ('HD', 'HD', 'FR'),
                        ('DISNEY CHANNEL+1', 'Disney Channel', 'FR')):
            self.assertFalse(self.lc.same_name(a, b, c), (a, b))

    def row(self, **change):
        return dict({'_precision_auto': True, '_precision_confidence': 960, '_suggestion_active': True, '_guide_class': 1,
                     'source_id': 'fr', 'channel_id': 'TF1.fr', 'display_name': 'TF1'}, **change)

    def test_pick_foreign(self):
        where = lambda sid: {'FR'} if sid == 'fr' else {'IT'}
        pick = lambda *rows: self.fix.pick_foreign(rows, 'TF1 HD', 'FR', where)[0]
        self.assertEqual(pick(self.row()), 'fix')
        self.assertEqual(pick(self.row(_suggestion_active=False)), 'source_off')
        self.assertEqual(pick(self.row(_suggestion_active=False), self.row()), 'fix')
        for change in ({'source_id': 'it'}, {'display_name': 'TF1 Series'}, {'_precision_confidence': 900}, {'_guide_class': 3},
                       {'_precision_auto': False}):
            self.assertEqual(pick(self.row(**change)), 'none', change)

    def test_budget_follows_memory(self):
        self.assertEqual(self.fix.foreign_budget(250), 0)
        self.assertEqual(self.fix.foreign_budget(600), 5120)
        self.assertEqual(self.fix.foreign_budget(4000), self.fix.MAX_FOREIGN)

    def test_analyse_counts_advice_and_budget(self):
        store = types.SimpleNamespace(_canonical_ref_key=lambda r: r, is_ignored=lambda r: False)
        names = ['TF1', 'M6', 'W9', 'Off 1', 'Off 2']

        class Engine(object):
            groups = [{'kind': 'bouquet', 'key': 'f', 'label': 'FR | TNT'}, {'kind': 'bouquet', 'key': 'x', 'label': 'PPV'}]

            def __init__(self):
                self.store = store

            def services(self, g):
                return [{'name': n, 'ref': g['key'] + n} for n in names]

            is_blocked = staticmethod(lambda ref: False)
            owner = staticmethod(lambda s: None)
        off = lambda n: ('source_off', self.row(source_id='pl', display_name=n))
        foreign = lambda s, c: off(s['name']) if s['name'].startswith('Off') else ('fix', self.row(display_name=s['name'], channel_id=s['name']))
        report, records = self.fix.analyse(Engine(), 3, None, foreign, 2)
        self.assertEqual((report['fix'], report['source_off'], report['none']), (2, 2, 6))
        self.assertEqual(report['advice'], [['pl', 2, ['Off 1', 'Off 2']]])
        self.assertEqual(report['used'], {'fr': 2})
        self.assertEqual(len(records), 2)

    def test_board(self):
        b = self.board
        items = [{'id': 'a', 'name': 'beIN', 'group': 'EPG SCRAPERS'}, {'id': 'f', 'name': 'France TNT', 'countries': ['FR', 'BE'], 'provider': 'RYTEC'},
                 {'id': 'g', 'name': 'France', 'countries': ['FR'], 'provider': 'EPGSHARE'}, {'id': 'i', 'name': 'News', 'countries': ['INT']},
                 {'id': 'u', 'name': 'UK', 'countries': ['UK'], 'provider': 'RYTEC'}]
        groups = b.groups(items, {'a', 'f'}, {'f': 9})
        self.assertEqual([g[0] for g in groups], [b.ARABIC, 'France', 'United Kingdom', b.WORLD])
        self.assertEqual((groups[1][2], groups[1][3], b.label_of(groups[1][1][1])), (1, 9, 'France (EPGShare)'))
        tips = b.suggestions(items, {'a', 'f'}, [['u', 40, ['ITV']], ['g', 500, []], ['f', 900, []], ['i', 2, []], ['gone', 99, []]])
        self.assertEqual([(t[0]['id'], t[1]) for t in tips], [('g', 500), ('u', 40)])
        self.assertEqual(b.health(items[0], {'a': {'ok': True, 'active_channels': 0}}, {}), ('No programmes', 'bad'))
        self.assertEqual(b.health(items[1], {}, {'f': {'online': True, 'checked': 5}}), ('Good', 'good'))
        self.assertEqual(b.health(items[1], {}, {}), ('Not checked yet', 'unknown'))
        self.assertIn('500 of your channels', b.describe(items[2], False, {}, {}, {}, 500))
        self.assertEqual(b.age(1000, 1000 + 3 * 86400), '3 days ago')


class OneSource(unittest.TestCase):
    def test_one_source_keeps_the_totals_of_home(self):
        _load()
        from EPGManager.core import activity_store, epg_cycle
        saved = {}
        real = (activity_store.load, activity_store.update, activity_store.record_cycle)
        activity_store.load = lambda *a: {'last_import': {'written_services': 3867, 'timestamp': 5}}
        activity_store.update = lambda section, values, *a: saved.__setitem__(section, dict(values))
        activity_store.record_cycle = lambda **v: saved.__setitem__('cycle', v)
        try:
            for scope, one in (('SOURCE IMPORT', True), ('FAST IMPORT', False)):
                saved.clear()
                stamps = []
                manager = types.SimpleNamespace(_busy=False, is_busy=lambda: False, _finish_job=lambda: None)
                config = types.SimpleNamespace(set_last_native_import=stamps.append)
                runner = epg_cycle.EPGCycleRunner(manager, config, preferences=object(), scope_label=scope)
                runner._worker = lambda: None
                self.assertTrue(runner.start())
                runner._native_done({'ok': True, 'imported_events': 1}, {}, {})
                self.assertEqual(saved.get('last_import', {}).get('written_services'), 3867 if one else None)
                self.assertEqual('cycle' in saved, not one)
                self.assertEqual(bool(stamps), not one)
        finally:
            activity_store.load, activity_store.update, activity_store.record_cycle = real


class CleanUp(unittest.TestCase):
    def test_screens_leave_the_names_of_enigma2_alone(self):
        """A Screen is a dict with its own methods: self.items = [...] crashes
        the receiver when the screen closes, self.shown is a flag."""
        import ast
        taken = set(dir(dict)) | set('shown show hide close execBegin execEnd doClose setTitle getTitle title setFocus setDesktop '
                                     'applySkin createGUIScreen deleteGUIScreen createSummary addSummary removeSummary session '
                                     'instance desktop onClose onShow onHide onLayoutFinish onShown helpList active screenPath'.split())
        for path in (PLUGIN / 'ui').glob('*.py'):
            for cls in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                if not isinstance(cls, ast.ClassDef) or not any('Screen' in ast.unparse(b) for b in cls.bases):
                    continue
                for node in ast.walk(cls):
                    name = ''
                    if isinstance(node, ast.FunctionDef) and node in cls.body:
                        name = node.name
                    elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store) and ast.unparse(node.value) == 'self':
                        name = node.attr
                    if name not in ('session', '__init__'):
                        self.assertNotIn(name, taken, '%s: %s.%s' % (path.name, cls.name, name))

    def test_removed_parts_are_gone(self):
        for gone in ('online_update.py', 'ui/channel_mapping.py', 'ui/guide.py', 'ui/simple_mapping.py', 'ui/url_repair.py', 'sources/snrt.py'):
            self.assertFalse((PLUGIN / gone).exists(), gone)
        self.assertEqual((PLUGIN / 'plugin.py').read_text(encoding='utf-8').count('WHERE_PLUGINMENU'), 1)

    def test_every_import_resolves(self):
        import ast
        for path in PLUGIN.rglob('*.py'):
            pkg = path.relative_to(PLUGIN).parts[:-1]
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                if not isinstance(node, ast.ImportFrom) or not node.level:
                    continue
                base = PLUGIN.joinpath(*pkg[:len(pkg) - node.level + 1])
                target = base.joinpath(*node.module.split('.')) if node.module else base
                if target.with_suffix('.py').exists():
                    text = target.with_suffix('.py').read_text(encoding='utf-8')
                    for a in node.names:
                        self.assertRegex(text, r'\b%s\b' % a.name, '%s: %s' % (path.name, a.name))
                    continue
                self.assertTrue(target.is_dir(), '%s: %s' % (path.name, node.module))
                init = (target / '__init__.py').read_text(encoding='utf-8')
                for a in node.names:
                    self.assertTrue((target / (a.name + '.py')).exists() or (target / a.name).is_dir() or a.name in init
                                    or (target / 'plugin.py').exists() and a.name == 'plugin', '%s: %s' % (path.name, a.name))

    def test_module_attributes_exist(self):
        """module.name() used on one of our modules must still be defined."""
        import ast
        import re
        texts = dict((p.stem, p.read_text(encoding='utf-8')) for p in (PLUGIN / 'core').glob('*.py'))
        for path in PLUGIN.rglob('*.py'):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            names = {}
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.level and (node.module or '') in ('', 'core'):
                    for a in node.names:
                        if a.name in texts:
                            names[a.asname or a.name] = a.name
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in names:
                    mod = names[node.value.id]
                    self.assertRegex(texts[mod], r'(?m)(def|class) %s\b|^[^\n=]*\b%s\b[^\n]*=|import .*\b%s\b' % ((node.attr,) * 3),
                                     '%s: %s.%s' % (path.name, mod, node.attr))

    def test_cleaner_keeps_what_matters(self):
        _load()
        from EPGManager.core import storage_hygiene as sh
        root = tempfile.mkdtemp()
        epg = os.path.join(root, 'etc/epgmanager_epg')
        maps, backups = os.path.join(epg, 'epgmanager_channels'), os.path.join(epg, 'backups')
        os.makedirs(maps); os.makedirs(backups)
        now = time.time()

        def put(path, days):
            with open(path, 'w') as fh:
                fh.write('x' * 10)
            os.utime(path, (now - days * 86400,) * 2)
        put(os.path.join(epg, 'osn.xml'), 5); put(os.path.join(epg, 'osn.xml.lastgood'), 60)
        put(os.path.join(epg, 'bein.xml'), 1); put(os.path.join(epg, 'rytec.channels.xml'), 90)
        put(os.path.join(epg, 'mine.xml'), 90)
        for i in range(4):
            put(os.path.join(epg, 'rytec.channels.xml.pre-exclusive-%d' % i), 9 - i)
        put(os.path.join(backups, 'my-own-copy.tar.gz'), 300)
        for i in range(8):
            d = os.path.join(backups, 'pre-upgrade-2026%d' % i)
            os.mkdir(d); put(os.path.join(d, 'a'), 1); os.utime(d, (now - (20 - i) * 86400,) * 2)
        done = sh.clean_leftovers(root, ['osn', 'bein'], now)
        self.assertEqual(done['files'], 2 + 2 + 3)
        left = sorted(os.listdir(epg))
        self.assertEqual([x for x in left if 'pre-' in x], ['rytec.channels.xml.pre-exclusive-2', 'rytec.channels.xml.pre-exclusive-3'])
        for keep in ('bein.xml', 'mine.xml', 'rytec.channels.xml'):
            self.assertIn(keep, left)
        self.assertIn('my-own-copy.tar.gz', os.listdir(backups))
        self.assertIn('pre-upgrade-20267', os.listdir(backups))
        self.assertEqual(sh.clean_leftovers(root, ['osn', 'bein'], now)['files'], 0)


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
        for change in ({'_precision_auto': False}, {'_precision_confidence': 800},
                       {'_guide_label': ''}, {'_guide_hours': 2}):
            self.assertEqual(self.fix.pick([dict(self.ROW, **change)])[0], 'review', change)
        unsure = dict(self.ROW, _precision_auto=False)
        self.assertEqual(self.fix.pick([unsure], name='MBC 1 4K')[0], 'fix')
        self.assertEqual(self.fix.pick([unsure], name='MBC 2 4K')[0], 'none')
        self.assertEqual(self.fix.pick([dict(unsure, _guide_hours=2)], name='MBC 1 4K')[0], 'review')
        no = {self.fix.refusal('MBC 1 HD', self.ROW)}
        self.assertEqual(self.fix.pick([self.ROW], name='MBC 1 4K', refused=no)[0], 'none')
        self.assertEqual(self.fix.pick([dict(self.ROW, _guide_class=3)])[0], 'none')
        self.assertEqual(self.fix.pick([dict(self.ROW, _suggestion_current=True)])[0], 'none')
        self.assertEqual(self.fix.pick([dict(self.ROW, _suggestion_active=False)])[0], 'source_off')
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


class SistersKeepTheirGuide(unittest.TestCase):
    """rc125: a choice of the user for one channel left the others without programmes."""
    def setUp(self):
        _load()
        import EPGManager.core.direct_native_import as module
        self.m = module
        self.parsed = {'src': {'tv.iq': ['A', 'B', 'C', 'D']}, 'other': {'x': ['C']}}
        self.rows = {'src::tv.iq': {'mode': 'manual', 'refs': ['A']}}

    def fill(self, blocked=()):
        m, rows = self.m, self.rows
        store = types.SimpleNamespace(blocked_refs=lambda: blocked)
        canon, owners = m._canon_ref, m._fast_single_owner_maps
        m._canon_ref = lambda ref: ref
        m._fast_single_owner_maps = lambda items, parsed, *a, **k: (parsed, {})
        try:
            sisters = m._without_sisters(self.parsed, m._merge_manual_overrides({}, store, store_rows=rows))
            parsed = m._merge_manual_overrides(self.parsed, store, store_rows=rows)
            self.assertEqual(parsed['src']['tv.iq'], ['A'])
            count = m._fill_sisters(parsed, sisters, [], ({}, {}), {}, store, rows)
        finally:
            m._canon_ref, m._fast_single_owner_maps = canon, owners
        return count, parsed

    def test_only_the_ones_without_a_guide(self):
        count, parsed = self.fill(blocked=['D'])
        self.assertEqual(count, 1)
        self.assertEqual(parsed, {'src': {'tv.iq': ['A', 'B']}, 'other': {'x': ['C']}})

    def test_other_choices_of_the_user_stay(self):
        self.rows['off::y'] = {'mode': 'manual', 'refs': ['B']}
        self.assertEqual(self.fill(blocked=['D'])[1]['src']['tv.iq'], ['A'])

    def test_message_of_guide_sources(self):
        src = (PLUGIN / 'ui/sources.py').read_text(encoding='utf-8')
        self.assertNotIn('live.get("result")', src)
        self.assertIn('on_complete=finished', src)


class LoadedGuides(unittest.TestCase):
    """rc125: My channels shows the guide that the import really loads."""
    def setUp(self):
        _load()
        import EPGManager.core.loaded_guides as module
        self.m = module
        self.path = os.path.join(tempfile.mkdtemp(), 'loaded.json')

    def test_only_the_differences_are_written(self):
        table = {'A': [{'source_id': 'Shahid', 'channel_id': 'MBCDramaUSA'}],
                 'B': [{'source_id': 'osn', 'channel_id': 'x'}], 'C': [{'source_id': 'osn', 'channel_id': 'y'}]}
        plan = {'A': {'shahid::mbcdrama'}, 'B': {'osn::x', 'rytec::x'}}
        rows = self.m.differences(table, plan, lambda ref, guides: (guides[0], 'MBC Drama'))
        self.assertEqual(rows, {'A': ['shahid::mbcdramausa', 'shahid::mbcdrama', 'MBC Drama']})
        self.m.remember(rows, self.path)
        self.assertEqual(self.m.read(self.path), rows)

    def test_an_old_note_is_ignored(self):
        old, self.m.read = self.m.read, lambda path=None: {'A': ['s::one', 's::two', 'Two'], 'B': ['s::one', 's::two']}
        try:
            self.assertEqual(self.m.instead('A', {'source_id': 'S', 'channel_id': 'One'}), ('s', 'two', 'Two'))
            self.assertIsNone(self.m.instead('A', {'source_id': 's', 'channel_id': 'three'}))
            self.assertIsNone(self.m.instead('B', {'source_id': 's', 'channel_id': 'one'}))
        finally:
            self.m.read = old

    def test_a_source_loaded_alone_keeps_to_its_channels(self):
        old, self.m.read = self.m.read, lambda path=None: {'P': ['stc::pop', 'rytec::pt', 'x'], 'N': ['old::x', 'stc::pop', 'y']}
        try:
            got = self.m.only_its_own({'stc': {'Pop': ['P', 'N', 'mine', 'same name', 'iptv']}}, {'P', 'mine'},
                                      lambda ref: ref, lambda ref: ref != 'iptv')
            self.assertEqual(got, {'stc': {'Pop': ['N', 'mine', 'iptv']}})
            self.assertEqual(self.m.only_its_own({'stc': {'Pop': ['P']}}, {'P'}, lambda r: r, lambda r: True), {})
        finally:
            self.m.read = old

    def test_place_of_a_guide(self):
        near = self.m.near
        self.assertTrue(near({'name': 'Al Aoula Inter', 'orbital': 13.0}, 'alaoula'))
        self.assertFalse(near({'name': 'Nick Jr.', 'orbital': -30.0}, 'nickjrarabia.ae@sd'))
        self.assertFalse(near({}, 'alaoula'))

    def test_the_choice_of_the_user_is_never_replaced(self):
        src = (PLUGIN / 'core/simple_mapping_engine.py').read_text(encoding='utf-8')
        self.assertIn('self._mapping_mode_class(info.get("mode")) == 1', src)

    def test_length_of_a_programme(self):
        import EPGManager.core.guide_now as guide_now
        self.assertEqual([guide_now.length(0, m * 60) for m in (45, 60, 90, 125)],
                         [guide_now.T('%d min') % 45, '1 h', '1 h 30', '2 h 05'])


class Sport24Retired(unittest.TestCase):
    def setUp(self):
        _load()
        import json
        import EPGManager.core.mapping_store as mapping_store
        self.json, self.ms = json, mapping_store
        self.path = os.path.join(tempfile.mkdtemp(), 'map.json')

    def store(self, mappings):
        with open(self.path, 'w') as fh:
            self.json.dump({'version': 3, 'mappings': mappings}, fh)
        return self.ms.MappingStore(self.path)

    def test_source_is_gone_and_starzplay_is_not_shifted(self):
        import EPGManager.core.external_sources as es
        self.assertNotIn('ext_epgscrapers_sport24', [s['id'] for s in es.SOURCES])
        for targets in self.ms._SPORT24_REPLACED.values():
            self.assertIn(targets[0], es.BY_ID)
        star = es.BY_ID['ext_epgscrapers_starzplay']
        self.assertFalse(star.get('time_shift_minutes'))
        self.assertNotEqual(star['time_policy_version'], 'rc75-source-time-v1')

    def test_channels_move_to_the_replacement(self):
        a, b, c = ['1:0:19:%X:1:1:1:0:0:0:' % i for i in (1, 2, 3)]
        s24, star = 'ext_epgscrapers_sport24::sport24.', 'ext_epgscrapers_starzplay::abudhabisports1.ae@sd'
        store = self.store({
            s24 + 'adsports.1': {'refs': [a, b], 'mode': 'manual', 'display_name': 'AD 1'},
            star: {'refs': [b], 'mode': 'auto-repair', 'display_name': 'AD 1'},
            s24 + 'dubaisports.2': {'refs': [c], 'mode': 'manual', 'display_name': 'Dubai 2'},
            s24 + 'adsports.3': {'refs': ['1:0:19:9:1:1:1:0:0:0:'], 'mode': 'auto-repair', 'display_name': 'AD 3'}})
        rows = store.all()
        self.assertEqual(sorted(rows[star]['refs']), [a, b])
        self.assertEqual(rows[star]['mode'], 'manual')
        self.assertEqual(rows['ext_epgscrapers_dubaiplus::dubaisports2.ae@sd'],
                         {'refs': [c], 'mode': 'manual', 'display_name': 'Dubai 2'})
        self.assertFalse([k for k in rows if 'epgscrapers_sport24' in k])
        self.assertIn(s24 + 'adsports.3', self.json.load(open(self.path))['orphaned_mappings'])

    def test_a_user_of_sport24_gets_the_new_sources(self):
        import EPGManager.core.source_preferences as sp
        path = os.path.join(os.path.dirname(self.path), 'prefs.json')
        with open(path, 'w') as fh:
            self.json.dump({'version': 14, 'countries': {}, 'pinned_ids': [],
                            'selected_ids': ['ext_epgscrapers_sport24', 'ext_epgscrapers_osn']}, fh)
        chosen = sp.SourcePreferences(path).data['selected_ids']
        self.assertEqual(set(chosen), {'ext_epgscrapers_osn', 'ext_epgscrapers_starzplay',
                                       'ext_epgscrapers_dubaiplus', 'ext_epgscrapers_stctv'})



class ListsOfSeveralCountries(unittest.TestCase):
    """rc125: IPTV channels of country, region and subject lists."""

    def setUp(self):
        _load()
        from EPGManager.core import auto_fix, list_country
        self.fix, self.lists = auto_fix, list_country

    def test_the_list_settles_the_country(self):
        row = {'source_id': 'uk', 'channel_id': 'c', 'display_name': 'CNN HD', '_precision_auto': False, '_suggestion_active': True,
               '_precision_confidence': 900, '_precision_reason': 'exact channel identity \u2022 source context requires manual confirmation'}
        pick = lambda row, country: self.fix.pick_foreign([row], 'CNN', country, lambda sid: {'GB'})[0]
        self.assertEqual(pick(row, 'GB'), 'fix')
        self.assertEqual(pick(row, 'FR'), 'none')
        self.assertEqual(pick(dict(row, _precision_reason='close XMLTV ID/name'), 'GB'), 'none')

    def test_countries_of_a_list(self):
        many, one = self.lists.list_countries, self.lists.list_country
        self.assertEqual(many('Allemagne et Autriche'), ['AT', 'DE'])
        self.assertEqual(one('Allemagne et Autriche'), '')
        self.assertEqual(many('Scandinavie'), ['DK', 'FI', 'NO', 'SE'])
        self.assertEqual(many('Hongrie, Tch\u00e9quie, Slovaquie'), ['CZ', 'HU', 'SK'])
        self.assertEqual(many('Am\u00e9rique du Nord'), ['CA', 'MX', 'US'])
        self.assertIn('AR_COUNTRY', many('Latin America'))
        self.assertNotIn('US', many('Latin America'))
        self.assertEqual(one('DSTV SUD AFRIQUE (SOUTH AFRICA)'), 'ZA')
        self.assertEqual(one('MY MALAYSIA'), 'MY')
        self.assertEqual(one('FR | FRANCE HEVC'), 'FR')
        self.assertEqual(one('ETATS-UNIS ( USA )'), 'US')
        for label in ('Sport', 'Documentaires', 'AR IRAQ', 'pTV ARABIC', 'Afrique du Nord', 'Moyen-Orient', ''):
            self.assertEqual(many(label), [], label)
        for label in ('Moyen-Orient', 'Afrique du Nord'):
            self.assertTrue(self.fix.arabic_place({'kind': 'bouquet', 'label': label}, {'name': 'x'}))

    def test_telling(self):
        for name in ('Canal 5', 'Sport 1 HD', 'Discovery Channel', 'ESPN 2', 'Kino', 'HBO'):
            self.assertFalse(self.lists.telling(name), name)
        for name in ('Caracol TV', 'Telefuturo', 'ORF Kitzbuehel'):
            self.assertTrue(self.lists.telling(name), name)

    def test_one_country(self):
        row = lambda cid: ('fix', {'source_id': 's', 'channel_id': cid})
        ask = lambda answers: (lambda place: answers.get(place, ('none', None)))
        pick = self.fix.one_country
        self.assertEqual(pick('Telefuturo', ('CL', 'CO'), ask({'CO': row('a')})), row('a'))
        self.assertEqual(pick('Telefuturo', ('CL', 'CO'), ask({'CO': row('a'), 'CL': row('b')}))[0], 'none')
        self.assertEqual(pick('Telefuturo', ('CZ', 'SK'), ask({'CZ': row('a'), 'SK': row('a')})), row('a'))
        self.assertEqual(pick('Discovery', ('CL', 'CO'), ask({'CO': row('a')}))[0], 'none')
        self.assertEqual(pick('Discovery', ('CO',), ask({'CO': row('a')})), row('a'))

    def _engine(self, lists, owners=None):
        owners = owners or {}

        class Engine(object):
            groups = [{'kind': 'bouquet', 'key': k, 'label': k} for k in lists]
            store = types.SimpleNamespace(_canonical_ref_key=lambda r: r, is_ignored=lambda r: False)
            services = staticmethod(lambda g: [{'ref': r, 'name': n} for r, n in lists[g['key']]])
            is_blocked = staticmethod(lambda r: False)
            owner = staticmethod(lambda s: owners.get(s['ref']))
            matches = staticmethod(lambda s, limit=8: [])
            _guide_strength = staticmethod(lambda s, c: (0, 48.0, True))
        return Engine()

    @staticmethod
    def _ref(sid, path, name):
        return '4097:0:1:%d:0:0:0:0:0:0:http%%3a//example.invalid/%s:%s' % (sid, path, name)

    def test_a_subject_list_learns_the_country_from_the_same_stream(self):
        mine, theirs = self._ref(1, 'a', 'Tele X'), self._ref(2, 'a', 'FR Tele X')
        asked = []
        foreign = lambda s, c: asked.append((s['name'], c)) or ('fix', {'source_id': 'fr', 'channel_id': 'x', 'display_name': 'Tele X'})
        lists = {'Sport': [(mine, 'Tele X')], 'FR | FRANCE': [(theirs, 'FR Tele X')]}
        _report, records = self.fix.analyse(self._engine(lists), 3, None, foreign, 9)
        self.assertEqual(sorted(records[0]['refs']), sorted([mine, theirs]))
        self.assertEqual(set(c for _n, c in asked), {'FR'})

    def test_a_country_list_comes_before_a_subject_list(self):
        ref = self._ref(1, 'a', 'Tele X')
        foreign = lambda s, c: ('fix', {'source_id': 'fr', 'channel_id': 'x', 'display_name': 'Tele X'})
        report, records = self.fix.analyse(self._engine({'Sport': [(ref, 'Tele X')], 'France': [(ref, 'Tele X')]}), 3, None, foreign, 9)
        self.assertEqual((report['channels'], records[0]['refs']), (1, [ref]))

    def test_the_same_stream_has_the_same_guide(self):
        known, copy, other = self._ref(1, 'a', 'Tele X'), self._ref(2, 'a', 'X 4K'), self._ref(3, 'b', 'X 4K')
        owner = {'source_id': 'fr', 'channel_id': 'x', 'mode': 'auto', 'display_name': 'Tele X'}
        from EPGManager.core import guide_check
        guide_check.is_wrong = lambda *_a: False
        lists = {'Mix': [(copy, 'X 4K'), (other, 'X 4K')], 'France': [(known, 'Tele X')]}
        report, records = self.fix.analyse(self._engine(lists, {known: owner}), 3, None, lambda s, c: ('none', None), 9)
        self.assertEqual([r['refs'] for r in records], [[copy]])
        self.assertEqual((report['fix'], report['none'], report['with_guide']), (1, 1, 1))

    def test_index_follows_the_lists_of_the_sources(self):
        from EPGManager.core import smart_name_index_cache as cache
        tmp = tempfile.mkdtemp()
        index, lists = os.path.join(tmp, 'index.gz'), os.path.join(tmp, 'lists')
        os.mkdir(lists)
        old, cache.source_channel_cache.DIR = cache.source_channel_cache.DIR, lists
        try:
            self.assertTrue(cache.outdated(index))
            open(index, 'w').close()
            os.utime(lists, (1000, 1000))
            self.assertFalse(cache.outdated(index))
            os.utime(index, (500, 500))
            self.assertTrue(cache.outdated(index))
        finally:
            cache.source_channel_cache.DIR = old


if __name__ == '__main__':
    unittest.main()
