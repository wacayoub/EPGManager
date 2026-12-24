# -*- coding: utf-8 -*-
"""EPGManager home screen (rc100 "Cinema").

One big fact, four actions and one coloured card per guide source. Native
Enigma2 widgets and small pictures only, so it stays fast on a Zero 4K.
"""
from __future__ import print_function

import time
import os

from enigma import eTimer, eSize
from Screens.Screen import Screen
from Screens.MessageBox import MessageBox
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.MenuList import MenuList
from Components.Pixmap import Pixmap

from . import cinema, theme
from .cinema import MenuScreen
from .compat import adapt_skin, scale_x, scale_y
from ..core import ui_activity, activity_store, auto_fix, smart_mapping_warm_cache, smart_catalog_boot
from ..core import github_direct_sync
from ..core.logger import get_logger
from ..version import __version__

log = get_logger(__name__)

BUTTONS = ("Update now", "My channels", "Settings", "Tools")
BUTTON_X, BUTTON_Y, BUTTON_W, BUTTON_H, BUTTON_STEP = 90, 468, 246, 82, 266
CARD_X, CARD_Y, CARD_W, CARD_H, CARD_STEP = 90, 640, 234, 292, 251
BAR_W = 190
# Colour of each card where its letters are, so they are smoothed correctly.
_CARD_TOP = ("#A93733", "#5D35AB", "#AE6A14", "#18797A", "#2863B4", "#A83275", "#3C7B32")
_CARD_LOW = ("#6E1C24", "#381C80", "#7F420A", "#0E5458", "#183F7D", "#6C1C4E", "#275722")


def _home_skin():
    parts = ['<screen name="EPGManagerHomeCinema" position="0,0" size="1920,1080" title="EPG Manager" '
             'backgroundColor="%s" flags="wfNoBorder">\n' % theme.BG,
             cinema.picture("hero", 680, 0, 1240, 620, 0),
             cinema.text("brand", 90, 44, 700, 50, 32, bold=True),
             cinema.text("version", 1230, 44, 600, 50, 22, theme.MUTED_TEXT, align="right"),
             cinema.text("title1", 90, 128, 1300, 118, 96, bold=True),
             cinema.text("title2", 90, 240, 1300, 118, 96, bold=True),
             cinema.text("subtitle", 94, 380, 1400, 50, 29, theme.TEXT),
             cinema.picture("button_on", BUTTON_X, BUTTON_Y, BUTTON_W, BUTTON_H, 2),
             cinema.text("cards_title", 90, 576, 900, 46, 29, bold=True),
             cinema.picture("card_focus", CARD_X - 12, CARD_Y - 12, 258, 316, 2)]
    for i, name in enumerate(BUTTONS):
        x = BUTTON_X + i * BUTTON_STEP
        parts.append(cinema.picture("button%d" % i, x, BUTTON_Y, BUTTON_W, BUTTON_H, 1))
        parts.append(cinema.text("button_text%d" % i, x, BUTTON_Y, BUTTON_W, BUTTON_H - 2, 30, align="center"))
    for i in range(len(_CARD_TOP)):
        x = CARD_X + i * CARD_STEP
        parts += [cinema.picture("card%d" % i, x, CARD_Y, CARD_W, CARD_H, 1),
                  cinema.text("card_name%d" % i, x + 22, CARD_Y + 18, 200, 84, 32, back=_CARD_TOP[i], bold=True, valign="top"),
                  cinema.picture("badge%d" % i, x, CARD_Y + 146, 150, 34, 3),
                  cinema.text("badge_text%d" % i, x + 20, CARD_Y + 146, 128, 34, 20, cinema.DARK_TEXT, "#FFD166", z=4),
                  cinema.text("card_count%d" % i, x + 22, CARD_Y + 192, 200, 42, 27, back=_CARD_LOW[i]),
                  '<widget name="card_bar%d" position="%d,%d" size="%d,8" backgroundColor="#FFFFFF" zPosition="3" />\n' % (
                      i, x + 22, CARD_Y + 242, BAR_W)]
    parts += [cinema.text("footer", 90, 962, 1740, 44, 25, theme.MUTED_TEXT),
              '<widget name="busy_track" position="90,1024" size="1740,8" backgroundColor="%s" zPosition="1" />\n' % theme.PROGRESS_TRACK,
              '<widget name="busy_bar" position="90,1024" size="1740,8" backgroundColor="%s" zPosition="2" />\n' % theme.ACCENT_PRIMARY,
              "</screen>"]
    return "".join(parts)


