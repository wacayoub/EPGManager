# -*- coding: utf-8 -*-
"""rc90 URL Repair Agent screen (Tools > Repair broken source addresses)."""
from __future__ import print_function

import time

from enigma import eTimer
from Screens.Screen import Screen
from Screens.MessageBox import MessageBox
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.MenuList import MenuList

from . import theme
from .compat import adapt_skin
from ..core import url_repair

_LABELS = {
    "repaired": "FIXED", "replaced": "MERGED", "reordered": "MIRROR", "ok_mirror_down": "OK",
    "ok": "OK", "dead": "DEAD", "error": "ERROR",
}
_PROVIDERS = {"OPENEPG": "OpenEPG", "EPGSHARE": "EPGShare", "RYTEC": "Rytec", "AZMAN": "Rytec",
              "KOALA": "Koala", "EPG SCRAPERS": "EPG Manager"}
_ORDER = {"repaired": 0, "replaced": 1, "dead": 2, "error": 3, "reordered": 4, "ok_mirror_down": 5, "ok": 6}


def _source_name(source_id):
    try:
        from ..core import source_catalog
        return (source_catalog.by_catalogue_id().get(source_id) or {}).get("name") or source_id
    except Exception:
        return source_id


def report_rows(report, show_ok=False):
    """Plain text lines for the list, problems and fixes first."""
    rows = []
    results = sorted((report or {}).get("results") or [],
                     key=lambda r: (_ORDER.get(r.get("status"), 9), str(r.get("provider")), str(r.get("name"))))
    for res in results:
        status = res.get("status")
        if status in ("ok", "ok_mirror_down") and not show_ok:
            continue
        label = _LABELS.get(status, str(status).upper())
        provider = _PROVIDERS.get(str(res.get("provider") or "").upper(), str(res.get("provider") or "").title())
        name = "%s %s" % (provider, res.get("name") or res.get("id"))
        if status == "repaired":
            detail = "%s  (%s)" % (res.get("note"), res.get("found_by"))
        elif status == "replaced":
            detail = "same guide as %s %s now" % (provider, res.get("replaced_by_name") or _source_name(res.get("replaced_by")))
        elif status == "reordered":
            detail = res.get("note") or "working mirror first"
        elif status == "dead":
            detail = "no working address found — source left unchanged"
        elif status == "ok_mirror_down":
            detail = "%d backup mirror(s) down" % len(res.get("dead") or [])
        else:
            detail = res.get("note") or ""
        rows.append("%-7s %s  —  %s" % (label, name, detail))
    ids = (report or {}).get("ids") or {}
    for move in ids.get("moves") or []:
        rows.append("ID FIX  %s %s  —  dead ID %s -> %s %s, %d channel%s (%s)" % (
            _source_name(move.get("sid")), move.get("name"), move.get("cid"), _source_name(move.get("to_sid")),
            move.get("to_cid"), len(move.get("refs") or []), "" if len(move.get("refs") or []) == 1 else "s",
            move.get("how")))
    for item in ids.get("unresolved") or [] if show_ok else []:
        rows.append("DEAD ID %s %s  —  %s (%d channel%s)" % (
            _source_name(item.get("sid")), item.get("name") or item.get("cid"), item.get("why"),
            int(item.get("channels") or 0), "" if int(item.get("channels") or 0) == 1 else "s"))
    return rows


def report_summary(report):
    counts = (report or {}).get("counts") or {}
    swaps = (report or {}).get("swaps") or {}
    text = "%d checked • %d fixed • %d merged • %d mirrors reordered • %d dead" % (
        int((report or {}).get("checked") or 0), counts.get("repaired", 0), counts.get("replaced", 0),
        counts.get("reordered", 0), counts.get("dead", 0))
    if swaps:
        text += " • %d selection%s switched" % (len(swaps), "" if len(swaps) == 1 else "s")
    ids = (report or {}).get("ids") or {}
    if ids:
        text += " • IDs: %d moved, %d without replacement" % (len(ids.get("moves") or []),
                                                             len(ids.get("unresolved") or []))
    return text


