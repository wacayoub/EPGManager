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
RAW = 'https://raw.githubusercontent.com/wacayoub/EPGManager/'
OE = 'https://www.open-epg.com/files/'
LISTING = RAW.replace('raw.githubusercontent.com', 'api.github.com/repos').rstrip('/')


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


def own(name, url):
    return {'id': 'ext_epgscrapers_' + name, 'provider': 'EPG SCRAPERS', 'name': name.title(),
            'source_repo': 'wacayoub/EPGManager', 'url': url, 'urls': [url]}


def listing(branch, folder, names):
    url = 'https://api.github.com/repos/wacayoub/EPGManager/contents/%s?ref=%s' % (folder, branch)
    return url, json.dumps([{'name': n} for n in names]).encode()


class Probe(unittest.TestCase):
    def test_compressed_and_plain_xmltv(self):
        for url in ('http://x/a.xml.gz', 'http://x/a.xz', 'http://x/a.xml'):
            body = feeds(url)[url]
            self.assertTrue(ur.is_xmltv(url, body), url)

    def test_html_error_page_is_not_a_feed(self):
        self.assertFalse(ur.is_xmltv('http://x/a.xml', b'<html><body>Moved</body></html>'))
        self.assertEqual(ur.probe('http://x/a.xml', FakeNet({'http://x/a.xml': b'<html></html>'}))['status'],
                         'not XMLTV')


class Scope(unittest.TestCase):
    def test_only_epg_manager_github_feeds(self):
        self.assertTrue(ur.is_own(own('osn', RAW + 'main/feeds/osn.xml.gz')))
        self.assertTrue(ur.is_own({'url': RAW + 'epg-data/morocco.xml.gz'}))
        self.assertFalse(ur.is_own({'provider': 'OPENEPG', 'url': OE + 'spain1.xml', 'urls': [OE + 'spain1.xml']}))
        self.assertFalse(ur.is_own({'url': 'https://raw.githubusercontent.com/someone/else/main/x.xml.gz'}))

    def test_third_party_sources_are_never_touched_and_old_repairs_dropped(self):
        tmp = tempfile.mkdtemp(); path = os.path.join(tmp, 'r.json')
        ur.save({'repairs': {'ext_openepg_spain': {'urls': [OE + 'spain.xml.gz']}}}, path)
        dead = {'id': 'ext_openepg_spain', 'provider': 'OPENEPG', 'name': 'Spain', 'url': OE + 'spain1.xml',
                'urls': [OE + 'spain1.xml']}
        net = FakeNet(feeds(OE + 'spain.xml.gz'))
        report = ur.run([dead], [], fetch=net, path=path)
        self.assertEqual(report['checked'], 0)
        self.assertEqual(net.calls, [])
        self.assertEqual(ur.load(path)['repairs'], {})
        item = dict(dead)
        self.assertEqual(ur.apply([item], {'repairs': {'ext_openepg_spain': {'urls': [OE + 'x.xml.gz']}}}), 0)
        self.assertEqual(item['url'], OE + 'spain1.xml')


class Candidates(unittest.TestCase):
    def test_github_doors(self):
        doors = ur.github_doors(RAW + 'main/feeds/osn.xml.gz')
        self.assertEqual(doors[:2], ['https://github.com/wacayoub/EPGManager/raw/main/feeds/osn.xml.gz',
                                     'https://cdn.jsdelivr.net/gh/wacayoub/EPGManager@main/feeds/osn.xml.gz'])
        self.assertIn(RAW + 'epg-data/feeds/osn.xml.gz', doors)
        self.assertEqual(ur.github_doors(OE + 'spain.xml'), [])

    def test_variants(self):
        got = ur.variants(RAW + 'main/feeds/osn2.xml.gz')
        self.assertIn(RAW + 'main/feeds/osn.xml.gz', got)
        self.assertIn(RAW + 'main/feeds/osn2.xz', got)

    def test_score(self):
        self.assertEqual(ur.score(RAW + 'main/feeds/osn2.xml.gz', RAW + 'main/feeds/osn.xml.gz'), 0.9)
        self.assertGreaterEqual(ur.score(RAW + 'main/feeds/stctv_old.xml.gz', RAW + 'main/feeds/stctv.xml.gz'), 0.6)
        self.assertLess(ur.score(RAW + 'main/feeds/osn.xml.gz', RAW + 'main/feeds/bein.xml.gz'), 0.6)
        self.assertEqual(ur.score(RAW + 'main/feeds/stc_tv_old.xml.gz', RAW + 'main/feeds/stctv.xml.gz', {'name': 'STC TV'}), 0.7)

    def test_listing(self):
        url, body = listing('main', 'feeds', ['osn.json', 'osn.xml.gz', 'bein.xml.gz'])
        links = ur.github_listing(RAW + 'main/feeds/x.xml.gz', FakeNet({url: body}))
        self.assertEqual(links, [RAW + 'main/feeds/osn.xml.gz', RAW + 'main/feeds/bein.xml.gz'])


