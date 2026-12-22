# -*- coding: utf-8 -*-
"""EPGManager home screen (rc98: menu on the left, sources as a guide grid).

The UI intentionally stays 100% native Enigma2: no WebView, no browser, no
animations and no large artwork, so it remains fast on Vu+ Zero 4K class
hardware.  One sentence says whether something needs attention, one strip
holds the totals, and every live source is one line of a TV-guide-like grid
whose block is as long as the share of its channels that have a guide.
"""
from __future__ import print_function

import time
import os

from enigma import eTimer, gRGB, ePoint
from Screens.Screen import Screen
from Screens.MessageBox import MessageBox
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.ProgressBar import ProgressBar
from Components.MenuList import MenuList

from . import theme
from .compat import adapt_skin
from ..core import ui_activity, activity_store, srp_channel_map, smart_mapping_warm_cache, smart_catalog_boot
from ..core import github_direct_sync, system_check, source_collision_audit
from ..core.source_preferences import SourcePreferences
from ..core.logger import get_logger
from ..version import __version__

log = get_logger(__name__)


# rc98 layout (1920x1080 canvas, scaled by compat.adapt_skin).
MENU_W = 340          # left menu
MAIN_X, MAIN_W = 376, 1504
ROW_Y, ROW_H, ROW_STEP = 356, 66, 70


def _menu_skin(names):
    return "".join('''
      <widget name="%s" position="0,%d" size="%d,70" font="Regular;28" halign="left" valign="center" foregroundColor="%s" backgroundColor="%s" transparent="0" />
    ''' % (name, 130 + i * 76, MENU_W, theme.MUTED_TEXT, theme.HEADER) for i, name in enumerate(names))


def _kpi_skin(idx, x, width=352):
    return '''
      <widget name="kpi%(i)d_value" position="%(x)d,176" size="%(w)d,54" font="Regular;42" foregroundColor="%(white)s" backgroundColor="%(panel)s" transparent="1" />
      <widget name="kpi%(i)d_title" position="%(x)d,230" size="%(w)d,28" font="Regular;21" foregroundColor="%(text)s" backgroundColor="%(panel)s" transparent="1" />
      <widget name="kpi%(i)d_note" position="%(x)d,258" size="%(w)d,26" font="Regular;19" foregroundColor="%(dim)s" backgroundColor="%(panel)s" transparent="1" />
    ''' % {"i": idx, "x": x, "w": width, "panel": theme.CARD, "white": theme.WHITE,
           "text": theme.TEXT, "dim": theme.DIM_TEXT}


def _row_bg_skin(idx, y):
    return '''
      <widget name="card%d_bg" position="%d,%d" size="%d,%d" backgroundColor="%s" />
    ''' % (idx, MAIN_X, y, MAIN_W, ROW_H, theme.CARD)


def _row_skin(idx, y):
    # Enigma2 stacks widgets in creation order, not skin order: zPosition keeps
    # line < highlight < block < text.
    return '''
      <widget name="card%(i)d_title" position="%(x1)d,%(y1)d" size="400,34" font="Regular;26" foregroundColor="%(white)s" backgroundColor="%(panel)s" transparent="1" zPosition="3" />
      <widget name="card%(i)d_subtitle" position="%(x1)d,%(y2)d" size="400,27" font="Regular;18" foregroundColor="%(dim)s" backgroundColor="%(panel)s" transparent="1" zPosition="3" />
      <widget name="card%(i)d_progress" position="%(x2)d,%(yb)d" size="500,46" borderWidth="0" backgroundColor="%(track)s" foregroundColor="%(fill)s" zPosition="2" />
      <widget name="card%(i)d_left" position="%(x2t)d,%(yb)d" size="476,46" font="Regular;23" valign="center" foregroundColor="%(white)s" backgroundColor="%(track)s" transparent="1" zPosition="3" />
      <widget name="card%(i)d_right" position="%(x3)d,%(yb)d" size="210,46" font="Regular;22" halign="right" valign="center" foregroundColor="%(text)s" backgroundColor="%(panel)s" transparent="1" zPosition="3" />
      <widget name="card%(i)d_footer" position="%(x4)d,%(yb)d" size="150,46" font="Regular;22" halign="right" valign="center" foregroundColor="%(text)s" backgroundColor="%(panel)s" transparent="1" zPosition="3" />
      <widget name="card%(i)d_status" position="%(x5)d,%(ys)d" size="150,38" font="Regular;21" halign="center" valign="center" foregroundColor="%(green)s" backgroundColor="%(badge)s" transparent="0" zPosition="3" />
    ''' % {
        "i": idx, "x1": MAIN_X + 20, "x2": MAIN_X + 430, "x2t": MAIN_X + 444,
        "x3": MAIN_X + 940, "x4": MAIN_X + 1166, "x5": MAIN_X + MAIN_W - 162,
        "y1": y + 3, "y2": y + 36, "yb": y + 10, "ys": y + 14,
        "panel": theme.CARD, "badge": theme.BADGE_BG, "green": theme.STATUS_GREEN,
        "white": theme.WHITE, "text": theme.TEXT, "dim": theme.DIM_TEXT,
        "track": theme.PROGRESS_TRACK, "fill": _FILL_COLORS["good"],
    }


# rc89: one place for the status words and colours used on the home screen.
_STATE_COLORS = {
    "good": theme.STATUS_GREEN, "partial": theme.STATUS_YELLOW,
    "old": theme.STATUS_ORANGE, "bad": theme.STATUS_RED,
}
# rc98: darker versions for the blocks, white text stays readable on them.
_FILL_COLORS = {"good": "#001C6B60", "partial": "#00755812", "old": "#0086491C", "bad": "#0088303E"}

