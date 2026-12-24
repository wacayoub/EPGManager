# -*- coding: utf-8 -*-
"""rc95/rc96: simple MAPPING screen.

Three columns: receiver group (satellite / bouquet) -> channel -> best EPG IDs.
OK maps the highlighted EPG ID, GREEN maps the best one, YELLOW unmaps,
BLUE opens the advanced Smart Mapping screen.

Everything heavy (loading, channel status, EPG matches) runs in one worker
thread; the screen only paints finished rows, so the remote never waits.
"""
from __future__ import print_function

import threading

from enigma import eListboxPythonMultiContent, gFont, RT_HALIGN_LEFT, RT_HALIGN_RIGHT, RT_VALIGN_CENTER, eTimer
from Screens.Screen import Screen
from Screens.MessageBox import MessageBox
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.MenuList import MenuList

from .compat import MultiContentEntryText, adapt_skin
from . import theme
from ..core import auto_fix, guide_now, id_quality
from ..core.simple_mapping_engine import MappingEngine
from ..core.logger import get_logger
from ..core.i18n import T, num

log = get_logger("simple_mapping_ui")

GROUPS, CHANNELS, MATCHES = 0, 1, 2


def _short(text, size):
    text = str(text or "")
    return text if len(text) <= size else text[:size - 1] + "…"


class _Rows(MenuList):
    def __init__(self, height=46):
        MenuList.__init__(self, [], False, eListboxPythonMultiContent)
        self.l.setFont(0, gFont("Regular", 22))
        self.l.setFont(1, gFont("Regular", 18))
        self.l.setItemHeight(height)
        self._height = height

    def set_focus(self, on):
        """rc96: the selection stays visible in every column.

        The active column gets the strong highlight, the other columns a soft
        one, so the user always sees which satellite / channel is open.
        Receivers without the colour API fall back to hiding the selection of
        inactive columns (the rc95 behaviour)."""
        try:
            from enigma import gRGB
            color = theme.LIST_SELECTED_INT if on else theme.LIST_SELECTED_IDLE_INT
            self.instance.setBackgroundColorSelected(gRGB(color))
            self.instance.setSelectionEnable(1)
        except Exception:
            pass
        else:
            try:
                self.instance.invalidate()
            except Exception:
                pass
            return
        try:
            self.instance.setSelectionEnable(1 if on else 0)
        except Exception:
            pass

    def current_index(self):
        try:
            return int(self.getSelectionIndex())
        except Exception:
            return 0


class GroupList(_Rows):
    def set_groups(self, groups, expanded):
        out = []
        for g in groups:
            if g.get("kind") == "sat":
                text = "★  %s" % g.get("label")
                right = str(g.get("count") or "")
                color = theme.TEXT_INT
            else:
                arrow = ""
                if g.get("has_children"):
                    arrow = "▼ " if g.get("key") in expanded else "▶ "
                text = "%s%s%s" % ("     " * int(g.get("depth") or 0), arrow, g.get("label"))
                right = ""
                color = theme.TEXT_INT
            out.append([g,
                MultiContentEntryText(pos=(14, 0), size=(310, self._height), font=0,
                    flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER, text=_short(text, 30),
                    color=color, color_sel=theme.WHITE_INT),
                MultiContentEntryText(pos=(320, 0), size=(90, self._height), font=1,
                    flags=RT_HALIGN_RIGHT | RT_VALIGN_CENTER, text=right,
                    color=theme.DIM_TEXT_INT, color_sel=theme.WHITE_INT)])
        self.setList(out)


