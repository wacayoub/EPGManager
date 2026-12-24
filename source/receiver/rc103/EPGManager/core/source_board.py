# -*- coding: utf-8 -*-
"""rc103: the guide sources, sorted by country, with suggestions.

Pure functions (no Enigma2, no network): the screen and the tests use them.
"""
from __future__ import print_function

import time

from .list_country import COUNTRIES, code_of, name_of

ARABIC, WORLD = "Arabic channels", "Several countries"
MIN_ADVICE = 5        # below, turning a source on is not worth a download


def group_of(item):
    if str(item.get("group") or item.get("provider") or "").upper() == "EPG SCRAPERS":
        return ARABIC
    known = [code_of(c) for c in item.get("countries") or []]
    for code in known:
        if code in COUNTRIES:
            return name_of(code)
    name = str(item.get("country_name") or "")
    return name if name and "international" not in name.lower() and "general" not in name.lower() else WORLD


def label_of(item):
    name = str(item.get("name") or item.get("id") or "")
    provider = {"EPGSHARE": "EPGShare", "OPENEPG": "OpenEPG"}.get(str(item.get("provider") or "").upper())
    return "%s (%s)" % (name, provider) if provider else name


def groups(items, selected, used):
    """[(name, items, on, channels using it)]: Arabic first, then the most used."""
    found = {}
    for item in items:
        found.setdefault(group_of(item), []).append(item)
    out = []
    for name, rows in found.items():
        rows.sort(key=lambda x: (x.get("id") not in selected, label_of(x).casefold()))
        out.append((name, rows, sum(1 for x in rows if x.get("id") in selected),
                    sum(int(used.get(str(x.get("id"))) or 0) for x in rows)))
    out.sort(key=lambda g: (g[0] != ARABIC, g[0] == WORLD, -g[3], g[2] == 0, g[0]))
    return out


def suggestions(items, selected, advice):
    """[(item, channels, examples)]: sources that are OFF and have the guide of
    channels without one, the most useful first."""
    by_id = dict((str(x.get("id")), x) for x in items)
    out = []
    for row in advice or []:
        item = by_id.get(str(row[0]))
        if item and item.get("id") not in selected and int(row[1]) >= MIN_ADVICE:
            out.append((item, int(row[1]), list(row[2] if len(row) > 2 else [])))
    return sorted(out, key=lambda x: -x[1])


def health(item, direct, fast):
    """(word, kind): kind is good / late / bad / unknown."""
    sid = str(item.get("id") or "")
    row = (direct or {}).get(sid)
    if row:
        if not row.get("ok") or not int(row.get("active_channels") or 0):
            return "No programmes", "bad"
        return ("Late", "late") if row.get("stale") else ("Good", "good")
    row = (fast or {}).get(sid)
    if not row or not row.get("checked"):
        return "Not checked yet", "unknown"
    return ("Good", "good") if row.get("online") else ("Offline", "bad")


def age(stamp, now=None):
    seconds = int((time.time() if now is None else now) - float(stamp or 0))
    if not stamp or seconds < 0:
        return ""
    if seconds < 3600:
        return "less than an hour ago"
    if seconds < 86400:
        hours = seconds // 3600
        return "%d hour%s ago" % (hours, "" if hours == 1 else "s")
    days = seconds // 86400
    return "%d day%s ago" % (days, "" if days == 1 else "s")


def describe(item, on, direct, fast, used, tip=None, now=None):
    """The explanation of one source, in short sentences."""
    sid = str(item.get("id") or "")
    word, kind = health(item, direct, fast)
    lines = [{"good": "This source works.", "late": "This source is late. It catches up by itself.",
              "bad": "This source sends nothing right now. It is checked again every day.",
              "unknown": "This source is checked when it is on."}[kind]]
    row = (direct or {}).get(sid) or {}
    if row.get("channels"):
        lines.append("%d of its %d channels have programmes." % (int(row.get("active_channels") or 0), int(row["channels"])))
    changed = age(((fast or {}).get(sid) or {}).get("remote_updated"), now) if not row else ""
    if changed:
        lines.append("Changed %s." % changed)
    count = int((used or {}).get(sid) or 0)
    if on and count:
        lines.append("At least {:,} of your channels use it.".format(count))
    if not on and tip:
        lines.append("{:,} of your channels without a guide are in it.".format(tip))
    return "\n\n".join(lines)
