# -*- coding: utf-8 -*-
"""rc108: the channels of one guide source, ON or OFF, and why.

The rows are built in a worker thread; the screen never freezes."""
from __future__ import print_function

import re
import threading

from enigma import eTimer
from Components.ActionMap import ActionMap

from . import cinema, theme
from .compat import adapt_skin
from ..core import channel_registry, github_direct_sync, guide_now, same_channel, srp_master_engine
from ..core.logger import get_logger
from ..core.i18n import T, num

log = get_logger(__name__)

# Codes of the feed check in plain words.
_REASONS = {
    "ZERO_FUTURE_EPG": "the source knows this channel but publishes no programmes for it",
    "NO_PROGRAMMES": "the source knows this channel but publishes no programmes for it",
    "MISSING": "the channel is no longer at this source",
    "STALE": "the programmes of this source are old",
}


def natural(name):
    """beIN 2 comes before beIN 10."""
    return [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.findall(r"\d+|\D+", str(name or "").casefold())]


def used_by():
    """{(source, channel): how many channels of the receiver use it}."""
    live = channel_registry.live_canonical_refs()
    try:
        claims = (srp_master_engine.load_state() or {}).get("service_map") or {}
    except Exception:
        claims = {}
    count = {}
    for raw, rows in claims.items():
        ref = channel_registry.canonical_service_ref(raw) or str(raw or "").strip()
        row = (rows[0] if rows else None) if isinstance(rows, list) else rows
        if row and ref and (not live or ref in live):
            key = (str(row.get("source_id") or "").strip().lower(), str(row.get("channel_id") or "").strip().casefold())
            count[key] = count.get(key, 0) + 1
    return count


def build(source_id, data, used, health):
    """[{"name", "id", "on" (True, False or None), "programmes", "hours", "used", "reason", "elsewhere"}]"""
    rows, others = [], {}
    for sid, label, stem in github_direct_sync.DIRECT_SOURCES:
        for item in (data.get("id_monitor") or {}).get(stem) or []:
            name, cid = str(item.get("name") or item.get("id") or ""), str(item.get("id") or "")
            programmes = int(item.get("future_programmes") or 0)
            if sid != source_id:
                if programmes > 0 and programmes > others.get(same_channel.key(name), (0, ""))[0]:
                    others[same_channel.key(name)] = (programmes, label)
                continue
            state = str(health(sid, cid) or "").upper()
            rows.append({"name": name, "id": cid, "programmes": programmes, "hours": float(item.get("future_hours") or 0),
                         "on": True if state in ("OK", "WARNING") else False if state == "NO_EPG" else None,
                         "used": used.get((sid.lower(), cid.casefold()), 0), "reason": str(item.get("reason") or "")})
    for row in rows:
        row["elsewhere"] = "" if row["on"] else others.get(same_channel.key(row["name"]), (0, ""))[1]
    return sorted(rows, key=lambda r: natural(r["name"]))


def status_text(row):
    """Why this channel is ON or OFF, in short sentences."""
    if row["on"]:
        lines = [T("This channel has %d programmes, for the next %.0f hours.") % (row["programmes"], row["hours"])]
    elif row["on"] is None:
        lines = [T("Not checked yet")]
    else:
        reason = _REASONS.get(row["reason"].upper(), _REASONS["NO_PROGRAMMES"])
        lines = [T("OFF: %s.") % T(reason), T("It is checked again every day and turns ON by itself.")]
        if row["elsewhere"]:
            lines.append(T("%s has a guide for this channel.") % row["elsewhere"])
    lines.append((T("%s of your channels use it.") % num(row["used"])) if row["used"] else T("None of your channels uses it."))
    return "\n\n".join(lines)


class DirectIdMonitorScreen(cinema.MeterScreen):
    ROWS, STEP, ART = 9, 84, "setting"
    skin = cinema.panel_skin("EPGManagerIdStatusV3", "Channels of a source", 9, 84, 76, (
        ("red", 90, 220, theme.BTN_RED), ("yellow", 330, 400, theme.BTN_YELLOW))).replace("</screen>", cinema.meter_skin() + "</screen>")

    def __init__(self, session, source_id, title):
        cinema.MeterScreen.__init__(self, session, str(title), (("red", T("Back")), ("yellow", "")))
        self.skinName = ["EPGManagerIdStatusV3"]
        self.source_id = str(source_id)
        self.only_off = False
        self._rows, self._result, self._loaded, self._version = [], None, False, 0
        self["actions"] = ActionMap(["OkCancelActions", "ColorActions", "DirectionActions"], {
            "cancel": self.close, "red": self.close, "yellow": self.toggle,
            "up": lambda: self.go(-1), "down": lambda: self.go(1),
            "left": lambda: self.page(-1), "right": lambda: self.page(1)}, -1)
        self._timer = eTimer()
        cb = self._timer.callback if hasattr(self._timer, "callback") else self._timer.timeout.get()
        cb.append(self._tick)
        self._timer.start(300, False)
        self.onClose.append(self._stop)
        self["status"].setText(T("Loading…"))
        threading.Thread(target=self._load, daemon=True).start()
        guide_now.request((self.source_id,))

    def _load(self):
        try:
            data = github_direct_sync.load() or {}
            self._result = build(self.source_id, data, used_by(), lambda s, c: github_direct_sync.id_health(s, c, data=data))
        except Exception:
            log.exception("The channels of a source could not be read")
            self._result = []

    def _tick(self):
        if self._result is not None and not self._loaded:
            self._loaded, self._rows = True, self._result
            self.paint_list()
        elif self._version != guide_now.version():
            self._version = guide_now.version()
            self.paint_list()

    def _stop(self):
        self._timer.stop()
        guide_now.forget()

    # ---- list --------------------------------------------------------
    def _shown(self):
        return [r for r in self._rows if r["on"] is False] if self.only_off else self._rows

    def list_rows(self):
        return [(r["name"], T("%d programmes") % r["programmes"] + "   ON" if r["on"] else "OFF" if r["on"] is False else T("Not checked"),
                 cinema.ON_COLOR if r["on"] else cinema.OFF_COLOR if r["on"] is False else theme.MUTED_TEXT) for r in self._shown()]

    def explain(self):
        row = self._shown()[self._index]
        words = status_text(row)
        rows = guide_now.programmes(self.source_id, row["id"]) if row["on"] else None
        if row["on"] and guide_now.words(self.source_id, row["id"])[0]:
            words = guide_now.words(self.source_id, row["id"])[0] + \
                ("\n" + T("Then, at %s: %s") % (guide_now.clock(rows[1][0]), rows[1][2]) if rows and len(rows) > 1 else "") + "\n\n" + words
        return row["name"], words

    def paint_list(self):
        cinema.MeterScreen.paint_list(self)
        on = sum(1 for r in self._rows if r["on"])
        off = sum(1 for r in self._rows if r["on"] is False)
        self.paint_meter(self.source_id, on, off)
        self.key_text("yellow", T("Show all") if self.only_off else T("Only OFF") if off else "")
        if self._loaded:
            shown = len(self._shown())
            self["status"].setText(T("%d of %d") % (self._index + 1, shown) if shown else T("This source sends nothing right now. It is checked again every day."))

    def toggle(self):
        if self.only_off or any(r["on"] is False for r in self._rows):
            self.only_off = not self.only_off
            self._index = self._first = 0
            self.paint_list()


DirectIdMonitorScreen.skin = adapt_skin(DirectIdMonitorScreen.skin)
