# -*- coding: utf-8 -*-
"""rc90 dead-ID step of the URL Repair Agent (EPG Manager GitHub feeds only).

A GitHub feed sometimes keeps a channel but stops filling its XMLTV ID, or the
same channel moves to another of our feeds.  Receiver channels still pointing
at that dead ID then show no guide.

For every ID proven dead (zero future programmes, same verdict as the ID
Monitor) that receiver channels still use, the agent looks for a live ID of the
same channel in the selected EPG Manager GitHub feeds:
  1. the same XMLTV ID in another feed,
  2. the same channel name (HD/SD ignored) in any feed, including a renamed ID
     in the same feed.
The receiver channels are then moved to the live ID ("auto-repair" mapping).
Manual mappings, blocked and ignored channels are never touched.  Every move is
recorded so "Undo all repairs" can put the channels back.
"""
from __future__ import print_function

import re
import time

_QUALIFIERS = set(["hd", "sd", "fhd", "uhd", "4k", "hevc"])
MIN_LIVE_HOURS = 24
LABEL = "URL Repair Agent (dead ID)"


def compact(name):
    """'Alfa Al Yawm HD' -> 'alfaalyawm'; Arabic letters are kept."""
    words = re.findall(r"\w+", str(name or "").casefold(), re.UNICODE)
    text = "".join(w for w in words if w not in _QUALIFIERS)
    return text if len(text) >= 4 and not text.isdigit() else ""


_ID_PREFIX = re.compile(r"^(starzplay|stctv|osn|sport24|shahid|elcinema|bein|rotana|tabie)[._]", re.I)


def id_agrees(cid, name):
    """False when an ID clearly names another channel than ``name``.

    'DiscoveryChannelMiddleEastAfrica.us@SD' labelled 'Alfa Series +2 HD' is a
    feed mistake: moving that channel by ID would give it the wrong guide.
    Opaque IDs (numbers, hashes) and non-Latin names cannot disagree.
    """
    core = _ID_PREFIX.sub("", str(cid or "")).split("@", 1)[0]
    core = re.sub(r"\.[a-z]{2}$", "", core, flags=re.I)
    if re.match(r"^[0-9a-f._-]*$", core, re.I):
        return True
    words = [w for w in re.findall(r"[a-z]{3,}", str(name or "").casefold()) if w not in _QUALIFIERS]
    if not words:
        return True
    text = re.sub(r"[^a-z]", "", core.casefold())
    return any(w in text for w in words)


def plan(entries):
    """Choose a live replacement for each dead ID used by receiver channels.

    ``entries``: dicts with sid, cid, name, health ("OK"/"WARNING"/"NO_EPG"/...),
    hours (future guide hours), refs (receiver channels using it), locked
    (manual / blocked / ignored: never move).
    Returns (moves, unresolved).
    """
    by_id, by_name = {}, {}
    for e in entries:
        if e.get("health") == "NO_EPG" or int(e.get("hours") or 0) < MIN_LIVE_HOURS:
            continue
        by_id.setdefault(str(e["cid"]).casefold(), []).append(e)
        key = compact(e.get("name"))
        if key:
            by_name.setdefault(key, []).append(e)
    moves, unresolved = [], []
    for e in entries:
        if e.get("health") != "NO_EPG" or not e.get("refs"):
            continue
        if e.get("locked"):
            unresolved.append(dict(e, why="manual mapping kept"))
            continue
        same = lambda x: x["sid"] == e["sid"] and str(x["cid"]).casefold() == str(e["cid"]).casefold()
        found, how = None, ""
        cands = [x for x in by_id.get(str(e["cid"]).casefold(), []) if not same(x)]
        if cands and not id_agrees(e["cid"], e.get("name")):
            unresolved.append(dict(e, why="feed gives this ID another channel name; left for review"))
            continue
        if cands:
            found, how = max(cands, key=lambda x: int(x.get("hours") or 0)), "same ID in another feed"
        else:
            cands = [x for x in by_name.get(compact(e.get("name")), []) if not same(x)] if compact(e.get("name")) else []
            if cands:
                found, how = max(cands, key=lambda x: int(x.get("hours") or 0)), "same channel name"
        if found:
            moves.append({"sid": e["sid"], "cid": e["cid"], "name": e.get("name") or e["cid"],
                          "refs": list(e["refs"]), "to_sid": found["sid"], "to_cid": found["cid"],
                          "to_name": found.get("name") or found["cid"], "hours": int(found.get("hours") or 0),
                          "how": how})
        else:
            unresolved.append(dict(e, why="no live ID for this channel in the GitHub feeds"))
    return moves, unresolved


