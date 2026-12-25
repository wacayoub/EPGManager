# -*- coding: utf-8 -*-
"""rc117: find a guide for every channel without one, in one go.

The sources of the receiver and the list of the internet are searched. What
leaves no doubt is selected in advance; the rest is only proposed. A name like
"Discovery" has other programmes in every country, so the name alone is never
enough: the country of the guide has to fit the list or the satellite.
"""
from __future__ import print_function

import re
import time

from . import auto_fix, guide_check, list_country, same_channel, web_search
from .logger import get_logger

log = get_logger(__name__)
CHOICES = 6                 # guides kept for one channel
ARAB = "arab"
_MENA = set(c.upper() for c in auto_fix._MENA_CODES)


def place_of(group, service):
    """Where a channel is made for: "arab", a country, or "" (unknown)."""
    if auto_fix.arabic_place(group, service):
        return ARAB
    if (group or {}).get("kind") == "sat":
        return ""
    label = str((group or {}).get("label") or "")
    prefix = re.match(r"\s*([A-Z]{2})(?=\s*[|:\-]|\s)", label)
    return list_country.list_country(label) or (list_country.code_of(prefix.group(1)) if prefix and prefix.group(1) not in _MENA else "")


def search_name(group, name):
    """"PL DA VINCI" in a list called "PL ..." is Da Vinci: the country is
    known from the list, and no guide has it in its name."""
    prefix = re.match(r"\s*([A-Z]{2,3})(?=\s*[|:\-]|\s)", str((group or {}).get("label") or "")) if (group or {}).get("kind") != "sat" else None
    short = re.sub(r"^\s*%s\s*[|:\-]?\s+(?=\S)" % prefix.group(1), "", str(name)) if prefix else str(name)
    return short.strip() or str(name)


def fits(place, countries):
    """Does a guide of these countries belong there? None: nobody knows."""
    codes = set(list_country.code_of(c) for c in countries or [])
    arab = bool(codes & _MENA)
    if place == ARAB:
        return arab
    if not codes:
        return None
    return place in codes if place else (False if arab else None)


def decide(name, place, rows, countries_of, refused=()):
    """The guides of one channel, the best first; "_sure" says which of them
    leave no doubt."""
    good, seen = [], set()
    for number, row in enumerate(rows):
        sid, cid = str(row.get("source_id") or ""), str(row.get("channel_id") or "")
        key = (sid.lower(), cid.lower())
        shown = row.get("display_name") or cid
        if not sid or not cid or key in seen or row.get("_suggestion_current") or int(row.get("_guide_class", 1)) >= 3 or \
                str(row.get("_precision_grade") or "").upper() == "NO EPG" or \
                guide_check.impossible(name, shown, cid) or auto_fix.refusal(name, row) in refused:
            continue
        seen.add(key)
        same = guide_check.same_name(name, shown, cid)
        if place not in ("", ARAB) and not same and list_country.same_name(name, shown, place):
            same = True
        proven = bool(row.get("_precision_auto")) and int(row.get("_precision_confidence") or 0) >= auto_fix.MIN_CONFIDENCE
        if same is False or (same is None and not proven):
            continue
        here = fits(place, countries_of(sid))
        if here is False and place and (place != ARAB or auto_fix._ARAB_NAME.search(name.casefold())):
            continue                    # the guide of another country
        good.append((here is False, here is None, not same, not row.get("_suggestion_active"), bool(row.get("_web")), number, row, sid))
    good.sort(key=lambda g: g[:6])
    named = [set(list_country.code_of(c) for c in countries_of(g[7]) or []) for g in good if not g[2]]
    # No country to compare with: sure only when every guide of this name is
    # made for the same one.
    one_land = bool(named and set.intersection(*named))
    return [dict(g[6], _sure=not g[0] and not g[2] and (not g[1] or one_land)) for g in good[:CHOICES]]


def group_key(name, guides):
    return same_channel.key(name), str(guides[0].get("source_id")), str(guides[0].get("channel_id"))


