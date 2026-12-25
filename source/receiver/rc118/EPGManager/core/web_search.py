# -*- coding: utf-8 -*-
"""rc110: search the internet for the guide of a channel.

EPGShare has guides for about 90 countries. Our server checks them and
publishes one small text file (about 0.3 MB) with the channels that really have
a guide: some have only a filler grid. The file is read when a channel without
a guide is looked at, never at the start of the receiver. A guide that the user takes
from a country the plugin does not know becomes one of the guide sources. It
serves only the channels the user gives it: the plugin does not use it alone.
"""
from __future__ import print_function

import html
import json
import os
import re
import threading
import time

from . import guide_check, same_channel
from .logger import get_logger

log = get_logger(__name__)
BASE = "https://epgshare01.online/epgshare01/epg_ripper_"
INDEX = "https://raw.githubusercontent.com/wacayoub/EPGManager/main/feeds/web-guides.txt"
PATH = "/etc/enigma2/epgmanager_web_sources.json"
FRESH, RETRY = 24 * 3600, 120           # seconds before the list is read again
MAX_INDEX = 4 * 1024 * 1024
MAX_GUIDE = 25 * 1024 * 1024            # compressed: more is too much for a receiver
# No real programmes, or far too big.
SKIP = ("DUMMY_CHANNELS", "US_LOCALS1", "ALL_SOURCES1")
_SECTION = re.compile(r"--\s*epg_ripper_([\w.\-]+?)\s*--$")
_COUNTRY = re.compile(r"\.[a-z]{2,3}\d?$")

_LOCK = threading.Lock()
_STATE = {"thread": None, "table": None, "time": 0.0, "failed": 0.0}


class TooBig(Exception):
    pass


def name_of_id(channel_id):
    """"Abu.Dhabi.HD.ae" -> "Abu Dhabi HD", "en:.Zee.TV.ae" -> "Zee TV"."""
    return " ".join(_COUNTRY.sub("", re.sub(r"^[A-Za-z]{2}:\.?", "", str(channel_id or ""))).replace("_", " ").replace(".", " ").split())


def parse(lines, pause=None):
    """{key of the name: [(file, channel ID)]}. ``pause`` lets others run."""
    table, code = {}, ""
    for number, line in enumerate(lines):
        line = line.strip()
        if line.startswith("--"):
            found = _SECTION.match(line)
            code = found.group(1) if found else ""
        elif line and code and code not in SKIP:
            cid = html.unescape(line)
            table.setdefault(same_channel.key(name_of_id(cid)), []).append((code, cid))
        if pause and number % 50 == 49:
            pause()
    return table


def _names(name):
    """The name, then the name without the country in front of it."""
    words = same_channel._tokens(name)
    out = [same_channel.key(name)]
    while len(words) > 1 and (words[0] in same_channel._FRONT or words[0] in same_channel._ABROAD):
        words = words[1:]
        out.append(same_channel.key(" ".join(words)))
    return out


def find(name, table=None):
    """[(file, channel ID)] with the name of this channel."""
    table = _STATE["table"] if table is None else table
    out = []
    for key in _names(name):
        for code, cid in (table or {}).get(key, ()):
            shown = name_of_id(cid)
            if (code, cid) not in out and same_channel.compare(name, shown) != "other" and not guide_check.impossible(name, shown, cid):
                out.append((code, cid))
    return out


def search(words, table=None, limit=40):
    """[(file, channel ID)] for the words the user typed, the closest first."""
    table = _STATE["table"] if table is None else table
    wanted = same_channel._tokens(words)
    if not wanted:
        return []
    exact, out = same_channel.key(words), []
    numbers = [int(w) for w in wanted if w.isdigit()]
    letters = [w.replace("sports", "sport") for w in wanted if not w.isdigit()]
    for key, rows in (table or {}).items():
        text, _space, digits = key.partition(" ")
        if all(w in text for w in letters) and all(n in [int(d) for d in digits.split()] for n in numbers):
            out.extend((key != exact, len(key), code, cid) for code, cid in rows)
    return [(code, cid) for _far, _size, code, cid in sorted(out)[:limit]]


# ---- the list on the internet ----------------------------------------------
def ready():
    return _STATE["table"] is not None


def state():
    """"ready", "busy", "failed" or "" (nobody asked yet)."""
    if ready():
        return "ready"
    if _STATE["thread"] is not None:
        return "busy"
    return "failed" if _STATE["failed"] else ""