class RepairedChannelsScreen(Screen):
    """What the automatic repair did, one line per channel."""
    skin = ('<screen name="EPGManagerRepaired" position="0,0" size="1920,1080" title="Repaired channels" backgroundColor="%s" flags="wfNoBorder">\n' % theme.BG +
            cinema.text("title", 90, 60, 1740, 84, 58, bold=True) +
            cinema.text("summary", 90, 148, 1740, 44, 26, theme.MUTED_TEXT) +
            '<widget name="list" position="90,220" size="1740,750" font="Regular;27" itemHeight="50" scrollbarMode="showOnDemand" '
            'foregroundColor="%(TEXT)s" backgroundColor="%(BG)s" foregroundColorSelected="%(WHITE)s" backgroundColorSelected="%(LIST_SELECTED)s" />\n' % theme.__dict__ +
            cinema.text("hint", 90, 990, 1740, 44, 24, theme.DIM_TEXT) + "</screen>")

    def __init__(self, session):
        Screen.__init__(self, session)
        self.skinName = ["EPGManagerRepaired"]
        state = auto_fix.load_state()
        rows, seen = [], set()
        for row in state.get("names") or []:
            line = "%s   :   %s   (%s)" % tuple(row[:3]) if len(row) > 2 else ""
            if line and line.casefold() not in seen:
                seen.add(line.casefold())
                rows.append(line)
        self["title"] = Label("Repaired channels")
        self["summary"] = Label("%s channels got a guide by themselves. Channel : its guide (source)" %
                                "{:,}".format(int(state.get("fixed_total") or 0)))
        self["list"] = MenuList(rows or ["Nothing had to be repaired yet"])
        self["hint"] = Label("UP and DOWN move, EXIT goes back")
        self["actions"] = ActionMap(["OkCancelActions", "ColorActions"], {
            "cancel": self.close, "red": self.close, "ok": self.close}, -1)


