#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Give an ID without programmes the guide of the same channel in another feed.

Only the pairs of config/empty-id-donors.json, checked by hand. The source's
own programmes always win: one future programme and the ID is left alone. The
programmes are copied as they are, nothing is written, translated or guessed.
A donor must be fresh, intact, and a real guide: a channel name repeated all
day is refused.
"""
from __future__ import annotations

import argparse
import copy
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

try:
    from tools.source_feed_pack import parse_xmltv_dt
except ModuleNotFoundError:
    from source_feed_pack import parse_xmltv_dt

MAX_AGE = timedelta(hours=36)
MIN_TITLES = 3


def load(path):
    raw = Path(path).read_bytes()
    return ET.fromstring(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)


def title(programme):
    return (programme.findtext("title") or "").strip()


def future(root, now):
    """{channel id: [programmes that are on now or later]}"""
    out = {}
    for programme in root.iter("programme"):
        stop = parse_xmltv_dt(programme.get("stop") or "")
        if stop and stop > now and title(programme):
            out.setdefault(programme.get("channel"), []).append(programme)
    return out


def donor_problem(feed_dir, source, now):
    """Why this feed cannot give programmes, or an empty text."""
    feed, meta = Path(feed_dir) / (source + ".xml.gz"), Path(feed_dir) / (source + ".json")
    try:
        info = json.loads(meta.read_text(encoding="utf-8"))
        if hashlib.sha256(feed.read_bytes()).hexdigest() != info.get("sha256"):
            return "FEED_DOES_NOT_MATCH_ITS_SHA256"
        made = datetime.fromisoformat(info["generated_utc"].replace("Z", "+00:00"))
    except (OSError, ValueError, KeyError, AttributeError):
        return "FEED_UNREADABLE"
    return "FEED_TOO_OLD" if now - made > MAX_AGE else ""


def fill(root, source, pairs, feed_dir, now):
    """Add the programmes to ``root``. Returns {target id: what happened}."""
    known = {channel.get("id") for channel in root.iter("channel")}
    own = future(root, now)
    feeds, result = {}, {}
    for target, (donor_source, donor_id) in sorted((pairs.get(source) or {}).items()):
        row = result[target] = {"donor_source": donor_source, "donor_id": donor_id, "programmes": 0}
        if target not in known:
            row["status"] = "NOT_IN_THIS_SOURCE"
        elif own.get(target):
            row["status"] = "HAS_ITS_OWN_GUIDE"
        elif donor_id in (pairs.get(donor_source) or {}):
            row["status"] = "DONOR_IS_FILLED_ITSELF"
        else:
            if donor_source not in feeds:
                problem = donor_problem(feed_dir, donor_source, now)
                feeds[donor_source] = (problem, {} if problem else future(load(Path(feed_dir) / (donor_source + ".xml.gz")), now))
            problem, table = feeds[donor_source]
            rows = table.get(donor_id) or []
            if problem or not rows:
                row["status"] = problem or "DONOR_HAS_NO_GUIDE"
            elif len({title(p) for p in rows}) < MIN_TITLES:
                row["status"] = "DONOR_REPEATS_ONE_TITLE"
            else:
                for programme in rows:
                    clone = copy.deepcopy(programme)
                    clone.set("channel", target)
                    root.append(clone)
                row.update(status="FILLED", programmes=len(rows))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True, help="written only when an ID was filled")
    parser.add_argument("--report", required=True)
    parser.add_argument("--feed-dir", default="feeds")
    parser.add_argument("--config", default="config/empty-id-donors.json")
    args = parser.parse_args(argv)
    pairs = json.loads(Path(args.config).read_text(encoding="utf-8"))
    if not isinstance(pairs.get(args.source), dict):
        return 0
    now = datetime.now(timezone.utc)
    root = load(args.input)
    result = fill(root, args.source, pairs, args.feed_dir, now)
    filled = [target for target, row in result.items() if row["status"] == "FILLED"]
    Path(args.report).write_text(json.dumps({"source": args.source, "generated_utc": now.isoformat(), "filled": len(filled),
                                             "ids": result}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if filled:
        with gzip.open(args.output, "wb") as out:
            out.write(ET.tostring(root, encoding="utf-8", xml_declaration=True))
    print("EMPTY_IDS source=%s filled=%d of %d" % (args.source, len(filled), len(result)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
