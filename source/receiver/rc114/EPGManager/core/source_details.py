# -*- coding: utf-8 -*-
"""rc114: what a guide source gives: its channels with the programme on now.

Pure functions (no Enigma2, no network): the screen and the tests use them.
"""
from __future__ import print_function

import re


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


def channels(names, refs, table, now, limit):
    """[{"name", "id", "refs", "title", "stop"}]: the channels with a programme
    now, first the ones most channels of the receiver use."""
    rows = []
    for cid, programmes in (table or {}).items():
        on = next((p for p in programmes if p[0] <= now < p[1]), None)
        if on:
            rows.append({"id": cid, "name": tidy(names.get(cid)) or readable(cid), "refs": refs.get(cid) or [], "title": on[2], "stop": on[1]})
    rows.sort(key=lambda r: (-len(r["refs"]), r["name"].casefold()))
    return rows[:limit]


def used_channels(names, refs, limit):
    """The same rows without programmes, when the source cannot be read here:
    the receiver knows what is on the channels that use it."""
    rows = [{"id": cid, "name": tidy(names.get(cid)) or readable(cid), "refs": list(r), "title": "", "stop": 0} for cid, r in refs.items() if r]
    rows.sort(key=lambda r: (-len(r["refs"]), r["name"].casefold()))
    return rows[:limit]


def initials(label):
    """Two letters when the receiver has no logo of the source."""
    words = [w for w in str(label).replace("/", " ").split() if w[:1].isalnum()]
    return ("".join(w[0] for w in words[:2]) if len(words) > 1 else "".join(words)[:2]).upper()
