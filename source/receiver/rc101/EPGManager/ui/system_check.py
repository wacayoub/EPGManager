# -*- coding: utf-8 -*-
from __future__ import print_function

import threading
from Screens.Screen import Screen
from Screens.MessageBox import MessageBox
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.MenuList import MenuList
from Components.ProgressBar import ProgressBar

from . import theme
from .compat import adapt_skin
from ..core import system_check


class SystemCheckScreen(Screen):
    skin = ("""
    <screen name="SystemCheckScreen" position="0,0" size="1920,1080" title="EPGManager System Check" backgroundColor="%(BG)s" flags="wfNoBorder">
      <widget name="head" position="0,0" size="1920,106" backgroundColor="%(PANEL)s" />
      <widget name="title" position="44,18" size="760,42" font="%(HEADING)s;34" foregroundColor="%(WHITE)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="summary" position="820,20" size="1035,38" font="Regular;23" halign="right" foregroundColor="%(MUTED_TEXT)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="hint" position="46,67" size="1780,26" font="Regular;17" foregroundColor="%(DIM_TEXT)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="progress" position="45,112" size="1830,8" borderWidth="0" backgroundColor="%(PROGRESS_TRACK)s" foregroundColor="%(ACCENT_SECONDARY)s" />
      <widget name="list" position="44,142" size="1832,778" font="Regular;27" itemHeight="60" scrollbarMode="showOnDemand" backgroundColor="%(PANEL_ALT)s" foregroundColorSelected="%(WHITE)s" backgroundColorSelected="%(LIST_SELECTED)s" />
      <widget name="detail" position="47,932" size="1825,45" font="Regular;18" foregroundColor="%(MUTED_TEXT)s" backgroundColor="%(BG)s" transparent="1" />
      <widget name="footer" position="0,990" size="1920,90" backgroundColor="%(FOOTER_PANEL)s" />
      <widget name="key_red" position="42,1008" size="290,52" font="Regular;23" foregroundColor="%(WHITE)s" backgroundColor="%(FOOTER_PANEL)s" transparent="1" />
      <widget name="key_green" position="350,1008" size="390,52" font="Regular;23" foregroundColor="%(WHITE)s" backgroundColor="%(FOOTER_PANEL)s" transparent="1" />
      <widget name="key_yellow" position="760,1008" size="430,52" font="Regular;23" foregroundColor="%(WHITE)s" backgroundColor="%(FOOTER_PANEL)s" transparent="1" />
      <widget name="key_blue" position="1210,1008" size="500,52" font="Regular;23" foregroundColor="%(WHITE)s" backgroundColor="%(FOOTER_PANEL)s" transparent="1" />
    </screen>""") % theme.__dict__

    def __init__(self, session, config=None):
        Screen.__init__(self, session)
        self.config = config
        self.report = system_check.load_cache() or {}
        self.running = False
        self["head"] = Label(""); self["footer"] = Label("")
        self["title"] = Label("Check the receiver")
        self["summary"] = Label("Not checked yet")
        self["hint"] = Label("Clock, time zone, sources and duplicates. This check only reads, it changes nothing.")
        self["progress"] = ProgressBar(); self["progress"].setValue(0)
        self["list"] = MenuList([])
        self["detail"] = Label("")
        self["key_red"] = Label("Back")
        self["key_green"] = Label("Check now")
        self["key_yellow"] = Label("Save a report")
        self["key_blue"] = Label("Source channels")
        self["actions"] = ActionMap(["OkCancelActions","ColorActions"], {
            "cancel": self.close, "red": self.close, "green": self.run_check,
            "yellow": self.export_diagnostic, "blue": self.open_id_health,
            "ok": self.show_selected,
        }, -1)
        self._paint(self.report)

    @staticmethod
    def plain_rows(report):
        """[(text, check or None)] in plain words. A source is only a problem
        when it sends no programmes: optional local copies are not needed."""
        report = report or {}
        rows, good, late = [], 0, []
        checks = report.get("checks") or []
        for item in checks:
            if not item.get("source_id"):
                continue
            if str(item.get("status") or "").upper() == "FAIL":
                late.append((item.get("name"), item))
            else:
                good += 1
        if good or late:
            rows.append(("Good      %d of %d guide sources send programmes" % (good, good + len(late)), None))
        for name, item in late:
            rows.append(("Late       %s sends no programmes right now. It comes back by itself." % name, item))
        if checks:
            linked, dup = int(report.get("mapped_refs") or 0), int(report.get("duplicate_owner_refs") or 0)
            rows.append(("Good      Your channels are linked to their guides" if linked
                         else "Problem  No channel is linked to a guide yet. Press Update now on Home.", None))
            rows.append(("Problem  %d channels have two guides. Open My channels to choose one." % dup if dup
                         else "Good      No channel has two guides", None))
        for item in checks:
            status = str(item.get("status") or "").upper()
            if item.get("name") == "TIMEZONE / NOW":
                rows.append(("Problem  The programme times do not match the clock. Check the time zone of the receiver."
                             if status == "FAIL" else "Good      No time shift was found in the programmes", item))
            elif item.get("name") == "RECEIVER TIME ZONE":
                rows.append(("Info        Time zone of the receiver: %s" % (item.get("detail") or "unknown"), item))
        return rows

    def _paint(self, report):
        self._rows = self.plain_rows(report)
        self["list"].setList([x[0] for x in self._rows] or ["Press GREEN to start the first check"])
        problems = sum(1 for x in self._rows if x[0].startswith("Problem"))
        self["summary"].setText("" if not self._rows else ("%d thing%s to look at" % (problems, "" if problems == 1 else "s"))
                                if problems else "Everything works")
        self["progress"].hide()
        self["detail"].setText("")

    def run_check(self):
        if self.running:
            self.session.open(MessageBox, "A check is already running.", MessageBox.TYPE_INFO, timeout=2)
            return
        self.running = True
        self["summary"].setText("Checking…")
        self["progress"].show()
        self["progress"].setValue(15)
        self["key_green"].setText("Checking…")
        def worker():
            try:
                report = system_check.run(self.config)
                error = ""
            except Exception as exc:
                report = {}; error = str(exc)
            def done():
                self.running = False
                self["key_green"].setText("Check now")
                if error:
                    self["summary"].setText("Failed: %s" % error[:100])
                    self["progress"].setValue(10)
                    return
                self.report = report
                self._paint(report)
            try:
                from twisted.internet import reactor
                reactor.callFromThread(done)
            except Exception:
                done()
        threading.Thread(target=worker, name="EPGM-SystemCheck", daemon=True).start()

    def export_diagnostic(self):
        if self.running:
            self.session.open(MessageBox, "Wait until the check has finished.", MessageBox.TYPE_INFO, timeout=2)
            return
        try:
            path = system_check.export_report(self.report or system_check.load_cache())
            self.session.open(MessageBox, "The report is saved here:\n%s" % path,
                              MessageBox.TYPE_INFO, timeout=7)
        except Exception as exc:
            self.session.open(MessageBox, "The report could not be saved:\n%s" % exc, MessageBox.TYPE_ERROR)

    def open_id_health(self):
        from .id_monitor import DirectIdMonitorScreen
        self.session.open(DirectIdMonitorScreen, self.config)

    def show_selected(self):
        try:
            item = self._rows[int(self["list"].getSelectedIndex())][1]
            if not item:
                return
            self.session.open(MessageBox, "%s\n\n%s" % (item.get("name") or "Check", item.get("detail") or ""), MessageBox.TYPE_INFO)
        except Exception:
            pass

try:
    SystemCheckScreen.skin = adapt_skin(SystemCheckScreen.skin)
except Exception:
    pass