class EPGManagerMainScreen(Screen):
    skin = _home_skin()

    # (card title, direct source ids)
    CARD_DEFS = (
        ("Morocco", ("ext_epgscrapers_morocco",)),
        ("beIN", ("ext_epgscrapers_bein",)),
        ("elCinema", ("ext_epgscrapers_elcinema",)),
        ("OSN", ("ext_epgscrapers_osn",)),
        ("Gulf & N. Africa", ("ext_epgscrapers_sport24", "ext_epgscrapers_dubaiplus", "ext_epgscrapers_aljazeera",
                              "ext_epgscrapers_alkass", "ext_epgscrapers_tabie", "ext_epgscrapers_tunisiatv")),
        ("Shahid / MBC", ("ext_epgscrapers_shahid",)),
        ("Rotana / STC", ("ext_epgscrapers_rotana", "ext_epgscrapers_stctv", "ext_epgscrapers_starzplay")),
    )
    _REFRESH_MS = 1500

    def __init__(self, session, manager, config):
        Screen.__init__(self, session)
        self.skinName = ["EPGManagerHomeCinema"]
        self.session = session
        self.manager = manager
        self.config = config
        try:
            ui_activity.begin()
        except Exception:
            pass
        for name in ("hero", "button_on", "card_focus"):
            self[name] = Pixmap()
        self["brand"] = Label("EPG Manager")
        self["version"] = Label("Version %s" % __version__.split("-")[-1])
        for name in ("title1", "title2", "subtitle", "footer", "busy_track", "busy_bar"):
            self[name] = Label("")
        self["title1"].setText("Loading")
        self["cards_title"] = Label("Your guide sources")
        for i, name in enumerate(BUTTONS):
            self["button%d" % i] = Pixmap()
            self["button_text%d" % i] = Label(name)
        for i, (name, _ids) in enumerate(self.CARD_DEFS):
            self["card%d" % i] = Pixmap()
            self["card_name%d" % i] = Label(name)
            self["badge%d" % i] = Pixmap()
            for part in ("badge_text", "card_count", "card_bar"):
                self["%s%d" % (part, i)] = Label("")
        # row 0 = the four actions, row 1 = the source cards
        self._row, self._columns = 0, [0, 0]
        self["actions"] = ActionMap(["OkCancelActions", "NumberActions", "ColorActions", "MenuActions",
                                     "DirectionActions", "InfoActions"], {
            "cancel": self.close, "red": self.close, "ok": self._ok,
            "left": lambda: self._move("left"), "right": lambda: self._move("right"),
            "up": lambda: self._move("up"), "down": lambda: self._move("down"),
            "green": self.open_channel_mapping, "yellow": self.run_cycle, "blue": self.open_tools,
            "1": lambda: self._activate(0), "2": lambda: self._activate(1),
            "3": lambda: self._activate(2), "4": lambda: self._activate(3),
            "menu": self.open_settings, "info": self.open_tools,
        }, -1)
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
        cinema.load(self, "button_on", "button_on")
        cinema.load(self, "card_focus", "card_focus")
        for i in range(len(BUTTONS)):
            cinema.load(self, "button%d" % i, "button")
        for i in range(len(self.CARD_DEFS)):
            cinema.load(self, "card%d" % i, "card%d" % (i + 1))
            cinema.load(self, "badge%d" % i, "badge")
        self._ready = True
        self._paint_focus()
        self._refresh()

    # ----------------------------------------------------------- refresh
    def _suspend_dashboard(self):
        self._dashboard_visible = False
        self._refresh_timer.stop()

    def _resume_dashboard(self):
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
        token = (tuple(self._stamp(path) for path in (
            github_direct_sync.CACHE_PATH, activity_store.PATH, auto_fix.STATE_PATH, auto_fix.OFF_PATH)),
            int(time.time() // 60), repr(live))
        if token == self._refresh_token:
            return
        try:
            self._refresh_full(live)
        except Exception:
            log.exception("Home screen refresh failed")
        self._refresh_token = token

    # ----------------------------------------------------- pure helpers
    @staticmethod
    def _card_state(online, expected, coverage, stale, syncing=False):
        """(label, kind) for a source card. Zero-guide IDs alone are normal
        upstream gaps, so a source is only Partial under 90 % coverage."""
        if expected and not online:
            return ("Syncing", "partial") if syncing else ("Offline", "bad")
        if online < expected:
            return "Partial", "partial"
        if stale:
            return "Out of date", "old"
        if coverage >= 90.0:
            return "Good", "good"
        return "Partial", "partial"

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
            return "Updating", "your guide", "good"
        if cycle_failed or (imp and not imp.get("ok", True)):
            return "The update", "did not finish", "bad"
        if not imp:
            return "Press OK to", "load your guide", "good"
        try:
            days = int((float(now) - float(imp.get("timestamp") or 0)) // 86400)
        except (TypeError, ValueError):
            days = 0
        if days >= 2:
            return "Your guide is", "%d days old" % days, "old"
        return "%s channels" % "{:,}".format(int(channels or 0)), "with a guide", "good"

    @staticmethod
    def _subtitle(imp, fixed, repair_on, next_update):
        parts = []
        if imp:
            parts.append("%s programmes" % "{:,}".format(int(imp.get("imported_events") or 0)))
        if not repair_on:
            parts.append("automatic repair is off")
        elif fixed:
            parts.append("%s channels repaired by itself" % "{:,}".format(int(fixed)))
        text = ", ".join(parts)
        text = text[:1].upper() + text[1:] + "." if text else ""
        return ("%s  %s" % (text, "Next update at %s." % next_update if next_update
                            else "Daily updates are off, see Settings.")).strip()

    @staticmethod
    def _sources_line(states):
        """Bottom line: what the badges mean, by name. ``states``: (name, kind)."""
        names = lambda kind: ", ".join(n for n, k in states if k == kind)
        parts = []
        if names("bad"):
            parts.append("Offline: %s." % names("bad"))
        if names("old"):
            parts.append("Late: %s. They catch up by themselves." % names("old"))
        if not parts:
            return "All your guide sources are up to date"
        return "  ".join(parts)[:130]

    @staticmethod
    def next_focus(row, columns, key, counts):
        """(row, [column of each row]) after an arrow key; ends wrap round."""
        columns = list(columns)
        if key in ("up", "down"):
            return 1 - row, columns
        columns[row] = (columns[row] + (1 if key == "right" else -1)) % counts[row]
        return row, columns

    # ----------------------------------------------------------- painting
    def _paint_card(self, i, source_ids, rows):
        picked = [rows.get(sid) or {} for sid in source_ids]
        online = sum(1 for r in picked if r.get("ok"))
        stale = sum(1 for r in picked if r.get("stale"))
        channels = sum(int(r.get("channels") or 0) for r in picked)
        active = sum(int(r.get("active_channels") or 0) for r in picked)
        coverage = (100.0 * active / channels) if channels else 0.0
        label, kind = self._card_state(online, len(source_ids), coverage, stale, github_direct_sync.is_running())
        self["card_count%d" % i].setText("%d / %d" % (active, channels) if channels else "No data yet")
        try:
            width = max(1, int(BAR_W * min(100.0, coverage) / 100.0))
            self["card_bar%d" % i].instance.resize(eSize(max(1, scale_x(width)), max(1, scale_y(8))))
        except Exception:
            pass
        self["badge_text%d" % i].setText(label)
        for name in ("badge%d" % i, "badge_text%d" % i):
            (self[name].hide if kind == "good" else self[name].show)()
        return kind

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
        pct = max(0, min(100, int(live.get("percent") or 0)))
        if running:
            sub = "%d%%   %s" % (pct, str(live.get("detail") or "").replace("  \u2022  ", ", ")[:80])
        elif kind == "bad":
            sub = str(cycle.get("message") or imp.get("message") or "See Tools, Logs")[:100]
        else:
            sub = self._subtitle(imp, state.get("fixed_total"), auto_fix.enabled(),
                                 self._next_update(enabled, hh, mm, time.time()))
        self["subtitle"].setText(sub)
        rows = (github_direct_sync.load() or {}).get("sources") or {}
        states = [(name, self._paint_card(i, ids, rows)) for i, (name, ids) in enumerate(self.CARD_DEFS)]
        self["footer"].setText(self._sources_line(states))
        for name in ("busy_track", "busy_bar"):
            (self[name].show if running else self[name].hide)()
        if running:
            try:
                self["busy_bar"].instance.resize(eSize(max(1, scale_x(1740 * pct // 100)), max(1, scale_y(8))))
            except Exception:
                pass

    def _paint_focus(self):
        on_buttons = self._row == 0
        for i in range(len(BUTTONS)):
            active = on_buttons and i == self._columns[0]
            cinema.color(self, "button_text%d" % i, cinema.DARK_TEXT if active else theme.WHITE,
                         theme.WHITE if active else "#2E2536")
            (self["button%d" % i].hide if active else self["button%d" % i].show)()
        if on_buttons:
            cinema.place(self, "button_on", BUTTON_X + self._columns[0] * BUTTON_STEP, BUTTON_Y)
        else:
            cinema.place(self, "card_focus", CARD_X - 12 + self._columns[1] * CARD_STEP, CARD_Y - 12)
        (self["button_on"].show if on_buttons else self["button_on"].hide)()
        (self["card_focus"].hide if on_buttons else self["card_focus"].show)()

    # --------------------------------------------------------- navigation
    def _move(self, key):
        self._row, self._columns = self.next_focus(self._row, self._columns, key, (len(BUTTONS), len(self.CARD_DEFS)))
        self._paint_focus()

    def _ok(self):
        if self._row == 0:
            return self._activate(self._columns[0])
        name, ids = self.CARD_DEFS[self._columns[1]]
        try:
            from .id_monitor import DirectIdMonitorScreen
            self.session.open(DirectIdMonitorScreen, self.config, source_ids=ids, title=name)
        except Exception:
            log.exception("Unable to open the channels of %s", name)

    def _activate(self, index):
        self._row, self._columns[0] = 0, index
        self._paint_focus()
        try:
            (self.run_cycle, self.open_channel_mapping, self.open_settings, self.open_tools)[index]()
        except Exception:
            log.exception("Home action %s failed", BUTTONS[index])

    # -------------------------------------------------------------- tools
    @staticmethod
    def tool_rows(fixed):
        rows = [("Guide sources", "sources", "Choose where your guide comes from")]
        if fixed:
            rows += [("Repaired channels", "repaired", "%s channels got a guide by themselves" % "{:,}".format(fixed)),
                     ("Undo the repairs", "undo", "Put these channels back as they were")]
        return rows + [("Check the receiver", "system", "Clock, time zone, sources and duplicates"),
                       ("Update the plugin", "update", "Look for a new version"),
                       ("Logs", "logs", "What the plugin did, for support")]

    def open_tools(self):
        fixed = int(auto_fix.load_state().get("fixed_total") or 0)
        self.session.openWithCallback(self._tool_selected, MenuScreen, title="Tools", list=self.tool_rows(fixed))

    def _tool_selected(self, answer):
        if not answer:
            return
        action = {
            "sources": self.open_sources, "repaired": lambda: self.session.open(RepairedChannelsScreen),
            "undo": self.undo_repairs, "system": self.open_system_check,
            "update": self.open_online_update, "logs": self.open_logs,
        }.get(answer[1])
        if action:
            try:
                action()
            except Exception:
                log.exception("Tool %s failed to open", answer[1])

    def undo_repairs(self):
        if self.manager.is_busy():
            self.session.open(MessageBox, "An update is running. Try again when it has finished.",
                              MessageBox.TYPE_INFO, timeout=5)
            return
        total = int(auto_fix.load_state().get("fixed_total") or 0)
        self.session.openWithCallback(
            self._undo_confirmed, MessageBox,
            "Take the guide away from the %s repaired channels?\n"
            "Automatic repair is turned off too. The guides you chose yourself do not change." % "{:,}".format(total),
            MessageBox.TYPE_YESNO, default=False)

    def _undo_confirmed(self, yes):
        if not yes:
            return
        try:
            count = auto_fix.undo()
            text = "%s channels were put back. Automatic repair is off." % "{:,}".format(count)
        except Exception:
            log.exception("Undo of the automatic repairs failed")
            text = "The repairs could not be undone. See Tools, Logs."
        self.session.open(MessageBox, text, MessageBox.TYPE_INFO, timeout=8)

    def run_cycle(self):
        """Analyse, repair and import in one go."""
        if not self.manager.run_fast_import_async(on_complete=self._cycle_done):
            self.session.open(MessageBox, "An update is already running.", MessageBox.TYPE_INFO, timeout=3)
            return
        self._refresh_token = None
        self._refresh()

    def _cycle_done(self, result):
        if (result or {}).get("ok"):
            from ..core.scheduler import post_import_check_async
            post_import_check_async(self.config)

    def open_system_check(self):
        from .system_check import SystemCheckScreen
        self.session.open(SystemCheckScreen, self.config)

    def open_sources(self):
        try:
            from .native_sources import SmartSourcesScreen
            self.session.open(SmartSourcesScreen, self.manager, self.config)
        except Exception:
            log.exception("Unable to open Sources catalogue")

    def open_settings(self):
        from .settings import EPGManagerSettingsScreen
        self.session.open(EPGManagerSettingsScreen, self.config)

    def open_logs(self):
        try:
            from .screens import LogsAboutScreen
            self.session.open(LogsAboutScreen, self.config)
        except Exception:
            log.exception("Unable to open Logs / About")

    def open_online_update(self):
        from .online_update import OnlineUpdateScreen
        self.session.open(OnlineUpdateScreen)

    def open_channel_mapping(self):
        # rc95: the MAPPING tab opens the simple screen; BLUE inside it (or
        # MENU) opens the advanced Smart Mapping screen.
        try:
            from .simple_mapping import SimpleMappingScreen
            self.session.open(SimpleMappingScreen, self.config, self.manager)
            return
        except Exception:
            log.exception("Simple mapping unavailable, opening advanced mapping")
        from .channel_mapping import ChannelMappingScreen
        self.session.open(ChannelMappingScreen, self.config, True, self.manager)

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


for _screen in (RepairedChannelsScreen, EPGManagerMainScreen):
    try:
        _screen.skin = adapt_skin(_screen.skin)
    except Exception:
        pass
