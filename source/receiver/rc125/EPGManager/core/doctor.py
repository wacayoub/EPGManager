# -*- coding: utf-8 -*-
"""rc120, the Doctor: every channel of the receiver whose guide is not good.

  "empty"  its ID has no programme any more, or the source took it out;
  "off"    its source is switched off;
  "wrong"  the plugin gave it the guide of a channel with another name;
  "mine"   the user chose a guide with another name: only shown.

A replacement comes from a source that is ON and has programmes; the search is
the one of the missing guides. The daily repair (auto_fix) does the same by
itself for the guides the plugin gave; the Doctor also treats dead guides the
user chose. Channels without any guide have their own page.
"""
from __future__ import print_function

import time

from . import guide_check, id_quality, missing_guides
from .logger import get_logger

log = get_logger(__name__)
ORDER = ("wrong", "empty", "off", "mine")


def sources_on(engine):
    rows = list(engine._auto_allowed_source_ids() or []) + list(engine.source_preferences.selected_mapping_ids() or [])
    return set(str(x).lower() for x in rows)


def sleeping(engine, on):
    """{channel: its saved guide} for the guides of sources that are off."""
    found, key_of = {}, engine.store._canonical_ref_key
    for key, record in (engine.store.all_readonly() or {}).items():
        source, _sep, cid = str(key).partition("::")
        if not cid or source.lower() in on:
            continue
        for ref in (record or {}).get("refs") or []:
            found[key_of(ref)] = {"source_id": source, "channel_id": cid, "mode": (record or {}).get("mode") or "manual",
                                  "display_name": (record or {}).get("display_name") or cid}
    return found


def why(name, owner, strength, on):
    """What is wrong with this guide, "" when nothing is."""
    if str(owner.get("source_id") or "").lower() not in on:
        return "off"
    if strength[2] and int(strength[0]) == id_quality.EMPTY:
        return "empty"
    if guide_check.is_wrong(name, owner):
        return "wrong"
    if str(owner.get("mode") or "").lower() == "manual" and guide_check._key(name, owner) not in guide_check.confirmed() and \
            guide_check.same_name(name, owner.get("display_name"), owner.get("channel_id")) is False:
        return "mine"
    return ""


def patients(engine, stopped=None):
    """([(group, channel)], number of channels with a guide)."""
    on, seen, jobs, checked, known = sources_on(engine), set(), [], 0, {}
    asleep, key_of = sleeping(engine, on), engine.store._canonical_ref_key
    for number, group in enumerate(engine.groups):
        if stopped and stopped():
            return [], 0
        if number % 20 == 0:
            time.sleep(0.01)                # the remote goes first
        for service in engine.services(group):
            ref = str(service.get("ref") or "")
            key = key_of(ref)
            if not key or key in seen:
                continue
            seen.add(key)
            owner = engine.owner(service) or (None if engine.is_blocked(ref) else asleep.get(key))
            if not owner:
                continue
            checked += 1
            # "RO TV 1000" of a list from Romania is TV 1000.
            name = missing_guides.search_name(group, str(service.get("name") or ""))
            memo = (name, str(owner.get("source_id")), str(owner.get("channel_id")), str(owner.get("mode")))
            if memo not in known:
                known[memo] = why(name, owner, engine._guide_strength(owner.get("source_id"), owner.get("channel_id")), on)
            if known[memo]:
                jobs.append((group, dict(service, _owner=owner, _why=known[memo],
                                         _state=guide_check.EMPTY if known[memo] == "empty" else guide_check.CHECK)))
    return jobs, checked


def _id(guide):
    return str(guide.get("source_id")).lower(), str(guide.get("channel_id")).lower()


def examine(engine, progress=None, stopped=None):
    """(rows for the page, {"checked", "sick", "without"})."""
    began = time.time()
    jobs, checked = patients(engine, stopped)
    rows = [r for r in missing_guides.analyse(engine, jobs, progress, stopped, web=False)
            if any(g.get("_suggestion_active") for g in r["guides"])]
    for row in rows:
        row["guides"] = [g for g in row["guides"] if g.get("_suggestion_active") and _id(g) != _id(row["channels"][0]["_owner"])]
    rows = [r for r in rows if r["guides"]]
    for row in rows:
        row["on"] = missing_guides.sure(row) and not row["kept"]
    rows.sort(key=lambda r: (not r["on"], ORDER.index(r["why"]), str(r["name"]).casefold()))
    better = sum(len(r["channels"]) for r in rows)
    log.info("Doctor: %d channels with a guide, %d not good, %d with a better one, %.0fs", checked, len(jobs), better, time.time() - began)
    return rows, {"checked": checked, "sick": len(jobs), "without": len(jobs) - better}
