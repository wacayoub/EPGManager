#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests for tools/elcinema_time_calibrate.py (synthetic feeds, no network)."""
from datetime import datetime, timedelta, timezone
import unittest
import xml.etree.ElementTree as ET

from tools import elcinema_time_calibrate as cal

NOW = datetime(2026, 11, 13, 12, 0, tzinfo=timezone.utc)
BASE = datetime(2026, 11, 13, 0, 0, tzinfo=timezone.utc)


def feed(channels):
    """channels: {cid: [(start_dt, minutes, title), ...]} -> XMLTV root."""
    root = ET.Element("tv")
    for cid, rows in channels.items():
        for start, minutes, title in rows:
            prog = ET.SubElement(root, "programme", start=cal.fmt_time(start),
                                 stop=cal.fmt_time(start + timedelta(minutes=minutes)), channel=cid)
            ET.SubElement(prog, "title").text = title
    return root


def grid(titles, start=BASE, step=95, offset_hours=0):
    """Irregular-length programmes, optionally shifted."""
    out, t = [], start + timedelta(hours=offset_hours)
    for i, title in enumerate(titles):
        minutes = step + (i % 3) * 20
        out.append((t, minutes, title))
        t += timedelta(minutes=minutes)
    return out


def refs(channels):
    return {"ref": cal.index_programmes(feed(channels))}


def starts(root, cid):
    return [p.get("start") for p in root.iter("programme") if p.get("channel") == cid]


TITLES = ["Film %d" % i for i in range(12)]


