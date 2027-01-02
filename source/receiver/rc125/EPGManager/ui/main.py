# -*- coding: utf-8 -*-
"""EPGManager home screen (rc124): four big cards over the live channel.

The channel you watch and the state of the guide at the top, one card with its
own colour and drawing for each part, and the details of the card with the
focus below it. A card that needs the user has a yellow sign.
"""
from __future__ import print_function

import time
import os

from enigma import eTimer
from Screens.Screen import Screen
from Screens.MessageBox import MessageBox
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap

from . import cinema, theme
from .compat import adapt_skin
from ..core import ui_activity, activity_store, auto_fix, smart_mapping_warm_cache, smart_catalog_boot
from ..core import channel_info, github_direct_sync, guide_now, home_results, picon_names, source_board, source_details, source_logo, web_search
from ..core.background import Worker
from ..core.logger import get_logger
from ..version import __version__
from ..core import i18n
from ..core.i18n import T, num

log = get_logger(__name__)

BUTTONS = ("Update now", "My channels", "Guide sources", "Settings")
UPDATE, CHANNELS, SOURCES, SETTINGS = range(4)
CARD_X, CARD_Y, CARD_W, CARD_H, CARD_STEP = 90, 286, 416, 420, 441
BOX_Y = 742                  # the details of the card with the focus
TINTS = ("#FFC2AE", "#C3CFFF", "#A9F0DE", "#E6CCFF")      # the light tone of each card
FACTS, FACT_X, FACT_STEP = 4, 858, 244
BAR, STATE = 560, 680        # widths of the programme bar and of the bar in the details
SHADE = "#0B0D12"            # the shade under the texts, to smooth the letters


def _home_skin():
    bar = lambda name, x, y, w, h, tint, z: '<widget name="%s" position="%d,%d" size="%d,%d" backgroundColor="%s" zPosition="%d" />\n' % (
        name, x, y, w, h, tint, z)
    text = lambda *a, **k: cinema.text(*a, **dict({"back": SHADE}, **k))
    parts = ['<screen name="EPGManagerHomeGlass" position="0,0" size="1920,1080" title="EPG Manager" '
             'backgroundColor="#FF000000" flags="wfNoBorder">\n',
             cinema.picture("scrim", 0, 0, 1920, 1080, 0),
             cinema.picture("picon", 90, 62, 200, 120, 2),
             text("picon_text", 90, 62, 200, 120, 52, theme.MUTED_TEXT, align="center", bold=True),
             text("channel", 322, 48, 880, 56, 42, bold=True),
             text("now", 322, 104, 880, 42, 28),
             bar("now_track", 322, 158, BAR, 6, theme.PROGRESS_TRACK, 3), bar("now_bar", 322, 158, BAR, 6, theme.ACCENT_PRIMARY, 4),
             text("next", 322, 174, 880, 38, 24, theme.MUTED_TEXT),
             cinema.picture("ring", 1318, 54, 150, 150, 2),
             text("ring_part", 1318, 96, 150, 66, 36, align="center", bold=True),
             text("title1", 1498, 44, 340, 82, 64, bold=True),
             text("title2", 1500, 124, 340, 38, 25, bold=True),
             text("ring_name", 1500, 164, 340, 36, 23, theme.MUTED_TEXT),
             cinema.picture("card_on", CARD_X, CARD_Y, CARD_W, CARD_H, 2),
             cinema.picture("pointer", CARD_X + 184, BOX_Y - 20, 48, 20, 1),
             cinema.picture("details", 90, BOX_Y, 1740, 208, 1)]
    for i in range(len(BUTTONS)):
        x = CARD_X + i * CARD_STEP
        parts += [cinema.picture("card%d" % i, x, CARD_Y, CARD_W, CARD_H, 1),
                  cinema.picture("alert%d" % i, x + CARD_W - 74, CARD_Y + 26, 48, 48, 3),
                  text("card_name%d" % i, x + 32, CARD_Y + 288, 356, 54, 35, bold=True),
                  text("card_line%d" % i, x + 32, CARD_Y + 344, 356, 40, 24, theme.MUTED_TEXT)]
    parts += [text("title", 126, BOX_Y + 24, STATE + 30, 54, 34, bold=True),
              text("subtitle", 126, BOX_Y + 78, STATE + 30, 68, 24, theme.MUTED_TEXT, valign="top"),
              cinema.state_bar_skin("state", 126, BOX_Y + 162, STATE, 10),
              bar("busy_track", 126, BOX_Y + 162, STATE, 10, theme.PROGRESS_TRACK, 3), bar("busy_bar", 126, BOX_Y + 162, STATE, 10, theme.ACCENT_PRIMARY, 4),
              bar("busy_light", 126, BOX_Y + 162, 70, 10, theme.WHITE, 5)]
    for i in range(FACTS):
        parts += [text("fact%d" % i, FACT_X + i * FACT_STEP, BOX_Y + 46, FACT_STEP - 8, 58, 40, bold=True),
                  text("fact_name%d" % i, FACT_X + i * FACT_STEP, BOX_Y + 106, FACT_STEP - 12, 60, 22, theme.MUTED_TEXT, valign="top")]
    parts += [text("footer", 90, 976, 1300, 44, 23, theme.DIM_TEXT),
              text("version", 1430, 976, 400, 44, 21, theme.DIM_TEXT, align="right"), "</screen>"]
    return "".join(parts)


