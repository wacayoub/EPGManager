# -*- coding: utf-8 -*-
import json
import unittest
import xml.etree.ElementTree as ET

from tools import aljazeera_source, live_catalogue as lc
from tools import find_new_channels as fn


def catalogue(*rows):
    root = ET.Element("channels")
    for sid, cid, name in rows:
        ET.SubElement(root, "channel", {"site_id": sid, "xmltv_id": cid}).text = name
    return root


class TestLiveCatalogue(unittest.TestCase):
    def test_new_number_of_the_same_channel(self):
        live = {str(i): "x%d" % i for i in range(30)}
        live.update({"900": "اقرأ", "901": "MBC1", "902": "MBC1"})
        root = catalogue(("500", "IqraaArabic.sa", "إقرأ"), ("501", "MBC1.ae@SD", "MBC1"), ("1", "a", "x1"))
        self.assertEqual(lc.renumber(root, live), {"500": "900"})
        self.assertEqual([c.get("site_id") for c in root], ["900", "501", "1"])

    def test_short_list_changes_nothing(self):
        self.assertEqual(lc.renumber(catalogue(("500", "a", "Iqraa")), {"900": "Iqraa"}), {})

    def test_extras_are_added_once(self):
        root = catalogue(("1", "a", "A"))
        self.assertEqual(lc.add(root, "s", {"1": "A", "2": "B"}, {"2": "B.id"}), 1)
        self.assertEqual(lc.add(root, "s", {"1": "A", "2": "B"}, {}), 0)
        self.assertEqual(root[1].get("xmltv_id"), "B.id")

    def test_shahid_pages(self):
        def get(params):
            page = json.loads(params["filter"])["pageNumber"]
            return {"productList": {"products": [{"id": page, "title": "t%d" % page}], "hasMore": page < 1}}
        self.assertEqual(lc.shahid_live(get, ("SA",)), {"0": "t0", "1": "t1"})

    def test_config(self):
        data = json.loads(lc.EXTRA.read_text(encoding="utf-8"))
        for source, rows in data["add"].items():
            self.assertFalse(set(rows) & set(data["ignore"].get(source, {})))


class TestPages(unittest.TestCase):
    def test_aljazeera_live_page(self):
        page = (r'{\"__typename\":\"LiveStream\",\"title\":\"الجزيرة الآن\",\"x\":\"\",\"epgSlug\":\"schedule-ajnow\"},'
                r'{\"__typename\":\"LiveStream\",\"title\":\"الجزيرة مباشر\",\"epgSlug\":null}')
        self.assertEqual(aljazeera_source.live_streams(page), {"الجزيرة الآن": "schedule-ajnow", "الجزيرة مباشر": ""})

    def test_readers(self):
        self.assertEqual(fn.elcinema_channels('<a href="/tvguide/1404/"><img></a> <a href="/tvguide/1404/">وان موفيز</a>'), {"1404": "وان موفيز"})
        self.assertEqual(fn.tabie_channels('<div data-channel-id="4" data-channel-name="A" data-channel-label="B" data-is-radio="false"><i data-channel-id="9" data-channel-name="R" data-is-radio="true">'), {"4": "B"})
        self.assertEqual(fn.rotana_channels('<a href="https://www.rotana.net/ar/streams?channel=431" class="a"><b> سينما</b></a>'), {"431": "سينما"})
        self.assertEqual(fn.compare({"1": "a", "2": "b", "3": "c"}, {"1"}, {"2"}), {"3": "c"})


if __name__ == "__main__":
    unittest.main()
