# -*- coding: utf-8 -*-
"""rc115: the channels (IDs) of a guide source, ON or OFF, and why.

Pure functions (no network): the screens and the tests use them.
"""
from __future__ import print_function

import re
import time

from . import github_direct_sync, same_channel
from .i18n import T

# Codes of the feed check in plain words.
_REASONS = {
    "ZERO_FUTURE_EPG": "the source knows this channel but publishes no programmes for it",
    "NO_PROGRAMMES": "the source knows this channel but publishes no programmes for it",
    "MISSING": "the channel is no longer at this source",
    "STALE": "the programmes of this source are old",
}


def mapped(source_id, mappings):
    """{channel id: [services of the receiver]} of one source."""
    start, out = str(source_id) + "::", {}
    for key, row in (mappings or {}).items():
        if str(key).startswith(start):
            out.setdefault(str(key)[len(start):].lower(), []).extend((row or {}).get("refs") or [])
    return out


def readable(channel_id):
    """A name for a channel of which only the ID is known."""
    text = str(channel_id).split("@")[0]
    head, dot, tail = text.rpartition(".")
    return (head if dot and head and len(tail) <= 4 else text).replace("_", " ").replace(".", " ").strip()


def tidy(name):
    """beINSPORTS1EN -> beIN SPORTS 1 EN."""
    name = str(name or "").strip()
    if name[:4] != "beIN" or " " in name:
        return name
    return " ".join(["beIN"] + re.findall(r"\d+|\D+", name[4:]))


def usual(pictures):
    """The logo most copies of a channel have: one copy can have a wrong one.
    ``pictures``: [(path, size of the file)]."""
    sizes = [size for path, size in pictures if path]
    return max((p for p in pictures if p[0]), key=lambda p: sizes.count(p[1]))[0] if sizes else ""


def natural(name):
    """beIN 2 comes before beIN 10."""
    return [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.findall(r"\d+|\D+", str(name or "").casefold())]


def checked(source_id, data, health):
    """The IDs of one of our sources, with the result of the check on GitHub:
    [{"id", "name", "on" (True, False or None), "programmes", "reason", "elsewhere"}]"""
    rows, others = [], {}
    for sid, label, stem in github_direct_sync.DIRECT_SOURCES:
        for item in ((data or {}).get("id_monitor") or {}).get(stem) or []:
            name, cid = str(item.get("name") or item.get("id") or ""), str(item.get("id") or "")
            programmes = int(item.get("future_programmes") or 0)
            if sid != source_id:
                if programmes > 0 and programmes > others.get(same_channel.key(name), (0, ""))[0]:
                    others[same_channel.key(name)] = (programmes, label)
                continue
            state = str(health(sid, cid) or "").upper()
            rows.append({"id": cid, "name": name, "programmes": programmes, "reason": str(item.get("reason") or ""),
                         "on": True if state in ("OK", "WARNING") else False if state == "NO_EPG" else None})
    for row in rows:
        row["elsewhere"] = "" if row["on"] else others.get(same_channel.key(row["name"]), (0, ""))[1]
    return rows


def listing(rows, names, refs):
    """Every channel of a source with the services that use it. The ones in
    use come first, the ones without programmes last. ``rows``: checked(), or
    empty for a source of the internet: then the names of its list are used."""
    known = set(r["id"].lower() for r in rows)
    rows, ours = [dict(r) for r in rows], bool(rows)
    for cid in ([] if rows else list(names)) + list(refs):
        if cid.lower() not in known:
            known.add(cid.lower())
            rows.append({"id": cid, "name": ("" if ours else names.get(cid.lower())) or readable(cid), "programmes": 0, "elsewhere": "",
                         "reason": "MISSING" if ours else "", "on": False if ours else None})
    for row in rows:
        row["name"], row["refs"], row["logo"] = tidy(row["name"]), list(refs.get(row["id"].lower()) or []), None
    return sorted(rows, key=lambda r: (r["on"] is False, not r["refs"], natural(r["name"])))


def why_off(row):
    """Why this ID has no programmes, in short sentences."""
    if row["on"] is None:
        return ""
    lines = [T("OFF: %s.") % T(_REASONS.get(row["reason"].upper(), _REASONS["NO_PROGRAMMES"])), T("It is checked again every day and turns ON by itself.")]
    if row["elsewhere"]:
        lines.append(T("%s has a guide for this channel.") % row["elsewhere"])
    return "\n".join(lines)


def service_names(refs, limit=5):
    """The names of these channels on the receiver, each one once."""
    names = []
    for ref in refs[:30]:
        try:
            from ServiceReference import ServiceReference
            name = str(ServiceReference(str(ref)).getServiceName() or "").strip()
        except Exception:
            name = ""
        if name and "://" not in name and name not in names:
            names.append(name)
    return names[:limit] + (["…"] if len(names) > limit else [])


def day(rows, index, step):
    """The first programme of the next or the previous day."""
    if not rows:
        return 0
    days = [time.localtime(p[0])[:3] for p in rows]
    firsts = [i for i, d in enumerate(days) if not i or d != days[i - 1]]
    here = max(k for k, first in enumerate(firsts) if first <= index)
    return firsts[max(0, min(here + step, len(firsts) - 1))]


def initials(label):
    """Two letters when the receiver has no logo of the source."""
    words = [w for w in str(label).replace("/", " ").split() if w[:1].isalnum()]
    return ("".join(w[0] for w in words[:2]) if len(words) > 1 else "".join(words)[:2]).upper()
