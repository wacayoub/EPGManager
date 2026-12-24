# -*- coding: utf-8 -*-
"""rc103: Guide sources, by country, with suggestions made from your channels.
rc107: IDs on and off, and the logo and meter of the selected source."""
from __future__ import print_function


from enigma import eTimer
from Screens.MessageBox import MessageBox
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap

from . import cinema, theme
from .compat import adapt_skin
from ..core import auto_fix, auto_readiness, github_direct_sync, source_board, source_catalog, source_fast_status, source_logo
from ..core.source_preferences import SourcePreferences
from ..core.logger import get_logger
from ..core import i18n
from ..core.i18n import T, num

log = get_logger(__name__)
_TINT = {"good": theme.STATUS_GREEN, "late": theme.STATUS_ORANGE, "bad": theme.STATUS_RED, "unknown": theme.MUTED_TEXT}
MAX_TIPS = 4
DIAL_STEPS = 30            # pictures dial0 (empty) to dial30 (full)
ON_COLOR, OFF_COLOR = "#6CF0A8", "#FF9AA6"
METER = ("dial", "logo", "chip", "percent", "ids_on", "ids_off")


class GuideSourcesScreen(cinema.PanelScreen):
    ROWS, STEP, ART = 9, 84, "setting"
    skin = cinema.panel_skin("EPGManagerSources", "Guide sources", 9, 84, 76, (
        ("red", 90, 220, theme.BTN_RED), ("green", 330, 400, theme.BTN_GREEN), ("yellow", 750, 340, theme.BTN_YELLOW))).replace(
        "</screen>",
        cinema.picture("dial", 1250, 700, 196, 196, 2) + cinema.picture("logo", 1293, 760, 110, 66, 3) +
        cinema.picture("chip", 1309, 864, 78, 34, 3) +
        cinema.text("percent", 1303, 863, 90, 34, 22, back="#100D1C", align="center", z=4, bold=True) +
        cinema.text("ids_on", 1480, 730, 350, 66, 46, ON_COLOR, bold=True) +
        cinema.text("ids_off", 1480, 800, 350, 66, 46, OFF_COLOR, bold=True) + "</screen>")

    def __init__(self, session, manager, config=None):
        cinema.PanelScreen.__init__(self, session, T("Guide sources"), (("red", T("Back")), ("green", ""), ("yellow", "")))
        self.skinName = ["EPGManagerSources"]
        self.manager, self.config = manager, config
        for name in METER:
            self[name] = Pixmap() if name in ("dial", "logo", "chip") else Label("")
        self.preferences = SourcePreferences()
        self.catalogue = [x for x in source_catalog.all_sources() if x.get("id")]
        self.country = None          # None = the countries, else the open one
        self._home_index = 0
        self._changed = False
        self._loading = None
        self._read()
        self["actions"] = ActionMap(["OkCancelActions", "ColorActions", "DirectionActions"], {
            "cancel": self.back, "red": self.back, "ok": self.ok, "green": self.green, "yellow": self.load_now,
            "up": lambda: self.go(-1), "down": lambda: self.go(1), "left": self.back, "right": self.open_country}, -1)
        self._timer = eTimer()
        cb = self._timer.callback if hasattr(self._timer, "callback") else self._timer.timeout.get()
        cb.append(self._tick)
        self._timer.start(1500, False)
        self.onClose.append(self._timer.stop)
        github_direct_sync.sync_async(force=False, min_age=60)
        self._check_status()

    # ---- data --------------------------------------------------------
    def _read(self):
        state = auto_fix.load_state()
        self.used = dict((str(k), int(v)) for k, v in (state.get("used") or {}).items())
        self.advice = state.get("advice") or []
        self.direct = (github_direct_sync.load() or {}).get("sources") or {}
        self.fast = source_fast_status.all_rows() or {}
        self._sort()

    def _sort(self):
        self.selected = set(self.preferences.selected_catalogue_ids())
        self.tips = source_board.suggestions(self.catalogue, self.selected, self.advice)
        self.groups = source_board.groups(self.catalogue, self.selected, self.used)

    def _check_status(self):
        """Ask the online sources if they answer (no guide is downloaded)."""
        old = [x["id"] for x in self.catalogue if x["id"] in self.selected and x["id"] not in self.direct
               and not source_fast_status.fresh(x["id"], 15 * 60)]
        if old:
            try:
                auto_readiness.refresh_sources_async(self.config, old, on_complete=lambda _rows: None, max_workers=2)
            except Exception:
                log.exception("Source status check failed")

    def _tick(self):
        live = (self.manager.get_cycle_status() if self.manager else {}) or {}
        if live.get("running"):
            self["status"].setText("%d%%  %s" % (int(live.get("percent") or 0), i18n.progress(live)))
        elif self._loading:
            self["status"].setText(T("%s is loaded") % self._loading if live.get("result", {}) and (live.get("result") or {}).get("ok")
                                   else T("%s could not be loaded") % self._loading)
            self._loading = None
        elif self._changed:
            self["status"].setText(T("Update now on Home loads your changes"))
        stamp = (source_fast_status._sig(), github_direct_sync.is_running())
        if stamp != getattr(self, "_seen", None):
            self._seen = stamp
            self._read()
            self.paint_list()

    # ---- list --------------------------------------------------------
    def _open_items(self):
        # Keep the order while the user turns sources on and off.
        return self._order

    def list_rows(self):
        if self.country is None:
            out = [(T("Turn on %s") % source_board.label_of(item), T("+%s channels") % num(count), theme.STATUS_GREEN)
                   for item, count, _names in self.tips[:MAX_TIPS]]
            for name, items, on, _used in self.groups:
                ids = source_board.counts(self.direct, set(x["id"] for x in items) & self.selected)
                out.append((T(name), "%d ON, %d OFF" % ids if any(ids) else T("%d of %d on") % (on, len(items)),
                            None if on else theme.MUTED_TEXT))
            return out
        out = []
        for item in self._open_items():
            on = item["id"] in self.selected
            word, kind = source_board.health(item, self.direct, self.fast)
            ids = source_board.counts(self.direct, (item["id"],))
            if on and kind in ("good", "late") and any(ids):
                out.append((source_board.label_of(item), "%d ON, %d OFF" % ids, _TINT[kind]))
                continue
            out.append((source_board.label_of(item), (T("On") + ", " + word.lower()) if on and kind != "unknown" else T("On") if on else T("Off"),
                        _TINT[kind] if on else theme.MUTED_TEXT))
        return out

    def explain(self):
        self._key("green", T("Turn on all suggestions") if self.country is None and self.tips else "")
        self._key("yellow", "")
        if self.country is None:
            tips = self.tips[:MAX_TIPS]
            if self._index < len(tips):
                item, count, names = tips[self._index]
                return T("Suggestion"), "%s\n\n%s%s\n\n%s" % (
                    T("%s of your channels have no guide, and this source has them:") % num(count), ", ".join(names),
                    "..." if count > len(names) else "", T("OK turns it on. The guide comes with the next update."))
            name, items, on, used = self.groups[self._index - len(tips)]
            words = [T("%d of %d sources are on.") % (on, len(items))]
            if used:
                words.append(T("At least %s of your channels use them.") % num(used))
            bad = [source_board.label_of(x) for x in items if x["id"] in self.selected
                   and source_board.health(x, self.direct, self.fast)[1] in ("late", "bad")]
            if bad:
                words.append(T("Late or empty: %s.") % ", ".join(bad[:6]))
            return T(name), "\n\n".join(words + [T("OK shows them.")])
        item = self._open_items()[self._index]
        on = item["id"] in self.selected
        self._key("yellow", T("Load it now") if on else "")
        self._key("green", T("See its channels") if item["id"] in self.direct else "")
        tip = dict((x[0]["id"], x[1]) for x in self.tips).get(item["id"])
        return source_board.label_of(item), source_board.describe(item, on, self.direct, self.fast, self.used, tip) + \
            "\n\n" + (T("OK turns it off.") if on else T("OK turns it on."))

    def paint_list(self):
        cinema.PanelScreen.paint_list(self)
        self._paint_meter()

    def _paint_meter(self):
        """Logo, ring and IDs of the selected source."""
        sid = self._open_items()[self._index]["id"] if self.country is not None else None
        on, off = source_board.counts(self.direct, (sid,))
        for name in METER:
            (self[name].show if on + off else self[name].hide)()
        if not on + off:
            return
        step, percent = source_board.dial(on, on + off, DIAL_STEPS)
        cinema.load(self, "dial", "dial%d" % step)
        cinema.load(self, "chip", "percent")
        self["percent"].setText("%d%%" % percent)
        self["ids_on"].setText("%d ON" % on)
        self["ids_off"].setText("%d OFF" % off)
        if self._logo != sid:
            self._logo = sid
            if not cinema.load_file(self, "logo", self._logo_path(sid)):
                cinema.load(self, "logo", "reel")

    _logo, _logos = None, {}         # the paths are kept while Enigma2 runs

    def _logo_path(self, sid):
        if sid not in self._logos:
            try:
                from ..core.mapping_store import MappingStore
                self._logos[sid] = source_logo.find(sid, lambda: MappingStore().all_readonly())
            except Exception:
                log.debug("No logo for %s", sid, exc_info=True)
                self._logos[sid] = ""
        return self._logos[sid]

    # ---- keys --------------------------------------------------------
    def _key(self, name, text):
        self["key_" + name].setText(text)
        (self["key_%s_bar" % name].show if text else self["key_%s_bar" % name].hide)()

    def ok(self):
        if self.country is not None:
            return self._switch(self._open_items()[self._index]["id"])
        if self._index < len(self.tips[:MAX_TIPS]):
            return self._switch(self.tips[self._index][0]["id"])
        self.open_country()

    def open_country(self):
        tips = len(self.tips[:MAX_TIPS])
        if self.country is None and self._index >= tips:
            self._home_index = self._index
            self.country, self._order = self.groups[self._index - tips][:2]
            self._order = list(self._order)
            self._index = self._first = 0
            self["title"].setText(T(self.country))
            self.paint_list()

    def back(self):
        if self.country is None:
            return self.close()
        self.country, self._index, self._first = None, self._home_index, 0
        self["title"].setText(T("Guide sources"))
        self._sort()
        self.paint_list()

    def _switch(self, source_id):
        self.preferences.toggle_catalogue(source_id, save=True)
        self._changed = True
        if self.country is None:
            self._sort()
        else:
            self.selected = set(self.preferences.selected_catalogue_ids())
        self.paint_list()

    def green(self):
        if self.country is None:
            return self.accept_all()
        item = self._open_items()[self._index]
        if item["id"] in self.direct:
            from .id_monitor import DirectIdMonitorScreen
            self.session.open(DirectIdMonitorScreen, self.config, source_ids=(item["id"],), title=source_board.label_of(item))

    def accept_all(self):
        if self.country is None and self.tips:
            total = sum(x[1] for x in self.tips)
            self.session.openWithCallback(
                self._accept_confirmed, MessageBox,
                T("Turn on %d sources?") % len(self.tips) + "\n\n" + T("%s of your channels get a guide. The daily update takes longer.") % num(total),
                MessageBox.TYPE_YESNO, default=True)

    def _accept_confirmed(self, yes):
        if yes:
            self.preferences.set_selected_catalogue_ids(
                list(self.preferences.selected_catalogue_ids()) + [x[0]["id"] for x in self.tips], save=True)
            self._changed = True
            self._index = self._first = 0
            self._sort()
            self.paint_list()

    def load_now(self):
        if self.country is None:
            return
        item = self._open_items()[self._index]
        if item["id"] not in self.selected:
            return
        if not self.manager.run_catalogue_import_async(item["id"], on_complete=lambda _result: None):
            self.session.open(MessageBox, T("An update is already running."), MessageBox.TYPE_INFO, timeout=3)
            return
        self._loading = source_board.label_of(item)


GuideSourcesScreen.skin = adapt_skin(GuideSourcesScreen.skin)
