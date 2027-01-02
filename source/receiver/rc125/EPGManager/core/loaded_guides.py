# -*- coding: utf-8 -*-
"""rc123: the guide that a channel really receives.

My channels reads a table made when the sources change. The import compares
the sources again every day and leaves the empty guides out, so a few channels
showed one guide and received another one. The import writes these few here.
"""
from __future__ import print_function

import json
import os

from .logger import get_logger

log = get_logger(__name__)
PATH = "/etc/enigma2/epgmanager_loaded_guides.json"
_KNOWN = {"stamp": None, "rows": {}}


def near(service, channel_id):
    """True on a satellite, or with a name, where an Arabic guide is at home:
    Nick Jr. of Portugal does not follow the choice made for Nick Jr. Arabia."""
    from . import auto_fix, guide_check
    return bool(service) and auto_fix.arabic_place({"kind": "sat"}, service) and \
        guide_check.same_name(service.get("name"), channel_id, channel_id) is not False


def differences(table, plan, best):
    """{channel: [guide of the table, guide of the import, its name]}, only
    where they are not the same. ``best`` gives the last two: it chooses when
    several sources send the channel."""
    out = {}
    for ref, rows in (table or {}).items():
        row = (rows or [{}])[0] or {}
        shown = "%s::%s" % (str(row.get("source_id") or "").lower(), str(row.get("channel_id") or "").lower())
        got = plan.get(ref)
        if got and shown not in got:
            out[ref] = [shown] + list(best(ref, sorted(got)))
    return out


def only_its_own(parsed, exact, canon, satellite):
    """A source loaded alone does not compete with the others: it must not
    write on a satellite channel that has the guide of another source."""
    notes, out = read(), {}
    for mid, channels in parsed.items():
        rows = {}
        for cid, refs in channels.items():
            guide = "%s::%s" % (str(mid).lower(), str(cid).lower())
            keep = []
            for ref in refs:
                key = canon(ref)
                note = notes.get(key)
                if note and guide in note[:2]:
                    if note[1] == guide:
                        keep.append(ref)
                elif key in exact or not satellite(ref):
                    keep.append(ref)
            if keep:
                rows[cid] = keep
        if rows:
            out[mid] = rows
    return out


def remember(rows, path=None):
    path = path or PATH
    try:
        if rows == read(path):
            return
        with open(path + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(rows, fh, sort_keys=True)
        os.replace(path + ".tmp", path)
    except Exception:
        log.exception("The loaded guides could not be written")


def read(path=None):
    path = path or PATH
    try:
        stamp = (path, os.stat(path).st_mtime_ns)
    except OSError:
        return {}
    if _KNOWN["stamp"] != stamp:
        try:
            with open(path, encoding="utf-8") as fh:
                rows = json.load(fh)
            _KNOWN["rows"] = rows if isinstance(rows, dict) else {}
        except Exception:
            log.exception("The loaded guides could not be read")
            _KNOWN["rows"] = {}
        _KNOWN["stamp"] = stamp
    return _KNOWN["rows"]


def instead(ref, info):
    """(source, ID, name) that the channel receives instead of ``info``, or None."""
    row = read().get(ref)
    shown = "%s::%s" % (str(info.get("source_id") or "").lower(), str(info.get("channel_id") or "").lower())
    if not row or len(row) != 3 or row[0] != shown or "::" not in str(row[1]):
        return None
    return tuple(str(row[1]).split("::", 1)) + (str(row[2] or ""),)