class Agent(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, 'repairs.json')

    def test_raw_down_uses_github_mirror(self):
        jsd = 'https://cdn.jsdelivr.net/gh/wacayoub/EPGManager@main/feeds/osn.xml.gz'
        net = FakeNet(feeds(jsd)); net.live[ur.REMOTE_FIXES_URL] = b'{}'
        res = ur.Agent(net).repair(own('osn', RAW + 'main/feeds/osn.xml.gz'))
        self.assertEqual((res['status'], res['found_by'], res['urls']), ('repaired', 'GitHub mirror', [jsd]))

    def test_renamed_feed_found_in_repository_listing(self):
        new = RAW + 'main/feeds/stctv.xml.gz'
        net = FakeNet(feeds(new)); net.live[ur.REMOTE_FIXES_URL] = b'{}'
        url, body = listing('main', 'feeds', ['stctv.xml.gz', 'osn.xml.gz'])
        net.live[url] = body
        res = ur.Agent(net).repair(own('stctv', RAW + 'main/feeds/stc_tv_v1.xml.gz'))
        self.assertEqual((res['status'], res['found_by'], res['urls']), ('repaired', 'repository file list', [new]))

    def test_merge_and_selection_switch(self):
        new = RAW + 'main/feeds/gulf.xml.gz'
        net = FakeNet(feeds(new)); net.live[ur.REMOTE_FIXES_URL] = json.dumps(
            {'urls': {RAW + 'main/feeds/sport24.xml.gz': new}}).encode()
        catalogue = [own('gulf', new), own('sport24', RAW + 'main/feeds/sport24.xml.gz')]
        report = ur.run(catalogue, ['ext_epgscrapers_sport24'], fetch=net, path=self.path, workers=1)
        by = dict((r['id'], r) for r in report['results'])
        self.assertEqual(by['ext_epgscrapers_sport24']['replaced_by'], 'ext_epgscrapers_gulf')
        self.assertEqual(by['ext_epgscrapers_sport24']['replaced_by_name'], 'Gulf')
        self.assertEqual(report['swaps'], {'ext_epgscrapers_sport24': 'ext_epgscrapers_gulf'})
        items = [dict(x) for x in catalogue]
        self.assertEqual(ur.apply(items, ur.load(self.path)), 1)
        self.assertEqual(items[1]['url'], new)
        self.assertEqual(items[1]['original_urls'], [RAW + 'main/feeds/sport24.xml.gz'])
        self.assertEqual(ur.undo(self.path), 1)

    def test_working_feed_is_left_alone(self):
        url = RAW + 'main/feeds/osn.xml.gz'
        report = ur.run([own('osn', url)], [], fetch=FakeNet(feeds(url)), path=self.path)
        self.assertEqual(report['counts'], {'ok': 1})
        self.assertEqual(ur.load(self.path).get('repairs'), {})

    def test_nothing_found_leaves_source_alone(self):
        net = FakeNet({ur.REMOTE_FIXES_URL: b'{}'})
        report = ur.run([own('mars', RAW + 'main/feeds/mars.xml.gz')], [], fetch=net, path=self.path)
        self.assertEqual(report['results'][0]['status'], 'dead')
        self.assertEqual(ur.load(self.path).get('repairs'), {})


