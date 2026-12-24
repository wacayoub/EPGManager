# -*- coding: utf-8 -*-
"""rc100 "Cinema" look: shared artwork, bold font and the plugin's own menus.

The pictures in icons/cinema are drawn for a 1920x1080 screen and scaled by
Enigma2 on other resolutions. A missing picture or function never breaks a
screen: the text and the solid colours stay.
"""
from __future__ import print_function

import os

from Screens.Screen import Screen
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap

from . import theme
from .compat import adapt_skin, desktop_size, scale_x, scale_y, BASE_W, BASE_H

ART = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "icons", "cinema")
DARK_TEXT = "#1A0E1C"


HEADING = theme.HEADING


def picture(name, x, y, w, h, z=1):
    return '<widget name="%s" position="%d,%d" size="%d,%d" alphatest="blend" zPosition="%d" />\n' % (name, x, y, w, h, z)


def text(name, x, y, w, h, size, color=theme.WHITE, back=theme.BG, align="left", z=3, bold=False, valign="center"):
    return ('<widget name="%s" position="%d,%d" size="%d,%d" font="%s;%d" halign="%s" valign="%s" foregroundColor="%s" '
            'backgroundColor="%s" transparent="1" zPosition="%d" />\n') % (
        name, x, y, w, h, HEADING if bold else "Regular", size, align, valign, color, back, z)


def load(screen, name, art):
    """Put icons/cinema/<art>.png into a Pixmap widget."""
    try:
        from Tools.LoadPixmap import LoadPixmap
        pix = LoadPixmap(os.path.join(ART, art + ".png"))
        if pix is None:
            return
        instance = screen[name].instance
        if desktop_size() != (BASE_W, BASE_H) and hasattr(instance, "setScale"):
            instance.setScale(1)
        instance.setPixmap(pix)
    except Exception:
        pass


def place(screen, name, x, y):
    try:
        from enigma import ePoint
        screen[name].instance.move(ePoint(scale_x(x), scale_y(y)))
    except Exception:
        pass


def color(screen, name, value, back=None):
    try:
        from enigma import gRGB
        instance = screen[name].instance
        instance.setForegroundColor(gRGB(int(value[1:], 16)))
        if back:
            instance.setBackgroundColor(gRGB(int(back[1:], 16)))
        instance.invalidate()
    except Exception:
        pass


def split_choice(item):
    """(label, note, answer) of one choice: (label, key) like Enigma2's
    ChoiceBox, or (label, key, note) with a plain explanation."""
    if not isinstance(item, (tuple, list)):
        return str(item), "", (str(item), None)
    label = str(item[0])
    key = item[1] if len(item) > 1 else None
    return label, str(item[2]) if len(item) > 2 else "", (label, key)


def window(index, first, visible, total):
    """First line to show so that ``index`` stays on the screen."""
    if index < first:
        return index
    if index >= first + visible:
        return index - visible + 1
    return max(0, min(first, max(0, total - visible)))


class MenuScreen(Screen):
    """The plugin's own menu. Same arguments and answer as ChoiceBox."""
    ROWS, TOP, STEP, X, W, H = 8, 210, 92, 90, 1740, 84

    _LINES = "".join(
        picture("line%d" % i, X, TOP + i * STEP, W, H, 1) +
        text("label%d" % i, X + 34, TOP + i * STEP, 1660, H, 30, theme.WHITE, theme.CARD) +
        text("note%d" % i, X + 760, TOP + i * STEP, 940, H, 24, theme.MUTED_TEXT, theme.CARD, "right")
        for i, (X, TOP, STEP, W, H) in enumerate([(90, 210, 92, 1740, 84)] * 8))
    skin = ('<screen name="EPGManagerMenu" position="0,0" size="1920,1080" title="EPG Manager" backgroundColor="%s" flags="wfNoBorder">\n' % theme.BG +
            text("title", 90, 60, 1740, 84, 58, bold=True) +
            picture("focus", X, TOP, W, H, 2) + _LINES +
            text("hint", 90, 980, 1740, 44, 24, theme.DIM_TEXT) + "</screen>")

    def __init__(self, session, title="", list=None, selection=0, *_args, **_kwargs):
        Screen.__init__(self, session)
        self.skinName = ["EPGManagerMenu"]
        self._choices = [split_choice(x) for x in list or []]
        self._first = 0
        self._index = max(0, min(int(selection or 0), len(self._choices) - 1)) if self._choices else 0
        self["title"] = Label(str(title or "").replace("\n", " "))
        self["hint"] = Label("")
        self["focus"] = Pixmap()
        for i in range(self.ROWS):
            self["line%d" % i] = Pixmap()
            self["label%d" % i] = Label("")
            self["note%d" % i] = Label("")
        actions = {"cancel": lambda: self.close(None), "red": lambda: self.close(None), "ok": self._ok,
                   "up": lambda: self._step(-1), "down": lambda: self._step(1),
                   "left": lambda: self._page(-1), "right": lambda: self._page(1)}
        for n in range(1, 9):
            actions[str(n)] = lambda n=n: self._number(n)
        self["actions"] = ActionMap(["OkCancelActions", "ColorActions", "DirectionActions", "NumberActions"], actions, -1)
        self.onLayoutFinish.append(self._ready)

    def _ready(self):
        load(self, "focus", "row_on")
        for i in range(self.ROWS):
            load(self, "line%d" % i, "row")
        self._paint()

    def _paint(self):
        total = len(self._choices)
        self._first = window(self._index, self._first, self.ROWS, total)
        for i in range(self.ROWS):
            pos = self._first + i
            shown = pos < total
            label, note, _answer = self._choices[pos] if shown else ("", "", None)
            self["label%d" % i].setText(label)
            self["note%d" % i].setText(note)
            active = shown and pos == self._index
            back = theme.WHITE if active else theme.CARD
            color(self, "label%d" % i, DARK_TEXT if active else theme.WHITE, back)
            color(self, "note%d" % i, "#5A4458" if active else theme.MUTED_TEXT, back)
            (self["line%d" % i].show if shown and not active else self["line%d" % i].hide)()
        place(self, "focus", self.X, self.TOP + (self._index - self._first) * self.STEP)
        (self["focus"].show if total else self["focus"].hide)()
        self["hint"].setText("OK opens, EXIT goes back" + (".   %d of %d" % (self._index + 1, total) if total > self.ROWS else ""))

    def _step(self, step):
        if self._choices:
            self._index = (self._index + step) % len(self._choices)
            self._paint()

    def _page(self, step):
        if self._choices:
            self._index = max(0, min(self._index + step * self.ROWS, len(self._choices) - 1))
            self._paint()

    def _number(self, number):
        pos = self._first + number - 1
        if number <= self.ROWS and pos < len(self._choices):
            self._index = pos
            self._paint()
            self._ok()

    def _ok(self):
        self.close(self._choices[self._index][2] if self._choices else None)


MenuScreen.skin = adapt_skin(MenuScreen.skin)
