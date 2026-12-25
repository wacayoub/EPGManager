# -*- coding: utf-8 -*-
"""rc108: a small message in the corner when the daily update failed.

The channel keeps playing. The box waits for the TV picture: never in standby,
never above a menu. OK opens EPG Manager, EXIT closes it, and it leaves alone
after a minute.
"""
from __future__ import print_function

import time

from enigma import eActionMap, eTimer
from Screens.Screen import Screen
from Components.Label import Label

from . import theme
from .cinema import text
from .compat import adapt_skin
from ..core.logger import get_logger
from ..core import i18n
from ..core.i18n import T

log = get_logger(__name__)
SECONDS, WAIT = 60, 12 * 3600
KEY_OK, KEY_EXIT = (28, 352), (1, 174)
_CURRENT = []


class UpdateAlert(Screen):
    skin = ('<screen name="EPGManagerAlert" position="1210,60" size="650,196" title="EPG Manager" backgroundColor="%s" flags="wfNoBorder" zPosition="20">\n' % theme.CARD +
            '<eLabel position="0,0" size="8,196" backgroundColor="%s" />\n' % theme.STATUS_ORANGE +
            text("title", 36, 16, 590, 44, 30, theme.WHITE, theme.CARD, bold=True) +
            text("words", 36, 62, 590, 76, 25, theme.TEXT, theme.CARD, valign="top") +
            text("keys", 36, 146, 590, 36, 23, theme.MUTED_TEXT, theme.CARD) + "</screen>")

    def __init__(self, session):
        Screen.__init__(self, session)
        self.skinName = ["EPGManagerAlert"]
        self["title"] = Label(T("The TV guide was not updated"))
        self["words"] = Label(T("Three attempts failed. The old guide stays, and the next try is tomorrow."))
        self["keys"] = Label(T("OK opens EPG Manager, EXIT closes this"))


UpdateAlert.skin = adapt_skin(UpdateAlert.skin)


def _watching_tv():
    """The session, when only the TV picture is on the screen."""
    from Screens.InfoBar import InfoBar
    from Screens.Standby import inStandby
    bar = InfoBar.instance
    return bar.session if bar and not inStandby and bar.session.current_dialog is bar else None


class _Alert(object):
    def __init__(self, open_plugin):
        self.open_plugin, self.dialog, self.session = open_plugin, None, None
        self.until = time.time() + WAIT
        self.answer = None
        self.timer = eTimer()
        cb = self.timer.callback if hasattr(self.timer, "callback") else self.timer.timeout.get()
        cb.append(self.tick)
        self.timer.start(500, False)

    def tick(self):
        try:
            if self.answer is not None:
                self.stop()
                if self.answer:
                    self.open_plugin(self.session)
            elif time.time() > self.until:
                self.stop()
            elif self.dialog is None:
                self.session = _watching_tv()
                if self.session:
                    i18n.start()
                    self.dialog = self.session.instantiateDialog(UpdateAlert)
                    self.dialog.show()
                    eActionMap.getInstance().bindAction("", -0x7FFFFFFF, self.key)
                    self.until = time.time() + SECONDS
            elif not _watching_tv():
                self.stop()             # the user opened something else
        except Exception:
            log.exception("Update message")
            self.stop()

    def key(self, key, flag):
        """Take OK and EXIT, leave every other key to the TV."""
        if self.answer is None and key in KEY_OK + KEY_EXIT and _watching_tv():
            if flag == 1:               # released
                self.answer = key in KEY_OK
            return 1
        return 0

    def stop(self):
        self.timer.stop()
        if self.dialog is not None:
            eActionMap.getInstance().unbindAction("", self.key)
            self.dialog.hide()
            self.session.deleteDialog(self.dialog)
            self.dialog = None
        if self in _CURRENT:
            _CURRENT.remove(self)


def show(open_plugin):
    """Show the message once, as soon as somebody watches TV."""
    if not _CURRENT:
        _CURRENT.append(_Alert(open_plugin))