_NAV_NAMES = ("nav_overview", "nav_guide", "nav_sources", "nav_mapping", "nav_tools", "settings_btn")
_KPIS = "".join(_kpi_skin(i + 1, MAIN_X + 24 + i * 372) for i in range(4))
_ROWS_BG = "".join(_row_bg_skin(i + 1, ROW_Y + i * ROW_STEP) for i in range(8))
_ROWS = "".join(_row_skin(i + 1, ROW_Y + i * ROW_STEP) for i in range(8))


class DuplicateAuditScreen(Screen):
    """Cache-only duplicate inspector opened from the dashboard DUPLICATES tab."""
    skin = ("""
    <screen name="DuplicateAuditScreen" position="0,0" size="1920,1080" title="EPG Duplicates" backgroundColor="%(BG)s" flags="wfNoBorder">
      <widget name="head" position="0,0" size="1920,104" backgroundColor="%(PANEL)s" />
      <widget name="title" position="46,18" size="700,42" font="Regular;34" foregroundColor="%(WHITE)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="summary" position="770,26" size="1060,36" font="Regular;21" halign="right" foregroundColor="%(MUTED_TEXT)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="hint" position="48,66" size="1780,26" font="Regular;18" foregroundColor="%(DIM_TEXT)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="list" position="44,126" size="1832,826" font="Regular;20" itemHeight="48" scrollbarMode="showOnDemand" foregroundColor="%(TEXT)s" backgroundColor="%(PANEL_ALT)s" selectionForegroundColor="%(WHITE)s" selectionBackgroundColor="%(NAV_ACTIVE)s" />
      <widget name="footer" position="0,990" size="1920,90" backgroundColor="%(FOOTER_PANEL)s" />
      <widget name="key_red" position="42,1008" size="330,52" font="Regular;23" foregroundColor="%(WHITE)s" backgroundColor="%(FOOTER_PANEL)s" transparent="1" />
      <widget name="key_green" position="405,1008" size="650,52" font="Regular;23" foregroundColor="%(WHITE)s" backgroundColor="%(FOOTER_PANEL)s" transparent="1" />
    </screen>""") % theme.__dict__

    def __init__(self, session, config=None):
        Screen.__init__(self, session)
        self.config = config
        self["head"] = Label(""); self["footer"] = Label("")
        self["title"] = Label("DUPLICATES")
        self["summary"] = Label("")
        self["hint"] = Label("Duplicate ServiceRef owners + shared XMLTV IDs • cache-only • no network scan")
        self["list"] = MenuList([])
        self["key_red"] = Label("Back")
        self["key_green"] = Label("Refresh")
        self["actions"] = ActionMap(["OkCancelActions", "ColorActions", "DirectionActions"], {
            "cancel": self.close, "red": self.close, "green": self._load, "ok": self._load,
        }, -1)
        self._load()

    def _load(self):
        rows = []
        try:
            mapping = system_check._mapping_summary()
        except Exception:
            mapping = {}
        dup = mapping.get("duplicates") or {}
        for ref, owners in sorted(dup.items(), key=lambda kv: str(kv[0])):
            labels = []
            for sid, cid, mode in owners or []:
                labels.append("%s:%s [%s]" % (sid or "source", cid or "ID", str(mode or "auto").upper()))
            rows.append("SERVICE REF • %s • %s" % (str(ref or "")[:76], "  |  ".join(labels)[:180]))
        try:
            selected = SourcePreferences().selected_mapping_ids()
            collisions = source_collision_audit.scan(selected, max_groups=200) or {}
        except Exception:
            collisions = {}
        for item in collisions.get("collisions") or []:
            owners = [str((x or {}).get("name") or (x or {}).get("source_id") or "source") for x in (item.get("owners") or [])]
            kind = "LANGUAGE PAIR" if item.get("known_parallel_language") else "SHARED ID"
            rows.append("%s • %s • %s" % (kind, item.get("channel_id") or "ID", " / ".join(owners)[:150]))
        if not rows:
            rows = ["No duplicate ServiceRef owners or shared selected-source IDs found"]
        self["list"].setList(rows)
        self["summary"].setText("%d duplicate ServiceRefs • %d shared IDs" % (
            int(mapping.get("duplicate_owner_refs") or 0), int(collisions.get("collision_count") or 0)))