def analyse(engine, jobs, progress=None, stopped=None, web=True):
    """``jobs``: [(group, channel)] without a guide. Returns the rows of the
    result page, the sure ones first. ``progress(done, total, found)``."""
    began, refused = time.time(), auto_fix.refused()
    countries, memo, found, done = {}, {}, {}, set()

    def countries_of(source_id):
        if source_id not in countries:
            source = engine._source_by_id(source_id) or web_search.by_id(source_id) or {}
            countries[source_id] = list(source.get("countries") or [])
        return countries[source_id]
    for number, (group, channel) in enumerate(jobs):
        if stopped and stopped():
            return []
        if progress:
            progress(number, len(jobs), sum(len(r["channels"]) for r in found.values()))
        ref, name = channel.get("ref"), search_name(group, channel.get("name") or "")
        if not ref or ref in done or not same_channel._tokens(name):
            continue
        done.add(ref)
        place = place_of(group, channel)
        state = channel.get("_state")
        key = (name, place, str((channel.get("_owner") or {}).get("channel_id") or ""))
        if key not in memo:
            rows = engine.matches(dict(channel, name=name, clean_name=name), limit=12)
            if web and web_search.ready():
                rows = rows + web_search.lines(web_search.find(name))
            memo[key] = decide(name, place, rows, countries_of, refused)
            time.sleep(0.01)            # the remote goes first
        guides = memo[key]
        if not guides:
            continue
        # The user removed this guide, or chose the one that is empty now.
        kept = state == guide_check.OFF or str((channel.get("_owner") or {}).get("mode") or "").lower() == "manual"
        why = channel.get("_why") or ""
        if why:                         # rc120, the Doctor: a dead guide helps nobody, also when the user chose it
            kept = why == "mine"
        row = found.setdefault(group_key(name, guides) + (kept, why), {
            "why": why,
            "name": name, "channels": [], "guides": guides, "pick": 0, "kept": kept, "on": False, "state": state})
        row["channels"].append(channel)
    if progress:
        progress(len(jobs), len(jobs), sum(len(r["channels"]) for r in found.values()))
    rows = without_dead_sources(list(found.values()))
    log.info("Missing guides: %d channels, %d lines, %.0fs", len(jobs), len(rows), time.time() - began)
    for row in rows:
        row["on"] = sure(row) and not row["kept"] and (not row["why"] or bool(chosen(row).get("_suggestion_active")))
    return sorted(rows, key=lambda r: (not r["on"], same_channel.key(r["name"])))


def without_dead_sources(rows, ask=None):
    """Take out the online sources with an old guide or without an answer."""
    from . import source_catalog
    used = set(str(g.get("source_id")) for r in rows for g in r["guides"] if not g.get("_web") and not g.get("_guide_label"))
    items = [x for x in source_catalog.all_sources() if str(x.get("id")) in used and x.get("url")]
    try:
        dead = (ask or auto_fix.ask_sources)(items)
    except Exception:
        log.exception("The sources could not be asked")
        dead = set()
    for row in rows:
        row["guides"] = [g for g in row["guides"] if str(g.get("source_id")) not in dead]
    return [r for r in rows if r["guides"]]


def chosen(row):
    return row["guides"][row["pick"]]


def sure(row):
    return bool(chosen(row).get("_sure"))


def totals(rows):
    """(channels selected, sources they need that are off now)."""
    on = [r for r in rows if r["on"]]
    return sum(len(r["channels"]) for r in on), len(set(str(chosen(r).get("source_id")) for r in on if not chosen(r).get("_suggestion_active")))


def save(engine, rows):
    """Give the selected channels their guide, in one write and one undo.
    Returns the receipt for undo()."""
    before = list(engine.source_preferences.selected_catalogue_ids() or [])
    failed, items, sources, ready = 0, [], [], {}
    for row in [r for r in rows if r["on"]]:
        guide = dict(chosen(row))
        code = guide.get("_web")
        if code:
            if code not in ready:
                try:
                    ready[code] = web_search.add(code)["id"]
                except Exception as exc:
                    log.info("The guide %s was not added: %s", code, type(exc).__name__)
                    ready[code] = ""
            if not ready[code]:
                failed += len(row["channels"])
                continue
            guide["source_id"] = ready[code]
        items.append((guide, row["channels"]))
        if guide["source_id"] not in sources:
            sources.append(guide["source_id"])
    if any(ready.values()):
        engine._load_sources()
    history = engine.assign_batch(items) if items else None
    return {"history": history, "items": items, "sources": sources, "failed": failed, "before": before,
            "saved": sum(len(channels) for _guide, channels in items)}


def undo(engine, receipt):
    """Everything as it was before save(). False when something changed since."""
    channels = [c for _guide, group in receipt["items"] for c in group]
    if not engine.take_back(channels, [c.get("_owner") for c in channels], receipt["history"]):
        return False
    engine.source_preferences.set_selected_catalogue_ids(receipt["before"], save=True)
    engine._refresh_selected()
    for channel in channels:
        if channel.get("_state") == guide_check.OFF:
            engine.block_again(channel)
    return True