def request(now=None):
    """Read the list in the background when it is missing or old."""
    now = time.time() if now is None else now
    with _LOCK:
        if _STATE["thread"] is not None or (ready() and now - _STATE["time"] < FRESH) or now - _STATE["failed"] < RETRY:
            return False
        _STATE["thread"] = threading.Thread(target=_work, daemon=True)
        _STATE["thread"].start()
        return True


def _open(url, method="GET", timeout=20):
    from urllib.request import Request, urlopen
    return urlopen(Request(url, headers={"User-Agent": "EPGManager"}, method=method), timeout=timeout)


def _work():
    table = None
    try:
        with _open(INDEX) as response:
            text = response.read(MAX_INDEX).decode("utf-8", "replace")
        began = time.time()
        table = parse(text.splitlines(), pause=lambda: time.sleep(0.003)) or None
        log.info("Guides on the internet: %d names in %.1fs", len(table or ()), time.time() - began)
    except Exception as exc:
        log.info("The internet search did not work: %s", type(exc).__name__)
    with _LOCK:
        if table:
            _STATE.update(table=table, time=time.time(), failed=0.0)
        else:
            _STATE["failed"] = time.time()
        _STATE["thread"] = None


def forget():
    """Give the memory back when the screens are closed."""
    with _LOCK:
        _STATE["table"] = None


# ---- the guides as sources of the plugin -----------------------------------
def label(code):
    """"LU1" -> "Luxembourg", "TR3" -> "Turkey 3"."""
    from .source_catalog import COUNTRY_NAMES
    letters, number = re.match(r"(.*?)(\d*)$", str(code)).groups()
    name = COUNTRY_NAMES.get({"AR": "AR_COUNTRY"}.get(letters, letters)) or letters.replace("_", " ")
    return "%s %s" % (name, number) if number not in ("", "1") else name


def item(code, name):
    """A guide source, like the others of the catalogue."""
    country = re.match(r"[A-Z]*", code).group(0)
    url = BASE + code
    return {"id": "ext_epgshare_web_" + re.sub(r"\W+", "_", code.lower()), "provider": "EPGSHARE", "name": name,
            "url": url + ".xml.gz", "urls": [url + ".xml.gz"], "region": "International",
            "countries": [country] if len(country) == 2 else [], "language": "", "web": True,
            "catalog_url": url + ".txt", "catalog_kind": "epgshare-id-list"}


def saved(path=None):
    """{file: name} of the guides the user took."""
    try:
        with open(path or PATH, encoding="utf-8") as fh:
            rows = json.load(fh)
        return dict((str(k), str(v)) for k, v in rows.items() if re.match(r"[\w.\-]+$", str(k)))
    except (OSError, ValueError, AttributeError):
        return {}


def saved_items():
    return [item(code, name) for code, name in sorted(saved().items())]


def _known(code):
    from . import external_sources
    url = BASE + code + ".xml.gz"
    return next((s for s in external_sources.SOURCES if s.get("url") == url), None)


def source_of(code):
    """The source of this file: from the catalogue, or a new one."""
    return _known(code) or item(code, label(code))


def by_id(source_id):
    """The source of a result the user has not taken yet, or {}."""
    return next((x for x in _SEEN.values() if x["id"] == source_id), {})


_SEEN = {}


def lines(found):
    """The results as the guides of My channels."""
    out = []
    for code, cid in found:
        source = _SEEN.get(code) or _SEEN.setdefault(code, source_of(code))
        out.append({"source_id": source["id"], "source_name": source["name"], "channel_id": cid, "display_name": name_of_id(cid),
                    "_suggestion_source_label": source["name"] + " (EPGShare)", "_web": code})
    return out


def is_web(source_id):
    return str(source_id or "").startswith("ext_epgshare_web_")


def add(code, path=None):
    """Make this file a guide source (it needs the network). TooBig when the
    receiver could not read it."""
    if _known(code):
        return _known(code)
    source = item(code, label(code))
    with _open(source["url"], "HEAD", 15) as response:
        size = int(response.headers.get("Content-Length") or 0)
    if size > MAX_GUIDE:
        raise TooBig(code)
    path = path or PATH
    rows = dict(saved(path), **{code: source["name"]})
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False)
    os.replace(path + ".tmp", path)
    from . import external_sources, source_catalog
    external_sources.SOURCES.append(source)
    external_sources.BY_ID[source["id"]] = source
    source_catalog._ALL_SOURCES_CACHE = source_catalog._PROVIDER_BUNDLES_CACHE = None
    return source
