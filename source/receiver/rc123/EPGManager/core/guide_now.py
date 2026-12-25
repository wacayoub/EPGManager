# -*- coding: utf-8 -*-
"""rc108: what is on now, on a channel and on a guide, to compare the two.

A guide is read from its own source, also when no channel uses it yet. One
background thread reads the sources the screens ask for; only the titles of the
next hours stay in memory.
"""
from __future__ import print_function

import html
import re
import threading
import time
import zlib

from .logger import get_logger
from .i18n import T

log = get_logger(__name__)
AHEAD = 8 * 3600            # seconds of programmes to keep
FRESH, RETRY = 3600, 300    # seconds before a source is read again
MAX_BYTES = 8 * 1024 * 1024 # bigger downloads are not worth a comparison
_START, _STOP = re.compile(r"\bstart=[\"'](\d{14})"), re.compile(r"\bstop=[\"'](\d{14})")
_ATTR = re.compile(r"(\w+)=[\"']([^\"']*)[\"']")
_TITLE = re.compile(r"<title\b[^>]*>(.*?)</title>", re.S)
_DESC = re.compile(r"<desc\b[^>]*>(.*?)</desc>", re.S)
_TABLES, _WANTED = {}, []   # source: (time read, {channel: [(start, stop, title)]} or None)
_LOCK = threading.Lock()
_STATE = {"thread": None, "version": 0}


def stamp(value):
    """XMLTV time -> seconds, 0 when it cannot be read."""
    found = re.match(r"(\d{14})(?:\s*([+-])(\d\d)(\d\d))?", str(value or "").strip())
    if not found:
        return 0
    import calendar
    digits, sign, hours, minutes = found.groups()
    try:
        seconds = calendar.timegm(time.strptime(digits, "%Y%m%d%H%M%S"))
    except ValueError:
        return 0
    shift = (int(hours) * 60 + int(minutes)) * 60 if sign else 0
    return seconds - shift if sign != "-" else seconds + shift


def collect(chunks, now, shift=0):
    """{channel: [(start, stop, title)]} of the next hours, from pieces of text."""
    from .direct_native_import import is_no_schedule
    # Most programmes are far from now. Comparing the digits is enough to skip
    # them; 15 hours of margin cover every time zone.
    margin = 15 * 3600 + abs(shift)
    low, high = [time.strftime("%Y%m%d%H%M%S", time.gmtime(x)) for x in (now - margin, now + AHEAD + margin)]
    table = {}
    for rest, begin, close, end in _items(chunks):
        head = rest[begin:close]
        first, stop = _START.search(head), _STOP.search(head)
        if not first or not stop or stop.group(1) < low or first.group(1) > high:
            continue
        attrs = dict(_ATTR.findall(head))
        start, stop = stamp(attrs.get("start")) + shift, stamp(attrs.get("stop")) + shift
        if stop <= now or start >= now + AHEAD:
            continue
        title = _words(_TITLE, rest[close + 1:end])
        if title and not is_no_schedule((start, stop - start, title)):
            table.setdefault(html.unescape(attrs.get("channel") or "").lower(), []).append((start, stop, title))
    for rows in table.values():
        rows.sort()
    return table


def _items(chunks):
    """(text, start of a programme, end of its head, its end), one by one."""
    rest = ""
    for chunk in chunks:
        rest += chunk
        last = 0
        while True:
            begin = rest.find("<programme", last)
            end = rest.find("</programme>", begin) if begin >= 0 else -1
            if end < 0:
                last = begin if begin >= 0 else max(last, len(rest) - 20)
                break
            last = end + 12
            yield rest, begin, rest.find(">", begin), end
        rest = rest[last:]
        if len(rest) > 2000000:     # not a programme list
            break


def _words(pattern, text):
    found = pattern.search(text)
    return " ".join(html.unescape(found.group(1)).split()) if found else ""


def of_channel(chunks, channel_id, now, shift=0):
    """[(start, stop, title, description)] of one channel, all its days."""
    from .direct_native_import import is_no_schedule
    wanted, rows = str(channel_id).lower(), {}
    quick = html.escape(wanted, quote=False)[:12]
    for rest, begin, close, end in _items(chunks):
        head = rest[begin:close]
        if quick not in head.lower():
            continue
        attrs = dict(_ATTR.findall(head))
        if html.unescape(attrs.get("channel") or "").lower() != wanted:
            continue
        start, stop = stamp(attrs.get("start")) + shift, stamp(attrs.get("stop")) + shift
        body = rest[close + 1:end]
        title = _words(_TITLE, body)
        if now < stop > start and title and not is_no_schedule((start, stop - start, title)):
            rows[start] = (start, stop, title, _words(_DESC, body))
    return [rows[k] for k in sorted(rows)]


def _texts(response, url):
    """The decompressed text of a download, piece by piece."""
    import codecs
    decode = codecs.getincrementaldecoder("utf-8")("replace").decode
    if url.endswith(".xz"):
        import lzma
        unpack = lzma.LZMADecompressor().decompress
    elif url.endswith(".gz"):
        unpack = zlib.decompressobj(31).decompress
    else:
        unpack = bytes
    size = 0
    while True:
        data = response.read(65536)
        if not data:
            return
        size += len(data)
        if size > MAX_BYTES:
            raise ValueError("too big to compare")
        yield decode(unpack(data))


