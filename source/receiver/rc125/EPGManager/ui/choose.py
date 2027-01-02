# -*- coding: utf-8 -*-
"""rc105: the channels the plugin is not sure of, one question at a time.
rc108: with the programme of each guide and of the channel, to compare."""
from __future__ import print_function

import threading

from enigma import eTimer
from Screens.Screen import Screen
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap

from . import cinema, theme
from .compat import adapt_skin
from ..core import auto_fix, guide_now
from ..core.logger import get_logger
from ..core.i18n import T, num

log = get_logger(__name__)
ROWS, TOP, STEP = 3, 500, 100


class ChooseScreen(Screen):
    """Channel, up to three guides, OK. Answers are saved by one worker."""
    skin = ('<screen name="EPGManagerChoose" position="0,0" size="1920,1080" title="Channels to choose" backgroundColor="%s" flags="wfNoBorder">\n' % theme.BG + cinema.BAND +
            cinema.text("title", 90, 50, 1200, 84, 58, bold=True) +
            cinema.text("counter", 1230, 50, 600, 84, 27, theme.MUTED_TEXT, align="right") +
            cinema.text("channel", 90, 190, 1740, 100, 72, theme.ACCENT_PRIMARY, bold=True) +
            cinema.text("where", 94, 296, 1100, 44, 27, theme.MUTED_TEXT) +
            cinema.text("count", 1230, 296, 600, 44, 27, theme.MUTED_TEXT, align="right") +
            cinema.text("question", 90, 420, 1740, 56, 34, bold=True) +
            cinema.picture("focus", 90, TOP, 1740, 84, 2) +
            "".join(cinema.picture("line%d" % i, 90, TOP + i * STEP, 1740, 84, 1) +
                    cinema.text("guide%d" % i, 124, TOP + i * STEP + 2, 900, 46, 30, theme.WHITE, theme.CARD) +
                    cinema.text("now%d" % i, 124, TOP + i * STEP + 46, 1660, 34, 24, theme.TEXT, theme.CARD) +
                    cinema.text("source%d" % i, 1040, TOP + i * STEP + 2, 750, 46, 25, theme.MUTED_TEXT, theme.CARD, "right")
                    for i in range(ROWS)) +
            cinema.text("now", 94, 346, 1740, 48, 32, theme.ACCENT_PRIMARY) +
            cinema.text("status", 94, 900, 1740, 44, 25, theme.STATUS_GREEN) +
            "".join(theme.key_bar_skin("key_" + key, x, 1002, w, 50, tint, 25).replace(theme.FOOTER_PANEL, theme.BG)
                    for key, x, w, tint in (("red", 90, 220, theme.BTN_RED), ("green", 330, 380, theme.BTN_GREEN),
                                            ("yellow", 730, 380, theme.BTN_YELLOW), ("blue", 1130, 300, theme.BTN_BLUE))) +
            "</screen>")

    def __init__(self, session, start=None):
        """``start``: the channels of the question to show first."""
        Screen.__init__(self, session)
        self.skinName = ["EPGManagerChoose"]
        self._questions = []
        self._pos = self._row = 0
        self._start, self._version = start, 0
        self._jobs, self._failed = [], 0
        self._wake, self._closing = threading.Event(), False
        self["title"] = Label(T("Channels to choose"))
        for name in ("counter", "channel", "where", "count", "question", "now", "status"):
            self[name] = Label("")
        self["focus"] = Pixmap()
        for i in range(ROWS):
            self["line%d" % i] = Pixmap()
            self["guide%d" % i] = Label("")
            self["now%d" % i] = Label("")
            self["source%d" % i] = Label("")
        for key, name in (("red", T("Back")), ("green", T("This is the guide")), ("yellow", T("None of these")), ("blue", T("Later"))):
            self["key_%s_bar" % key] = Label("")
            self["key_" + key] = Label(name)
        self["actions"] = ActionMap(["OkCancelActions", "ColorActions", "DirectionActions"], {
            "cancel": self.close, "red": self.close, "ok": self.accept, "green": self.accept, "yellow": self.refuse,
            "blue": lambda: self._turn(1), "up": lambda: self._step(-1), "down": lambda: self._step(1),
            "left": lambda: self._turn(-1), "right": lambda: self._turn(1)}, -1)
        self._timer = eTimer()
        cb = self._timer.callback if hasattr(self._timer, "callback") else self._timer.timeout.get()
        cb.append(self._tick)
        self.onLayoutFinish.append(self._ready)
        self.onClose.append(self._stop)

    # ---- worker: answers are saved in order, also after closing --------
    def _ready(self):
        cinema.load(self, "focus", "row_on")
        for i in range(ROWS):
            cinema.load(self, "line%d" % i, "row")
        try:
            self._questions = auto_fix.open_questions()
            self._pos = next((i for i, q in enumerate(self._questions) if q["refs"] == self._start), 0)
        except Exception:
            log.exception("The questions could not be read")
        threading.Thread(target=self._worker).start()
        self._timer.start(500, False)
        self._paint()

    def _worker(self):
        while True:
            self._wake.wait()
            self._wake.clear()
            while self._jobs:
                question, choice = self._jobs.pop(0)
                try:
                    auto_fix.answer(question, choice)
                except Exception:
                    log.exception("A choice could not be saved")
                    self._failed += 1
            if self._closing:
                return

    def _stop(self):
        self._timer.stop()
        self._closing = True
        self._wake.set()

    def _tick(self):
        if self._version != guide_now.version():
            self._paint()
        if self._failed:
            self._failed = 0
            self["status"].setText(T("The guide could not be saved."))

    # ---- painting ----------------------------------------------------
    def _paint(self):
        total = len(self._questions)
        question = self._questions[self._pos] if total else {}
        choices = (question.get("choices") or [])[:ROWS]
        guide_now.request(c[0] for c in choices)
        self._version = guide_now.version()
        on_air = next((t for t in map(guide_now.on_channel, (question.get("refs") or [])[:8]) if t), "")
        self["counter"].setText(T("%d of %d") % (self._pos + 1, total) if total else "")
        self["channel"].setText(question.get("name") or T("Nothing to choose"))
        count = len(question.get("refs") or [])
        where = T("List: %s") % question.get("list") if total else \
            T("Every channel is settled. New questions come with the next updates.")
        self["where"].setText(where)
        self["count"].setText(T("%s channels have this name") % num(count) if count > 1 else "")
        self["question"].setText(T("Which guide is the right one?") if total else "")
        for i in range(ROWS):
            shown, active = i < len(choices), i == self._row
            back = theme.WHITE if active else theme.CARD
            _sid, _cid, name, source, hours = choices[i] if shown else ("", "", "", "", 0)
            self["guide%d" % i].setText(name)
            days = int(round(hours / 24.0))
            self["source%d" % i].setText(source + (", " + (T("1 day") if days == 1 else T("%d days") % days) if days else ""))
            now, title = guide_now.words(_sid, _cid) if shown else ("", "")
            same = guide_now.same_title(title, on_air)
            self["now%d" % i].setText(now + (T(", the same programme") if same else ""))
            cinema.color(self, "now%d" % i, cinema.DARK_SOFT if active else theme.STATUS_GREEN if same else theme.TEXT, back)
            cinema.color(self, "guide%d" % i, cinema.DARK_TEXT if active else theme.WHITE, back)
            cinema.color(self, "source%d" % i, cinema.DARK_SOFT if active else theme.MUTED_TEXT, back)
            (self["line%d" % i].show if shown and not active else self["line%d" % i].hide)()
        cinema.place(self, "focus", 90, TOP + self._row * STEP)
        (self["focus"].show if choices else self["focus"].hide)()
        for key in ("green", "yellow", "blue"):
            for name in ("key_" + key, "key_%s_bar" % key):
                (self[name].show if total else self[name].hide)()
        self["now"].setText("" if not total else T("On this channel now: %s") % on_air if on_air else T("This channel shows no programme now"))

    # ---- keys --------------------------------------------------------
    def _step(self, step):
        choices = (self._questions[self._pos]["choices"] if self._questions else [])[:ROWS]
        if choices:
            self._row = (self._row + step) % len(choices)
            self._paint()

    def _turn(self, step):
        if self._questions:
            self._pos, self._row = (self._pos + step) % len(self._questions), 0
            self["status"].setText("")
            self._paint()

    def _settle(self, choice, words):
        if not self._questions:
            return
        question = self._questions.pop(self._pos)
        self._jobs.append((question, choice))
        self._wake.set()
        self._pos, self._row = min(self._pos, max(0, len(self._questions) - 1)), 0
        self["status"].setText(words % question["name"])
        self._paint()

    def accept(self):
        if self._questions:
            self._settle(self._questions[self._pos]["choices"][self._row],
                         T("%s: saved. The guide comes with the next update."))

    def refuse(self):
        self._settle(None, T("%s: these guides are not offered again."))


ChooseScreen.skin = adapt_skin(ChooseScreen.skin)
