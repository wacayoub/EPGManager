# -*- coding: utf-8 -*-
"""
ui/screens.py

- SourcesScreen: per-source status list + PERSISTENT enable/disable +
  manual "update this source only" (spec sections 32/33).
- LogsAboutScreen: the last 80 lines of the rotating log file in a
  scrollable viewer, plus About text (spec 37/49).
"""

import os

from Screens.Screen import Screen
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.ScrollLabel import ScrollLabel

from . import theme
from ..core.logger import get_log_path
from ..core import diagnostics
from ..version import __version__
from .compat import adapt_skin
from ..core.i18n import T


class LogsAboutScreen(Screen):
    LOG_LINE_LIMIT = 80

    _KEY_BARS = (
        theme.key_bar_skin("key_red", 30, 1008, 420, 54, theme.BTN_RED)
    )

    skin = ("""
    <screen name="LogsAboutScreen" position="0,0" size="1920,1080" title="EPG Manager - Logs / About" backgroundColor="%(BG)s">
        <widget name="header_bg" position="0,0" size="1920,110" backgroundColor="%(PANEL)s" />
        <widget name="content_bg" position="30,125" size="1860,865" backgroundColor="%(PANEL)s" />
        <widget name="title" position="55,26" size="1500,60" font="%(HEADING)s;39" foregroundColor="%(WHITE)s" backgroundColor="%(PANEL)s" transparent="1" />
        <widget name="subtitle" position="60,145" size="1800,65" font="Regular;24" foregroundColor="%(MUTED_TEXT)s" backgroundColor="%(PANEL)s" transparent="1" />
        <widget name="text" position="60,220" size="1800,720" font="Regular;22" foregroundColor="%(TEXT)s" backgroundColor="%(PANEL)s" transparent="1" />
        <widget name="hint" position="480,1008" size="1410,54" font="Regular;24" halign="left" valign="center" foregroundColor="%(TEXT)s" backgroundColor="%(PANEL_ALT)s" transparent="0" />
        <widget name="footer_bg" position="0,990" size="1920,90" backgroundColor="%(FOOTER_PANEL)s" />
        <widget name="key_strip_rule" position="30,990" size="1860,2" backgroundColor="%(RULE)s" />
        """ + _KEY_BARS + """
    </screen>""") % theme.__dict__

    def __init__(self, session, config=None):
        Screen.__init__(self, session)
        self.config = config
        self["header_bg"] = Label("")
        self["content_bg"] = Label("")
        self["title"] = Label(T("Logs"))

        log_path = get_log_path()
        total_lines = self._count_lines(log_path)
        shown = min(total_lines, self.LOG_LINE_LIMIT)
        self["subtitle"] = Label(
            T("Version %s.   File: %s.   Last %d of %d lines") %
            (__version__, log_path, shown, total_lines))

        self["text"] = ScrollLabel(self._build_text(log_path))
        self["hint"] = Label(T("UP and DOWN scroll, 0 first page, 9 last page"))

        self["footer_bg"] = Label("")
        self["key_strip_rule"] = Label("")
        self["key_red_bar"] = Label("")
        self["key_red"] = Label(T("Back"))

        self["actions"] = ActionMap(
            ["OkCancelActions", "ColorActions", "DirectionActions", "NumberActions"],
            {
                "cancel": self.close,
                "red": self.close,
                "up": self._scroll_up,
                "down": self._scroll_down,
                "0": self._scroll_top,
                "9": self._scroll_bottom,
            },
            -1,
        )




    def _scroll_call(self, names):
        """Call the first ScrollLabel method available on this Enigma2 image."""
        widget = self["text"]
        for name in names:
            fn = getattr(widget, name, None)
            if callable(fn):
                try:
                    fn()
                except Exception:
                    pass
                return

    def _scroll_up(self):
        self._scroll_call(("pageUp", "up"))

    def _scroll_down(self):
        self._scroll_call(("pageDown", "down"))

    def _scroll_top(self):
        self._scroll_call(("goTop", "home", "top", "firstPage"))

    def _scroll_bottom(self):
        self._scroll_call(("goBottom", "end", "bottom", "lastPage"))

    def _count_lines(self, path):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                return sum(1 for _ in f)
        except Exception:
            return 0

    def _tail_log(self, path, n):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
            return "".join(lines[-n:]) if lines else T("(log is empty)")
        except Exception as e:
            return T("(could not read log: %s)") % e

    def _build_text(self, log_path):
        plugin_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        try:
            diag = diagnostics.summary(plugin_dir, self.config)
        except Exception as exc:
            diag = "QUICK DIAGNOSTICS\nUnavailable: %s" % exc
        # Developer checksums mean nothing to a user: keep the useful lines.
        diag = "\n".join(x for x in diag.splitlines() if not x.startswith(("Golden", "Overall", "QUICK")))
        about = "%s\n\n%s\n\n" % (diag.strip(), T("Last %d lines") % self.LOG_LINE_LIMIT)

        return about + self._tail_log(log_path, self.LOG_LINE_LIMIT)


# Universal receiver UI: adapt FHD-authored skin to active Enigma2 desktop.
for _epgm_screen in (LogsAboutScreen,):
    try:
        _epgm_screen.skin = adapt_skin(_epgm_screen.skin)
    except Exception:
        pass
try:
    del _epgm_screen
except Exception:
    pass
