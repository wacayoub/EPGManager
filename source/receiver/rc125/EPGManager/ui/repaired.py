# -*- coding: utf-8 -*-
"""rc102: what the automatic repair did, and the key to take it back."""
from __future__ import print_function

from Screens.Screen import Screen
from Screens.MessageBox import MessageBox
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.MenuList import MenuList

from . import cinema, theme
from .compat import adapt_skin
from ..core import auto_fix
from ..core.logger import get_logger
from ..core.i18n import T, num

log = get_logger(__name__)


class RepairedChannelsScreen(Screen):
    """What the automatic repair did, one line per channel."""
    skin = ('<screen name="EPGManagerRepaired" position="0,0" size="1920,1080" title="Repaired channels" backgroundColor="%s" flags="wfNoBorder">\n' % theme.BG + cinema.BAND +
            cinema.text("title", 90, 60, 1740, 84, 58, bold=True) +
            cinema.text("summary", 90, 148, 1740, 44, 26, theme.MUTED_TEXT) +
            '<widget name="list" position="90,220" size="1740,750" font="Regular;27" itemHeight="50" scrollbarMode="showOnDemand" '
            'foregroundColor="%(TEXT)s" backgroundColor="%(BG)s" foregroundColorSelected="%(WHITE)s" backgroundColorSelected="%(LIST_SELECTED)s" />\n' % theme.__dict__ +
            theme.key_bar_skin("key_red", 90, 1002, 250, 50, theme.BTN_RED, 25).replace(theme.FOOTER_PANEL, theme.BG) +
            theme.key_bar_skin("key_yellow", 370, 1002, 500, 50, theme.BTN_YELLOW, 25).replace(theme.FOOTER_PANEL, theme.BG) +
            "</screen>")

    def __init__(self, session, manager=None):
        Screen.__init__(self, session)
        self.manager = manager
        self.skinName = ["EPGManagerRepaired"]
        state = auto_fix.load_state()
        rows, seen = [], set()
        for row in state.get("names") or []:
            line = "%s   :   %s   (%s)" % tuple(row[:3]) if len(row) > 2 else ""
            if line and line.casefold() not in seen:
                seen.add(line.casefold())
                rows.append(line)
        self._total = int(state.get("fixed_total") or 0)
        self["title"] = Label(T("Repaired channels"))
        self["summary"] = Label(T("%s channels got a guide by themselves. Channel : its guide (source)") %
                                num(self._total))
        self["list"] = MenuList(rows or [T("Nothing had to be repaired yet")])
        self["key_red_bar"] = Label(""); self["key_red"] = Label(T("Back"))
        self["key_yellow_bar"] = Label(""); self["key_yellow"] = Label(T("Undo all the repairs") if self._total else "")
        self["actions"] = ActionMap(["OkCancelActions", "ColorActions"], {
            "cancel": self.close, "red": self.close, "ok": self.close, "yellow": self.undo_repairs}, -1)

    def undo_repairs(self):
        if not self._total:
            return
        if self.manager is not None and self.manager.is_busy():
            self.session.open(MessageBox, T("An update is running. Try again when it has finished."),
                              MessageBox.TYPE_INFO, timeout=5)
            return
        self.session.openWithCallback(
            self._undo_confirmed, MessageBox,
            T("Take the guide away from the %s repaired channels?") % num(self._total) + "\n" +
            T("Automatic repair is turned off too. The guides you chose yourself do not change."),
            MessageBox.TYPE_YESNO, default=False)

    def _undo_confirmed(self, yes):
        if not yes:
            return
        try:
            count = auto_fix.undo()
            text = T("%s channels were put back. Automatic repair is off.") % num(count)
        except Exception:
            log.exception("Undo of the automatic repairs failed")
            text = T("The repairs could not be undone. See the logs.")
        self.session.openWithCallback(lambda *_a: self.close(), MessageBox, text, MessageBox.TYPE_INFO, timeout=8)


RepairedChannelsScreen.skin = adapt_skin(RepairedChannelsScreen.skin)