class ChannelList(_Rows):
    @staticmethod
    def entry(row, height):
        state = row.get("_state")
        if state == "ok":
            dot, color = "●", theme.STATUS_GREEN_INT
        elif state == "weak":
            dot, color = "●", theme.STATUS_ORANGE_INT
        elif state == "off":
            dot, color = "○", theme.STATUS_GREY_INT
        else:
            dot, color = "○", theme.STATUS_RED_INT
        return [row,
            MultiContentEntryText(pos=(12, 0), size=(34, height), font=0,
                flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER, text=dot, color=color, color_sel=color),
            MultiContentEntryText(pos=(46, 0), size=(330, height), font=0,
                flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER, text=_short(row.get("name"), 26),
                color=theme.TEXT_INT, color_sel=theme.WHITE_INT),
            MultiContentEntryText(pos=(380, 0), size=(250, height), font=1,
                flags=RT_HALIGN_RIGHT | RT_VALIGN_CENTER, text=_short(row.get("_owner_text"), 26),
                color=(theme.DIM_TEXT_INT if state in ("ok", "none", None) else color),
                color_sel=theme.WHITE_INT)]

    def set_rows(self, rows):
        self.setList([self.entry(r, self._height) for r in rows])

    def set_entries(self, entries):
        self.setList(entries)


class MatchList(_Rows):
    def set_rows(self, rows, message="", on_air=""):
        """``on_air``: what the channel shows now, to compare with each guide."""
        out = []
        if not rows:
            out.append([None, MultiContentEntryText(pos=(16, 0), size=(680, self._height), font=1,
                flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER, text=message or "",
                color=theme.DIM_TEXT_INT, color_sel=theme.DIM_TEXT_INT)])
        for e in rows:
            current = bool(e.get("_suggestion_current"))
            empty = int(e.get("_guide_class", 1)) == id_quality.EMPTY or \
                str(e.get("_precision_grade") or "").upper() == "NO EPG"
            if current:
                tag, color = T("In use"), theme.STATUS_GREEN_INT
            elif empty:
                tag, color = T("Empty"), theme.STATUS_RED_INT
            else:
                tag = str(e.get("_precision_grade") or "REVIEW").upper()
                color = theme.STATUS_GREEN_INT if tag in ("SAFE", "PROVEN", "EXACT") else theme.STATUS_YELLOW_INT
            guide = str(e.get("_guide_label") or "")
            line2 = "  •  ".join(x for x in (str(e.get("_suggestion_source_label") or e.get("source_name") or e.get("source_id") or ""), guide) if x)
            now, title = guide_now.words(e.get("source_id"), e.get("channel_id"))
            out.append([e,
                MultiContentEntryText(pos=(16, 4), size=(520, 34), font=0,
                    flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER, text=_short(e.get("display_name") or e.get("channel_id"), 38),
                    color=theme.TEXT_INT, color_sel=theme.WHITE_INT),
                MultiContentEntryText(pos=(16, 38), size=(560, 28), font=1,
                    flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER, text=_short(line2, 60),
                    color=theme.DIM_TEXT_INT, color_sel=theme.WHITE_INT),
                MultiContentEntryText(pos=(16, 66), size=(664, 32), font=1,
                    flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER, text=_short(now, 70),
                    color=theme.STATUS_GREEN_INT if guide_now.same_title(title, on_air) else theme.TEXT_INT, color_sel=theme.WHITE_INT),
                MultiContentEntryText(pos=(540, 0), size=(150, 44), font=1,
                    flags=RT_HALIGN_RIGHT | RT_VALIGN_CENTER, text={"SAFE": T("Sure"), "PROVEN": T("Sure"), "EXACT": T("Sure"), "REVIEW": T("To check"), "MAPPED": T("In use")}.get(tag, tag), color=color, color_sel=color)])
        self.setList(out)