class DeadIDs(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('dead_id_agent_rc90', PLUGIN / 'core/dead_id_agent.py')
        self.d = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.d)

    def e(self, sid, cid, name, health='OK', hours=100, refs=None, locked=False):
        return {'sid': sid, 'cid': cid, 'name': name, 'health': health, 'hours': hours,
                'refs': refs or [], 'locked': locked}

    def test_same_id_in_another_feed(self):
        moves, left = self.d.plan([
            self.e('stctv', 'BahrainTV.bh@SD', 'Bahrain TV', 'NO_EPG', 0, ['1:0:1:A']),
            self.e('elcinema', 'BahrainTV.bh@SD', 'البحرين', hours=158),
            self.e('osn', 'BahrainTV.bh@SD', 'Bahrain TV', hours=30)])
        self.assertEqual([(m['to_sid'], m['how']) for m in moves], [('elcinema', 'same ID in another feed')])
        self.assertEqual(left, [])

    def test_renamed_id_same_name(self):
        moves, _ = self.d.plan([
            self.e('osn', 'Cinema1.ae@SD', 'Alfa Cinema 1', 'NO_EPG', 0, ['r1']),
            self.e('osn', 'osn.900', 'Alfa Cinema 1 HD', hours=80)])
        self.assertEqual((moves[0]['to_cid'], moves[0]['how']), ('osn.900', 'same channel name'))

    def test_safety_rules(self):
        moves, left = self.d.plan([
            self.e('osn', 'DiscoveryChannelMiddleEastAfrica.us@SD', 'Alfa Series +2 HD', 'NO_EPG', 0, ['a']),
            self.e('elcinema', 'DiscoveryChannelMiddleEastAfrica.us@SD', 'Discovery', hours=150),
            self.e('tabie', 'QatarTelevision.qa@SD', 'Qatar TV', 'NO_EPG', 0, ['b'], locked=True),
            self.e('elcinema', 'QatarTelevision.qa@SD', 'قطر', hours=70),
            self.e('rotana', 'RotanaClip.sa@SD', 'Rotana Clip', 'NO_EPG', 0, ['c']),
            self.e('x', 'RotanaClipNew', 'Rotana Clip', hours=5),
            self.e('sport24', 'unused.id', 'Unused', 'NO_EPG', 0, [])])
        self.assertEqual(moves, [])
        self.assertEqual(sorted(u['why'][:10] for u in left),
                         ['feed gives', 'manual map', 'no live ID'])

    def test_compact_and_agreement(self):
        self.assertEqual(self.d.compact('Alfa Al Yawm HD'), self.d.compact('alfa al-yawm'))
        self.assertEqual(self.d.compact('TV 2'), '')
        self.assertTrue(self.d.id_agrees('stctv.cac5e490d765', 'AD Sports 1'))
        self.assertTrue(self.d.id_agrees('QatarTelevision.qa@SD', 'Qatar TV'))
        self.assertFalse(self.d.id_agrees('DiscoveryChannelMiddleEastAfrica.us@SD', 'Alfa Series +2 HD'))


class Wiring(unittest.TestCase):
    def test_hooks(self):
        ext = (PLUGIN / 'core/external_sources.py').read_text(encoding='utf-8')
        self.assertIn('_url_repair.apply(SOURCES)', ext)
        sched = (PLUGIN / 'core/scheduler.py').read_text(encoding='utf-8')
        self.assertIn('url_repair.run_on_receiver(selected_only=True)', sched)
        main = (PLUGIN / 'ui/main.py').read_text(encoding='utf-8')
        self.assertIn('"url_repair": self.open_url_repair', main)

    def test_shared_fix_list_is_valid_and_own_repo_only(self):
        data = json.loads((ROOT / 'config/url_fixes.json').read_text(encoding='utf-8'))
        for old, new in data['urls'].items():
            self.assertTrue(old.startswith(RAW) and new.startswith(RAW))

    def test_package(self):
        self.assertIn('__version__ = "2026.12.10-rc90"', (PLUGIN / 'version.py').read_text(encoding='utf-8'))
        listed = set((PLUGIN / 'PACKAGE_MANIFEST.txt').read_text(encoding='utf-8').split())
        files = set(str(p.relative_to(PLUGIN)).replace(os.sep, '/') for p in PLUGIN.rglob('*')
                    if p.is_file() and '__pycache__' not in p.parts)
        self.assertEqual(listed, files)


if __name__ == '__main__':
    unittest.main()