def _receiver_entries(selected_ids):
    """Collect dead/live IDs of the selected direct GitHub feeds on the receiver."""
    from . import github_direct_sync as gds, srp_channel_map
    from .mapping_store import MappingStore
    store = MappingStore()
    data = gds.load() or {}
    monitor = data.get("id_monitor") or {}
    mappings = dict((k.casefold(), v) for k, v in (store.all() or {}).items())
    manual_refs = set()
    for rec in mappings.values():
        if str((rec or {}).get("mode") or "").lower() == "manual":
            manual_refs.update(str(r) for r in (rec or {}).get("refs") or [])
    try:
        index = (srp_channel_map.load_index() or {}).get("sources") or {}
    except Exception:
        index = {}
    selected = set(selected_ids or [])
    entries = []
    for sid, _label, stem in gds.DIRECT_SOURCES:
        if selected and sid not in selected:
            continue
        official = {}
        path = (index.get(sid) or {}).get("map_path")
        if path:
            try:
                official = dict((str(k).casefold(), v) for k, v in srp_channel_map.parse_channels_xml(path).items())
            except Exception:
                official = {}
        for row in monitor.get(stem) or []:
            cid = str((row or {}).get("id") or "").strip()
            if not cid:
                continue
            health = gds.id_health(sid, cid, data=data)
            rec = mappings.get(("%s::%s" % (sid, cid)).casefold()) or {}
            refs = []
            for ref in list(rec.get("refs") or []) + list(official.get(cid.casefold()) or []):
                if ref and ref not in refs:
                    refs.append(str(ref))
            locked = str(rec.get("mode") or "").lower() == "manual" or any(
                r in manual_refs or store.is_blocked(r) or store.is_ignored(r) for r in refs)
            entries.append({"sid": sid, "cid": cid, "name": row.get("name") or cid, "health": health,
                            "hours": int(row.get("future_hours") or 0) if health != "NO_EPG" else 0,
                            "refs": refs if health == "NO_EPG" else [], "locked": locked})
    return entries, store


def run_on_receiver(selected_ids=None, apply=True):
    """Move receiver channels from dead IDs to live ones. Returns a report."""
    started = time.time()
    entries, store = _receiver_entries(selected_ids)
    moves, unresolved = plan(entries)
    done = []
    for move in moves if apply else []:
        try:
            res = store.assign_exclusive(move["to_sid"], move["to_cid"], move["refs"], display_name=move["to_name"],
                                         old_source_ids=[move["sid"]], label=LABEL, mode="auto-repair")
            if int((res or {}).get("changed") or 0) or int((res or {}).get("target_map_changed") or 0):
                done.append(move)
        except Exception as exc:
            unresolved.append(dict(move, why="could not save: %s" % exc))
    return {"checked": len(entries), "dead": sum(1 for e in entries if e.get("health") == "NO_EPG"),
            "moves": done if apply else moves, "unresolved": [
                {"sid": u.get("sid"), "cid": u.get("cid"), "name": u.get("name"), "why": u.get("why"),
                 "channels": len(u.get("refs") or [])} for u in unresolved],
            "elapsed": round(time.time() - started, 1)}


def undo(moves):
    """Give the channels back to the IDs they had before the agent moved them."""
    if not moves:
        return 0
    from .mapping_store import MappingStore
    store = MappingStore()
    count = 0
    for move in reversed(list(moves)):
        try:
            store.assign_exclusive(move["sid"], move["cid"], move["refs"], display_name=move.get("name"),
                                   old_source_ids=[move["to_sid"]], label=LABEL + " undo", mode="auto-repair")
            count += 1
        except Exception:
            pass
    return count
