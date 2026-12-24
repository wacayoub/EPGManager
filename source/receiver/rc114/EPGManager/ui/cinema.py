# -*- coding: utf-8 -*-
"""rc112 look, glass over the TV picture (tools/home_art.py): shared artwork, bold font and the plugin's own menus.

The pictures in icons/cinema are drawn for a 1920x1080 screen and scaled by
Enigma2 on other resolutions. A missing picture or function never breaks a
screen: the text and the solid colours stay.
"""
from __future__ import print_function

import os
import time

from Screens.Screen import Screen
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap

from . import theme
from .compat import adapt_skin, desktop_size, scale_x, scale_y, BASE_W, BASE_H
from ..core.i18n import T

ART = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "icons", "cinema")
DARK_TEXT, DARK_SOFT = "#0B0D12", "#4A4F5A"      # on the white line


HEADING = theme.HEADING


def picture(name, x, y, w, h, z=1):
    return '<widget name="%s" position="%d,%d" size="%d,%d" alphatest="blend" zPosition="%d" />\n' % (name, x, y, w, h, z)


# Behind the titles; it needs no widget of its own.
BAND = '<ePixmap pixmap="%s/band.png" position="0,0" size="1920,200" alphatest="blend" scale="1" zPosition="0" />\n' % ART


def text(name, x, y, w, h, size, color=theme.WHITE, back=theme.BG, align="left", z=3, bold=False, valign="center"):
    return ('<widget name="%s" position="%d,%d" size="%d,%d" font="%s;%d" halign="%s" valign="%s" foregroundColor="%s" '
            'backgroundColor="%s" transparent="1" zPosition="%d" />\n') % (
        name, x, y, w, h, HEADING if bold else "Regular", size, align, valign, color, back, z)


def load(screen, name, art, cache=None):
    """Put icons/cinema/<art>.png into a Pixmap widget. ``cache``: a dict that
    keeps the pictures used by several widgets."""
    try:
        from Tools.LoadPixmap import LoadPixmap
        pix = (cache or {}).get(art) or LoadPixmap(os.path.join(ART, art + ".png"))
        if cache is not None and pix is not None:
            cache[art] = pix
        if pix is None:
            return
        instance = screen[name].instance
        if desktop_size() != (BASE_W, BASE_H) and hasattr(instance, "setScale"):
            instance.setScale(1)
        instance.setPixmap(pix)
    except Exception:
        pass


def load_file(screen, name, path):
    """Fit a picture of any size into a Pixmap widget. True when shown."""
    try:
        from Tools.LoadPixmap import LoadPixmap
        pix = LoadPixmap(path)
        if pix is None:
            return False
        instance = screen[name].instance
        if hasattr(instance, "setPixmapScaleFlags"):
            import enigma
            instance.setPixmapScaleFlags(enigma.BT_SCALE | enigma.BT_KEEP_ASPECT_RATIO |
                                         enigma.BT_HALIGN_CENTER | enigma.BT_VALIGN_CENTER)
        elif hasattr(instance, "setScale"):
            instance.setScale(1)
        else:
            return False
        instance.setPixmap(pix)
        return True
    except Exception:
        return False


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


def width(screen, name, w, h):
    try:
        from enigma import eSize
        screen[name].instance.resize(eSize(max(1, scale_x(w)), max(1, scale_y(h))))
    except Exception:
        pass


def shares(size, good, check, total):
    """(green, yellow) widths of a state bar; a small number stays visible."""
    if total <= 0:
        return 0, 0
    part = lambda n: max(6, int(size * n / float(total))) if n else 0
    yellow = part(check)
    return min(part(good), size - yellow), yellow


def state_bar_skin(name, x, y, w, h):
    line = '<widget name="%s_%s" position="%d,%d" size="%d,%d" backgroundColor="%s" zPosition="%d" />\n'
    return "".join(line % (name, part, x, y, w, h, tint, z) for part, tint, z in (
        ("all", theme.PROGRESS_TRACK, 3), ("good", theme.GUIDE_GOOD, 4), ("check", theme.GUIDE_CHECK, 5)))


