"""rc90: URL Repair Agent (offline, fake network)."""
import gzip
import importlib.util
import json
import lzma
import os
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / 'source/receiver/rc90/EPGManager'
spec = importlib.util.spec_from_file_location('url_repair_rc90', PLUGIN / 'core/url_repair.py')
ur = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ur)

XML = b'<?xml version="1.0"?><tv><channel id="a"><display-name>A</display-name></channel><programme/></tv>'
OE = 'https://www.open-epg.com/files/'
INDEX = ('<a href="/files/turkey.xml.gz">t</a> <a href="https://www.open-epg.com/files/france.xml.gz">f</a>'
         ' <a href="/files/egypt.xml.gz">e</a> <a href="/files/spain.xml.gz">s</a>').encode()


class FakeNet(object):
    def __init__(self, live):
        self.live = dict(live)
        self.calls = []

    def __call__(self, url, limit=65536, timeout=12):
        self.calls.append(url)
        if url in self.live:
            return 200, self.live[url]
        return 404, b''


def feeds(*urls):
    return dict((u, gzip.compress(XML) if u.endswith('.gz') else (lzma.compress(XML) if u.endswith('.xz') else XML))
                for u in urls)


def openepg(name, url):
    return {'id': 'ext_openepg_' + name.lower().replace(' ', '_'), 'provider': 'OPENEPG', 'name': name,
            'url': url, 'urls': [url]}


class Probe(unittest.TestCase):
    def test_compressed_and_plain_xmltv(self):
        for url in ('http://x/a.xml.gz', 'http://x/a.xz', 'http://x/a.xml'):
            body = feeds(url)[url]
            self.assertTrue(ur.is_xmltv(url, body), url)

    def test_html_error_page_is_not_a_feed(self):
        self.assertFalse(ur.is_xmltv('http://x/a.xml', b'<html><body>Moved</body></html>'))
        self.assertEqual(ur.probe('http://x/a.xml', FakeNet({'http://x/a.xml': b'<html></html>'}))['status'],
                         'not XMLTV')


class Candidates(unittest.TestCase):
    def test_variants(self):
        got = ur.variants(OE + 'turkey3.xml.gz')
        self.assertIn(OE + 'turkey.xml.gz', got)
        self.assertIn('http://www.open-epg.com/files/turkey3.xml.gz', got)
        self.assertIn(OE + 'turkey3.xz', got)
        self.assertNotIn(OE + 'turkey3.xml.gz', got)

    def test_score(self):
        self.assertEqual(ur.score(OE + 'spain1.xml', OE + 'spain1.xml.gz'), 1.0)
        self.assertEqual(ur.score(OE + 'turkey4.xml.gz', OE + 'turkey.xml.gz'), 0.9)
        self.assertGreaterEqual(ur.score(OE + 'egypt_old_v2.xml.gz', OE + 'egypt.xml.gz'), 0.6)
        self.assertLess(ur.score(OE + 'turkey1.xml.gz', OE + 'france.xml.gz'), 0.6)

    def test_index_links(self):
        net = FakeNet({'https://www.open-epg.com/app/guides.php': INDEX})
        links = ur.index_links('https://www.open-epg.com/app/guides.php', net)
        self.assertIn(OE + 'turkey.xml.gz', links)
        self.assertIn(OE + 'france.xml.gz', links)


