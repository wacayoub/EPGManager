#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Give a programme without a description the one another source publishes.

Only for the same channel, proven by its timetable: at least 80 % of the start
times of the two guides must be identical. The programme itself must also be the
same: same start, and a title that shares a word. Titles in two different
alphabets cannot be compared, so then the end must match too and the
timetables must agree at 95 %. Nothing is written, translated or guessed.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import gzip
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

try:
    from tools.programme_authenticity import channel_filler_description
    from tools.source_feed_pack import parse_xmltv_dt
except ModuleNotFoundError:
    from programme_authenticity import channel_filler_description
    from source_feed_pack import parse_xmltv_dt

MIN_COMMON = 8
SAME_CHANNEL = 0.80
SAME_CHANNEL_OTHER_ALPHABET = 0.95
ARABIC = re.compile(r"[\u0600-\u06FF]")
# Made from the title by tools/bein_hybrid.py: true, but not a description.
FROM_TITLE = re.compile(r"^(?:Live \| )?مباراة بين ")
WORD = re.compile(r"[^\W\d_]{3,}")
COMMON_WORDS = {"برنامج", "مسلسل", "فيلم", "الحلقة", "الموسم", "صلاة", "season", "episode", "the", "show", "film", "series"}


def text(node, tag):
    return next(((x.text or "").strip() for x in node.findall(tag) if (x.text or "").strip()), "")


def names(channel):
    """The ID, and the names without HD, TV and punctuation."""
    out = {"#" + (channel.get("id") or "").casefold()}
    for node in channel.findall("display-name"):
        name = re.sub(r"\b(?:hd|sd|tv)\b|قناة|[\W_]+", "", (node.text or "").casefold())
        if name:
            out.add(name)
    return out


def timetable(root):
    out = defaultdict(dict)
    for p in root.findall("programme"):
        start = parse_xmltv_dt(p.get("start") or "")
        if start:
            out[p.get("channel")][start] = p
    return out


def agreement(mine, other):
    low, high = max(min(mine), min(other)), min(max(mine), max(other))
    common = [s for s in mine if low <= s <= high]
    if len(common) < MIN_COMMON:
        return 0.0
    return sum(s in other for s in common) / len(common)


def same_programme(a, b, share):
    first, second = text(a, "title"), text(b, "title")
    if bool(ARABIC.search(first)) == bool(ARABIC.search(second)):
        words = [set(WORD.findall(t.casefold())) - COMMON_WORDS for t in (first, second)]
        return bool(words[0] & words[1])
    return (share >= SAME_CHANNEL_OTHER_ALPHABET
            and parse_xmltv_dt(a.get("stop") or "") == parse_xmltv_dt(b.get("stop") or ""))


def usable(p):
    desc = text(p, "desc")
    return bool(desc and len(desc) >= 20 and desc.casefold() != text(p, "title").casefold()
                and not channel_filler_description(desc) and not FROM_TITLE.match(desc))


def complete(root, donors):
    """Add descriptions to root in place; return {channel: {source: count}}."""
    guides = [(source, {c.get("id"): names(c) for c in feed.findall("channel")}, timetable(feed))
              for source, feed in donors]
    mine = timetable(root)
    added = {}
    for channel in root.findall("channel"):
        cid = channel.get("id")
        rows = mine.get(cid) or {}
        if not any(not text(p, "desc") for p in rows.values()):
            continue
        found = []
        for source, catalogue, table in guides:
            for other, labels in catalogue.items():
                if table.get(other) and labels & names(channel):
                    share = agreement(rows, table[other])
                    if share >= SAME_CHANNEL:
                        found.append((share, source, table[other]))
        for share, source, table in sorted(found, key=lambda x: (-x[0], x[1])):
            for start, p in rows.items():
                donor = table.get(start)
                if text(p, "desc") or donor is None or not usable(donor) or not same_programme(p, donor, share):
                    continue
                for empty in p.findall("desc"):
                    p.remove(empty)
                node = next(d for d in donor.findall("desc") if (d.text or "").strip())
                desc = ET.Element("desc", dict(node.attrib))
                desc.text = node.text.strip()
                # XMLTV order: title, sub-title, desc, then everything else.
                p.insert(sum(1 for x in p if x.tag in ("title", "sub-title")), desc)
                counts = added.setdefault(cid, {})
                counts[source] = counts.get(source, 0) + 1
    return added


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True, help="Written only when a description was added")
    ap.add_argument("--feed-dir", default="feeds")
    ap.add_argument("--policy", default="config/canonical-channel-policy.json")
    ap.add_argument("--report", required=True)
    args = ap.parse_args()

    root = ET.fromstring(gzip.decompress(Path(args.input).read_bytes()))
    donors = []
    for source in json.loads(Path(args.policy).read_text(encoding="utf-8"))["default_source_order"]:
        path = Path(args.feed_dir) / (source + ".xml.gz")
        if source != args.source and path.is_file():
            donors.append((source, ET.fromstring(gzip.decompress(path.read_bytes()))))
    added = complete(root, donors)
    total = sum(sum(x.values()) for x in added.values())
    missing = sum(1 for p in root.findall("programme") if not text(p, "desc"))
    Path(args.report).write_text(json.dumps({
        "source": args.source, "descriptions_added": total, "still_without_description": missing,
        "channels": added}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if total:
        Path(args.output).write_bytes(gzip.compress(
            ET.tostring(root, encoding="utf-8", xml_declaration=True), compresslevel=9, mtime=0))
    print(json.dumps({"source": args.source, "descriptions_added": total, "still_without": missing}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
