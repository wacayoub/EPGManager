from __future__ import annotations

from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

from tools import fill_empty_ids as fill

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[1]


def feed(rows, channels):
    """rows: (channel, hour from now, title)"""
    root = ET.Element("tv")
    for channel in channels:
        ET.SubElement(root, "channel", id=channel)
    for channel, hour, name in rows:
        start = NOW + timedelta(hours=hour)
        item = ET.SubElement(root, "programme", channel=channel, start=start.strftime("%Y%m%d%H%M%S +0000"),
                             stop=(start + timedelta(hours=1)).strftime("%Y%m%d%H%M%S +0000"))
        ET.SubElement(item, "title").text = name
    return root


class FillEmptyIds(unittest.TestCase):
    PAIRS = {"a": {"empty": ["b", "good"], "own": ["b", "good"], "loop": ["b", "same"], "gone": ["b", "good"], "dry": ["b", "none"]}}

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.publish(NOW - timedelta(hours=2))
        self.target = feed([("own", 1, "Mine"), ("empty", -5, "Old")], ["empty", "own", "loop", "dry"])

    def publish(self, made, sha=None):
        rows = [("good", h, "T%d" % h) for h in range(-3, 4)] + [("same", h, "Channel") for h in range(4)]
        raw = gzip.compress(ET.tostring(feed(rows, ["good", "same", "none"])))
        (self.dir / "b.xml.gz").write_bytes(raw)
        (self.dir / "b.json").write_text(json.dumps({"sha256": sha or hashlib.sha256(raw).hexdigest(), "generated_utc": made.isoformat()}))

    def status(self, pairs=None):
        return {k: v["status"] for k, v in fill.fill(self.target, "a", pairs or self.PAIRS, self.dir, NOW).items()}

    def titles(self, channel):
        return [fill.title(p) for p in self.target.iter("programme") if p.get("channel") == channel]

    def test_only_an_empty_id_gets_a_real_guide(self):
        self.assertEqual(self.status(), {"empty": "FILLED", "own": "HAS_ITS_OWN_GUIDE", "loop": "DONOR_REPEATS_ONE_TITLE",
                                         "gone": "NOT_IN_THIS_SOURCE", "dry": "DONOR_HAS_NO_GUIDE"})
        self.assertEqual(self.titles("empty"), ["Old", "T0", "T1", "T2", "T3"])
        self.assertEqual(self.titles("own"), ["Mine"])
        self.assertEqual(self.titles("loop"), [])

    def test_a_donor_has_to_be_fresh_intact_and_original(self):
        pairs = {"a": {"empty": ["b", "good"]}}
        self.publish(NOW - timedelta(hours=40))
        self.assertEqual(self.status(pairs), {"empty": "FEED_TOO_OLD"})
        self.publish(NOW, sha="0" * 64)
        self.assertEqual(self.status(pairs), {"empty": "FEED_DOES_NOT_MATCH_ITS_SHA256"})
        self.publish(NOW)
        self.assertEqual(self.status(dict(pairs, b={"good": ["c", "x"]})), {"empty": "DONOR_IS_FILLED_ITSELF"})
        self.assertEqual(self.titles("empty"), ["Old"])

    def test_config(self):
        pairs = json.loads((ROOT / "config/empty-id-donors.json").read_text(encoding="utf-8"))
        pairs.pop("about")
        for source, rows in pairs.items():
            for target, (donor, donor_id) in rows.items():
                self.assertNotEqual(donor, source)
                self.assertTrue((ROOT / "feeds" / (donor + ".xml.gz")).exists())
                self.assertNotIn(donor_id, pairs.get(donor) or {})


if __name__ == "__main__":
    unittest.main()