class Agent(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, 'repairs.json')

    def test_openepg_merge_is_repaired_and_selection_switched(self):
        net = FakeNet(feeds(OE + 'turkey.xml.gz', OE + 'france.xml.gz', OE + 'spain.xml.gz'))
        net.live['https://www.open-epg.com/app/guides.php'] = INDEX
        net.live[ur.REMOTE_FIXES_URL] = b'{}'
        catalogue = [openepg('France', OE + 'france.xml.gz'), openepg('France 1', OE + 'france1.xml.gz'),
                     openepg('Spain', OE + 'spain1.xml'), openepg('Turkey 1', OE + 'turkey1.xml.gz'),
                     openepg('Turkey 2', OE + 'turkey2.xml.gz')]
        report = ur.run(catalogue, ['ext_openepg_turkey_2', 'ext_openepg_france'], fetch=net, path=self.path, workers=1)
        by = dict((r['id'], r) for r in report['results'])
        self.assertEqual(by['ext_openepg_france']['status'], 'ok')
        self.assertEqual(by['ext_openepg_france_1']['replaced_by'], 'ext_openepg_france')
        self.assertEqual(by['ext_openepg_spain']['urls'], [OE + 'spain.xml.gz'])
        self.assertEqual(by['ext_openepg_turkey_1']['status'], 'repaired')
        self.assertEqual(by['ext_openepg_turkey_2']['replaced_by'], 'ext_openepg_turkey_1')
        self.assertEqual(report['swaps'], {'ext_openepg_turkey_2': 'ext_openepg_turkey_1'})

        items = [dict(x) for x in catalogue]
        self.assertEqual(ur.apply(items, ur.load(self.path)), 4)
        spain = [x for x in items if x['id'] == 'ext_openepg_spain'][0]
        self.assertEqual(spain['url'], OE + 'spain.xml.gz')
        self.assertEqual(spain['original_urls'], [OE + 'spain1.xml'])
        self.assertEqual(ur.undo(self.path), 4)
        self.assertEqual(ur.apply([dict(x) for x in catalogue], ur.load(self.path)), 0)

    def test_dead_primary_mirror_moves_last(self):
        good = 'http://www.xmltvepg.nl/azman_basic.xml.xz'
        item = {'id': 'pl', 'provider': 'AZMAN', 'name': 'Poland',
                'urls': ['http://www.topolowa4.pl/azman_basic.xml.xz', good]}
        res = ur.Agent(FakeNet(feeds(good))).repair(item)
        self.assertEqual(res['status'], 'reordered')
        self.assertEqual(res['urls'][0], good)

    def test_github_fix_list_is_tried_first(self):
        new = 'https://new.example/epg/france.xml.gz'
        net = FakeNet(feeds(new))
        net.live[ur.REMOTE_FIXES_URL] = json.dumps({'urls': {OE + 'france9.xml.gz': new}}).encode()
        res = ur.Agent(net).repair(openepg('France 9', OE + 'france9.xml.gz'))
        self.assertEqual((res['status'], res['found_by'], res['urls']), ('repaired', 'GitHub fix list', [new]))

    def test_nothing_found_leaves_source_alone(self):
        net = FakeNet({ur.REMOTE_FIXES_URL: b'{}'})
        report = ur.run([openepg('Mars', OE + 'mars7.xml.gz')], [], fetch=net, path=self.path)
        self.assertEqual(report['results'][0]['status'], 'dead')
        self.assertEqual(ur.load(self.path).get('repairs'), {})


class Wiring(unittest.TestCase):
    def test_hooks(self):
        ext = (PLUGIN / 'core/external_sources.py').read_text(encoding='utf-8')
        self.assertIn('_url_repair.apply(SOURCES)', ext)
        sched = (PLUGIN / 'core/scheduler.py').read_text(encoding='utf-8')
        self.assertIn('url_repair.run_on_receiver(selected_only=True)', sched)
        main = (PLUGIN / 'ui/main.py').read_text(encoding='utf-8')
        self.assertIn('"url_repair": self.open_url_repair', main)

    def test_shared_fix_list_is_valid(self):
        data = json.loads((ROOT / 'config/url_fixes.json').read_text(encoding='utf-8'))
        self.assertEqual(data['urls'][OE + 'turkey3.xml.gz'], OE + 'turkey.xml.gz')

    def test_package(self):
        self.assertIn('__version__ = "2026.12.10-rc90"', (PLUGIN / 'version.py').read_text(encoding='utf-8'))
        listed = set((PLUGIN / 'PACKAGE_MANIFEST.txt').read_text(encoding='utf-8').split())
        files = set(str(p.relative_to(PLUGIN)).replace(os.sep, '/') for p in PLUGIN.rglob('*')
                    if p.is_file() and '__pycache__' not in p.parts)
        self.assertEqual(listed, files)


if __name__ == '__main__':
    unittest.main()
