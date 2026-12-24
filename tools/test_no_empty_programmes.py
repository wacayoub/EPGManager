# -*- coding: utf-8 -*-
"""Rows that only say "no schedule" must never reach a published feed."""
from datetime import date, datetime, timedelta, timezone
import gzip
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET

from tools import tunisiatv_source
from tools.monitor_feeds import build_all_rows, country_of
from tools.programme_authenticity import channel_name_rows, placeholder_title
from tools.xml_text import clean_tree, clean_xml_bytes

NONE = "جدول البرامج غير متاح"
PACK = Path(__file__).with_name("source_feed_pack.py")


def feed(guides):
    """guides: {(id, name): [title, ...]}, one hour each from now."""
    root = ET.Element("tv")
    now = datetime.now(timezone.utc)
    for cid, name in guides:
        ET.SubElement(ET.SubElement(root, "channel", {"id": cid}), "display-name").text = name
    for (cid, _name), titles in guides.items():
        for i, title in enumerate(titles):
            p = ET.SubElement(root, "programme", {
                "channel": cid,
                "start": (now + timedelta(hours=i)).strftime("%Y%m%d%H%M%S +0000"),
                "stop": (now + timedelta(hours=i + 1)).strftime("%Y%m%d%H%M%S +0000")})
            ET.SubElement(p, "title").text = title
    return root


class TestNoEmptyProgrammes(unittest.TestCase):
    def test_pack_drops_fillers_and_keeps_every_id(self):
        root = feed({("SBC.sa@SD", "SBC"): [NONE] * 8,
                     ("MBC1.ae@SD", "MBC 1"): ["الأخبار", NONE, "مسلسل"],
                     ("MTV.lb@SD", "MTV Lebanon"): ["MTV"] * 20,
                     ("Real.sa", "Real"): ["A", "B"]})
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            raw = ET.tostring(root, encoding="utf-8").replace(b">B<", b">B\x1f<")
            (tmp / "in.xml").write_bytes(raw)
            subprocess.run([sys.executable, str(PACK), "--input", str(tmp / "in.xml"),
                            "--output-gz", str(tmp / "x.xml.gz"), "--output-txt", str(tmp / "x.txt"),
                            "--stats", str(tmp / "x.json"), "--label", "x"],
                           check=True, capture_output=True)
            out = ET.fromstring(gzip.decompress((tmp / "x.xml.gz").read_bytes()))
            rows, _ = build_all_rows([tmp / "x.xml.gz"], tmp)
        titles = {}
        for p in out.findall("programme"):
            titles.setdefault(p.get("channel"), []).append(p.findtext("title"))
        self.assertEqual(titles, {"MBC1.ae@SD": ["الأخبار", "مسلسل"], "Real.sa": ["A", "B"]})
        self.assertEqual(len(out.findall("channel")), 4)
        self.assertEqual({r["id"]: r["status"] for r in rows}["SBC.sa@SD"], "NO_EPG")
        self.assertEqual({r["id"]: r["country"] for r in rows}["SBC.sa@SD"], "SA")

    def test_monitor_does_not_count_fillers_of_an_older_feed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "old.xml.gz"
            path.write_bytes(gzip.compress(ET.tostring(feed({("a.sa", "A"): [NONE] * 3}), encoding="utf-8")))
            rows, _ = build_all_rows([path], Path(tmp))
        self.assertEqual((rows[0]["future_programmes"], rows[0]["status"]), (0, "NO_EPG"))

    def test_titles(self):
        self.assertTrue(placeholder_title(NONE))
        self.assertTrue(placeholder_title("Schedule not available"))
        self.assertFalse(placeholder_title("جدول الضرب"))
        names = ["Sky News Arabia HD", "سكاي نيوز عربية"]
        self.assertEqual(len(channel_name_rows(["Sky News عربية HD"] * 12, names)), 12)
        # Short guides, real repeats and a few name rows stay.
        self.assertEqual(channel_name_rows(["Sky News"] * 5, names), [])
        self.assertEqual(channel_name_rows(["الأخبار"] * 40, names), [])
        self.assertEqual(channel_name_rows(["Sky News"] * 5 + ["Match"] * 7, names), [])
        self.assertEqual(country_of("osn.319") + country_of("AFLAM.ma"), "MA")

    def test_forbidden_characters(self):
        root = ET.fromstring("<tv><a>x</a></tv>")
        root[0].text = "a\x08b"
        self.assertEqual(ET.fromstring(ET.tostring(clean_tree(root))).findtext("a"), "ab")
        self.assertEqual(clean_xml_bytes("é\x0b\tع".encode()).decode(), "é\tع")


class TestTunisiaRetries(unittest.TestCase):
    def test_random_404_and_empty_pages_are_asked_again(self):
        grid = "".join("<div><time>%02d:00 - %02d:00</time><h3>برنامج %d</h3></div>" % (h, h + 1, h)
                       for h in range(6, 16))
        answers = [404, "", grid]

        class Session:
            def get(self, *a, **k):
                got = answers.pop(0)
                page = tunisiatv_source.requests.Response()
                page.status_code = 200 if isinstance(got, str) else got
                page._content = (got if isinstance(got, str) else "").encode()
                page.encoding = "utf-8"
                return page
        with mock.patch.object(tunisiatv_source.time, "sleep"):
            _url, rows = tunisiatv_source.fetch_day(Session(), "x", "y", date(2026, 12, 24))
        self.assertEqual((len(rows), answers), (10, []))


if __name__ == "__main__":
    unittest.main()
