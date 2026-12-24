"""List the channels that really have a guide in the public EPGShare files.

The plugin searches this list for channels without a guide. The provider also
gives one filler grid to dozens of unrelated channels, or repeats one title all
day. Those are not guides, so they are left out here.

    python tools/web_guide_index.py feeds/web-guides.txt
"""
from __future__ import print_function

import collections
import gzip
import io
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

BASE = "https://epgshare01.online/epgshare01/epg_ripper_"
SKIP = {"DUMMY_CHANNELS", "US_LOCALS1", "ALL_SOURCES1"}
MAX_BYTES = 25 * 1024 * 1024        # the limit of the plugin
SECTION = re.compile(r"--\s*epg_ripper_([\w.\-]+?)\s*--$")


def fetch(url, limit=MAX_BYTES):
    request = urllib.request.Request(url, headers={"User-Agent": "EPGManager guide list"})
    with urllib.request.urlopen(request, timeout=90) as answer:
        data = answer.read(limit + 1)
    if len(data) > limit:
        raise ValueError("too big")
    return data


def stamp(text):
    match = re.match(r"(\d{12})\d{0,2}\s*([+-]\d{4})?", str(text or ""))
    if not match:
        return 0
    return datetime.strptime(match.group(1) + (match.group(2) or "+0000"), "%Y%m%d%H%M%z").timestamp()


def schedules(xml):
    """{channel ID: sorted [(start, title)]}"""
    out, root = collections.defaultdict(list), None
    for event, node in ET.iterparse(io.BytesIO(xml), events=("start", "end")):
        if root is None:
            root = node
        if event == "end" and node.tag == "programme":
            out[node.get("channel") or ""].append((stamp(node.get("start")), " ".join((node.findtext("title") or "").split()).casefold()))
            root.clear()
    return dict((k, sorted(v)) for k, v in out.items())


def real(table, now):
    """The IDs with a guide of their own that is not over."""
    same = collections.defaultdict(set)
    for cid, rows in table.items():
        same[tuple(rows)].add(re.sub(r"\W", "", re.sub(r"^\w\w:", "", cid.casefold()))[:3])
    good = []
    for cid, rows in table.items():
        if not cid or len(same[tuple(rows)]) >= 3:       # one grid for channels with other names
            continue
        if len(set(title for _start, title in rows)) < 2 or rows[-1][0] < now:
            continue
        good.append(cid)
    return sorted(good)


def sections(text):
    out, code = collections.OrderedDict(), ""
    for line in str(text or "").splitlines():
        match = SECTION.match(line.strip())
        if match:
            code = match.group(1)
            out[code] = []
        elif code and line.strip():
            out[code].append(line.strip())
    return out


def build(previous, now, get=fetch, log=print):
    """The new list. A file that does not answer keeps its old channels."""
    out = collections.OrderedDict()
    for code in sections(get(BASE + "ALL_SOURCES1.txt").decode("utf-8", "replace")):
        if code in SKIP:
            continue
        try:
            table = schedules(gzip.decompress(get(BASE + code + ".xml.gz")))
            out[code] = real(table, now)
            log("%s: %d of %d channels" % (code, len(out[code]), len(table)))
        except Exception as exc:
            out[code] = previous.get(code, [])
            log("%s: %s, %d channels kept" % (code, type(exc).__name__, len(out[code])))
    return out


def write(found, now):
    lines = [datetime.fromtimestamp(now, timezone.utc).strftime("%Y%m%d%H%M"), ""]
    for code, ids in found.items():
        if ids:
            lines += ["-- epg_ripper_%s --" % code] + ids + [""]
    return "\n".join(lines)


def main(path):
    try:
        with open(path, encoding="utf-8") as fh:
            previous = sections(fh.read())
    except OSError:
        previous = {}
    now = time.time()
    found = build(previous, now)
    total, before = sum(map(len, found.values())), sum(map(len, previous.values()))
    if total < 1000 or total < before / 2:
        raise SystemExit("only %d channels: the old list is kept" % total)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(write(found, now))
    print("%d channels in %d files" % (total, len([x for x in found.values() if x])))


if __name__ == "__main__":
    main(sys.argv[1])
