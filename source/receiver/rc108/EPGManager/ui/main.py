# -*- coding: utf-8 -*-
"""EPGManager home screen (rc107 "Aurora").

One big fact, three smaller ones and five big buttons. The sources and their
IDs are in Guide sources. Native Enigma2 widgets and small pictures only, so it stays fast on a Zero 4K.
"""
from __future__ import print_function

import time
import os

from enigma import eTimer, eSize
from Screens.Screen import Screen
from Screens.MessageBox import MessageBox
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap

from . import cinema, theme
from .compat import adapt_skin, scale_x, scale_y
from ..core import ui_activity, activity_store, auto_fix, smart_mapping_warm_cache, smart_catalog_boot
from ..core import github_direct_sync, source_board
from ..core.logger import get_logger
from ..version import __version__
from ..core import i18n
from ..core.i18n import T, num

log = get_logger(__name__)

BUTTONS = ("Update now", "My channels", "Channels to choose", "Guide sources", "Settings")
CHOOSE = 2                  # this button shows a number in place of a drawing
TILE_X, TILE_Y, TILE_W, TILE_H, TILE_STEP = 90, 600, 328, 290, 353
FACTS = ("programmes", "channels repaired by itself", "guide sources used")
# Colour of each button under its texts, so the letters are smoothed correctly
# (measured on the pictures of tools/aurora_art.py).
_TILE_LOW = ("#4E378A", "#24538A", "#82295D", "#824B24", "#186F70")

ORB = "#160F2B"              # the dark centre of the sphere
ON_COLOR, OFF_COLOR = "#6CF0A8", "#FF9AA6"   # IDs with and without a guide


def _home_skin():
    parts = ['<screen name="EPGManagerHomeCinema" position="0,0" size="1920,1080" title="EPG Manager" '
             'backgroundColor="%s" flags="wfNoBorder">\n' % theme.BG,
             cinema.picture("hero", 680, 0, 1240, 620, 0),
             cinema.text("brand", 90, 46, 700, 48, 30, bold=True),
             cinema.text("title1", 90, 116, 1230, 146, 120, bold=True),
             cinema.text("title2", 94, 258, 1200, 68, 50, bold=True),
             cinema.text("subtitle", 94, 338, 1200, 44, 26, theme.MUTED_TEXT),
             cinema.text("orb_big", 1360, 158, 340, 112, 92, theme.WHITE, ORB, "center", bold=True),
             cinema.text("orb_top", 1370, 270, 320, 38, 25, theme.WHITE, ORB, "center"),
             '<widget name="orb_track" position="1410,322" size="240,8" backgroundColor="%s" zPosition="3" />\n' % OFF_COLOR,
             '<widget name="orb_bar" position="1410,322" size="240,8" backgroundColor="%s" zPosition="4" />\n' % ON_COLOR,
             cinema.text("orb_on", 1370, 342, 150, 44, 28, ON_COLOR, ORB, "right", bold=True),
             cinema.text("orb_off", 1540, 342, 150, 44, 28, OFF_COLOR, ORB, bold=True),
             cinema.picture("tile_focus", TILE_X - 8, TILE_Y - 8, TILE_W + 16, TILE_H + 16, 2)]
    for i in range(len(FACTS)):
        parts += [cinema.text("fact%d" % i, 94 + i * 390, 428, 380, 56, 38, bold=True),
                  cinema.text("fact_name%d" % i, 94 + i * 390, 484, 380, 36, 23, theme.MUTED_TEXT)]
    for i in range(len(BUTTONS)):
        x = TILE_X + i * TILE_STEP
        parts += [cinema.picture("tile%d" % i, x, TILE_Y, TILE_W, TILE_H, 1),
                  cinema.text("tile_name%d" % i, x + 26, TILE_Y + 146, 298, 44, 30, back=_TILE_LOW[i], bold=True),
                  cinema.text("tile_note%d" % i, x + 26, TILE_Y + 196, 280, 64, 22, back=_TILE_LOW[i], valign="top")]
    parts += [cinema.text("tile_number", TILE_X + CHOOSE * TILE_STEP + 26, TILE_Y + 30, 280, 88, 72, back="#241B2C", bold=True)]
    parts += [cinema.text("footer", 90, 950, 1500, 44, 24, theme.MUTED_TEXT),
              cinema.text("version", 1530, 950, 300, 44, 20, theme.DIM_TEXT, align="right"),
              '<widget name="busy_track" position="90,1024" size="1740,8" backgroundColor="%s" zPosition="1" />\n' % theme.PROGRESS_TRACK,
              '<widget name="busy_bar" position="90,1024" size="1740,8" backgroundColor="%s" zPosition="2" />\n' % theme.ACCENT_PRIMARY,
              "</screen>"]
    return "".join(parts)