class EPGManagerMainScreen(Screen):
    _KEYS = (
        theme.key_bar_skin("key_red", 32, 1015, 220, 48, theme.BTN_RED, 22) +
        theme.key_bar_skin("key_green", 376, 1015, 270, 48, theme.BTN_GREEN, 22) +
        theme.key_bar_skin("key_yellow", 666, 1015, 270, 48, theme.BTN_YELLOW, 22) +
        theme.key_bar_skin("key_blue", 956, 1015, 270, 48, theme.BTN_BLUE, 22)
    )
    # rc98: new screen name again, so a third-party skin written for an older
    # layout cannot break the redesigned home screen.
    skin = ('''
    <screen name="EPGManagerHomeV3" position="0,0" size="1920,1080" title="EPG Manager" backgroundColor="%(BG)s" flags="wfNoBorder">
      <widget name="menu_bg" position="0,0" size="%(MENU_W)d,1000" backgroundColor="%(HEADER)s" />
      <widget name="brand" position="32,34" size="300,46" font="Regular;34" foregroundColor="%(WHITE)s" backgroundColor="%(HEADER)s" transparent="1" />
      <widget name="brand_sub" position="32,950" size="300,28" font="Regular;19" foregroundColor="%(DIM_TEXT)s" backgroundColor="%(HEADER)s" transparent="1" />
      %(MENU)s
      <widget name="menu_mark" position="0,130" size="8,70" backgroundColor="%(ACCENT_PRIMARY)s" zPosition="3" />

      <widget name="headline" position="%(MAIN_X)d,30" size="1504,58" font="Regular;42" foregroundColor="%(STATUS_GREEN)s" backgroundColor="%(BG)s" transparent="1" />
      <widget name="headline_sub" position="%(MAIN_X)d,94" size="1504,36" font="Regular;24" foregroundColor="%(TEXT)s" backgroundColor="%(BG)s" transparent="1" />

      <widget name="kpi_bg" position="%(MAIN_X)d,160" size="1504,138" backgroundColor="%(CARD)s" />
      %(KPIS)s

      <widget name="head_source" position="396,316" size="400,30" font="Regular;21" foregroundColor="%(DIM_TEXT)s" backgroundColor="%(BG)s" transparent="1" />
      <widget name="head_guide" position="806,316" size="500,30" font="Regular;21" foregroundColor="%(DIM_TEXT)s" backgroundColor="%(BG)s" transparent="1" />
      <widget name="head_programmes" position="1316,316" size="210,30" font="Regular;21" halign="right" foregroundColor="%(DIM_TEXT)s" backgroundColor="%(BG)s" transparent="1" />
      <widget name="head_updated" position="1542,316" size="150,30" font="Regular;21" halign="right" foregroundColor="%(DIM_TEXT)s" backgroundColor="%(BG)s" transparent="1" />
      %(ROWS_BG)s
      <widget name="row_focus" position="%(MAIN_X)d,%(ROW_Y)d" size="1504,%(ROW_H)d" backgroundColor="%(LIST_SELECTED)s" zPosition="1" />
      <widget name="row_mark" position="%(MAIN_X)d,%(ROW_Y)d" size="8,%(ROW_H)d" backgroundColor="%(ACCENT_PRIMARY)s" zPosition="1" />
      %(ROWS)s

      <widget name="runtime_state" position="%(MAIN_X)d,930" size="420,34" font="Regular;24" foregroundColor="%(STATUS_GREEN)s" backgroundColor="%(BG)s" transparent="1" />
      <widget name="runtime_detail" position="806,932" size="1074,32" font="Regular;21" halign="right" foregroundColor="%(MUTED_TEXT)s" backgroundColor="%(BG)s" transparent="1" />
      <widget name="runtime_progress" position="%(MAIN_X)d,974" size="1504,8" borderWidth="0" backgroundColor="%(PROGRESS_TRACK)s" foregroundColor="%(ACCENT_SECONDARY)s" />

      <widget name="footer" position="0,1000" size="1920,80" backgroundColor="%(FOOTER_PANEL)s" />
      <widget name="footer_rule" position="0,1000" size="1920,1" backgroundColor="%(RULE_SOFT)s" />
      %(KEYS)s
      <widget name="key_hint" position="1290,1015" size="590,48" font="Regular;20" halign="right" valign="center" foregroundColor="%(MUTED_TEXT)s" backgroundColor="%(FOOTER_PANEL)s" transparent="1" />
    </screen>''') % dict(theme.__dict__, KPIS=_KPIS, ROWS=_ROWS, ROWS_BG=_ROWS_BG, KEYS=_KEYS, MENU=_menu_skin(_NAV_NAMES),
                       MENU_W=MENU_W, MAIN_X=MAIN_X, ROW_Y=ROW_Y, ROW_H=ROW_H)

    # (title, channels shown under the title, direct source ids)
    CARD_DEFS = (
        ("Morocco", "SNRT • 2M • Medi1 • Chada • Laayoune", ("ext_epgscrapers_morocco",)),
        ("beIN", "beIN Sports & entertainment", ("ext_epgscrapers_bein",)),
        ("elCinema", "Arabic entertainment channels", ("ext_epgscrapers_elcinema",)),
        ("OSN", "OSN official schedule", ("ext_epgscrapers_osn",)),
        ("Gulf & N. Africa", "Sport24 • Dubai • Al Jazeera • Kass • Tunisia",
         ("ext_epgscrapers_sport24", "ext_epgscrapers_dubaiplus", "ext_epgscrapers_aljazeera",
          "ext_epgscrapers_alkass", "ext_epgscrapers_tabie", "ext_epgscrapers_tunisiatv")),
        ("Shahid / MBC", "MBC • Al Arabiya • Al Hadath", ("ext_epgscrapers_shahid",)),
        ("Rotana / STC", "Rotana • STC TV • STARZPLAY",
         ("ext_epgscrapers_rotana", "ext_epgscrapers_stctv", "ext_epgscrapers_starzplay")),
        ("Import & system", "Time zone and duplicates", ()),
    )
    _REFRESH_MS = 1500

    def __init__(self, session, manager, config):
        Screen.__init__(self, session)
        self.skinName = ["EPGManagerHomeV3"]
        self.session = session
        self.manager = manager
        self.config = config
        self.preferences = SourcePreferences()
        try:
            ui_activity.begin()
        except Exception:
            pass

        for name in ("menu_bg", "menu_mark", "kpi_bg", "row_focus", "row_mark", "footer", "footer_rule"):
            self[name] = Label("")
        self["brand"] = Label("EPG Manager")
        self["brand_sub"] = Label("Version %s" % __version__)
        self["nav_overview"] = Label("    1   Home")
        self["nav_guide"] = Label("    2   Guide")
        self["nav_sources"] = Label("    3   Sources")
        self["nav_mapping"] = Label("    4   Mapping")
        self["nav_tools"] = Label("    5   Tools")
        self["settings_btn"] = Label("    6   Settings")
        self["headline"] = Label("Loading...")
        self["headline_sub"] = Label("")
        self["head_source"] = Label("Source")
        self["head_guide"] = Label("Channels with a guide")
        self["head_programmes"] = Label("Programmes")
        self["head_updated"] = Label("Updated")

        for i in range(1, 5):
            for part in ("title", "value", "note"):
                self["kpi%d_%s" % (i, part)] = Label("")

        for idx, (title, subtitle, _ids) in enumerate(self.CARD_DEFS, 1):
            self["card%d_bg" % idx] = Label("")
            self["card%d_title" % idx] = Label(title)
            self["card%d_status" % idx] = Label("...")
            self["card%d_subtitle" % idx] = Label(subtitle)
            self["card%d_left" % idx] = Label("")
            self["card%d_right" % idx] = Label("")
            self["card%d_progress" % idx] = ProgressBar()
            self["card%d_progress" % idx].setValue(0)
            self["card%d_footer" % idx] = Label("")

        self["runtime_state"] = Label("")
        self["runtime_detail"] = Label("")
        self["runtime_progress"] = ProgressBar(); self["runtime_progress"].setValue(0)
        self["key_red_bar"] = Label(""); self["key_red"] = Label("Exit")
        self["key_green_bar"] = Label(""); self["key_green"] = Label("Mapping")
        self["key_yellow_bar"] = Label(""); self["key_yellow"] = Label("Import now")
        self["key_blue_bar"] = Label(""); self["key_blue"] = Label("Sources")
        self["key_hint"] = Label("RIGHT: choose a source, OK: its channels")

        self._nav_widgets = _NAV_NAMES
        self._nav_index = 0
        # rc98: 0 = left menu; 1..8 = the source line with the focus.
        self._card_focus = 0
        self._last_card = 1
        self._painted_card = 0
        self["actions"] = ActionMap(["OkCancelActions", "NumberActions", "ColorActions", "MenuActions",
                                     "DirectionActions", "InfoActions"], {
            "cancel": self._back, "red": self.close, "ok": self._ok,
            "left": self._nav_left, "right": self._nav_right,
            "up": self._move_up, "down": self._move_down,
            "green": self.open_channel_mapping, "yellow": self.run_cycle, "blue": self.open_sources,
            "1": lambda: self._nav_open(0), "2": lambda: self._nav_open(1), "3": lambda: self._nav_open(2),
            "4": lambda: self._nav_open(3), "5": lambda: self._nav_open(4), "6": lambda: self._nav_open(5),
            "menu": self.open_settings, "info": self.open_tools,
        }, -1)
        try:
            self.onLayoutFinish.append(self._nav_paint)
        except Exception:
            pass

        self._dashboard_visible = True
        self._refresh_token = None
        # rc89: mapping totals need the receiver registries (seconds on a
        # Zero 4K). Read them in a worker thread; the screen opens at once.
        self._map_stats = None
        self._map_stats_stamp = None
        self._map_worker = None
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
        if not self._dashboard_visible:
            return
        stamps = tuple(self._stamp(path) for path in (
            github_direct_sync.CACHE_PATH, srp_channel_map.INDEX_PATH,
            activity_store.PATH, system_check.CACHE_PATH,
            "/etc/enigma2/epgmanager_source_preferences.json"))
        self._ensure_map_stats(stamps[1])
        live = (self.manager.get_cycle_status() if self.manager else {}) or {}
        # Ages ("3h ago", "in 2h") only need a repaint once a minute.
        token = (stamps, int(time.time() // 60), repr(live), self._map_stats)
        if token == self._refresh_token:
            return
        try:
            self._refresh_full(live)
        except Exception:
            log.exception("Home screen refresh failed")
        self._refresh_token = token

    def _ensure_map_stats(self, stamp):
        if self._map_stats_stamp == stamp or (self._map_worker and self._map_worker.is_alive()):
            return
        self._map_stats_stamp = stamp
        if self._map_stats is None:
            try:
                m = (activity_store.load().get("mapping") or {})
                self._map_stats = (int(m.get("mapped_channel_ids") or 0), int(m.get("mapped_service_refs") or 0),
                                   int(m.get("unmapped_channel_ids") or 0))
            except Exception:
                self._map_stats = (0, 0, 0)
        import threading

        def worker():
            try:
                self._map_stats = self._mapping_stats()
            except Exception:
                log.debug("Mapping totals failed", exc_info=True)
        self._map_worker = threading.Thread(target=worker, name="EPGManagerHomeStats")
        self._map_worker.daemon = True
        self._map_worker.start()

    def _set_fg(self, name, color):
        try:
            self[name].instance.setForegroundColor(gRGB(int(color[1:], 16)))
        except Exception:
            pass

    def _set_bg(self, name, color):
        try:
            self[name].instance.setBackgroundColor(gRGB(int(color[1:], 16)))
            self[name].instance.invalidate()  # not automatic on every image
        except Exception:
            pass

    # ----------------------------------------------------- pure helpers
    @staticmethod
    def _import_note(receipt):
        if not receipt:
            return "No import yet"
        try:
            stamp = float(receipt.get("timestamp") or 0)
            if stamp <= 0:
                return "Time unknown"
            day = time.localtime(stamp)[:3]
            if day == time.localtime()[:3]:
                when = "today"
            elif day == time.localtime(time.time() - 86400)[:3]:
                when = "yesterday"
            else:
                when = time.strftime("%d/%m", time.localtime(stamp))
            return "imported %s %s" % (when, time.strftime("%H:%M", time.localtime(stamp)))
        except (TypeError, ValueError, OverflowError, OSError):
            return "Time unknown"

    @staticmethod
    def _age(ts):
        try:
            delta = max(0, int(time.time() - float(ts)))
        except Exception:
            return "never"
        if delta < 60: return "%ds ago" % delta
        if delta < 3600: return "%dm ago" % (delta // 60)
        if delta < 86400: return "%dh ago" % (delta // 3600)
        return "%dd ago" % (delta // 86400)

    @staticmethod
    def _next_import(enabled, hh, mm, now):
        """Next daily slot (stored in UTC) as (local HH:MM, 'in 2h 05m')."""
        if not enabled:
            return "OFF", "Turn on in Settings"
        try:
            hh, mm = int(hh), int(mm)
            day = int(now) - int(now) % 86400
            slot = day + hh * 3600 + mm * 60
            if slot <= now:
                slot += 86400
            wait = int(slot - now)
            hours, mins = divmod(wait // 60, 60)
            left = ("in %dh %02dm" % (hours, mins)) if hours else ("in %dm" % max(1, mins))
            return time.strftime("%H:%M", time.localtime(slot)), "every day, " + left
        except (TypeError, ValueError, OverflowError, OSError):
            return "—", "time not set"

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
    def _headline(running, failed, kinds, names=None):
        """One plain sentence for the top of the screen: (text, kind).
        ``names`` (same order as ``kinds``) lets a single problem be named."""
        names = list(names or [])
        if running:
            return "Importing the guide", "partial"
        if failed:
            return "The last run failed", "bad"
        for kind, many, one in (("bad", "%d sources are offline", "%s is offline"),
                                ("old", "%d sources are out of date", "%s is out of date")):
            hits = [i for i, k in enumerate(kinds) if k == kind]
            if len(hits) == 1:
                return one % (names[hits[0]] if hits[0] < len(names) else "1 source"), kind
            if hits:
                return many % len(hits), kind
        return "All sources are up to date", "good"

    @staticmethod
    def _headline_detail(kinds, names, missing_ids):
        """Second line: which sources the first line is about, by name."""
        parts = []
        for kind, label in (("bad", "Offline"), ("old", "Out of date"), ("partial", "Partial")):
            hits = [n for n, k in zip(names, kinds) if k == kind]
            if hits:
                parts.append("%s: %s" % (label, ", ".join(hits)))
        if missing_ids:
            parts.append("%d channels have no guide at the source" % missing_ids)
        return ".  ".join(parts)[:120]

    @staticmethod
    def _iso_ts(value):
        try:
            text = str(value or "").strip()
            if not text:
                return 0
            import calendar
            text = text.replace("Z", "+00:00")
            base = text[:19]
            stamp = calendar.timegm(time.strptime(base, "%Y-%m-%dT%H:%M:%S"))
            tail = text[19:]
            if "." in tail:
                tail = tail[tail.find(".") + 1:]
                tail = tail.lstrip("0123456789")
            if tail and tail[0] in "+-" and len(tail) >= 6:
                sign = 1 if tail[0] == "+" else -1
                stamp -= sign * (int(tail[1:3]) * 3600 + int(tail[4:6]) * 60)
            return stamp
        except Exception:
            return 0

    def _mapping_stats(self):
        mapped_ids = mapped_refs = unmapped = 0
        try:
            idx = srp_channel_map.load_index() or {}
            rows = _unique_mapping_rows(idx)
            mapped_ids = sum(int((r or {}).get("channels") or 0) for r in rows)
            mapped_refs = sum(int((r or {}).get("refs") or (r or {}).get("service_refs") or (r or {}).get("mapped_service_refs") or 0) for r in rows)
            unmapped = sum(int((r or {}).get("unmapped") or (r or {}).get("unmapped_channel_ids") or 0) for r in rows)
        except Exception:
            pass
        if not mapped_ids and not unmapped:
            try:
                m = (activity_store.load().get("mapping") or {})
                mapped_ids = int(m.get("mapped_channel_ids") or 0)
                mapped_refs = int(m.get("mapped_service_refs") or 0)
                unmapped = int(m.get("unmapped_channel_ids") or 0)
            except Exception:
                pass
        return mapped_ids, mapped_refs, unmapped

    # ----------------------------------------------------------- painting
    def _set_card(self, idx, label, kind, progress):
        color = _STATE_COLORS.get(kind, theme.STATUS_GREY)
        self["card%d_status" % idx].setText(label)
        self["card%d_progress" % idx].setValue(max(0, min(100, int(progress))))
        # rc97: warnings are solid colour badges with dark text (readable on a
        # TV); GOOD stays a discreet green label so problems stand out.
        if kind == "good":
            self._set_fg("card%d_status" % idx, color)
            self._set_bg("card%d_status" % idx, theme.BADGE_BG)
        else:
            self._set_fg("card%d_status" % idx, theme.BG)
            self._set_bg("card%d_status" % idx, color)
        try:
            self["card%d_progress" % idx].instance.setForegroundColor(
                gRGB(int(_FILL_COLORS.get(kind, theme.PROGRESS_TRACK)[1:], 16)))
        except Exception:
            pass

    def _direct_card(self, idx, source_ids, rows):
        selected_rows = [rows.get(sid) or {} for sid in source_ids]
        online = sum(1 for r in selected_rows if r.get("ok"))
        stale = sum(1 for r in selected_rows if r.get("stale"))
        channels = sum(int(r.get("channels") or 0) for r in selected_rows)
        active = sum(int(r.get("active_channels") or 0) for r in selected_rows)
        programmes = sum(int(r.get("programmes") or 0) for r in selected_rows)
        coverage = (100.0 * active / channels) if channels else 0.0
        label, kind = self._card_state(online, len(source_ids), coverage, stale, github_direct_sync.is_running())
        self._set_card(idx, label, kind, coverage if online else 0)
        text = "%d of %d channels" % (active, channels) if channels else "No data yet"
        if online < len(source_ids) and len(source_ids) > 1:
            text += ", %d of %d feeds online" % (online, len(source_ids))
        self["card%d_left" % idx].setText(text)
        self["card%d_right" % idx].setText("{:,}".format(programmes) if programmes else "—")
        generated = [s for s in (self._iso_ts(r.get("generated")) for r in selected_rows) if s]
        # The oldest feed of the line decides, like the Out of date status.
        self["card%d_footer" % idx].setText(self._age(min(generated)) if generated else "—")
        return kind

    @staticmethod
    def _health_state(import_ok, has_import, tz_status, dups):
        """Badge for the import/system card. Optional System Check WARN rows
        (no local XML copies...) are not problems, so only real faults count."""
        if has_import and not import_ok:
            return "Failed", "bad"
        if str(tz_status or "").upper() == "FAIL" or dups:
            return "Check", "partial"
        if not has_import:
            return "No import", "partial"
        return "Good", "good"

    @staticmethod
    def _duration(seconds):
        try:
            seconds = int(float(seconds))
        except (TypeError, ValueError):
            return ""
        if seconds <= 0:
            return ""
        mins, secs = divmod(seconds, 60)
        return ("%dm %02ds" % (mins, secs)) if mins else ("%ds" % secs)

    def _health_card(self, sysc, imp, tz_label):
        tz_status = str((sysc.get("timezone") or {}).get("status") or "")
        dups = int(sysc.get("duplicate_owner_refs") or 0)
        import_ok = not imp or imp.get("ok", True)
        label, kind = self._health_state(import_ok, bool(imp), tz_status, dups)
        self._set_card(8, label, kind, {"good": 100, "partial": 60}.get(kind, 15))
        if not imp:
            big = "No import yet, press YELLOW"
        elif import_ok:
            took = self._duration(imp.get("elapsed"))
            big = "Last import OK" + (", took %s" % took if took else "")
        else:
            big = "Last import failed"
        self["card8_left"].setText(big)
        tz_text = "Time zone OK" if tz_status == "PASS" else ("Time zone wrong" if tz_status == "FAIL" else "Time %s" % tz_label)
        self["card8_subtitle"].setText("%s, %s" % (tz_text, ("%d duplicates" % dups) if dups else "no duplicates"))
        self["card8_right"].setText("{:,}".format(int(imp.get("imported_events") or 0)) if imp else "—")
        try:
            stamp = float(imp.get("timestamp") or 0)
        except (TypeError, ValueError):
            stamp = 0
        self["card8_footer"].setText(self._age(stamp) if stamp > 0 else "—")

    @staticmethod
    def _tz_label(sysc):
        tz_state = str((sysc.get("timezone") or {}).get("status") or "")
        if tz_state not in ("", "UNKNOWN", "CHECK"):
            return tz_state
        for item in sysc.get("checks") or []:
            if item.get("name") == "RECEIVER TIME ZONE":
                offset = int(item.get("utc_offset_minutes") or 0)
                hours, mins = divmod(abs(offset), 60)
                zone = str(item.get("zone") or "").replace("Etc/", "")
                utc_box = zone in ("", "UTC", "UCT", "GMT", "Universal", "Zulu", "GMT0", "GMT+0", "GMT-0", "Greenwich")
                return ("UTC%s%d%s" % ("+" if offset >= 0 else "-", hours, (":%02d" % mins) if mins else "")) if offset else ("UTC" if utc_box else "UTC+0")
        return "not checked"

    def _refresh_full(self, live=None):
        data = github_direct_sync.load() or {}
        rows = data.get("sources") or {}
        sources = github_direct_sync.DIRECT_SOURCES

        mapped, refs, unmapped = self._map_stats or (0, 0, 0)
        activity = activity_store.load()
        imp = activity.get("last_import") or {}
        cycle = activity.get("cycle") or {}
        imported = int(imp.get("imported_events") or 0)
        sysc = system_check.load_cache() or {}

        mon = data.get("id_monitor") or {}
        green_ids = red_ids = unknown_ids = 0
        for sid, _label, stem in sources:
            for row in mon.get(stem, []) or []:
                health = github_direct_sync.id_health(sid, row.get("id"), data=data)
                if health in ("OK", "WARNING"): green_ids += 1
                elif health == "NO_EPG": red_ids += 1
                else: unknown_ids += 1
        total_ids = green_ids + red_ids + unknown_ids

        try:
            enabled = self.config.get_native_import_schedule_enabled()
            hh, mm = self.config.get_native_import_time()
        except Exception:
            enabled, hh, mm = False, 0, 0
        next_value, next_note = self._next_import(enabled, hh, mm, time.time())
        import_ok = not imp or imp.get("ok", True)

        # rc98: totals are plain white; a colour here means "look at this".
        kpis = (
            ("Channels with a guide", "{:,}".format(refs) if refs else "—",
             ("%s EPG IDs linked" % "{:,}".format(mapped)) if mapped else "open Mapping to link them", theme.WHITE),
            ("Guide at the sources", ("%d%%" % int(100.0 * green_ids / total_ids)) if total_ids else "—",
             ("%d of %d channels" % (green_ids, total_ids)) if total_ids else "waiting for GitHub", theme.WHITE),
            ("Programmes", "{:,}".format(imported) if imp else "—", self._import_note(imp),
             theme.WHITE if import_ok else theme.STATUS_RED),
            ("Next import", next_value, next_note, theme.WHITE if enabled else theme.STATUS_ORANGE),
        )
        for idx, (title, value, note, color) in enumerate(kpis, 1):
            self["kpi%d_title" % idx].setText(title)
            self["kpi%d_value" % idx].setText(value)
            self["kpi%d_note" % idx].setText(note)
            self._set_fg("kpi%d_value" % idx, color)

        kinds = []
        for idx, (_title, _sub, ids) in enumerate(self.CARD_DEFS, 1):
            if ids:
                kinds.append(self._direct_card(idx, ids, rows))
        self._health_card(sysc, imp, self._tz_label(sysc))

        live = (live if live is not None else (self.manager.get_cycle_status() if self.manager else {})) or {}
        running = bool(live.get("running"))
        failed = (not import_ok) or (cycle and cycle.get("ok") is False)
        names = [title for title, _sub, ids in self.CARD_DEFS if ids]
        text, kind = self._headline(running, failed, kinds, names)
        self["headline"].setText(text)
        self._set_fg("headline", _STATE_COLORS[kind])
        self["headline_sub"].setText(self._headline_detail(kinds, names, red_ids))

        if running:
            pct = max(0, min(100, int(live.get("percent") or 0)))
            self["runtime_state"].setText("%s, %d%%" % (str(live.get("stage") or "Importing").capitalize(), pct))
            self["runtime_detail"].setText(str(live.get("detail") or "Working")[:120])
            self["runtime_progress"].setValue(pct)
            self["runtime_progress"].show()
            self._set_fg("runtime_state", theme.STATUS_YELLOW)
        elif failed:
            self["runtime_state"].setText("See Tools, Logs")
            self["runtime_detail"].setText(str(cycle.get("message") or imp.get("message") or "The last run reported an error")[:120])
            self["runtime_progress"].hide()
            self._set_fg("runtime_state", theme.STATUS_ORANGE)
        else:
            self["runtime_state"].setText("Ready")
            self._set_fg("runtime_state", theme.STATUS_GREEN)
            self["runtime_detail"].setText(self._ready_detail(cycle, imp))
            self["runtime_progress"].hide()

    @staticmethod
    def _ready_detail(cycle, imp):
        """Bottom line when idle: what the last run skipped, else what it did."""
        message = str((cycle or {}).get("message") or "")
        marker = "skipped unavailable:"
        if marker in message:
            return "Last run skipped: %s" % message.split(marker, 1)[1].strip()[:90]
        if imp:
            failed = int(imp.get("failed_events") or 0)
            return ("%d programmes could not be imported" % failed) if failed else "Last import finished with no errors"
        return "Press YELLOW to import the guide now"

    # --------------------------------------------------------- navigation
    def _nav_paint(self):
        on_menu = not self._card_focus
        for idx, name in enumerate(self._nav_widgets):
            active = idx == int(self._nav_index or 0)
            # The menu keeps a soft highlight while a source line has the focus.
            self._set_bg(name, (theme.LIST_SELECTED if on_menu else theme.LIST_SELECTED_IDLE) if active else theme.HEADER)
            self._set_fg(name, theme.WHITE if active else theme.MUTED_TEXT)
        self._paint_card_focus()

    def _paint_card_focus(self):
        """Move one highlight behind the focused line (a background colour
        change of the line itself is not repainted by every image)."""
        try:
            menu = self[self._nav_widgets[int(self._nav_index or 0)]].instance.position()
            self["menu_mark"].instance.move(ePoint(menu.x(), menu.y()))
            if self._painted_card != self._card_focus:
                self._paint_line_text(self._painted_card, False)
                self._paint_line_text(self._card_focus, True)
                self._painted_card = self._card_focus
            if not self._card_focus:
                self["menu_mark"].show(); self["row_focus"].hide(); self["row_mark"].hide()
                return
            pos = self["card%d_bg" % self._card_focus].instance.position()
            self["menu_mark"].hide()
            for name in ("row_focus", "row_mark"):
                self[name].instance.move(ePoint(pos.x(), pos.y()))
                self[name].show()
        except Exception:
            log.exception("Line focus paint failed")

    def _paint_line_text(self, idx, focused):
        """The letters are smoothed towards the widget background colour, so
        it has to follow the highlight or small text looks thin on a TV."""
        if not idx:
            return
        back = theme.LIST_SELECTED if focused else theme.CARD
        for part in ("title", "subtitle", "right", "footer"):
            self._set_bg("card%d_%s" % (idx, part), back)
        self._set_fg("card%d_subtitle" % idx, theme.WHITE if focused else theme.DIM_TEXT)

    @staticmethod
    def card_move(focus, key, count=8, last=1):
        """Next focus for an arrow key: 0 = left menu, 1..count = a source."""
        focus = int(focus or 0)
        if key == "left":
            return 0
        if focus == 0:
            return max(1, min(int(last or 1), count)) if key == "right" else 0
        if key == "down":
            return focus % count + 1
        if key == "up":
            return (focus - 2) % count + 1
        return focus

    def _move(self, key):
        self._card_focus = self.card_move(self._card_focus, key, len(self.CARD_DEFS), self._last_card)
        if self._card_focus:
            self._last_card = self._card_focus
        self._nav_paint()

    def _menu_step(self, step):
        self._nav_index = (int(self._nav_index or 0) + step) % len(self._nav_widgets)
        self._nav_paint()

    def _move_up(self):
        return self._move("up") if self._card_focus else self._menu_step(-1)

    def _move_down(self):
        return self._move("down") if self._card_focus else self._menu_step(1)

    def _nav_left(self):
        self._move("left")

    def _nav_right(self):
        self._move("right")

    def _back(self):
        if self._card_focus:
            self._card_focus = 0
            self._nav_paint()
            return
        self.close()

    def _ok(self):
        if self._card_focus:
            return self.open_card(self._card_focus)
        self._nav_activate()

    def open_card(self, idx):
        try:
            title, _sub, ids = self.CARD_DEFS[int(idx) - 1]
        except (IndexError, ValueError, TypeError):
            return
        try:
            if not ids:
                return self.open_system_check()
            from .id_monitor import DirectIdMonitorScreen
            self.session.open(DirectIdMonitorScreen, self.config, source_ids=ids, title=title)
        except Exception:
            log.exception("Unable to open the IDs of %s", title)

    def _nav_open(self, index):
        self._card_focus = 0
        self._nav_index = max(0, min(int(index), len(self._nav_widgets) - 1))
        self._nav_paint()
        self._nav_activate()

    def _nav_activate(self):
        actions = (self._force_refresh, self.open_guide, self.open_sources, self.open_channel_mapping,
                   self.open_tools, self.open_settings)
        try:
            actions[int(self._nav_index or 0)]()
        except Exception:
            log.exception("Dashboard tab activation failed")

    def _force_refresh(self):
        self._refresh_token = None
        self._map_stats_stamp = None
        self._refresh()

    # rc89: everything that used to hide behind Settings > BLUE in one list.
    TOOLS = (
        ("Import all sources now", "import"),
        ("Repair GitHub feed addresses (agent)", "url_repair"),
        ("Import progress & history", "native_import"),
        ("System check", "system"),
        ("Channels without a guide", "zero"),
        ("Duplicate / shared channel IDs", "duplicates"),
        ("Check for plugin update", "update"),
        ("Logs & about", "logs"),
    )

    def open_tools(self):
        from Screens.ChoiceBox import ChoiceBox
        self.session.openWithCallback(self._tool_selected, ChoiceBox, title="EPG Manager tools",
                                      list=list(self.TOOLS))

    def _tool_selected(self, answer):
        if not answer:
            return
        action = {
            "import": self.run_cycle, "native_import": self.open_native_import,
            "url_repair": self.open_url_repair,
            "system": self.open_system_check, "zero": self.open_zero_epg,
            "duplicates": lambda: self.session.open(DuplicateAuditScreen, self.config),
            "update": self.open_online_update, "logs": self.open_logs,
        }.get(answer[1])
        if action:
            try:
                action()
            except Exception:
                log.exception("Tool %s failed to open", answer[1])

    def open_guide(self):
        try:
            from .guide import EPGManagerGuideScreen
            self.session.open(EPGManagerGuideScreen, self.config)
        except Exception:
            log.exception("Unable to open the guide")

    def open_url_repair(self):
        from .url_repair import URLRepairScreen
        self.session.open(URLRepairScreen, self.config)

    def open_duplicates(self):
        from .channel_mapping import ChannelMappingScreen
        self.session.open(ChannelMappingScreen, self.config, True, self.manager, initial_filter="conflicts")

    def open_zero_epg(self):
        from .channel_mapping import ChannelMappingScreen
        self.session.open(ChannelMappingScreen, self.config, True, self.manager, initial_filter="no_future")

    def run_cycle(self):
        started = self.manager.run_fast_import_async(on_complete=lambda _result: None)
        if not started:
            self.session.open(MessageBox, "EPG Manager is already busy.", MessageBox.TYPE_INFO, timeout=3)
        else:
            self.session.open(MessageBox, "Import started. Progress shows at the bottom of this screen.",
                              MessageBox.TYPE_INFO, timeout=3)

    def open_system_check(self):
        from .system_check import SystemCheckScreen
        self.session.open(SystemCheckScreen, self.config)

    def open_github_sync(self):
        from .github_sync import GitHubSyncScreen
        self.session.open(GitHubSyncScreen, self.manager, self.config)

    def open_sources(self):
        try:
            from .native_sources import SmartSourcesScreen
            self.session.open(SmartSourcesScreen, self.manager, self.config)
        except Exception:
            log.exception("Unable to open Sources catalogue")
            self.open_github_sync()

    def open_status(self):
        from .status import EPGStatusScreen
        self.session.open(EPGStatusScreen, self.manager, self.config)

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

    def open_native_import(self):
        from .native_import import NativeImportScreen
        self.session.open(NativeImportScreen, self.config, self.manager)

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


for _screen in (DuplicateAuditScreen, EPGManagerMainScreen):
    try:
        _screen.skin = adapt_skin(_screen.skin)
    except Exception:
        pass


def _unique_mapping_rows(index):
    rows = []
    seen_native = set()
    for row in ((index or {}).get("sources") or {}).values():
        row = row or {}
        path = str(row.get("map_path") or "")
        if path and row.get("official") and row.get("provider") == "RYTEC":
            if path in seen_native:
                continue
            seen_native.add(path)
        rows.append(row)
    return rows


def open_diagnostics_menu(session, config):
    """One entry point for system checks, logs and shared source-ID inspection."""
    from Screens.ChoiceBox import ChoiceBox
    def selected(answer):
        if not answer: return
        if answer[1] == "system":
            from .system_check import SystemCheckScreen
            session.open(SystemCheckScreen, config)
        elif answer[1] == "logs":
            from .screens import LogsAboutScreen
            session.open(LogsAboutScreen, config)
        elif answer[1] == "shared":
            session.open(DuplicateAuditScreen, config)
    session.openWithCallback(selected, ChoiceBox, title="Diagnostics",
        list=[("System check", "system"), ("Logs / About", "logs"),
              ("Shared source IDs", "shared")])
