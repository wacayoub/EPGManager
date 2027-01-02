# -*- coding: utf-8 -*-
"""rc108: every channel that waits for a guide. One key accepts the very likely
ones, one key takes that back; the others are answered one by one."""
from __future__ import print_function

import threading

from enigma import eTimer
from Components.ActionMap import ActionMap

from . import cinema, theme
from .compat import adapt_skin
from ..core import auto_fix, guide_now
from ..core.logger import get_logger
from ..core.i18n import T, num

log = get_logger(__name__)


class ChooseListScreen(cinema.PanelScreen):
    ROWS, STEP, ART = 9, 84, "setting"
    skin = cinema.panel_skin("EPGManagerChooseList", "Channels to choose", 9, 84, 76, (
        ("red", 90, 200, theme.BTN_RED), ("green", 310, 470, theme.BTN_GREEN), ("yellow", 800, 300, theme.BTN_YELLOW),
        ("blue", 1120, 200, theme.BTN_BLUE))).replace('name="status" position="1100,1002" size="730,50"', 'name="status" position="1340,1002" size="490,50"')

    def __init__(self, session):
        cinema.PanelScreen.__init__(self, session, T("Channels to choose"),
                                    (("red", T("Back")), ("green", ""), ("yellow", ""), ("blue", T("Later"))))
        self.skinName = ["EPGManagerChooseList"]
        self._questions, self._likely = [], []
        self._receipt, self._job, self._version = None, None, 0
        self["actions"] = ActionMap(["OkCancelActions", "ColorActions", "DirectionActions"], {
            "cancel": self.back, "red": self.back, "ok": self.open_one, "green": self.accept_likely, "yellow": self.undo,
            "blue": self.later, "up": lambda: self.go(-1), "down": lambda: self.go(1),
            "left": lambda: self.page(-1), "right": lambda: self.page(1)}, -1)
        self._timer = eTimer()
        cb = self._timer.callback if hasattr(self._timer, "callback") else self._timer.timeout.get()
        cb.append(self._tick)
        self._timer.start(400, False)
        self.onClose.append(self._stop)
        self._read()

    def _stop(self):
        self._timer.stop()
        guide_now.forget()

    # ---- data --------------------------------------------------------
    def _read(self):
        """The very likely ones first, then the most useful ones."""
        try:
            rows = [(q, auto_fix.very_likely(q)) for q in auto_fix.open_questions()]
        except Exception:
            log.exception("The questions could not be read")
            rows = []
        rows.sort(key=lambda r: r[1] is None)
        self._questions = rows
        self._likely = [(q, choice) for choice, group in auto_fix.accept_groups(r for r in rows if r[1]) for q in group]

    def list_rows(self):
        return [(q["name"], T("Very likely") if best else T("Your choice"), theme.STATUS_GREEN if best else theme.STATUS_YELLOW)
                for q, best in self._questions]

    def explain(self):
        question, best = self._questions[self._index]
        on_air = next((t for t in map(guide_now.on_channel, question["refs"][:8]) if t), "")
        lines = [T("List: %s") % question.get("list")]
        if len(question["refs"]) > 1:
            lines[0] += "\n" + T("%s channels have this name") % num(len(question["refs"]))
        lines.append(T("On this channel now: %s") % on_air if on_air else T("This channel shows no programme now"))
        choices = [best] if best else question["choices"][:3]
        guide_now.request(c[0] for c in choices)
        for choice in choices:
            now, title = guide_now.words(choice[0], choice[1])
            lines.append("%s (%s)%s" % (choice[2], choice[3], "\n" + now if now else "") +
                         (T(", the same programme") if guide_now.same_title(title, on_air) else ""))
        lines.append(T("OK shows this channel alone."))
        return question["name"], "\n\n".join(lines)

    def paint_list(self):
        cinema.PanelScreen.paint_list(self)
        busy = self._job is not None
        self.key_text("green", T("Accept the %d very likely") % len(self._likely) if self._likely and not busy else "")
        self.key_text("yellow", T("Undo") if self._receipt and not busy else "")
        self.key_text("blue", T("Later") if len(self._questions) > 1 and not busy else "")
        if not self._questions:
            self["help_title"].setText(T("Nothing to choose"))
            self["help_text"].setText(T("Every channel is settled. New questions come with the next updates."))
        if not busy and not self._receipt:
            self["status"].setText(T("%d of %d") % (self._index + 1, len(self._questions)) if self._questions else "")

    # ---- keys --------------------------------------------------------
    def _run(self, work, words):
        """Saving takes a few seconds: the screen stays alive."""
        job = self._job = {"done": False, "result": None}
        self["status"].setText(words)

        def worker():
            try:
                job["result"] = work()
            except Exception:
                log.exception("The guides could not be saved")
            job["done"] = True
        threading.Thread(target=worker).start()
        self.paint_list()

    def _tick(self):
        if self._job and self._job["done"]:
            result, self._job = self._job["result"], None
            self._read()
            if isinstance(result, dict):
                self._receipt = result if result["saved"] else None
                self["status"].setText(T("%d saved for the next update") % auto_fix.accepted(result) if not result["failed"] else T("The guide could not be saved."))
            else:
                self._receipt = None
                self["status"].setText(T("%d taken back") % result if result else T("The change could not be undone."))
                self.paint_list()
                self["status"].setText(T("%d taken back") % result if result else T("The change could not be undone."))
                return
            self._index = self._first = 0
            self.paint_list()
        elif self._version != guide_now.version():
            self._version = guide_now.version()
            self.paint_list()

    def accept_likely(self):
        if self._likely and self._job is None:
            pairs = list(self._likely)
            self._run(lambda: auto_fix.accept_many(pairs), T("Saving…"))

    def undo(self):
        if self._receipt and self._job is None:
            receipt = self._receipt
            self._run(lambda: auto_fix.take_back(receipt), T("Taking it back…"))

    def later(self):
        """Put this channel at the end of the list."""
        if len(self._questions) > 1 and self._job is None:
            self._questions.append(self._questions.pop(self._index))
            self.paint_list()

    def open_one(self):
        if self._questions and self._job is None:
            from .choose import ChooseScreen
            self.session.openWithCallback(self._one_done, ChooseScreen, self._questions[self._index][0]["refs"])

    def _one_done(self, *_args):
        self._read()
        if not auto_fix.can_take_back(self._receipt):
            self._receipt = None
        self.paint_list()

    def back(self):
        if self._job is None:
            self.close()


ChooseListScreen.skin = adapt_skin(ChooseListScreen.skin)