class Calibration(unittest.TestCase):
    def test_channel_five_hours_early_is_moved(self):
        elc = feed({"Rotana.sa@SD": grid(TITLES, offset_hours=-5)})
        learned = {}
        report = cal.calibrate(elc, refs({"Rotana.sa@SD": grid(TITLES)}), learned, NOW)
        self.assertEqual(report["calibrated"]["rotana.sa@sd"]["shift_minutes"], 300)
        self.assertEqual(starts(elc, "Rotana.sa@SD"), [cal.fmt_time(r[0]) for r in grid(TITLES)])
        stops = [p.get("stop") for p in elc.iter("programme")]
        self.assertEqual(stops[0], cal.fmt_time(BASE + timedelta(minutes=95)))
        self.assertEqual(learned["rotana.sa@sd"]["shift_minutes"], 300)

    def test_correct_channel_is_left_alone_and_recorded(self):
        elc = feed({"MBC3.ae@SD": grid(TITLES)})
        before = starts(elc, "MBC3.ae@SD")
        learned = {}
        report = cal.calibrate(elc, refs({"MBC3.ae@SD": grid(TITLES)}), learned, NOW)
        self.assertEqual(starts(elc, "MBC3.ae@SD"), before)
        self.assertIn("mbc3.ae@sd", report["unchanged_with_reference"])
        self.assertEqual(learned["mbc3.ae@sd"]["shift_minutes"], 0)

    def test_references_that_disagree_change_nothing(self):
        elc = feed({"Bolly.ae@SD": grid(TITLES)})
        before = starts(elc, "Bolly.ae@SD")
        two = {"a": cal.index_programmes(feed({"Bolly.ae@SD": grid(TITLES)})),
               "b": cal.index_programmes(feed({"Bolly.ae@SD": grid(TITLES, offset_hours=5)}))}
        report = cal.calibrate(elc, two, {}, NOW)
        self.assertEqual(starts(elc, "Bolly.ae@SD"), before)
        self.assertIn("bolly.ae@sd", report["conflicts"])

    def test_too_little_evidence_changes_nothing(self):
        elc = feed({"Few.eg@SD": grid(TITLES[:4], offset_hours=-5)})
        before = starts(elc, "Few.eg@SD")
        report = cal.calibrate(elc, refs({"Few.eg@SD": grid(TITLES[:4])}), {}, NOW)
        self.assertEqual(starts(elc, "Few.eg@SD"), before)
        self.assertEqual(report["channels_shifted"], 0)

    def test_no_reference_keeps_raw_times(self):
        elc = feed({"Alone.iq@SD": grid(TITLES)})
        before = starts(elc, "Alone.iq@SD")
        report = cal.calibrate(elc, {}, {}, NOW)
        self.assertEqual(starts(elc, "Alone.iq@SD"), before)
        self.assertEqual(report["no_reference"], 1)

    def test_remembered_shift_is_not_reused_without_proof(self):
        # MBC Drama was 5 h early in one run and correct in the next: a shift
        # remembered from an earlier run must never move today's rows.
        learned = {"mbcdrama.ae@sd": {"shift_minutes": 300, "verified_utc": (NOW - timedelta(hours=12)).isoformat()}}
        elc = feed({"MBCDrama.ae@SD": grid(TITLES)})
        before = starts(elc, "MBCDrama.ae@SD")
        report = cal.calibrate(elc, {}, learned, NOW)
        self.assertEqual(starts(elc, "MBCDrama.ae@SD"), before)
        self.assertEqual(report["learned_applied"], {})
        self.assertEqual(report["no_reference"], 1)

    def test_same_channel_follows_each_runs_own_proof(self):
        learned = {}
        early = feed({"MBCDrama.ae@SD": grid(TITLES, offset_hours=-5)})
        cal.calibrate(early, refs({"MBCDrama.ae@SD": grid(TITLES)}), learned, NOW)
        self.assertEqual(starts(early, "MBCDrama.ae@SD"), [cal.fmt_time(r[0]) for r in grid(TITLES)])
        on_time = feed({"MBCDrama.ae@SD": grid(TITLES)})
        cal.calibrate(on_time, refs({"MBCDrama.ae@SD": grid(TITLES)}), learned, NOW)
        self.assertEqual(starts(on_time, "MBCDrama.ae@SD"), [cal.fmt_time(r[0]) for r in grid(TITLES)])
        self.assertEqual(learned["mbcdrama.ae@sd"]["shift_minutes"], 0)

    def test_repeats_every_eight_hours_pick_the_aligned_shift(self):
        # Same six titles re-aired every 8 h: titles fit +5 h and -3 h equally;
        # only +5 h makes the start times line up with the reference.
        # Durations differ a little between re-airs, as on real channels, so
        # the schedule is not exactly periodic.
        block = ["Ep %d" % i for i in range(6)]
        ref_rows = []
        for cycle in range(4):
            t = BASE + timedelta(hours=8 * cycle)
            for i, title in enumerate(block):
                minutes = 70 + i * 7 + cycle * 4
                ref_rows.append((t, minutes, title))
                t += timedelta(minutes=minutes)
        elc_rows = [(s - timedelta(hours=5), m, title) for s, m, title in ref_rows]
        elc = feed({"Comedy.sa@SD": elc_rows})
        report = cal.calibrate(elc, refs({"Comedy.sa@SD": ref_rows}), {}, NOW)
        self.assertEqual(report["calibrated"]["comedy.sa@sd"]["shift_minutes"], 300)

    def test_offset_suffix_parsing(self):
        self.assertEqual(cal.parse_time("20261113050000 +0300"), datetime(2026, 11, 13, 2, 0, tzinfo=timezone.utc))
        self.assertEqual(cal.parse_time("20261113050000"), datetime(2026, 11, 13, 5, 0, tzinfo=timezone.utc))

    def run_of(self, hours, extra=None):
        names = ["C%d.sa@SD" % i for i in range(len(hours))]
        elc = {n: grid(TITLES, offset_hours=-h) for n, h in zip(names, hours)}
        elc.update({"Jordan.jo@SD": grid(["Only here %d" % i for i in range(9)], offset_hours=-5)}, **(extra or {}))
        return feed(elc), refs({n: grid(TITLES) for n in names})

    def test_shift_of_the_run_reaches_channels_without_reference(self):
        elc, ref = self.run_of([5] * 7 + [6])
        report = cal.calibrate(elc, ref, {}, NOW)
        self.assertEqual((report["run_shift_minutes"], report["run_shift_applied"]), (300, ["jordan.jo@sd"]))
        self.assertEqual(starts(elc, "Jordan.jo@SD")[0], cal.fmt_time(BASE))
        self.assertEqual(starts(elc, "C7.sa@SD")[0], cal.fmt_time(BASE))       # its own proof wins

    def test_run_without_agreement_or_with_few_proofs_moves_nothing_more(self):
        for hours in ([5] * 5, [5, 5, 5, 5, 0, 0, 0, 5], [0] * 8):
            elc, ref = self.run_of(hours)
            before = starts(elc, "Jordan.jo@SD")
            self.assertEqual(cal.calibrate(elc, ref, {}, NOW)["run_shift_applied"], [], hours)
            self.assertEqual(starts(elc, "Jordan.jo@SD"), before, hours)

    def test_rows_of_another_source_are_not_moved_and_prove_nothing(self):
        report = {"generated_utc": NOW.isoformat(), "applied": {"KTV1.kw@SD": {}}}
        filled = cal.filled_ids(report, NOW)
        self.assertEqual(filled, {"ktv1.kw@sd"})
        self.assertEqual(cal.filled_ids(report, NOW + timedelta(hours=9)), set())
        elc, ref = self.run_of([5] * 8, {"KTV1.kw@SD": grid(TITLES)})
        before = starts(elc, "KTV1.kw@SD")
        cal.calibrate(elc, ref, {}, NOW, filled)
        self.assertEqual(starts(elc, "KTV1.kw@SD"), before)

    def test_a_copy_of_elcinema_is_no_proof(self):
        copies = cal.copies_of_elcinema({"about": "x", "ref": {"C0.sa@SD": ["elcinema", "C0.sa@SD"], "Z": ["stctv", "Z"]}})
        self.assertEqual(copies, {("ref", "c0.sa@sd")})
        elc, ref = self.run_of([0] + [5] * 7)
        report = cal.calibrate(elc, ref, {}, NOW, (), copies)
        self.assertNotIn("c0.sa@sd", report["unchanged_with_reference"])
        self.assertIn("c0.sa@sd", report["run_shift_applied"])


if __name__ == "__main__":
    unittest.main()