def state_bar(screen, name, x, y, w, h, counts, t=1.0):
    """Correct in green, to check in yellow, the rest stays grey."""
    good, check, none = counts
    green, yellow = [int(v * t) for v in shares(w, good, check, good + check + none)]
    for part, size, left in (("good", green, x), ("check", yellow, x + green)):
        if size:
            place(screen, "%s_%s" % (name, part), left, y)
            width(screen, "%s_%s" % (name, part), size, h)
        (screen["%s_%s" % (name, part)].show if size else screen["%s_%s" % (name, part)].hide)()


def ease(t):
    """Fast at the start, soft at the end."""
    return 1.0 - (1.0 - max(0.0, min(1.0, t))) ** 3


class Motion(object):
    """One short movement: ``paint(t)`` with t from 0.0 to 1.0. It follows the
    clock, so a slow receiver shows fewer steps and never a longer movement."""
    def __init__(self, screen, paint):
        from enigma import eTimer
        self._paint, self._begin, self._seconds = paint, 0.0, 0.0
        self._timer = eTimer()
        (self._timer.callback if hasattr(self._timer, "callback") else self._timer.timeout.get()).append(self._tick)
        screen.onClose.append(self._timer.stop)

    def start(self, seconds):
        self._begin, self._seconds = time.time(), seconds
        self._paint(0.0)
        self._timer.start(40, False)

    def finish(self):
        """Go to the end at once."""
        if self.busy():
            self._begin = 0.0
            self._tick()

    def busy(self):
        return self._timer.isActive()

    def _tick(self):
        done = time.time() - self._begin
        if not 0 <= done < self._seconds:       # finished, or the clock was set
            self._timer.stop()
            done = self._seconds
        self._paint(ease(done / self._seconds))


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
    skin = ('<screen name="EPGManagerMenu" position="0,0" size="1920,1080" title="EPG Manager" backgroundColor="%s" flags="wfNoBorder">\n' % theme.BG + BAND +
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
            color(self, "note%d" % i, DARK_SOFT if active else theme.MUTED_TEXT, back)
            (self["line%d" % i].show if shown and not active else self["line%d" % i].hide)()
        place(self, "focus", self.X, self.TOP + (self._index - self._first) * self.STEP)
        (self["focus"].show if total else self["focus"].hide)()
        self["hint"].setText(T("OK opens, EXIT goes back") + (T(".   %d of %d") % (self._index + 1, total) if total > self.ROWS else ""))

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


def panel_skin(name, title, rows, step, height, keys):
    """A list of ``rows`` lines on the left and an explanation on the right."""
    x, y, w = 90, 190, 1090
    lines = "".join(
        picture("line%d" % i, x, y + i * step, w, height, 1) +
        text("label%d" % i, x + 28, y + i * step, 720, height, 26, theme.WHITE, theme.CARD) +
        text("value%d" % i, x + 740, y + i * step, 322, height, 26, theme.ACCENT_PRIMARY, theme.CARD, "right")
        for i in range(rows))
    bars = "".join(theme.key_bar_skin("key_%s" % key, kx, 1002, kw, 50, color_, 25).replace(theme.FOOTER_PANEL, theme.BG)
                   for key, kx, kw, color_ in keys)
    return ('<screen name="%s" position="0,0" size="1920,1080" title="%s" backgroundColor="%s" flags="wfNoBorder">\n' % (name, title, theme.BG) + BAND +
            text("title", 90, 50, 1100, 84, 58, bold=True) + picture("focus", x, y, w, height, 2) + lines +
            text("help_title", 1260, 190, 570, 100, 36, bold=True, valign="top") +
            text("help_text", 1260, 300, 570, 600, 27, theme.MUTED_TEXT, valign="top") +
            text("status", 1100, 1002, 730, 50, 24, theme.DIM_TEXT, align="right") + bars + "</screen>")


class PanelScreen(Screen):
    """Shared behaviour of Settings and Guide sources: a scrolling list."""
    ROWS, STEP, ART = 9, 84, "setting"

    def __init__(self, session, title, keys):
        Screen.__init__(self, session)
        self._index = self._first = 0
        self["title"] = Label(title)
        self["focus"] = Pixmap()
        for name in ("help_title", "help_text", "status"):
            self[name] = Label("")
        for key, name in keys:
            self["key_%s_bar" % key] = Label("")
            self["key_%s" % key] = Label(name)
        for i in range(self.ROWS):
            self["line%d" % i] = Pixmap()
            self["label%d" % i] = Label("")
            self["value%d" % i] = Label("")
        self.onLayoutFinish.append(self._load_art)

    def _load_art(self):
        load(self, "focus", self.ART + "_on")
        for i in range(self.ROWS):
            load(self, "line%d" % i, self.ART)
        self.paint_list()

    def list_rows(self):
        """[(label, value, tint or None)] of every line."""
        return []

    def explain(self):
        """(title, text) for the line with the focus."""
        return "", ""

    def paint_list(self):
        rows = self.list_rows()
        self._index = max(0, min(self._index, len(rows) - 1))
        self._first = window(self._index, self._first, self.ROWS, len(rows))
        for i in range(self.ROWS):
            shown = self._first + i < len(rows)
            label, value, tint = rows[self._first + i] if shown else ("", "", None)
            active = shown and self._first + i == self._index
            back = theme.WHITE if active else theme.CARD
            self["label%d" % i].setText(label)
            self["value%d" % i].setText(value)
            color(self, "label%d" % i, DARK_TEXT if active else theme.WHITE, back)
            color(self, "value%d" % i, DARK_TEXT if active else tint or theme.ACCENT_PRIMARY, back)
            (self["line%d" % i].show if shown and not active else self["line%d" % i].hide)()
        place(self, "focus", 90, 190 + (self._index - self._first) * self.STEP)
        (self["focus"].show if rows else self["focus"].hide)()
        title, words = self.explain() if rows else ("", "")
        self["help_title"].setText(title)
        self["help_text"].setText(words)

    def go(self, step):
        count = len(self.list_rows())
        if count:
            self._index = (self._index + step) % count
            self.paint_list()

    def page(self, step):
        count = len(self.list_rows())
        if count:
            self._index = max(0, min(self._index + step * self.ROWS, count - 1))
            self.paint_list()

    def key_text(self, name, words):
        """The name of a colour key; an empty one hides it."""
        self["key_" + name].setText(words)
        (self["key_%s_bar" % name].show if words else self["key_%s_bar" % name].hide)()


DIAL_STEPS = 30            # pictures dial0 (empty) to dial30 (full)
ON_COLOR, OFF_COLOR = theme.WHITE, theme.ACCENT_PRIMARY
METER = ("dial", "logo", "chip", "percent", "ids_on", "ids_off")


def meter_skin():
    return (picture("dial", 1250, 700, 196, 196, 2) + picture("logo", 1293, 760, 110, 66, 3) + picture("chip", 1309, 864, 78, 34, 3) +
            text("percent", 1303, 863, 90, 34, 22, back="#14171D", align="center", z=4, bold=True) +
            text("ids_on", 1480, 730, 350, 66, 46, ON_COLOR, bold=True) + text("ids_off", 1480, 800, 350, 66, 46, OFF_COLOR, bold=True))


class MeterScreen(PanelScreen):
    """A list with the logo of a source, its ring and its IDs on and off."""
    _logo, _logos = None, {}         # the paths are kept while Enigma2 runs

    def __init__(self, session, title, keys):
        PanelScreen.__init__(self, session, title, keys)
        for name in METER:
            self[name] = Pixmap() if name in ("dial", "logo", "chip") else Label("")

    def paint_meter(self, sid, on, off):
        from ..core import source_board
        for name in METER:
            (self[name].show if on + off else self[name].hide)()
        if not on + off:
            return
        step, percent = source_board.dial(on, on + off, DIAL_STEPS)
        load(self, "dial", "dial%d" % step)
        load(self, "chip", "percent")
        self["percent"].setText("%d%%" % percent)
        self["ids_on"].setText("%d ON" % on)
        self["ids_off"].setText("%d OFF" % off)
        if self._logo != sid:
            self._logo = sid
            if not load_file(self, "logo", self._logo_path(sid)):
                load(self, "logo", "reel")

    def _logo_path(self, sid):
        if sid not in self._logos:
            try:
                from ..core import source_logo
                from ..core.mapping_store import MappingStore
                self._logos[sid] = source_logo.find(sid, lambda: MappingStore().all_readonly())
            except Exception:
                self._logos[sid] = ""
        return self._logos[sid]