class URLRepairScreen(Screen):
    skin = ("""
    <screen name="EPGManagerURLRepair" position="0,0" size="1920,1080" title="URL Repair Agent" backgroundColor="%(BG)s" flags="wfNoBorder">
      <widget name="head" position="0,0" size="1920,120" backgroundColor="%(PANEL)s" />
      <widget name="title" position="46,16" size="900,46" font="%(HEADING)s;36" foregroundColor="%(WHITE)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="summary" position="46,70" size="1830,34" font="Regular;22" foregroundColor="%(STATUS_GREEN)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="hint" position="46,134" size="1830,30" font="Regular;20" foregroundColor="%(DIM_TEXT)s" backgroundColor="%(BG)s" transparent="1" />
      <widget name="list" position="44,176" size="1832,800" font="Regular;22" itemHeight="44" scrollbarMode="showOnDemand" foregroundColor="%(TEXT)s" backgroundColor="%(PANEL_ALT)s" foregroundColorSelected="%(WHITE)s" backgroundColorSelected="%(NAV_ACTIVE)s" />
      <widget name="footer" position="0,1000" size="1920,80" backgroundColor="%(FOOTER_PANEL)s" />
      %(KEYS)s
    </screen>""") % dict(theme.__dict__, KEYS=(
        theme.key_bar_skin("key_red", 34, 1015, 300, 48, theme.BTN_RED, 22) +
        theme.key_bar_skin("key_green", 350, 1015, 460, 48, theme.BTN_GREEN, 22) +
        theme.key_bar_skin("key_yellow", 826, 1015, 460, 48, theme.BTN_YELLOW, 22) +
        theme.key_bar_skin("key_blue", 1302, 1015, 580, 48, theme.BTN_BLUE, 22)))

    def __init__(self, session, config=None):
        Screen.__init__(self, session)
        self.skinName = ["EPGManagerURLRepair"]
        self.config = config
        self._show_ok = False
        self["head"] = Label(""); self["footer"] = Label("")
        self["title"] = Label("URL REPAIR AGENT")
        self["summary"] = Label("")
        self["hint"] = Label("Checks the EPG Manager GitHub feeds only (other providers are never changed): dead addresses and dead channel IDs. "
                             "Manual mappings are never touched. Runs on this receiver.")
        self["list"] = MenuList([])
        for color, text in (("red", "Back"), ("green", "Scan & repair GitHub feeds"),
                            ("yellow", "Selected sources only"), ("blue", "More")):
            self["key_%s_bar" % color] = Label("")
            self["key_%s" % color] = Label(text)
        self["actions"] = ActionMap(["OkCancelActions", "ColorActions"], {
            "cancel": self.close, "red": self.close,
            "green": lambda: self._start(False), "yellow": lambda: self._start(True),
            "blue": self._more, "ok": self._toggle_ok,
        }, -1)
        self._timer = eTimer()
        cb = self._timer.callback if hasattr(self._timer, "callback") else self._timer.timeout.get()
        cb.append(self._poll)
        self.onClose.append(self._timer.stop)
        self.onLayoutFinish.append(self._show_last)

    def _show_last(self):
        report = (url_repair.load().get("last_report") or {})
        if url_repair.status().get("running"):
            self._timer.start(700, False)
        elif report:
            self._paint(report, "Last scan %s" % time.strftime("%d/%m %H:%M", time.localtime(report.get("time") or 0)))
        else:
            self["summary"].setText("Not run yet — press GREEN to check the GitHub feeds (about 10 s)")
            self["list"].setList(["Press GREEN to check the EPG Manager GitHub feeds now."])

    def _start(self, selected_only):
        if not url_repair.start_async(selected_only):
            self.session.open(MessageBox, "The agent is already running.", MessageBox.TYPE_INFO, timeout=3)
            return
        self["summary"].setText("Scanning...")
        self["list"].setList([])
        self._timer.start(700, False)

    def _poll(self):
        st = url_repair.status()
        if st.get("running"):
            self["summary"].setText("Scanning %d / %d  •  %s" % (st.get("done") or 0, st.get("total") or 0,
                                                                  st.get("current") or ""))
            return
        self._timer.stop()
        report = st.get("report") or {}
        if report.get("error"):
            self["summary"].setText("Agent stopped: %s" % report["error"])
            return
        self._paint(report, "Done")

    def _paint(self, report, prefix):
        self._report = report
        self["summary"].setText("%s  •  %s" % (prefix, report_summary(report)))
        rows = report_rows(report, self._show_ok)
        self["list"].setList(rows or ["Every GitHub feed address and used ID works. Nothing to fix."])

    def _toggle_ok(self):
        self._show_ok = not self._show_ok
        report = getattr(self, "_report", None) or url_repair.load().get("last_report")
        if report:
            self._paint(report, "Showing all" if self._show_ok else "Problems and fixes")

    def _more(self):
        from .cinema import MenuScreen as ChoiceBox
        self.session.openWithCallback(self._more_done, ChoiceBox, title="URL Repair Agent",
                                      list=[("Show all sources / only problems (OK)", "toggle"),
                                            ("Undo all repairs", "undo")])

    def _more_done(self, answer):
        if answer and answer[1] == "toggle":
            self._toggle_ok()
        elif answer and answer[1] == "undo":
            self._ask_undo()

    def _ask_undo(self):
        self.session.openWithCallback(self._undo, MessageBox,
                                      "Forget every address the agent fixed, give moved channels back to their old IDs and use the original catalogue again?",
                                      MessageBox.TYPE_YESNO)

    def _undo(self, answer):
        if answer:
            count = url_repair.undo()
            url_repair.refresh_catalogue()
            self["summary"].setText("%d repairs undone. Original addresses and IDs restored." % count)


try:
    URLRepairScreen.skin = adapt_skin(URLRepairScreen.skin)
except Exception:
    pass
