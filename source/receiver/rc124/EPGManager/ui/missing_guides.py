# -*- coding: utf-8 -*-
"""rc117: My channels, the missing guides: the plugin searches a guide for
every channel without one, the user looks at the list and saves it with GREEN."""
from __future__ import print_function

import time

from enigma import eTimer
from Screens.MessageBox import MessageBox
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap

from . import cinema, theme
from .compat import adapt_skin
from .satellites import rows_of
from ..core import doctor, guide_check, guide_now, missing_guides, source_catalog, web_search
from ..core.logger import get_logger
from ..core.i18n import T, num

log = get_logger(__name__)
WITHOUT = (guide_check.NONE, guide_check.OFF, guide_check.EMPTY)
WAIT_WEB = 40               # seconds for the list of the internet
BAR = 1740


def _room_for_the_mark(skin):
    """The sign of a selected channel stands at the end of its line."""
    for i in range(9):
        skin = skin.replace('name="value%d" position="830,' % i, 'name="value%d" position="690,' % i)
        skin = skin.replace('position="690,%d" size="322,' % (190 + i * 84), 'position="690,%d" size="422,' % (190 + i * 84))
        skin = skin.replace('name="label%d" position="118,%d" size="720,' % (i, 190 + i * 84), 'name="label%d" position="118,%d" size="564,' % (i, 190 + i * 84))
    return skin