def _read_source(source_id, reader=None):
    from urllib.request import Request, urlopen
    from . import source_catalog, web_search
    item = source_catalog.by_mapping_id().get(source_id) or source_catalog.by_catalogue_id().get(source_id) or \
        web_search.by_id(source_id)
    url = str(item.get("url") or "")
    if not url.startswith(("https://", "http://")):
        return None
    with urlopen(Request(url, headers={"User-Agent": "EPGManager"}), timeout=15) as response:
        return (reader or collect)(_texts(response, url.split("?")[0].lower()), int(time.time()),
                                   int(item.get("time_shift_minutes") or 0) * 60)


def schedule(source_id, channel_id):
    """Every programme of one channel, read from its source now. None when the
    source cannot be read. For a worker thread."""
    try:
        return _read_source(source_id, lambda chunks, now, shift: of_channel(chunks, channel_id, now, shift))
    except Exception as exc:
        log.info("No programmes from %s: %s", source_id, type(exc).__name__)
        return None


def _known(source_id, now):
    row = _TABLES.get(source_id)
    return row if row and now - row[0] < (RETRY if row[1] is None else FRESH) else None


def request(source_ids, only=False):
    """Read these sources in the background when they are not known yet. They
    go before the ones of an earlier line: the user sees this one. ``only``:
    the earlier lines are not read any more."""
    now = time.time()
    with _LOCK:
        busy = _WANTED[:1] if _STATE["thread"] is not None else []
        wanted = []
        for source_id in [str(x or "") for x in source_ids]:
            if source_id and not _known(source_id, now) and source_id not in busy + wanted:
                wanted.append(source_id)
        _WANTED[:] = busy + wanted + [x for x in _WANTED[len(busy):] if x not in wanted and not only]
        if _WANTED and _STATE["thread"] is None:
            _STATE["thread"] = threading.Thread(target=_work, daemon=True)
            _STATE["thread"].start()


def _work():
    while True:
        with _LOCK:
            if not _WANTED:
                _STATE["thread"] = None
                return
            source_id = _WANTED[0]
        try:
            table = _read_source(source_id)
        except Exception as exc:
            log.info("Nothing to compare for %s: %s", source_id, type(exc).__name__)
            table = None
        with _LOCK:
            _TABLES[source_id] = (time.time(), table)
            _WANTED.remove(source_id)
            _STATE["version"] += 1


def version():
    """It changes when a source has been read: time to paint again."""
    return _STATE["version"]


def waiting(source_id):
    """True while this source is being read."""
    return str(source_id or "") in _WANTED


def table(source_id):
    """{channel: [(start, stop, title)]} of a source, None when it is not known."""
    return (_TABLES.get(str(source_id or "")) or (0, None))[1]


def forget():
    """Give the memory back when the screens are closed."""
    with _LOCK:
        _TABLES.clear()


def programmes(source_id, channel_id, now=None):
    """[(start, stop, title)] from now on, or None when it is not known."""
    now = time.time() if now is None else now
    row = _TABLES.get(str(source_id or ""))
    if not row or row[1] is None:
        return None
    return [p for p in row[1].get(str(channel_id or "").lower(), ()) if p[1] > now]


def clock(seconds):
    return time.strftime("%H:%M", time.localtime(seconds))


def length(start, stop):
    """"45 min", "2 h", "1 h 30"."""
    minutes = int(round(max(0, stop - start) / 60.0))
    if minutes < 60:
        return T("%d min") % minutes
    return "%d h" % (minutes // 60) + (" %02d" % (minutes % 60) if minutes % 60 else "")


def span(start, stop):
    """"12:00 - 13:30"."""
    return "%s - %s" % (clock(start), clock(stop))


def words(source_id, channel_id, now=None):
    """(sentence, title) of a guide at this moment."""
    now = time.time() if now is None else now
    rows = programmes(source_id, channel_id, now)
    if rows is None:
        return (T("Now: reading the guide…"), "") if str(source_id or "") in _WANTED else ("", "")
    if not rows or rows[0][0] > now:
        return T("Now: nothing on this guide"), ""
    return T("Now: %s, until %s") % (rows[0][2], clock(rows[0][1])), rows[0][2]


def event_on(ref):
    """(title, start, stop) of what the receiver shows on a channel now, or ("", 0, 0)."""
    try:
        from enigma import eEPGCache, eServiceReference
        from .direct_native_import import is_no_schedule
        event = eEPGCache.getInstance().lookupEventTime(eServiceReference(str(ref)), -1)
        title = " ".join(str(event.getEventName() or "").split()) if event else ""
        if not title or is_no_schedule((0, 0, title)):
            return "", 0, 0
        start = int(event.getBeginTime())
        return title, start, start + int(event.getDuration())
    except Exception:
        return "", 0, 0


def on_channel(ref):
    """The title the receiver shows on a channel now, "" when it has none."""
    return event_on(ref)[0]


def same_title(one, two):
    one, two = [re.sub(r"[\W_]+", "", str(x or "").casefold()) for x in (one, two)]
    return bool(one and two and (one == two or (min(len(one), len(two)) >= 5 and (one in two or two in one))))
