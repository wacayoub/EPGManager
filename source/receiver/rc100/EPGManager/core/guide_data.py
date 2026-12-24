# -*- coding: utf-8 -*-
"""rc92 GUIDE tab: pure helpers (no Enigma2 imports, unit-tested).

The guide reads the receiver's own EPG cache, so it shows whatever guide the
box has for a channel (EPG Manager feeds, satellite EIT, other importers).
"""
from __future__ import print_function

import time

DAYS = 7
_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def local_midnight(ts):
    """Unix time of the local midnight that starts the day of ``ts``."""
    lt = time.localtime(int(ts))
    return int(time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1)))


def day_bounds(now, index):
    """(start, end) of day ``index`` (0 = today) in local time.

    Day 0 starts now, so programmes that already ended today are not listed."""
    start = local_midnight(now)
    for _ in range(int(index)):
        # +26 h then back to midnight copes with daylight-saving days.
        start = local_midnight(start + 26 * 3600)
    end = local_midnight(start + 26 * 3600)
    return (int(now) if index == 0 else start), end


def day_labels(now, count=DAYS):
    out = []
    for i in range(count):
        start, _end = day_bounds(now, i)
        lt = time.localtime(start)
        out.append("Today %d" % lt.tm_mday if i == 0 else "%s %d" % (_WEEKDAYS[lt.tm_wday], lt.tm_mday))
    return out


def clock(ts):
    lt = time.localtime(int(ts))
    return "%02d:%02d" % (lt.tm_hour, lt.tm_min)


def duration_text(seconds):
    minutes = max(0, int(seconds) // 60)
    if minutes < 60:
        return "%d min" % minutes
    return "%dh%02d" % (minutes // 60, minutes % 60) if minutes % 60 else "%dh" % (minutes // 60)


def rows_for_day(events, start, end, now):
    """Turn EPG cache tuples (id, begin, duration, title, short, extended)
    into display rows for one day: programmes still running at ``start`` or
    beginning before ``end``, sorted, without duplicates."""
    rows, seen = [], set()
    for ev in events or ():
        try:
            eid, begin, length = int(ev[0] or 0), int(ev[1] or 0), int(ev[2] or 0)
        except (TypeError, ValueError, IndexError):
            continue
        title = str((ev[3] if len(ev) > 3 else "") or "").strip()
        if not begin or length <= 0 or not title:
            continue
        finish = begin + length
        if finish <= start or begin >= end or (begin, title) in seen:
            continue
        seen.add((begin, title))
        short = str((ev[4] if len(ev) > 4 else "") or "").strip()
        extended = str((ev[5] if len(ev) > 5 else "") or "").strip()
        running = begin <= now < finish
        rows.append({
            "id": eid, "begin": begin, "end": finish, "title": title,
            "short": short if short != title else "",
            "extended": extended,
            "now": running,
            "left": (finish - now) if running else 0,
            "progress": int(100 * (now - begin) / length) if running else 0,
        })
    rows.sort(key=lambda r: r["begin"])
    return rows


def first_row(rows):
    """Index of the row to select first: the programme on now, else 0."""
    for idx, row in enumerate(rows):
        if row.get("now"):
            return idx
    return 0


def detail_text(row):
    """Plain description for the details panel / OK window."""
    if not row:
        return ""
    parts = [p for p in (row.get("short"), row.get("extended")) if p]
    # Many feeds repeat the short text at the start of the long one.
    if len(parts) == 2 and parts[1].startswith(parts[0]):
        parts = [parts[1]]
    return "\n\n".join(parts) if parts else "No description for this programme."


def meta_text(row, now):
    if not row:
        return ""
    text = "%s - %s  •  %s" % (clock(row["begin"]), clock(row["end"]), duration_text(row["end"] - row["begin"]))
    if row.get("now"):
        text += "  •  on now, %s left" % duration_text(row["end"] - now)
    elif row["begin"] > now and row["begin"] - now < 6 * 3600:
        text += "  •  starts in %s" % duration_text(row["begin"] - now)
    return text