class MissingGuidesScreen(cinema.PanelScreen):
    ROWS, STEP, ART = 9, 84, "setting"
    TITLE, NOTHING, NEW = "Find the missing guides", "No guide found for these channels", ""
    skin = _room_for_the_mark(cinema.panel_skin("EPGManagerMissingGuides", "Find the missing guides", 9, 84, 76, (
        ("red", 90, 200, theme.BTN_RED), ("green", 310, 480, theme.BTN_GREEN), ("yellow", 810, 330, theme.BTN_YELLOW))).replace(
        'name="status" position="1100,1002" size="730,50"', 'name="status" position="1160,1002" size="670,50"').replace(
        "</screen>",
        "".join(cinema.picture("mark%d" % i, 1132, 190 + i * 84 + 24, 28, 28, 4) for i in range(9)) +
        cinema.text("where", 90, 128, 1090, 44, 26, theme.MUTED_TEXT) +
        cinema.text("message", 90, 470, BAR, 60, 34, theme.WHITE, align="center", z=5) +
        '<widget name="bar_track" position="90,550" size="%d,8" backgroundColor="%s" zPosition="4" />\n' % (BAR, theme.PROGRESS_TRACK) +
        '<widget name="bar" position="90,550" size="%d,8" backgroundColor="%s" zPosition="5" />\n' % (BAR, theme.ACCENT_PRIMARY) +
        cinema.text("found", 90, 574, BAR, 50, 27, theme.MUTED_TEXT, align="center", z=5) + "</screen>"))

    def __init__(self, session, engine, worker, group, channels, new_sources, where):
        """``channels``: only these, or None for the whole group."""
        cinema.PanelScreen.__init__(self, session, T(self.TITLE), (("red", T("Back")), ("green", ""), ("yellow", "")))
        self.skinName = ["EPGManagerMissingGuides"]
        self.engine, self.worker, self.group = engine, worker, group
        self._channels, self._new_sources = channels, new_sources
        self._lines, self._receipt, self._changed, self._busy = [], None, False, "search"
        self._added = []                    # sources to load after My channels
        self._progress, self._closing, self._version, self._note = (0, 0, 0), False, 0, ""
        self["where"] = Label(where)
        for name in ("message", "found", "bar", "bar_track"):
            self[name] = Label("")
        for i in range(self.ROWS):
            self["mark%d" % i] = Pixmap()
        self["actions"] = ActionMap(["OkCancelActions", "ColorActions", "DirectionActions"], {
            "cancel": self.back, "red": self.back, "ok": self.select, "green": self.save, "yellow": self.yellow,
            "up": lambda: self.go(-1), "down": lambda: self.go(1),
            "left": lambda: self.other(-1), "right": lambda: self.other(1)}, -1)
        try:
            self["pages"] = ActionMap(["ChannelSelectBaseActions"], {
                "nextBouquet": lambda: self.page(-1), "prevBouquet": lambda: self.page(1)}, -1)
        except Exception:
            pass
        self._timer = eTimer()
        cb = self._timer.callback if hasattr(self._timer, "callback") else self._timer.timeout.get()
        cb.append(self._tick)
        self.onLayoutFinish.append(self._begin)
        self.onClose.append(self._stop)

    # ---- the search (worker thread) ----------------------------------
    def _begin(self):
        for i in range(self.ROWS):
            cinema.load(self, "mark%d" % i, "sign_ok")
        self.worker.submit("missing", self._search, 1)
        self._timer.start(200, False)
        self.paint_list()

    def _search(self):
        web_search.request()
        end = time.time() + WAIT_WEB
        while web_search.state() == "busy" and time.time() < end and not self._closing:
            time.sleep(0.2)
        rows = self._channels if self._channels is not None else [r for r in rows_of(self.engine, self.group) if r["_state"] in WITHOUT]

        def progress(*numbers):
            self._progress = numbers
        return self, missing_guides.analyse(self.engine, [(self.group, r) for r in rows], progress, lambda: self._closing)

    def _stop(self):
        self._closing = True
        self._timer.stop()

    def _tick(self):
        done = self.worker.take("missing", "missing_save", "missing_undo")
        for name, result in done.items():
            if result is not None and result[0] is not self:
                continue                # of a page that was closed
            self._busy, self._note = "", ""
            if name == "missing":
                if result is None:
                    self._note = T("The search did not work. Try again later.")
                else:
                    self._lines = result[1]
            elif name == "missing_save":
                self._saved(result[1] if result else None)
            else:
                self._undone(result[1] if result else False)
            self._index = self._first = 0
            self.paint_list()
        if self._busy:
            self._paint_progress()
        elif self._version != guide_now.version():
            self._version = guide_now.version()
            self.paint_list()

    # ---- painting ----------------------------------------------------
    def _paint_progress(self):
        done, total, found = self._progress
        searching = self._busy == "search"
        self["message"].setText(T("Saving…") if self._busy == "save" else T("Taking it back…") if self._busy == "undo" else
                                T("%s of %s channels checked") % (num(done), num(total)) if total else T("Searching on the internet…"))
        self["found"].setText(T("Guides found: %s") % num(found) if searching and total else "")
        for name in ("bar", "bar_track"):
            (self[name].show if searching else self[name].hide)()
        cinema.width(self, "bar", BAR * done // total if total else 0, 8)

    def list_rows(self):
        if self._busy:
            return []
        return [("%s  (%s)" % (r["name"], num(len(r["channels"]))) if len(r["channels"]) > 1 else r["name"],
                 str(missing_guides.chosen(r).get("_suggestion_source_label") or "").replace(" (EPGShare)", "")[:28],
                 theme.GUIDE_GOOD if missing_guides.sure(r) else theme.GUIDE_CHECK) for r in self._lines]

    def _story(self, row):
        """What is the matter with the guide of now."""
        return T("Its guide is empty now.") if row["state"] == guide_check.EMPTY else \
            T("You removed the guide of this channel.") if row["state"] == guide_check.OFF else ""

    def explain(self):
        row = self._lines[self._index]
        guide = missing_guides.chosen(row)
        sid, cid = guide.get("source_id"), guide.get("channel_id")
        guide_now.request([sid], only=True)
        now, _title = guide_now.words(sid, cid)
        lines = [self._story(row)]
        if len(row["channels"]) > 1:
            lines.append(T("%s channels have this name") % num(len(row["channels"])))
        lines.append("\n".join(x for x in (T(self.NEW) if self.NEW else "", str(guide.get("display_name") or cid), str(guide.get("_suggestion_source_label") or ""), "ID: %s" % cid, now) if x))
        lines.append(T("Sure: the name and the country match.") if missing_guides.sure(row) else T("To check: another country or another name is possible."))
        if not guide.get("_suggestion_active"):
            lines.append(T("This source is off. Saving turns it on."))
        if len(row["guides"]) > 1:
            lines.append(T("Guide %d of %d: left and right show the others.") % (row["pick"] + 1, len(row["guides"])))
        lines.append(T("OK: do not use this guide") if row["on"] else T("OK: use this guide"))
        return row["name"], "\n\n".join(x for x in lines if x)

    def paint_list(self):
        cinema.PanelScreen.paint_list(self)
        for i in range(self.ROWS):
            pos = self._first + i
            (self["mark%d" % i].show if not self._busy and pos < len(self._lines) and self._lines[pos]["on"] else self["mark%d" % i].hide)()
        if self._busy:
            self._paint_progress()
        else:
            for name in ("bar", "bar_track"):
                self[name].hide()
            self["found"].setText("")
            self["message"].setText("" if self._lines else self._note or T(self.NOTHING))
        count, _off = missing_guides.totals(self._lines)
        idle = not self._busy
        self.key_text("green", T("Save the selected ones: %s") % num(count) if count and idle else "")
        self.key_text("yellow", "" if not idle else T("Undo") if self._receipt else "" if not self._lines else
                      T("Select none") if count else T("Select the sure ones"))
        self["status"].setText("" if not idle else self._note if self._lines and self._note else
                               T("%d of %d") % (self._index + 1, len(self._lines)) if self._lines else "")

    # ---- keys --------------------------------------------------------
    def go(self, step):
        self._note = ""
        cinema.PanelScreen.go(self, step)

    def select(self):
        if self._lines and not self._busy:
            row = self._lines[self._index]
            row["on"] = not row["on"]
            self.paint_list()

    def other(self, step):
        """Another guide for this channel."""
        if self._lines and not self._busy:
            row = self._lines[self._index]
            if len(row["guides"]) > 1:
                row["pick"] = (row["pick"] + step) % len(row["guides"])
                self.paint_list()

    def yellow(self):
        if self._busy:
            return
        if self._receipt:
            receipt, self._busy = self._receipt, "undo"
            self.worker.submit("missing_undo", lambda: (self, missing_guides.undo(self.engine, receipt)), 0)
        elif self._lines:
            some = any(r["on"] for r in self._lines)
            for row in self._lines:
                row["on"] = not some and missing_guides.sure(row) and not row["kept"]
        self.paint_list()

    def save(self):
        count, off = missing_guides.totals(self._lines)
        if self._busy or not count:
            return
        words = T("Save the guides of these channels: %s?") % num(count)
        if off:
            words += "\n\n" + T("Guide sources turned on for them: %d. The daily update takes longer.") % off
        self.session.openWithCallback(self._save, MessageBox, words, MessageBox.TYPE_YESNO, default=True)

    def _save(self, yes):
        if yes:
            self._busy = "save"
            rows = list(self._lines)
            self.worker.submit("missing_save", lambda: (self, missing_guides.save(self.engine, rows)), 0)
            self.paint_list()

    def _saved(self, receipt):
        if not receipt or not receipt["history"]:
            self._note = T("The guide could not be saved.")
            return
        self._receipt, self._changed = dict(receipt, lines=self._lines), True
        used = set(id(c) for _guide, group in receipt["items"] for c in group)
        self._lines = [r for r in self._lines if id(r["channels"][0]) not in used]
        self._added = []
        for sid in receipt["sources"]:
            item = source_catalog.by_mapping_id().get(sid) or source_catalog.by_catalogue_id().get(sid)
            cid = source_catalog.catalogue_source_id(item) if item else ""
            if cid and cid not in self._new_sources:
                self._new_sources.append(cid)
                self._added.append(cid)
        self._note = T("Channels saved: %s") % num(receipt["saved"]) + ("   " + T("Not saved: %s") % num(receipt["failed"]) if receipt["failed"] else "")
        self.session.open(MessageBox, self._note + "\n\n" + T("Their programmes come a few minutes after you leave My channels."),
                          MessageBox.TYPE_INFO, timeout=12)

    def _undone(self, ok):
        if not ok:
            self._receipt, self._note = None, T("The change could not be undone.")
            return
        self._lines, self._receipt = self._receipt["lines"], None
        self._new_sources[:] = [x for x in self._new_sources if x not in self._added]
        self._note = T("Everything is as before")

    def back(self):
        if self._busy in ("", "search"):
            self.close(self._changed)


class DoctorScreen(MissingGuidesScreen):
    """rc120: the guides that are empty, off or of another channel, each with
    a better one; GREEN changes them all."""
    TITLE, NOTHING, NEW = "Doctor", "All the guides are good", "Better:"

    def __init__(self, session, engine, worker, new_sources):
        MissingGuidesScreen.__init__(self, session, engine, worker, None, None, new_sources, T("Checks the guide of every channel and changes the bad ones"))
        self._numbers = {}

    def _search(self):
        self.engine.refine_owners()

        def progress(*numbers):
            self._progress = numbers
        rows, self._numbers = doctor.examine(self.engine, progress, lambda: self._closing)
        return self, rows

    def _paint_progress(self):
        MissingGuidesScreen._paint_progress(self)
        if self._busy == "search" and not self._progress[1]:
            self["message"].setText(T("Checking your guides…"))

    def _story(self, row):
        owner = row["channels"][0].get("_owner") or {}
        cid, shown = str(owner.get("channel_id") or ""), str(owner.get("display_name") or "")
        return "%s\n%s" % ({"empty": T("Its guide is empty now."), "off": T("The source of its guide is off."),
                            "wrong": T("Its guide belongs to another channel."),
                            "mine": T("You chose a guide with another name.")}[row["why"]],
                           T("Now: %s") % (shown if shown and shown != cid else cid))

    def paint_list(self):
        MissingGuidesScreen.paint_list(self)
        numbers = self._numbers
        if not self._busy and numbers:
            self["where"].setText(T("%s guides checked, %s not good, %s without a better one for now") %
                                  (num(numbers["checked"]), num(numbers["sick"]), num(numbers["without"])))
            if not self._lines and numbers["sick"] and not self._note:
                self["message"].setText(T("No better guide in your sources for now"))


DoctorScreen.skinName = ["EPGManagerMissingGuides"]
MissingGuidesScreen.skin = DoctorScreen.skin = adapt_skin(MissingGuidesScreen.skin)
