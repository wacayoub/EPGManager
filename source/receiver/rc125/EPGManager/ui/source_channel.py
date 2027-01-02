# -*- coding: utf-8 -*-
"""rc115: one channel (ID) of a guide source: its programmes for all the days
the source gives, and what is known about the ID.

The programmes come from the source itself, not from the receiver: this is
where the user checks that an ID really is the channel it says."""
from __future__ import print_function

import time

from enigma import eTimer
from Screens.Screen import Screen
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap

from . import cinema, theme
from .compat import adapt_skin
from ..core import channel_info, guide_now, source_details
from ..core.background import Worker
from ..core.logger import get_logger
from ..core.i18n import T, num

log = get_logger(__name__)
ROWS, TOP, STEP, LX = 8, 130, 76, 750
CX = 90


class SourceChannelScreen(Screen):
    skin = ('<screen name="EPGManagerSourceChannel" position="0,0" size="1920,1080" title="Channel of a source" backgroundColor="%s" flags="wfNoBorder">\n' % theme.BG + cinema.BAND +
            cinema.text("title", 90, 36, 1240, 74, 48, bold=True) +
            cinema.text("place", 1330, 36, 500, 74, 26, theme.MUTED_TEXT, align="right") +
            cinema.picture("panel", CX, TOP, 624, 830, 1) + cinema.picture("logo", CX + 30, 156, 150, 88, 3) +
            cinema.text("letters", CX + 30, 156, 150, 88, 42, theme.DIM_TEXT, "#0014171D", "center", bold=True) +
            cinema.text("source", CX + 206, 152, 400, 46, 30, bold=True) +
            cinema.picture("state", CX + 206, 208, 28, 28, 3) + cinema.text("state_text", CX + 244, 200, 366, 44, 24) +
            cinema.text("fact0", CX + 30, 270, 290, 48, 36, bold=True) + cinema.text("fact1", CX + 330, 270, 280, 48, 36, bold=True) +
            cinema.text("about0", CX + 30, 318, 290, 34, 22, theme.MUTED_TEXT) + cinema.text("about1", CX + 330, 318, 280, 34, 22, theme.MUTED_TEXT) +
            cinema.text("id", CX + 30, 374, 564, 40, 22, theme.DIM_TEXT).replace(" />", ' noWrap="1" />') +
            cinema.text("words", CX + 30, 430, 564, 510, 25, theme.MUTED_TEXT, valign="top") +
            "".join(cinema.picture("line%d" % i, LX, TOP + i * STEP, 1080, 68, 1) +
                    cinema.text("hour%d" % i, LX + 24, TOP + i * STEP, 100, 68, 26, theme.MUTED_TEXT, theme.CARD) +
                    cinema.text("name%d" % i, LX + 134, TOP + i * STEP, 700, 68, 27, back=theme.CARD).replace(" />", ' noWrap="1" />') +
                    cinema.text("date%d" % i, LX + 844, TOP + i * STEP, 212, 68, 22, theme.MUTED_TEXT, theme.CARD, "right")
                    for i in range(ROWS)) +
            cinema.text("message", LX, 150, 1080, 120, 28, theme.MUTED_TEXT, valign="top") +
            cinema.text("about", LX, 752, 1080, 208, 25, theme.MUTED_TEXT, valign="top") +
            theme.key_bar_skin("key_red", 90, 1002, 180, 50, theme.BTN_RED, 25).replace(theme.FOOTER_PANEL, theme.BG) +
            cinema.text("status", 1080, 1002, 750, 50, 24, theme.DIM_TEXT, align="right") + "</screen>")

    def __init__(self, session, source_id, source_name, row, logo=""):
        """``row``: a line of source_details.listing()."""
        Screen.__init__(self, session)
        self.skinName = ["EPGManagerSourceChannel"]
        self.source_id, self.row, self._logo = str(source_id), row, logo
        self._list, self._index, self._first, self._from_source = [], 0, 0, True
        self._art, self._set = {}, {}
        for name in ("title", "place", "letters", "source", "state_text", "fact0", "fact1", "about0", "about1", "id", "words", "message", "about", "status"):
            self[name] = Label("")
        for name in ("panel", "logo", "state"):
            self[name] = Pixmap()
        for i in range(ROWS):
            self["line%d" % i] = Pixmap()
            for name in ("hour", "name", "date"):
                self["%s%d" % (name, i)] = Label("")
        self["key_red_bar"], self["key_red"] = Label(""), Label(T("Back"))
        self["title"].setText(row["name"])
        self["source"].setText(str(source_name))
        self["id"].setText("ID  %s" % row["id"])
        self["message"].setText(T("Reading its programmes…"))
        self["actions"] = ActionMap(["OkCancelActions", "ColorActions", "DirectionActions"], {
            "cancel": self.close, "red": self.close, "ok": self.close,
            "up": lambda: self._go(self._index - 1), "down": lambda: self._go(self._index + 1),
            "left": lambda: self._day(-1), "right": lambda: self._day(1)}, -1)
        try:
            self["pages"] = ActionMap(["ChannelSelectBaseActions"], {
                "nextBouquet": lambda: self._go(self._index - ROWS), "prevBouquet": lambda: self._go(self._index + ROWS)}, -1)
        except Exception:
            pass
        self.worker = Worker()
        self._timer = eTimer()
        cb = self._timer.callback if hasattr(self._timer, "callback") else self._timer.timeout.get()
        cb.append(self._tick)
        self.onLayoutFinish.append(self._begin)
        self.onClose.append(self._end)

    def _begin(self):
        self._picture("panel", "panel")
        shown = bool(self._logo) and cinema.load_file(self, "logo", self._logo)
        (self["logo"].show if shown else self["logo"].hide)()
        self["letters"].setText("" if shown else source_details.initials(self.row["name"]))
        self._facts()
        self._paint()
        self.worker.submit("schedule", lambda: guide_now.schedule(self.source_id, self.row["id"]))
        self._timer.start(200, False)

    def _end(self):
        self._timer.stop()
        self.worker.close()

    def _tick(self):
        done = self.worker.take("schedule")
        if "schedule" not in done:
            return
        self._timer.stop()
        rows = done["schedule"]
        if rows is None:                     # the source did not answer: what the receiver has
            self._from_source = False
            for ref in self.row["refs"][:3]:
                rows = [p + ("",) for p in channel_info.programmes(ref)]
                if rows:
                    break
        self._list = rows or []
        if not rows and self._from_source:   # the check of this morning can be over
            self.row = dict(self.row, programmes=0, reason=self.row["reason"] or ("STALE" if self.row["programmes"] else "NO_PROGRAMMES"), on=False)
        self["message"].setText("" if self._list else T("No programmes") if self._from_source else T("Its programmes cannot be shown here."))
        self._facts()
        self._paint()

    # ---- the ID ------------------------------------------------------
    def _facts(self):
        row, rows = self.row, self._list
        on = True if rows else row["on"]
        self._picture("state", "sign_ok" if on else "sign_none" if on is False else "sign_off")
        self["state_text"].setText("ON" if on else "OFF" if on is False else T("Not checked yet"))
        cinema.color(self, "state_text", theme.GUIDE_GOOD if on else theme.GUIDE_NONE if on is False else theme.DIM_TEXT)
        self["fact0"].setText(num(len(rows) or row["programmes"]))
        self["about0"].setText(T("programmes"))
        self["fact1"].setText(num(len(row["refs"])))
        self["about1"].setText(T("of yours use it"))
        words = []
        if not on:
            words.append(source_details.why_off(row))
        elif rows:
            words.append(T("until %s") % time.strftime("%d/%m %H:%M", time.localtime(rows[-1][1])))
        names = source_details.service_names(row["refs"])
        if names:
            words.append(T("Your channels: %s") % ", ".join(names))
        words.append(self._compare())
        self["words"].setText("\n\n".join(w for w in words if w))

    def _compare(self):
        """Is the same programme on the channel of the user now?"""
        now = time.time()
        here = next((p for p in self._list if p[0] <= now < p[1]), None)
        if not here or not self._from_source:
            return ""
        title = next((t for t in (guide_now.on_channel(ref) for ref in self.row["refs"][:3]) if t), "")
        if not title:
            return ""
        return T("Your channel shows the same programme now.") if guide_now.same_title(title, here[2]) else \
            T("Your channel shows another programme now: %s") % title

    # ---- its programmes ----------------------------------------------
    def _paint(self):
        now, today = time.time(), time.strftime("%d/%m")
        self._first = cinema.window(self._index, self._first, ROWS, len(self._list))
        for i in range(ROWS):
            pos = self._first + i
            p = self._list[pos] if pos < len(self._list) else None
            white, live = p is not None and pos == self._index, p is not None and p[0] <= now < p[1]
            self._picture("line%d" % i, "" if not p else "hour_on" if white else "hour")
            date = time.strftime("%d/%m", time.localtime(p[0])) if p else ""
            self["hour%d" % i].setText(guide_now.clock(p[0]) if p else "")
            self["name%d" % i].setText(p[2] if p else "")
            self["date%d" % i].setText(("" if date == today else date + "   ") + guide_now.length(p[0], p[1]) if p else "")
            back = theme.WHITE if white else theme.CARD
            cinema.color(self, "hour%d" % i, cinema.DARK_SOFT if white else theme.GUIDE_GOOD if live else theme.MUTED_TEXT, back)
            cinema.color(self, "name%d" % i, cinema.DARK_TEXT if white else theme.WHITE, back)
            cinema.color(self, "date%d" % i, cinema.DARK_SOFT if white else theme.GUIDE_GOOD if live else theme.MUTED_TEXT, back)
        p = self._list[self._index] if self._list else None
        self["about"].setText("%s, %s   %s\n%s" % (time.strftime("%d/%m", time.localtime(p[0])), guide_now.span(p[0], p[1]), guide_now.length(p[0], p[1]), p[3]) if p else "")
        self["place"].setText(T("%d of %d") % (self._index + 1, len(self._list)) if p else "")
        self["status"].setText(T("Left and right: day") if p else "")

    def _picture(self, name, art):
        if self._set.get(name) != art:
            self._set[name] = art
            if art:
                cinema.load(self, name, art, self._art)
            (self[name].show if art else self[name].hide)()

    def _go(self, index):
        if self._list:
            self._index = max(0, min(index, len(self._list) - 1))
            self._paint()

    def _day(self, step):
        self._go(source_details.day(self._list, self._index, step))


SourceChannelScreen.skin = adapt_skin(SourceChannelScreen.skin)