class EPGManagerMainScreen(Screen):
    skin = _home_skin()

    _REFRESH_MS = 1500

    def __init__(self, session, manager, config):
        Screen.__init__(self, session)
        self.skinName = ["EPGManagerHomeCinema"]
        self.session = session
        self._language = i18n.start()
        self.manager = manager
        self.config = config
        try:
            ui_activity.begin()
        except Exception:
            pass
        for name in ("hero", "tile_focus"):
            self[name] = Pixmap()
        self["brand"] = Label("EPG Manager")
        self["version"] = Label(T("Version %s") % __version__.split("-")[-1])
        for name in ("title1", "title2", "subtitle", "footer", "busy_track", "busy_bar", "tile_number",
                     "orb_top", "orb_big", "orb_on", "orb_off", "orb_track", "orb_bar"):
            self[name] = Label("")
        self["title1"].setText(T("Loading"))
        for i in range(len(FACTS)):
            self["fact%d" % i], self["fact_name%d" % i] = Label(""), Label("")
        for i, name in enumerate(BUTTONS):
            self["tile%d" % i] = Pixmap()
            self["tile_name%d" % i], self["tile_note%d" % i] = Label(T(name)), Label("")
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
        self._orb, self._ids, self._live = None, (0, 0), {}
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
        cinema.load(self, "hero", "hero")
        cinema.load(self, "tile_focus", "tile_focus")
        for i in range(len(BUTTONS)):
            cinema.load(self, "tile%d" % i, "tile%d" % (i + 1))
        self._ready = True
        self._paint_focus()
        self._refresh()

    # ----------------------------------------------------------- refresh
    def _suspend_dashboard(self):
        self._dashboard_visible = False
        self._refresh_timer.stop()

    def _new_language(self):
        """Write the fixed texts again after a change in Settings."""
        self._language = i18n.start()
        self["version"].setText(T("Version %s") % __version__.split("-")[-1])
        for i, name in enumerate(BUTTONS):
            self["tile_name%d" % i].setText(T(name))
        self._orb = None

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
        self._paint_orb()
        token = (tuple(self._stamp(path) for path in (
            github_direct_sync.CACHE_PATH, activity_store.PATH, auto_fix.STATE_PATH, auto_fix.CHOOSE_PATH, auto_fix.OFF_PATH)),
            int(time.time() // 60), repr(live))
        if token == self._refresh_token:
            return
        try:
            self._refresh_full(live)
        except Exception:
            log.exception("Home screen refresh failed")
        self._refresh_token = token

    # --------------------------------------------------------- the sphere
    def _paint_orb(self):
        words = self._orb_words(self._live, self._ids[0], self._ids[1])
        if words == self._orb:
            return
        self._orb = words
        for name, text in zip(("orb_big", "orb_top", "orb_on", "orb_off"), words):
            self[name].setText(text)
        try:
            self["orb_bar"].instance.resize(eSize(max(1, scale_x(240 * words[4] // 100)), max(1, scale_y(8))))
        except Exception:
            pass

    # ----------------------------------------------------- pure helpers
    @staticmethod
    def _orb_words(live, on, off):
        """(big, small, IDs on, IDs off, percent) inside the sphere."""
        if live.get("running"):
            part = max(0, min(100, int(live.get("percent") or 0)))
            return "%d%%" % part, T("Updating"), "", "", part
        if not on + off:
            return "", T("No data yet"), "", "", 0
        part = 100 * on // (on + off)
        return "%d%%" % part, T("of IDs have a guide"), "%d ON" % on, "%d OFF" % off, part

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
        parts = []
        if offline:
            parts.append(T("Offline: %s.") % names(offline))
        if late:
            parts.append(T("Late: %s.") % names(late))
        if not repair_on:
            parts.append(T("Automatic repair is off."))
        if not parts:
            parts.append(T("Everything is up to date."))
        parts.append(T("Next update at %s.") % next_update if next_update else T("Daily updates are off, see Settings."))
        return "  ".join(parts)

    # ----------------------------------------------------------- painting
    def _refresh_full(self, live):
        activity = activity_store.load()
        imp = activity.get("last_import") or {}
        cycle = activity.get("cycle") or {}
        state = auto_fix.load_state()
        running = bool(live.get("running"))
        first, second, kind = self._headline(running, imp, cycle.get("ok") is False, imp.get("written_services"), time.time())
        self["title1"].setText(first)
        self["title2"].setText(second)
        tint = {"good": theme.WHITE, "old": theme.STATUS_ORANGE, "bad": theme.STATUS_RED}[kind]
        cinema.color(self, "title1", tint)
        cinema.color(self, "title2", tint)
        try:
            enabled = self.config.get_native_import_schedule_enabled()
            hh, mm = self.config.get_native_import_time()
        except Exception:
            enabled, hh, mm = False, 0, 0
        rows = (github_direct_sync.load() or {}).get("sources") or {}
        pct = max(0, min(100, int(live.get("percent") or 0)))
        if running:
            sub = "%d%%   %s" % (pct, i18n.progress(live))
        elif kind == "bad":
            sub = T("See Settings, Check the receiver")
        else:
            late, offline = self._source_problems(rows)
            sub = self._status(late, offline, auto_fix.enabled(), self._next_update(enabled, hh, mm, time.time()))
        self["subtitle"].setText(sub)
        self._ids = source_board.counts(rows)
        self._paint_orb()
        facts = (imp.get("imported_events"), state.get("fixed_total"), imp.get("sources"))
        for i, value in enumerate(facts):
            self["fact%d" % i].setText(num(value) if value else "")
            self["fact_name%d" % i].setText(T(FACTS[i]) if value else "")
        waiting = len(auto_fix.questions())
        self["tile_number"].setText(num(waiting))
        notes = ("%d%%" % pct if running else self._updated(float(imp["timestamp"]), time.time()) if imp.get("timestamp") else "",
                 T("Find a channel, change its guide"),
                 T("wait for your answer") if waiting else T("Nothing to choose"),
                 "%d ON, %d OFF" % self._ids if any(self._ids) else "",
                 T("Language, daily update, repair"))
        for i, note in enumerate(notes):
            self["tile_note%d" % i].setText(note)
        self["footer"].setText(T("Keys 1 to 5 open the buttons"))
        for name in ("busy_track", "busy_bar"):
            (self[name].show if running else self[name].hide)()
        if running:
            try:
                self["busy_bar"].instance.resize(eSize(max(1, scale_x(1740 * pct // 100)), max(1, scale_y(8))))
            except Exception:
                pass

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

    def _paint_focus(self):
        cinema.place(self, "tile_focus", TILE_X - 8 + self._index * TILE_STEP, TILE_Y - 8)

    # --------------------------------------------------------- navigation
    def _move(self, step):
        self._index = (self._index + step) % len(BUTTONS)
        self._paint_focus()

    def _ok(self):
        self._activate(self._index)

    def _activate(self, index):
        self._index = index
        self._paint_focus()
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
        from .simple_mapping import SimpleMappingScreen
        self.session.open(SimpleMappingScreen, self.config, self.manager)

    def _cleanup(self):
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