class EPGManagerMainScreen(Screen):
    skin = _home_skin()

    _REFRESH_MS = 1500

    def __init__(self, session, manager, config):
        Screen.__init__(self, session)
        self.skinName = ["EPGManagerHomeGlass"]
        self.session = session
        self._language = i18n.start()
        self.manager = manager
        self.config = config
        try:
            ui_activity.begin()
        except Exception:
            pass
        for name in ("scrim", "picon", "ring", "card_on", "pointer", "details"):
            self[name] = Pixmap()
        self["version"] = Label("EPG Manager   " + T("Version %s") % __version__.split("-")[-1])
        for name in ("picon_text", "channel", "now", "now_track", "now_bar", "next", "ring_part", "ring_name", "title1", "title2", "title", "subtitle",
                     "state_all", "state_good", "state_check", "footer", "busy_track", "busy_bar", "busy_light"):
            self[name] = Label("")
        for i in range(FACTS):
            self["fact%d" % i], self["fact_name%d" % i] = Label(""), Label("")
        for i, name in enumerate(BUTTONS):
            self["card%d" % i], self["alert%d" % i] = Pixmap(), Pixmap()
            self["card_name%d" % i], self["card_line%d" % i] = Label(T(name)), Label("")
        self._index = 0
        self["actions"] = ActionMap(["OkCancelActions", "NumberActions", "ColorActions", "MenuActions",
                                     "DirectionActions", "InfoActions"], {
            "cancel": self.close, "red": self.close, "ok": self._ok,
            "left": lambda: self._move(-1), "right": lambda: self._move(1),
            "up": lambda: self._move(-1), "down": lambda: self._move(1),
            "green": self.open_channel_mapping, "yellow": self.run_cycle, "blue": self.open_settings,
            "1": lambda: self._activate(0), "2": lambda: self._activate(1), "3": lambda: self._activate(2),
            "4": lambda: self._activate(3),
            "menu": self.open_settings, "info": self.open_settings,
        }, -1)
        self._live, self._data, self._view, self._said, self._art = {}, {}, None, {}, {}
        self._ring, self._ring_step, self._over, self._from, self._channel, self._measured = (0, ""), None, 0.0, CARD_X, None, 0
        self._opening, self._counting = cinema.Motion(self, self._paint_opening), cinema.Motion(self, self._paint_view)
        self._sliding, self._light = cinema.Motion(self, self._paint_slide), cinema.Motion(self, self._paint_light)
        self._worker, self._logo = None, None
        self._dashboard_visible = True
        self._refresh_token = None
        self._ready = False
        self.onLayoutFinish.append(self._load_art)
        self.onHide.append(self._suspend_dashboard)
        self.onShow.append(self._resume_dashboard)
        self._refresh_timer = eTimer()
        cb = self._refresh_timer.callback if hasattr(self._refresh_timer, "callback") else self._refresh_timer.timeout.get()
        cb.append(self._refresh)
        self._refresh_timer.start(self._REFRESH_MS, False)
        self.onClose.append(self._cleanup)
        github_direct_sync.sync_async(force=False, min_age=45)
        try:
            smart_mapping_warm_cache.ensure_async(); smart_catalog_boot.ensure_async()
        except Exception:
            pass

    def _load_art(self):
        cinema.load(self, "scrim", "scrim")
        for name in ("card_on", "pointer", "details"):
            cinema.load(self, name, name)
        for i in range(len(BUTTONS)):
            cinema.load(self, "card%d" % i, "card%d" % i)
            cinema.load(self, "alert%d" % i, "alert", self._art)
            self["alert%d" % i].hide()
        for name in ("picon", "now_bar", "now_track", "busy_track", "busy_bar", "busy_light", "state_all", "state_good", "state_check"):
            self[name].hide()
        self._ready = True
        self._paint_slide(1.0)
        self._refresh()
        self._opening.start(0.9)

    # ----------------------------------------------------------- refresh
    def _suspend_dashboard(self):
        self._dashboard_visible = False
        self._refresh_timer.stop()

    def _new_language(self):
        """Write the fixed texts again after a change in Settings."""
        self._language = i18n.start()
        self["version"].setText("EPG Manager   " + T("Version %s") % __version__.split("-")[-1])
        for i, name in enumerate(BUTTONS):
            self["card_name%d" % i].setText(T(name))

    def _resume_dashboard(self):
        if self._ready and i18n.start() != self._language:
            self._new_language()
        self._dashboard_visible = True
        self._refresh_token = None
        if hasattr(self, "_refresh_timer"):
            self._refresh_timer.start(self._REFRESH_MS, False)
            self._refresh()

    @staticmethod
    def _stamp(path):
        try:
            st = os.stat(path)
            return (getattr(st, "st_mtime_ns", st.st_mtime), st.st_size)
        except OSError:
            return None

    def _refresh(self):
        if not self._dashboard_visible or not self._ready:
            return
        live = (self.manager.get_cycle_status() if self.manager else {}) or {}
        self._live = live
        if live.get("running") and not self._light.busy():
            self._light.start(1.4)
        self._take_results()
        token = (tuple(self._stamp(path) for path in (
            github_direct_sync.CACHE_PATH, activity_store.PATH, auto_fix.STATE_PATH, auto_fix.OFF_PATH, home_results.PATH)),
            int(time.time() // 60), repr(live), channel_info.playing(self.session)[0])
        if token == self._refresh_token:
            return
        try:
            self._refresh_full(live)
        except Exception:
            log.exception("Home screen refresh failed")
        self._refresh_token = token

    # ----------------------------------------------------- pure helpers
    @staticmethod
    def _ring_words(live, on, off):
        """(percent, words under the ring)."""
        if live.get("running"):
            return max(0, min(100, int(live.get("percent") or 0))), T("Updating")
        if not on + off:
            return 0, T("No data yet")
        return 100 * on // (on + off), T("of IDs have a guide")

    @staticmethod
    def _minutes(seconds):
        seconds = int(seconds or 0)
        return T("%d min") % max(1, int(round(seconds / 60.0))) if seconds else ""

    @staticmethod
    def _updated(made, now):
        """When the last update ran, in calendar days."""
        noon = lambda t: time.mktime(time.localtime(t)[:3] + (12, 0, 0, 0, 0, -1))
        days = int(round((noon(now) - noon(made)) / 86400.0))
        if days <= 0:
            return T("Updated %s") % time.strftime("%H:%M", time.localtime(made))
        return T("Updated yesterday") if days == 1 else T("%d days ago") % days

    @staticmethod
    def _next_update(enabled, hh, mm, now):
        """Local clock time of the next daily update (stored in UTC)."""
        if not enabled:
            return ""
        try:
            slot = int(now) - int(now) % 86400 + int(hh) * 3600 + int(mm) * 60
            if slot <= now:
                slot += 86400
            return time.strftime("%H:%M", time.localtime(slot))
        except (TypeError, ValueError, OverflowError, OSError):
            return ""

    @staticmethod
    def _headline(running, imp, cycle_failed, channels, now):
        """The big title: (line 1, line 2, colour kind)."""
        if running:
            return T("Updating"), T("your guide"), "good"
        if cycle_failed or (imp and not imp.get("ok", True)):
            return T("The update"), T("did not finish"), "bad"
        if not imp:
            return T("Press OK to"), T("load your guide"), "good"
        try:
            days = int((float(now) - float(imp.get("timestamp") or 0)) // 86400)
        except (TypeError, ValueError):
            days = 0
        if days >= 2:
            return T("Your guide is"), T("%d days old") % days, "old"
        return num(channels), T("channels with a guide"), "good"

    @staticmethod
    def _status(late, offline, repair_on, next_update):
        """One sentence on the sources, one on the next update."""
        names = lambda rows: ", ".join(rows[:3]) + (" +%d" % (len(rows) - 3) if len(rows) > 3 else "")
        parts = ([T("Offline: %s.") % names(offline)] if offline else []) + ([T("Late: %s.") % names(late)] if late else [])
        if not repair_on:
            parts.append(T("Automatic repair is off."))
        if not parts:
            parts.append(T("Everything is up to date."))
        parts.append(T("Next update at %s.") % next_update if next_update else T("Daily updates are off, see Settings."))
        return "  ".join(parts)

    # ----------------------------------------------------------- painting
    def _refresh_full(self, live):
        """Read everything the buttons show; the painting only uses it."""
        activity = activity_store.load()
        imp, cycle, now = activity.get("last_import") or {}, activity.get("cycle") or {}, time.time()
        running = bool(live.get("running"))
        try:
            enabled = self.config.get_native_import_schedule_enabled()
            hh, mm = self.config.get_native_import_time()
            days = int(self.config.get_epg_days())
        except Exception:
            enabled, hh, mm, days = False, 0, 0, 0
        rows = (github_direct_sync.load() or {}).get("sources") or {}
        late, offline, on, total = self._sources(rows)
        self._data = {
            "head": self._headline(running, imp, cycle.get("ok") is False, int(imp.get("written_services") or 0), now),
            "channels": int(imp.get("written_services") or 0), "running": running, "imp": imp, "took": self._minutes(cycle.get("elapsed")),
            "updated": self._updated(float(imp["timestamp"]), now) if imp.get("timestamp") else "",
            "next": self._next_update(enabled, hh, mm, now), "days": days, "late": late, "offline": offline, "on": on, "total": total,
            "progress": i18n.progress(live) if running else "", "ids": source_board.counts(rows), "repair": auto_fix.enabled(),
            "fixed": int(auto_fix.load_state().get("fixed_total") or 0), "found": home_results.load()}
        part, words = self._ring_words(live, *self._data["ids"])
        self._ring = (part, words if running or not part else "%d%% %s" % (part, words))
        self._say("footer", T("Keys 1 to 4 open the buttons"))
        self._read_channel(now)
        self._paint_cards()
        self._view = self._panel(self._index)
        if not self._opening.busy() and not self._counting.busy():
            self._paint_opening(1.0)

    @staticmethod
    def _card_lines(d):
        """[(the line under the name, the card needs the user)]."""
        kind, found = d["head"][2], d["found"]
        checks = int(found.get("check") or 0)
        return [
            ("%s   %d%%" % (T("Updating"), d["percent"]) if d["running"] else " ".join(d["head"][:2]) if kind != "good" or not d["imp"] else d["updated"],
             kind != "good"),
            ("%s %s" % (num(checks), T("to check")) if checks else T("Find a channel, change its guide") if not found else
             "%s %s" % (num(int(found.get("without") or 0)), T("without a guide")), False),
            (T("%d of %d on") % (d["on"], d["total"]) if d["total"] else "", bool(d["late"] or d["offline"])),
            ((T("Next update at %s.") % d["next"]).rstrip(".") if d["next"] else T("Update every day") + ": " + T("Off"), not d["next"] or not d["repair"])]

    def _paint_cards(self):
        for i, (line, alert) in enumerate(self._card_lines(dict(self._data, percent=self._ring[0]))):
            self._say("card_line%d" % i, line)
            (self["alert%d" % i].show if alert else self["alert%d" % i].hide)()

    def _panel(self, index):
        """(title, sentence, [(value, name)], (good, to check, without) or None, kind) for this card."""
        d = self._data
        if index == UPDATE:
            first, second, kind = d["head"]
            facts = [(int(d["imp"].get("imported_events") or 0), T("programmes")), (d["updated"].replace(T("Updated %s") % "", ""), T("last update")),
                     (d["took"], T("length of the update")), (d["days"], T("days of guide"))]
            if d["running"]:
                return first + " " + second, d["progress"], facts, None, kind
            if kind != "good" or not d["imp"]:
                return first + " " + second, T("See Settings, Check the receiver") if kind == "bad" else "", facts, None, kind
            title, _space, words = self._status(d["late"], d["offline"], d["repair"], d["next"]).partition("  ")
            return title, words, facts, None, kind
        if index == CHANNELS:
            found = d["found"]
            if not found:
                return T("My channels"), T("The plugin counts your channels…"), [], None, "good"
            right, check, without = [int(found.get(k) or 0) for k in ("right", "check", "without")]
            return (num(right) + " " + T("satellite channels with the right guide"), T("Find a channel, change its guide"), [
                (check, T("to check")), (without, T("without a guide")),
                (found.get("internet", ""), T("found on the internet")), (d["fixed"], T("repaired by itself"))], (right, check, without), "good")
        if index == SOURCES:
            return (num(int(d["imp"].get("sources") or 0)) + " " + T("guide sources used"),
                    self._status(d["late"], d["offline"], True, d["next"]) if d["late"] or d["offline"] else T("All your sources work."), [
                (d["ids"][0], T("IDs with a guide")), (d["ids"][1], T("IDs without a guide")),
                (len(d["late"]), T("late")), (len(d["offline"]), T("offline"))], (d["ids"][0], 0, d["ids"][1]), "good")
        return (T("Settings"), T("Language, daily update, repair"), [
            (i18n.NAMES.get(i18n.current(), "English"), T("Language")), (d["next"] or T("Off"), T("Update every day")),
            (T("On") if d["repair"] else T("Off"), T("Repair by itself")), (__version__.split("-")[-1], T("version"))], None, "good")

    # ------------------------------------------------- counted in the background
    def _take_results(self):
        """The channels are counted again after a change, never during an update."""
        if self._worker is None:
            from ..core.mapping_store import MappingStore
            self._worker = Worker()
            self._worker.submit("logos", lambda: source_logo.learn(MappingStore().all_readonly()) and picon_names.load(), 1)
        done = self._worker.take("measure", "logos", "logo")
        if done:
            self._refresh_token = None
        if "logos" in done or "logo" in done:
            self._channel = None             # its logo can be another one now
        if self._live.get("running") or time.time() - self._measured < 600:
            return
        from ..core.mapping_store import DEFAULT_PATH
        stamp = self._stamp(DEFAULT_PATH)
        if home_results.due(home_results.load(), stamp[0] / 1e9 if stamp else 0):
            self._measured = time.time()
            self._worker.submit("measure", self._measure)

    def _measure(self):
        """Worker thread."""
        from .satellites import measure
        from ..core.simple_mapping_engine import MappingEngine
        web_search.request()
        engine = MappingEngine(self.config)
        engine.load()
        engine.refine_owners()
        for _i in range(40):
            if web_search.state() != "busy":
                break
            time.sleep(0.5)
        return measure(engine, internet=True)

    # ------------------------------------------------- the channel behind
    def _read_channel(self, now):
        ref, name = channel_info.playing(self.session)
        here, after = channel_info.split(channel_info.programmes(ref, now), now) if ref else (None, None)
        self._say("channel", name)
        self._say("now", here[2] if here else T("This channel shows no programme now") if ref else "")
        self._say("next", "   ".join((guide_now.span(here[0], here[1]), guide_now.length(here[0], here[1]),
                                      T("At %s: %s") % (guide_now.clock(after[0]), after[2]) if after else "")) if here else "")
        self._over = channel_info.part(here, now)
        for bar in ("now_bar", "now_track"):
            (self[bar].show if here else self[bar].hide)()
        if ref != self._channel:
            self._channel = ref
            path = source_logo.picon(ref, name) if ref else ""
            shown = bool(path) and cinema.load_file(self, "picon", path)
            (self["picon"].show if shown else self["picon"].hide)()
            self["picon_text"].setText("" if shown else source_details.initials(name))
            if ref and self._worker and self._logo != (ref, path):
                self._logo = (ref, path)     # once: does this picture show this channel?
                self._worker.submit("logo", lambda: source_logo.checked(ref, name), 2)

    @staticmethod
    def _sources(rows):
        """(names of the late sources, names of the offline ones, sources on, all the sources)."""
        try:
            from ..core import source_catalog
            from ..core.source_preferences import SourcePreferences
            used = set(SourcePreferences().selected_catalogue_ids())
            everything = source_catalog.all_sources()
            chosen = [x for x in everything if x.get("id") in used]
        except Exception:
            log.exception("Source names could not be read")
            return [], [], 0, 0
        late, offline = [], []
        for item in chosen:
            row = rows.get(item["id"])
            if row is None:
                continue
            if not row.get("ok"):
                offline.append(source_board.label_of(item))
            elif row.get("stale"):
                late.append(source_board.label_of(item))
        return late, offline, len(chosen), len(everything)

    # ----------------------------------------------------------- painting
    def _say(self, name, text):
        if self._said.get(name) != text:
            self._said[name] = text
            self[name].setText(text)

    def _paint_opening(self, t):
        """The ring fills, the bar grows and the numbers count up."""
        part, words = self._ring
        step, _percent = source_board.dial(int(part * t), 100, cinema.DIAL_STEPS)
        if step != self._ring_step:
            self._ring_step = step
            cinema.load(self, "ring", "dial%d" % step, self._art)
        self._say("ring_part", "%d%%" % int(part * t))
        self._say("ring_name", words)
        if self._data:
            total = self._data["channels"]
            self._say("title1", num(int(total * t)) if total else "")
            self._say("title2", T("channels with a guide") if total else "")
        cinema.width(self, "now_bar", BAR * self._over * t, 6)
        self._paint_view(t)

    def _paint_view(self, t):
        if not self._view:
            self._say("title", T("Loading"))
            return
        title, words, facts, state, kind = self._view
        value = lambda x: num(int(x * t)) if isinstance(x, int) else str(x)
        if self._said.get("kind") != (kind, self._index):
            self._said["kind"] = (kind, self._index)
            cinema.color(self, "title", {"good": theme.WHITE, "old": theme.STATUS_ORANGE, "bad": theme.STATUS_RED}[kind])
            for i in range(FACTS):
                cinema.color(self, "fact%d" % i, TINTS[self._index])
        self._say("title", title)
        self._say("subtitle", words)
        shown = bool(state and sum(state))
        busy = self._index == UPDATE and bool(self._data.get("running"))
        for name in ("busy_track", "busy_bar", "busy_light"):
            (self[name].show if busy else self[name].hide)()
        if busy:
            cinema.width(self, "busy_bar", STATE * self._ring[0] / 100.0, 10)
            cinema.width(self, "busy_light", self._light_size(), 10)
        lower = 0 if shown or busy else 26        # no bar: the words move to the middle
        cinema.place(self, "title", 126, BOX_Y + 24 + lower)
        cinema.place(self, "subtitle", 126, BOX_Y + 78 + lower)
        for name in ("state_all", "state_good", "state_check"):
            (self[name].show if shown else self[name].hide)()
        if shown:
            cinema.state_bar(self, "state", 126, BOX_Y + 162, STATE, 10, state, t)
        for i in range(FACTS):
            fact, name = facts[i] if i < len(facts) else ("", "")
            self._say("fact%d" % i, value(fact))
            self._say("fact_name%d" % i, name if fact != "" else "")

    def _paint_slide(self, t):
        to = CARD_X + self._index * CARD_STEP
        self._place = self._from + (to - self._from) * t
        cinema.place(self, "card_on", self._place, CARD_Y)
        cinema.place(self, "pointer", self._place + 184, BOX_Y - 20)

    def _light_size(self):
        return min(70, STATE * self._ring[0] / 300.0)

    def _paint_light(self, t):
        """A light runs along the bar while the guide is updated."""
        cinema.place(self, "busy_light", 126 + (STATE * self._ring[0] / 100.0 - self._light_size()) * t, BOX_Y + 162)

    # --------------------------------------------------------- navigation
    def _move(self, step):
        self._focus((self._index + step) % len(BUTTONS))

    def _focus(self, index):
        if index == self._index:
            return
        self._from = getattr(self, "_place", CARD_X + self._index * CARD_STEP)
        self._index = index
        self._sliding.start(0.18)
        self._opening.finish()
        if self._data:
            view = self._panel(index)
            if view != self._view:
                self._view = view
                self._counting.start(0.35)

    def _ok(self):
        self._activate(self._index)

    def _activate(self, index):
        self._focus(index)
        try:
            (self.run_cycle, self.open_channel_mapping, self.open_sources, self.open_settings)[index]()
        except Exception:
            log.exception("Home action %s failed", BUTTONS[index])

    # ------------------------------------------------------------ actions
    def run_cycle(self):
        """Analyse, repair and import in one go."""
        if not self.manager.run_fast_import_async(on_complete=self._cycle_done):
            self.session.open(MessageBox, T("An update is already running."), MessageBox.TYPE_INFO, timeout=3)
            return
        self._refresh_token = None
        self._refresh()

    def _cycle_done(self, result):
        if (result or {}).get("ok"):
            from ..core.scheduler import post_import_check_async
            post_import_check_async(self.config)

    def open_settings(self):
        from .settings import EPGManagerSettingsScreen
        self.session.open(EPGManagerSettingsScreen, self.config, self.manager)

    def open_sources(self):
        from .sources import GuideSourcesScreen
        self.session.open(GuideSourcesScreen, self.manager, self.config)

    def open_channel_mapping(self):
        from .satellites import SatellitesScreen
        self.session.open(SatellitesScreen, self.config, self.manager)

    def _cleanup(self):
        if self._worker:
            self._worker.close()
        web_search.forget()
        try:
            ui_activity.end()
        except Exception:
            pass
        # rc93: drop the receiver registries kept in RAM while EPG Manager was open.
        try:
            from ..core import channel_registry
            channel_registry.release_memory()
        except Exception:
            pass
        try:
            self._refresh_timer.stop()
        except Exception:
            pass


for _screen in (EPGManagerMainScreen,):
    try:
        _screen.skin = adapt_skin(_screen.skin)
    except Exception:
        pass