class SimpleMappingScreen(Screen):
    skin = ("""
    <screen name="EPGManagerSimpleMapping" position="0,0" size="1920,1080" title="Mapping" backgroundColor="%(BG)s" flags="wfNoBorder">
      <widget name="head" position="0,0" size="1920,118" backgroundColor="%(PANEL)s" />
      <widget name="title" position="46,16" size="700,44" font="%(HEADING)s;34" foregroundColor="%(WHITE)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="summary" position="760,24" size="1114,34" font="Regular;22" halign="right" foregroundColor="%(MUTED_TEXT)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="detail" position="48,70" size="1826,34" font="Regular;21" foregroundColor="%(ACCENT_SECONDARY)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="h_groups" position="44,132" size="450,32" font="Regular;20" foregroundColor="%(DIM_TEXT)s" backgroundColor="%(BG)s" transparent="1" />
      <widget name="h_channels" position="514,132" size="650,32" font="Regular;20" foregroundColor="%(DIM_TEXT)s" backgroundColor="%(BG)s" transparent="1" />
      <widget name="h_matches" position="1184,132" size="700,32" font="Regular;20" foregroundColor="%(DIM_TEXT)s" backgroundColor="%(BG)s" transparent="1" />
      <widget name="groups" position="44,170" size="450,800" scrollbarMode="showOnDemand" backgroundColor="%(PANEL_ALT)s" foregroundColorSelected="%(WHITE)s" backgroundColorSelected="%(LIST_SELECTED)s" />
      <widget name="channels" position="514,170" size="650,800" scrollbarMode="showOnDemand" backgroundColor="%(PANEL_ALT)s" foregroundColorSelected="%(WHITE)s" backgroundColorSelected="%(LIST_SELECTED)s" />
      <widget name="matches" position="1184,170" size="700,800" scrollbarMode="showOnDemand" backgroundColor="%(PANEL_ALT)s" foregroundColorSelected="%(WHITE)s" backgroundColorSelected="%(LIST_SELECTED)s" />
      <widget name="footer" position="0,990" size="1920,90" backgroundColor="%(FOOTER_PANEL)s" />
      <widget name="key_red" position="42,1008" size="240,52" font="Regular;23" foregroundColor="%(BTN_RED)s" backgroundColor="%(FOOTER_PANEL)s" transparent="1" />
      <widget name="key_green" position="290,1008" size="340,52" font="Regular;23" foregroundColor="%(BTN_GREEN)s" backgroundColor="%(FOOTER_PANEL)s" transparent="1" />
      <widget name="key_yellow" position="640,1008" size="300,52" font="Regular;23" foregroundColor="%(BTN_YELLOW)s" backgroundColor="%(FOOTER_PANEL)s" transparent="1" />
      <widget name="key_blue" position="950,1008" size="380,52" font="Regular;23" foregroundColor="%(BTN_BLUE)s" backgroundColor="%(FOOTER_PANEL)s" transparent="1" />
      <widget name="key_ok" position="1340,1008" size="550,52" font="Regular;21" halign="right" foregroundColor="%(DIM_TEXT)s" backgroundColor="%(FOOTER_PANEL)s" transparent="1" />
    </screen>""") % theme.__dict__

    def __init__(self, session, config=None, manager=None):
        Screen.__init__(self, session)
        self.skinName = ["EPGManagerSimpleMapping"]
        self.config = config
        self.manager = manager
        self.engine = MappingEngine(config)
        self["head"] = Label("")
        self["footer"] = Label("")
        self["title"] = Label(T("My channels"))
        self["summary"] = Label(T("Loading channels…"))
        self["detail"] = Label("")
        self["h_groups"] = Label(T("List"))
        self["h_channels"] = Label(T("Channel"))
        self["h_matches"] = Label(T("Guides for this channel"))
        self["groups"] = GroupList(46)
        self["channels"] = ChannelList(46)
        self["matches"] = MatchList(104)
        self["key_red"] = Label(T("Back"))
        self["key_green"] = Label(T("Use the best guide"))
        self["key_yellow"] = Label(T("Remove its guide"))
        self["key_blue"] = Label(T("Options"))
        self["key_ok"] = Label("")
        self.focus = GROUPS
        self.groups = []
        self.visible_groups = []
        self.expanded = set()
        self.channel_rows = []
        self.channel_entries = []
        self.match_rows = []
        self._match_ref = ""
        self.only_missing = False
        self.search = ""
        self._last_change = None  # (channel, guide it had)
        self._group_key = None
        self._jobs = {}
        self._results = {}
        self._job_lock = threading.Lock()
        self._job_event = threading.Event()
        self._closing = False
        self._match_delay = 0
        self._on_air, self._now_version = "", 0
        self["actions"] = ActionMap(["OkCancelActions", "ColorActions", "DirectionActions", "MenuActions"], {
            "cancel": self.close, "red": self.close, "ok": self.ok,
            "green": self.map_best, "yellow": self.unmap, "blue": self.open_options,
            "menu": self.open_options,
            "up": self.up, "down": self.down, "left": self.left, "right": self.right,
        }, -1)
        try:
            self["page"] = ActionMap(["ChannelSelectBaseActions"], {
                "nextBouquet": self.page_up, "prevBouquet": self.page_down}, -1)
        except Exception:
            pass
        self._timer = eTimer()
        cb = self._timer.callback if hasattr(self._timer, "callback") else self._timer.timeout.get()
        cb.append(self._tick)
        self.onLayoutFinish.append(self._start)
        self.onClose.append(self._cleanup)

    # ---- worker ------------------------------------------------------
    def _start(self):
        self._paint_focus()
        self["matches"].set_rows([], "")
        threading.Thread(target=self._worker, daemon=True).start()
        self._submit("load", None)
        self._timer.start(60, False)

    def _submit(self, kind, payload):
        """Latest request of each kind wins; the worker runs them in order."""
        with self._job_lock:
            self._jobs[kind] = payload
        self._job_event.set()

    def _worker(self):
        order = ("load", "reload", "channels", "matches", "exact")
        while not self._closing:
            self._job_event.wait(1.0)
            with self._job_lock:
                kind = next((k for k in order if k in self._jobs), None)
                if kind is None:
                    self._job_event.clear()
                    continue
                payload = self._jobs.pop(kind)
            try:
                if kind in ("load", "reload"):
                    if kind == "load":
                        self.engine.load()
                    else:
                        self.engine = MappingEngine(self.config).load()
                    result = self._group_tree()
                elif kind == "exact":
                    self.engine.refine_owners()
                    result = True
                elif kind == "channels":
                    rows = [r for r in self._channel_rows(payload) if self.visible(r, self.only_missing, self.search)]
                    result = (payload, rows, [ChannelList.entry(r, 46) for r in rows])
                else:
                    result = (str(payload.get("ref") or ""), self.engine.matches(payload, limit=12))
            except Exception:
                log.exception("simple mapping job %s", kind)
                result = None
            with self._job_lock:
                self._results[kind] = result

    def _group_tree(self):
        groups = list(self.engine.groups)
        parents = set(str(g.get("parent") or "") for g in groups if g.get("parent"))
        for g in groups:
            g["has_children"] = g.get("kind") == "bouquet" and g.get("key") in parents
        return groups

    def _channel_rows(self, group):
        rows = []
        for service in self.engine.services(group):
            row = dict(service)
            ref = str(service.get("ref") or "")
            owner = self.engine.owner(service)
            if owner:
                g_class, _h, known = self.engine._guide_strength(owner.get("source_id"), owner.get("channel_id"))
                row["_state"] = "weak" if (known and int(g_class) == id_quality.EMPTY) else "ok"
                row["_owner_text"] = self.engine.source_label(owner.get("source_id"))
            elif self.engine.is_blocked(ref):
                row["_state"] = "off"
                row["_owner_text"] = T("removed by you")
            else:
                row["_state"] = "none"
                row["_owner_text"] = T("no guide")
            rows.append(row)
        return rows

    def _tick(self):
        with self._job_lock:
            done = self._results
            self._results = {}
        for kind in ("load", "reload"):
            if kind in done:
                self._on_groups(done[kind] or [], first=(kind == "load"))
                self._submit("exact", None)
        if done.get("exact"):
            # Exact owners are in: repaint the open list, same position.
            group = self._current_group()
            if group:
                self._keep_channel_index = self["channels"].current_index()
                self._submit("channels", group)
        if "channels" in done and done["channels"]:
            group, rows, entries = done["channels"]
            if group is self._current_group():
                self._on_channels(rows, entries)
        if "matches" in done and done["matches"]:
            ref, rows = done["matches"]
            service = self._current_channel()
            if service and str(service.get("ref") or "") == ref:
                self._on_matches(rows)
        if self.match_rows and guide_now.version() != self._now_version:
            self._now_version = guide_now.version()
            keep = self["matches"].current_index()
            self["matches"].set_rows(self.match_rows, "", self._on_air)
            self["matches"].moveToIndex(keep)
        if self._match_delay:
            self._match_delay -= 1
            if self._match_delay == 0:
                self._request_matches()

    # ---- painting ----------------------------------------------------
    def _on_groups(self, groups, first=False):
        self.groups = groups
        self._rebuild_visible_groups()
        if not self.visible_groups:
            self["summary"].setText(T("No satellite or bouquet found"))
            return
        if first:
            self["groups"].moveToIndex(0)
        self._group_changed(force=True)

    def _rebuild_visible_groups(self, keep_key=None):
        children = {}
        for g in self.groups:
            if g.get("kind") == "bouquet" and g.get("parent"):
                children.setdefault(g.get("parent"), []).append(g)
        out = []

        def add(items, depth):
            for g in items:
                g["depth"] = depth
                out.append(g)
                if g.get("key") in self.expanded:
                    add(children.get(g.get("key"), []), depth + 1)
        add([g for g in self.groups if g.get("kind") == "sat" or not g.get("parent")], 0)
        self.visible_groups = out
        self["groups"].set_groups(out, self.expanded)
        if keep_key is not None:
            for i, g in enumerate(out):
                if g.get("key") == keep_key:
                    self["groups"].moveToIndex(i)
                    break

    def _current_group(self):
        i = self["groups"].current_index()
        return self.visible_groups[i] if 0 <= i < len(self.visible_groups) else None

    def _current_channel(self):
        i = self["channels"].current_index()
        return self.channel_rows[i] if 0 <= i < len(self.channel_rows) else None

    def _current_match(self):
        i = self["matches"].current_index()
        return self.match_rows[i] if 0 <= i < len(self.match_rows) else None

    def _group_changed(self, force=False):
        group = self._current_group()
        if not group or (not force and group.get("key") == self._group_key):
            return
        self._group_key = group.get("key")
        self.channel_rows = []
        self.channel_entries = []
        self["channels"].set_entries([])
        self.match_rows = []
        self["matches"].set_rows([], "")
        self["summary"].setText(T("Loading…"))
        self["detail"].setText("")
        self._submit("channels", group)

    def _on_channels(self, rows, entries):
        keep = getattr(self, "_keep_channel_index", None)
        self._keep_channel_index = None
        self.channel_rows = rows
        self.channel_entries = entries
        self["channels"].set_entries(entries)
        self["channels"].moveToIndex(keep if keep is not None and keep < len(rows) else 0)
        if keep is not None:
            self._paint_summary()
            service = self._current_channel()
            if service:
                self._paint_detail(service)
            return
        self._paint_summary()
        self._channel_changed()

    def _paint_summary(self):
        group = self._current_group() or {}
        total = len(self.channel_rows)
        ok = sum(1 for r in self.channel_rows if r.get("_state") in ("ok", "weak"))
        shown = T("without a guide") if self.only_missing else (T("found") if self.search else "")
        if shown:
            self["summary"].setText("%s:  %d %s" % (_short(group.get("label"), 34), total, shown))
            return
        self["summary"].setText(T("%s:  %d channels, %d with a guide, %d without") % (
            _short(group.get("label"), 34), total, ok, total - ok))

    def _channel_changed(self):
        service = self._current_channel()
        self.match_rows = []
        if not service:
            self["detail"].setText("")
            self["matches"].set_rows([], T("No channel in this list") if self._group_key else "")
            return
        self._paint_detail(service)
        self["matches"].set_rows([], T("Looking for guides…"))
        self._match_delay = 3   # ~180 ms after the cursor stops

    def _paint_detail(self, service):
        owner = self.engine.owner(service)
        if owner:
            text = "%s   :   %s, %s%s" % (
                service.get("name"), self.engine.source_label(owner.get("source_id")),
                owner.get("display_name") or owner.get("channel_id"),
                T("  (your choice)") if str(owner.get("mode") or "").lower() == "manual" else "")
        else:
            text = T("%s   :   no guide") % service.get("name")
        self._on_air = guide_now.on_channel(service.get("ref"))
        self["detail"].setText(_short(text, 90) + "     " + (
            T("On this channel now: %s") % _short(self._on_air, 50) if self._on_air else T("This channel shows no programme now")))

    def _request_matches(self):
        service = self._current_channel()
        if service:
            self._submit("matches", service)

    def _on_matches(self, rows):
        self.match_rows = list(rows or [])
        guide_now.request(e.get("source_id") for e in self.match_rows)
        self._now_version = guide_now.version()
        self["matches"].set_rows(self.match_rows, T("No source has a guide for this channel"), self._on_air)
        self["matches"].moveToIndex(0)

    def _paint_focus(self):
        for idx, name in enumerate(("groups", "channels", "matches")):
            self[name].set_focus(idx == self.focus)
        hints = {GROUPS: T("OK or RIGHT: its channels"),
                 CHANNELS: T("OK or RIGHT: choose a guide"),
                 MATCHES: T("OK: use this guide")}
        self["key_ok"].setText(hints.get(self.focus, ""))

    # ---- keys --------------------------------------------------------
    def _list(self):
        return self[("groups", "channels", "matches")[self.focus]]

    def _moved(self):
        if self.focus == GROUPS:
            self._group_changed()
        elif self.focus == CHANNELS:
            self._channel_changed()

    def up(self):
        self._list().up()
        self._moved()

    def down(self):
        self._list().down()
        self._moved()

    def page_up(self):
        self._list().pageUp()
        self._moved()

    def page_down(self):
        self._list().pageDown()
        self._moved()

    def left(self):
        if self.focus > GROUPS:
            self.focus -= 1
            self._paint_focus()

    def right(self):
        if self.focus == GROUPS and self.channel_rows:
            self.focus = CHANNELS
        elif self.focus == CHANNELS and self.match_rows:
            self.focus = MATCHES
        self._paint_focus()

    def ok(self):
        if self.focus == GROUPS:
            group = self._current_group()
            if group and group.get("has_children"):
                key = group.get("key")
                if key in self.expanded:
                    self.expanded.discard(key)
                else:
                    self.expanded.add(key)
                self._rebuild_visible_groups(keep_key=key)
                return
            self.right()
        elif self.focus == CHANNELS:
            self.right()
        else:
            self._assign(self._current_match())

    def map_best(self):
        if not self.match_rows:
            return
        best = self.match_rows[0]
        if best.get("_suggestion_current"):
            self["detail"].setText(T("This channel already has the best guide"))
            return
        self._assign(best)

    def _assign(self, epg):
        service = self._current_channel()
        if not service or not epg:
            return
        if epg.get("_suggestion_current"):
            self["detail"].setText(T("This channel already uses this guide"))
            return
        before = self.engine.owner(service)
        try:
            info = self.engine.assign(service, epg)
        except Exception as exc:
            log.exception("simple mapping: save")
            self.session.open(MessageBox, T("The guide could not be saved.") + "\n\n%s" % exc, MessageBox.TYPE_ERROR)
            return
        if info:
            self._last_change = (dict(service), dict(before) if before else None)
            self._refresh_current_row()
            self["detail"].setText(_short(T("Saved.  %s   :   %s, %s") % (
                service.get("name"), info.get("source_name"), info.get("display_name")), 120))
            self._submit("matches", service)

    def unmap(self):
        service = self._current_channel()
        if not service or not self.engine.owner(service):
            return
        self.session.openWithCallback(lambda yes: self._unmap_confirmed(yes, service), MessageBox,
            T("Remove the guide of %s?") % _short(service.get("name"), 60) + "\n\n" + T("It stays without a guide until you choose one."),
            MessageBox.TYPE_YESNO, default=False)

    def _unmap_confirmed(self, yes, service):
        if not yes:
            return
        before = self.engine.owner(service)
        try:
            self.engine.unmap(service)
            self._last_change = (dict(service), dict(before) if before else None)
        except Exception as exc:
            log.exception("simple mapping: unmap")
            self.session.open(MessageBox, T("The guide could not be removed.") + "\n\n%s" % exc, MessageBox.TYPE_ERROR)
            return
        self._refresh_current_row()
        self["detail"].setText(T("%s   :   no guide") % service.get("name"))
        self._submit("matches", service)

    def _refresh_current_row(self):
        idx = self["channels"].current_index()
        group = self._current_group()
        if not group or not (0 <= idx < len(self.channel_rows)):
            return
        fresh = self._channel_rows_for([self.channel_rows[idx]])
        if fresh:
            self.channel_rows[idx] = fresh[0]
            self.channel_entries[idx] = ChannelList.entry(fresh[0], 46)
            self["channels"].set_entries(self.channel_entries)
            self["channels"].moveToIndex(idx)
            self._paint_summary()

    def _channel_rows_for(self, services):
        out = []
        for service in services:
            row = dict(service)
            owner = self.engine.owner(service)
            if owner:
                row["_state"] = "ok"
                row["_owner_text"] = self.engine.source_label(owner.get("source_id"))
            elif self.engine.is_blocked(service.get("ref")):
                row["_state"] = "off"
                row["_owner_text"] = T("removed by you")
            else:
                row["_state"] = "none"
                row["_owner_text"] = T("no guide")
            out.append(row)
        return out

    # ---- options -----------------------------------------------------
    @staticmethod
    def visible(row, only_missing, search):
        """True when a channel passes the filter and the search."""
        if only_missing and row.get("_state") == "ok":
            return False
        return not search or search in str(row.get("name") or "").casefold()

    def open_options(self):
        from .cinema import MenuScreen
        rows = [(T("Show all channels"), "all", T("Channels with and without a guide")) if self.only_missing or self.search
                else (T("Only channels without a guide"), "missing", T("In the list you opened")),
                (T("Search a channel"), "search", T("In the list you opened"))]
        waiting = len(auto_fix.questions())
        if waiting:
            rows.append((T("Channels to choose"), "choose", num(waiting)))
        if self._last_change:
            rows.append((T("Undo the last change"), "undo", _short(self._last_change[0].get("name"), 40)))
        self.session.openWithCallback(self._option_selected, MenuScreen, title=T("My channels"), list=rows)

    def _option_selected(self, answer):
        key = answer[1] if answer else None
        if key == "search":
            from Screens.VirtualKeyBoard import VirtualKeyBoard
            self.session.openWithCallback(self._search_entered, VirtualKeyBoard, title=T("Search a channel"), text=self.search)
        elif key == "choose":
            from .choose_list import ChooseListScreen
            self.session.openWithCallback(lambda *_a: self._submit("reload", None), ChooseListScreen)
        elif key == "undo":
            self.undo_last()
        elif key in ("all", "missing"):
            self.only_missing, self.search = key == "missing", ""
            self._reload_list()

    def _search_entered(self, text):
        if text is not None:
            self.search = str(text).strip().casefold()
            self._reload_list()

    def _reload_list(self):
        group = self._current_group()
        if group:
            self.focus = CHANNELS
            self._paint_focus()
            self._submit("channels", group)

    def undo_last(self):
        """Give the channel back the guide it had before the last change."""
        service, before = self._last_change
        self._last_change = None
        try:
            if before:
                self.engine.assign(service, before)
            else:
                self.engine.unmap(service)
                self.engine.unblock(service)
        except Exception as exc:
            log.exception("simple mapping: undo")
            self.session.open(MessageBox, T("The change could not be undone.") + "\n\n%s" % exc, MessageBox.TYPE_ERROR)
            return
        self._reload_list()

    def _cleanup(self):
        self._closing = True
        self._job_event.set()
        guide_now.forget()
        try:
            self._timer.stop()
        except Exception:
            pass


SimpleMappingScreen.skin = adapt_skin(SimpleMappingScreen.skin)
