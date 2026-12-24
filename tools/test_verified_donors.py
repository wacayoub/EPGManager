# -*- coding: utf-8 -*-
"""A donor channel is used only when its hash, audit and real timeline agree."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import gzip
import hashlib
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET

from tools import verified_donors as mod

NOW = datetime(2026, 10, 18, 9, 0, tzinfo=timezone.utc)
CID = "DubaiTV.ae@SD"


def make(root):
    feeds, reports = root / "feeds", root / "reports"
    feeds.mkdir()
    reports.mkdir()
    tv = ET.Element("tv")
    ET.SubElement(tv, "channel", {"id": CID})
    for start, stop in ((-1, 5), (5, 25), (25, 45)):
        p = ET.SubElement(tv, "programme", {
            "channel": CID,
            "start": (NOW + timedelta(hours=start)).strftime("%Y%m%d%H%M%S +0000"),
            "stop": (NOW + timedelta(hours=stop)).strftime("%Y%m%d%H%M%S +0000")})
        ET.SubElement(p, "title", {"lang": "ar"}).text = "برنامج حقيقي"
    blob = gzip.compress(ET.tostring(tv, encoding="utf-8"), mtime=0)
    (feeds / "osn.xml.gz").write_bytes(blob)
    at = (NOW - timedelta(hours=1)).isoformat()
    (feeds / "osn.json").write_text(json.dumps({
        "label": "osn", "generated_utc": at, "sha256": hashlib.sha256(blob).hexdigest(),
        "size_bytes": len(blob), "channels": 1, "programmes": 3}))
    (reports / "osn-48h-audit.json").write_text(json.dumps({"generated_utc": at, "feeds": [{
        "feed": "osn.xml.gz", "channels": 1, "invalid_times": 0, "orphan_programmes": 0,
        "rows": [{"id": CID, "status": "PASS", "future_hours": 48.0, "max_gap_minutes": 0}]}]}))
    (reports / "osn-quality.json").write_text(json.dumps({
        "source": "osn", "source_file": "osn.xml.gz", "generated_utc": at,
        "quality_status": "PASS", "suspected_placeholder_channels": []}))
    return feeds, reports


def change(path, edit):
    data = json.loads(path.read_text())
    edit(data)
    path.write_text(json.dumps(data))


class VerifiedDonors(unittest.TestCase):
    def test_good_donor(self):
        with tempfile.TemporaryDirectory() as td:
            feeds, _ = make(Path(td))
            rows, why = mod.audited_donor(feeds, "osn", CID, NOW)
            self.assertEqual((len(rows), why), (3, "DONOR_VERIFIED"))

    def test_other_channel_is_never_a_donor(self):
        with tempfile.TemporaryDirectory() as td:
            feeds, _ = make(Path(td))
            self.assertEqual(mod.audited_donor(feeds, "osn", "DubaiOne.ae@SD", NOW)[0], [])

    def test_anything_unproven_gives_nothing(self):
        cases = {
            "hash": lambda f, r: (f / "osn.xml.gz").write_bytes((f / "osn.xml.gz").read_bytes() + b"bad"),
            "stale": lambda f, r: change(f / "osn.json", lambda d: d.update(
                generated_utc=(NOW - timedelta(days=4)).isoformat())),
            "gap": lambda f, r: change(r / "osn-48h-audit.json", lambda d: d["feeds"][0]["rows"][0].update(
                max_gap_minutes=200)),
            "placeholder": lambda f, r: change(r / "osn-quality.json", lambda d: d.update(
                suspected_placeholder_channels=[{"id": CID, "count": 5}])),
        }
        for name, spoil in cases.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as td:
                feeds, reports = make(Path(td))
                spoil(feeds, reports)
                self.assertEqual(mod.audited_donor(feeds, "osn", CID, NOW)[0], [])


if __name__ == "__main__":
    unittest.main()
