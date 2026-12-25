# -*- coding: utf-8 -*-
"""EPGManager home screen (rc112): the live channel is the background.

A shade under the texts, the channel you watch at the top, one big result and
its details for the button with the focus. The numbers count up, the ring
fills and the white button slides: small widgets only, for a Zero 4K.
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

BUTTONS = ("Update now", "My channels", "Channels to choose", "Guide sources", "Settings")
UPDATE, CHANNELS, CHOOSE, SOURCES, SETTINGS = range(5)       # CHOOSE shows a number in place of a drawing
TILE_X, TILE_Y, TILE_W, TILE_H, TILE_STEP = 90, 736, 328, 170, 353
FACTS, FACT_STEP = 4, 441
BAR = 520                    # width of the programme bar
SHADE = "#0B0D12"            # the shade under the texts, to smooth the letters


def _home_skin():
    bar = lambda name, x, y, w, h, tint, z: '<widget name="%s" position="%d,%d" size="%d,%d" backgroundColor="%s" zPosition="%d" />\n' % (
        name, x, y, w, h, tint, z)
    text = lambda *a, **k: cinema.text(*a, **dict({"back": SHADE}, **k))
    parts = ['<screen name="EPGManagerHomeGlass" position="0,0" size="1920,1080" title="EPG Manager" '
             'backgroundColor="#FF000000" flags="wfNoBorder">\n',
             cinema.picture("scrim", 0, 0, 1920, 1080, 0),
             cinema.picture("picon", 90, 52, 176, 106, 2),
             text("picon_text", 90, 52, 176, 106, 52, theme.MUTED_TEXT, align="center", bold=True),
             text("channel", 296, 44, 900, 54, 40, bold=True),
             text("now", 296, 98, 860, 40, 26),
             bar("now_track", 296, 146, BAR, 6, theme.PROGRESS_TRACK, 3), bar("now_bar", 296, 146, BAR, 6, theme.ACCENT_PRIMARY, 4),
             text("next", 296, 158, 860, 36, 23, theme.MUTED_TEXT),
             cinema.picture("ring", 90, 282, 196, 196, 2),
             text("ring_part", 98, 346, 180, 68, 44, align="center", bold=True),
             text("ring_name", 60, 488, 256, 32, 21, theme.MUTED_TEXT, align="center"),
             text("title1", 330, 252, 1100, 146, 120, bold=True),
             text("title2", 334, 392, 1100, 60, 44, bold=True),
             text("subtitle", 334, 456, 1300, 44, 26, theme.MUTED_TEXT)]
    for i in range(FACTS):
        parts += [text("fact%d" % i, 94 + i * FACT_STEP, 580, 420, 56, 40, bold=True),
                  text("fact_name%d" % i, 94 + i * FACT_STEP, 636, 420, 36, 23, theme.MUTED_TEXT)]
    parts += [cinema.picture("tile_on", TILE_X, TILE_Y, TILE_W, TILE_H, 2)]
    for i in range(len(BUTTONS)):
        x = TILE_X + i * TILE_STEP
        parts += [cinema.picture("tile%d" % i, x, TILE_Y, TILE_W, TILE_H, 1),
                  text("tile_name%d" % i, x + 26, TILE_Y + 100, 296, 50, 28, bold=True)]
        parts += [text("tile_number", x + 26, TILE_Y + 18, 280, 72, 60, bold=True)] if i == CHOOSE else [
            cinema.picture("icon%d" % i, x + 26, TILE_Y + 26, 60, 60, 3)]
    parts += [text("footer", 90, 940, 1300, 44, 23, theme.DIM_TEXT),
              text("version", 1430, 940, 400, 44, 21, theme.DIM_TEXT, align="right"),
              bar("busy_track", 90, 1010, 1740, 6, theme.PROGRESS_TRACK, 1), bar("busy_bar", 90, 1010, 1740, 6, theme.ACCENT_PRIMARY, 2),
              bar("busy_light", 90, 1010, 90, 6, theme.WHITE, 3), "</screen>"]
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
        for name in ("scrim", "picon", "ring", "tile_on"):
            self[name] = Pixmap()
        self["version"] = Label("EPG Manager   " + T("Version %s") % __version__.split("-")[-1])
        for name in ("picon_text", "channel", "now", "now_track", "now_bar", "next", "ring_part", "ring_name", "title1", "title2", "subtitle",
                     "footer", "busy_track", "busy_bar", "busy_light", "tile_number"):
            self[name] = Label("")
        for i in range(FACTS):
            self["fact%d" % i], self["fact_name%d" % i] = Label(""), Label("")
        for i, name in enumerate(BUTTONS):
            self["tile%d" % i], self["tile_name%d" % i] = Pixmap(), Label(T(name))
            if i != CHOOSE:
                self["icon%d" % i] = Pixmap()
        self._index = 0
        self["actions"] = ActionMap(["OkCancelActions", "NumberActions", "ColorActions", "MenuActions",
                                     "DirectionActions", "InfoActions"], {
            "cancel": self.close, "red": self.close, "ok": self._ok,
            "left": lambda: self._move(-1), "right": lambda: self._move(1),
            "up": lambda: self._move(-1), "down": lambda: self._move(1),
            "green": self.open_channel_mapping, "yellow": self.run_cycle, "blue": self.open_settings,
            "1": lambda: self._activate(0), "2": lambda: self._activate(1), "3": lambda: self._activate(2),
            "4": lambda: self._activate(3), "5": lambda: self._activate(4),
            "menu": self.open_settings, "info": self.open_settings,
        }, -1)
        self._live, self._data, self._view, self._said, self._art = {}, {}, None, {}, {}
        self._ring, self._ring_step, self._over, self._from, self._channel, self._measured = (0, ""), None, 0.0, TILE_X, None, 0
        self._opening, self._counting = cinema.Motion(self, self._paint_opening), cinema.Motion(self, self._paint_view)
        self._sliding, self._light = cinema.Motion(self, self._paint_slide), cinema.Motion(self, self._paint_light)
        self._worker = None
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
        cinema.load(self, "tile_on", "tile_on")
        for i in range(len(BUTTONS)):
            cinema.load(self, "tile%d" % i, "tile", self._art)
        for name in ("picon", "now_bar", "now_track", "busy_track", "busy_bar", "busy_light"):
            self[name].hide()
        self._ready = True
        self._paint_buttons()
        cinema.place(self, "tile_on", TILE_X, TILE_Y)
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
            self["tile_name%d" % i].setText(T(name))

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
            github_direct_sync.CACHE_PATH, activity_store.PATH, auto_fix.STATE_PATH, auto_fix.CHOOSE_PATH, auto_fix.OFF_PATH, home_results.PATH)),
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
        late, offline = self._source_problems(rows)
        questions = auto_fix.questions()
        self._data = {
            "head": self._headline(running, imp, cycle.get("ok") is False, int(imp.get("written_services") or 0), now),
            "channels": int(imp.get("written_services") or 0), "running": running, "imp": imp, "took": self._minutes(cycle.get("elapsed")),
            "updated": self._updated(float(imp["timestamp"]), now) if imp.get("timestamp") else "",
            "next": self._next_update(enabled, hh, mm, now), "days": days, "late": late, "offline": offline,
            "progress": i18n.progress(live) if running else "", "ids": source_board.counts(rows), "repair": auto_fix.enabled(),
            "fixed": int(auto_fix.load_state().get("fixed_total") or 0), "waiting": len(questions),
            "names": [str(q.get("name") or "") for q in questions[:4]], "found": home_results.load()}
        self._ring = self._ring_words(live, *self._data["ids"])
        self._say("tile_number", num(self._data["waiting"]))
        self._say("footer", T("Keys 1 to 5 open the buttons"))
        self._read_channel(now)
        self._view = self._panel(self._index)
        for name in ("busy_track", "busy_bar", "busy_light"):
            (self[name].show if running else self[name].hide)()
        if running:
            cinema.width(self, "busy_bar", 17.4 * self._ring[0], 6)
        if not self._opening.busy() and not self._counting.busy():
            self._paint_opening(1.0)

    def _panel(self, index):
        """(big, title, sentence, [(value, name)], kind) for this button."""
        d = self._data
        if index == UPDATE or d["running"]:
            first, second, kind = d["head"]
            words = d["progress"] if d["running"] else T("See Settings, Check the receiver") if kind == "bad" else \
                self._status(d["late"], d["offline"], d["repair"], d["next"])
            return (d["channels"] if first == num(d["channels"]) else first, second, words, [
                (int(d["imp"].get("imported_events") or 0), T("programmes")), (d["updated"].replace(T("Updated %s") % "", ""), T("last update")),
                (d["took"], T("length of the update")), (d["days"], T("days of guide"))], kind)
        if index == CHANNELS:
            found = d["found"]
            if not found:
                return T("My channels"), T("The plugin counts your channels…"), T("Find a channel, change its guide"), [], "good"
            return (int(found.get("right") or 0), T("satellite channels with the right guide"), T("Find a channel, change its guide"), [
                (int(found.get("check") or 0), T("to check")), (int(found.get("without") or 0), T("without a guide")),
                (found.get("internet", ""), T("found on the internet")), (d["fixed"], T("repaired by itself"))], "good")
        if index == CHOOSE:
            return (d["waiting"], T("channels to choose") if d["waiting"] else T("Nothing to choose"),
                    T("You say which guide is right"), [(name if len(name) < 19 else name[:17].strip() + "…", "") for name in d["names"]], "good")
        if index == SOURCES:
            return (int(d["imp"].get("sources") or 0), T("guide sources used"),
                    self._status(d["late"], d["offline"], True, d["next"]) if d["late"] or d["offline"] else T("All your sources work."), [
                (d["ids"][0], T("IDs with a guide")), (d["ids"][1], T("IDs without a guide")),
                (len(d["late"]), T("late")), (len(d["offline"]), T("offline"))], "good")
        return (T("Settings"), T("Language, daily update, repair"), "", [
            (i18n.NAMES.get(i18n.current(), "English"), T("Language")), (d["next"] or T("Off"), T("Update every day")),
            (T("On") if d["repair"] else T("Off"), T("Repair by itself")), (__version__.split("-")[-1], T("version"))], "good")

    # ------------------------------------------------- counted in the background
    def _take_results(self):
        """The channels are counted again after a change, never during an update."""
        if self._worker is None:
            from ..core.mapping_store import MappingStore
            self._worker = Worker()
            self._worker.submit("logos", lambda: source_logo.learn(MappingStore().all_readonly()) and picon_names.load(), 1)
        done = self._worker.take("measure", "logos")
        if done:
            self._refresh_token = None
        if "logos" in done:
            self._channel = None             # its logo can be known now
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
        self._say("next", "%s   %s" % (T("until %s") % guide_now.clock(here[1]), after[2] if after else "") if here else "")
        self._over = channel_info.part(here, now)
        for bar in ("now_bar", "now_track"):
            (self[bar].show if here else self[bar].hide)()
        if ref != self._channel:
            self._channel = ref
            path = source_logo.picon(ref, name) if ref else ""
            shown = bool(path) and cinema.load_file(self, "picon", path)
            (self["picon"].show if shown else self["picon"].hide)()
            self["picon_text"].setText("" if shown else source_details.initials(name))

    @staticmethod
    def _source_problems(rows):
        """(names of the late sources, names of the offline ones) in use."""
        try:
            from ..core import source_catalog
            from ..core.source_preferences import SourcePreferences
            used = set(SourcePreferences().selected_catalogue_ids())
            items = [x for x in source_catalog.all_sources() if x.get("id") in used and x.get("id") in rows]
        except Exception:
            log.exception("Source names could not be read")
            return [], []
        late, offline = [], []
        for item in items:
            row = rows[item["id"]]
            if not row.get("ok"):
                offline.append(source_board.label_of(item))
            elif row.get("stale"):
                late.append(source_board.label_of(item))
        return late, offline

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
        cinema.width(self, "now_bar", BAR * self._over * t, 6)
        self._paint_view(t)

    def _paint_view(self, t):
        if not self._view:
            self._say("title1", T("Loading"))
            return
        big, title, words, facts, kind = self._view
        value = lambda x: num(int(x * t)) if isinstance(x, int) else str(x)
        if self._said.get("kind") != kind:
            self._said["kind"] = kind
            for name in ("title1", "title2"):
                cinema.color(self, name, {"good": theme.WHITE, "old": theme.STATUS_ORANGE, "bad": theme.STATUS_RED}[kind])
        self._say("title1", value(big))
        self._say("title2", title)
        self._say("subtitle", words)
        for i in range(FACTS):
            fact, name = facts[i] if i < len(facts) else ("", "")
            self._say("fact%d" % i, value(fact))
            self._say("fact_name%d" % i, name if fact != "" else "")

    def _paint_buttons(self):
        for i in range(len(BUTTONS)):
            on = i == self._index
            cinema.color(self, "tile_name%d" % i, cinema.DARK_TEXT if on else theme.WHITE, theme.WHITE if on else theme.CARD)
            if i == CHOOSE:
                cinema.color(self, "tile_number", cinema.DARK_TEXT if on else theme.WHITE, theme.WHITE if on else theme.CARD)
            else:
                cinema.load(self, "icon%d" % i, "icon%d%s" % (i + 1, "_on" if on else ""), self._art)

    def _paint_slide(self, t):
        to = TILE_X + self._index * TILE_STEP
        self._place = self._from + (to - self._from) * t
        cinema.place(self, "tile_on", self._place, TILE_Y)

    def _paint_light(self, t):
        """A light runs along the bar while the guide is updated."""
        cinema.place(self, "busy_light", 90 + max(0, 17.4 * self._ring[0] - 90) * t, 1010)

    # --------------------------------------------------------- navigation
    def _move(self, step):
        self._focus((self._index + step) % len(BUTTONS))

    def _focus(self, index):
        if index == self._index:
            return
        self._from = getattr(self, "_place", TILE_X + self._index * TILE_STEP)
        self._index = index
        self._paint_buttons()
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
            (self.run_cycle, self.open_channel_mapping, self.open_choose, self.open_sources, self.open_settings)[index]()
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

    def open_choose(self):
        from .choose_list import ChooseListScreen
        self.session.open(ChooseListScreen)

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
