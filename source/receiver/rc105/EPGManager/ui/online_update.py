# -*- coding: utf-8 -*-
"""Online Update UI for EPG Manager."""
from __future__ import absolute_import

import threading
import time

from enigma import eTimer, eSize
from Screens.Screen import Screen
from Components.ActionMap import ActionMap
from Components.Label import Label

from . import theme
from ..core.updater import OnlineUpdater, load_updater_settings
from ..version import __version__
from .compat import adapt_skin
from ..core.i18n import T


class OnlineUpdateScreen(Screen):
    _KEY_BARS = (
        theme.key_bar_skin("key_red", 30, 994, 420, 60, theme.BTN_RED) +
        theme.key_bar_skin("key_green", 510, 994, 420, 60, theme.BTN_GREEN) +
        theme.key_bar_skin("key_blue", 990, 994, 420, 60, theme.BTN_BLUE)
    )
    skin = ("""
    <screen name="OnlineUpdateScreen" position="0,0" size="1920,1080"
            title="EPG Manager Online Update" backgroundColor="%(BG)s" flags="wfNoBorder">
      <widget name="header_bg" position="0,0" size="1920,110" backgroundColor="%(PANEL)s" />
      <widget name="title" position="55,30" size="1120,62" font="%(HEADING)s;42" foregroundColor="%(WHITE)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="date" position="1320,20" size="260,62" font="Regular;22" halign="right" foregroundColor="%(MUTED_TEXT)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="clock" position="1580,18" size="300,62" font="Regular;45" halign="right" foregroundColor="%(WHITE)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="header_rule" position="55,103" size="1825,2" backgroundColor="%(RULE)s" />

      <widget name="left_panel" position="55,122" size="1180,850" backgroundColor="%(PANEL)s" />
      <widget name="section" position="82,145" size="1112,45" font="Regular;28" foregroundColor="%(ACCENT_SECONDARY)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="status" position="82,215" size="1112,54" font="Regular;31" foregroundColor="%(STATUS_GREEN)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="progress_track" position="82,292" size="1112,12" backgroundColor="%(PANEL_ROW_ALT)s" />
      <widget name="progress_fill" position="82,292" size="1,12" backgroundColor="%(ACCENT_PRIMARY)s" />
      <widget name="current_label" position="82,345" size="300,42" font="Regular;23" foregroundColor="%(MUTED_TEXT)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="current" position="400,345" size="760,42" font="Regular;26" foregroundColor="%(WHITE)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="latest_label" position="82,405" size="300,42" font="Regular;23" foregroundColor="%(MUTED_TEXT)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="latest" position="400,405" size="760,42" font="Regular;26" foregroundColor="%(ACCENT_PRIMARY)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="server_label" position="82,465" size="300,42" font="Regular;23" foregroundColor="%(MUTED_TEXT)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="server" position="400,465" size="760,92" font="Regular;20" foregroundColor="%(TEXT)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="notes_title" position="82,590" size="1080,42" font="Regular;24" foregroundColor="%(ACCENT_SECONDARY)s" backgroundColor="%(PANEL)s" transparent="1" />
      <widget name="notes" position="82,638" size="1080,235" font="Regular;22" foregroundColor="%(TEXT)s" backgroundColor="%(PANEL)s" transparent="1" />

      <widget name="right_panel" position="1260,122" size="620,850" backgroundColor="%(PANEL_BLUE)s" />
      <widget name="help_title" position="1305,190" size="530,50" font="Regular;31" halign="center" foregroundColor="%(WHITE)s" backgroundColor="%(PANEL_BLUE)s" transparent="1" />
      <widget name="help_rule" position="1365,262" size="410,2" backgroundColor="%(ACCENT_PRIMARY)s" />
      <widget name="help_text" position="1320,310" size="500,470" font="Regular;23" halign="center" valign="center" foregroundColor="%(TEXT)s" backgroundColor="%(PANEL_BLUE)s" transparent="1" />
      <widget name="help_status" position="1320,815" size="500,55" font="Regular;22" halign="center" foregroundColor="%(STATUS_GREEN)s" backgroundColor="%(PANEL_BLUE)s" transparent="1" />

      <widget name="footer_bg" position="0,972" size="1920,108" backgroundColor="%(FOOTER_PANEL)s" />
      <widget name="key_strip_rule" position="55,972" size="1825,2" backgroundColor="%(RULE)s" />
      """ + _KEY_BARS + """
    </screen>""") % theme.__dict__

    def __init__(self, session):
        Screen.__init__(self, session)
        self.session = session
        self.settings = load_updater_settings()
        self.updater = OnlineUpdater(__version__)
        self.manifest = None
        self.downloaded_ipk = None
        self._messages = []
        self._busy = False

        for name in ("header_bg", "header_rule", "left_panel", "progress_track", "progress_fill",
                     "right_panel", "help_rule", "footer_bg", "key_strip_rule"):
            self[name] = Label("")
        self["title"] = Label(T("Update the plugin"))
        self["date"] = Label("")
        self["clock"] = Label("")
        self["section"] = Label("")
        self["status"] = Label(T("Ready"))
        self["current_label"] = Label(T("Installed version"))
        self["current"] = Label(__version__)
        self["latest_label"] = Label(T("Latest version"))
        self["latest"] = Label(T("Not checked"))
        self["server_label"] = Label("")
        self["server"] = Label("")
        self["notes_title"] = Label(T("What is new"))
        self["notes"] = Label("")
        self["help_title"] = Label(T("How it works"))
        self["help_text"] = Label(
            "\n\n".join((T("GREEN looks for a new version."),
                         T("BLUE installs it. The file is verified and your settings are saved first."),
                         T("Restart the receiver interface at the end to use the new version.")))
        )
        self["help_status"] = Label("")
        for key, text in (("key_red", T("Back")), ("key_green", T("Check again")),
                          ("key_blue", T("Install"))):
            self[key + "_bar"] = Label("")
            self[key] = Label(text)

        self["actions"] = ActionMap(
            ["OkCancelActions", "ColorActions", "DirectionActions"],
            {"cancel": self.close, "red": self.close, "green": self.check_update,
             "blue": self.install_update, "ok": self.check_update}, -1)

        self._timer = eTimer()
        cb = self._timer.callback if hasattr(self._timer, "callback") else self._timer.timeout.get()
        cb.append(self._poll)
        self._timer.start(150, False)
        self._clock_timer = eTimer()
        cb2 = self._clock_timer.callback if hasattr(self._clock_timer, "callback") else self._clock_timer.timeout.get()
        cb2.append(self._refresh_clock)
        self._clock_timer.start(1000, False)
        self.onClose.append(self._cleanup)
        self._refresh_clock()
        if self.settings.get("manifest_url"):
            self.onLayoutFinish.append(self.check_update)

    def _refresh_clock(self):
        now = time.localtime()
        self["date"].setText(time.strftime("%A\n%d %b", now))
        self["clock"].setText(time.strftime("%H:%M", now))

    def _cleanup(self):
        for timer in (self._timer, self._clock_timer):
            try:
                timer.stop()
            except Exception:
                pass

    def _queue(self, kind, value=None):
        self._messages.append((kind, value))

    def _poll(self):
        while self._messages:
            kind, value = self._messages.pop(0)
            if kind == "status":
                self["status"].setText(str(value))
            elif kind == "latest":
                self["latest"].setText(str(value))
            elif kind == "notes":
                self["notes"].setText(str(value or ""))
            elif kind == "progress":
                done, total = value
                pct = int((100.0 * done / total)) if total else 0
                try:
                    self["progress_fill"].instance.resize(eSize(max(1, int(1112 * pct / 100.0)), 12))
                except Exception:
                    pass
                self["help_status"].setText("%d%%" % pct if total else "%d KB" % (done // 1024))
            elif kind == "checked":
                self.manifest = value
                tag = "%s%s" % (value.get("version"), T("  (new)") if value.get("newer") else T("  (installed)"))
                self["latest"].setText(tag)
                self["notes"].setText(value.get("notes") or T("No release notes supplied."))
                self["status"].setText(T("Update available") if value.get("newer") else T("You already have the latest version"))
                self["help_status"].setText(T("New version") if value.get("newer") else T("Up to date"))
                self._busy = False
            elif kind == "downloaded":
                self.downloaded_ipk = value
                self["status"].setText(T("Package verified. Installing..."))
                thread = threading.Thread(target=self._install_worker)
                thread.daemon = True
                thread.start()
            elif kind == "installed":
                self._busy = False
                self["status"].setText(T("Update installed successfully"))
                self["help_status"].setText(T("Installed"))
                self._ask_restart()
            elif kind == "error":
                self._busy = False
                self["status"].setText(T("Not possible: %s") % value)
                self["help_status"].setText(T("Failed"))

    def check_update(self):
        if self._busy:
            return
        url = (self.settings.get("manifest_url") or "").strip()
        if not url:
            return
        self._busy = True
        self["status"].setText(T("Checking update server..."))
        self["help_status"].setText(T("Checking"))
        thread = threading.Thread(target=self._check_worker, args=(url,))
        thread.daemon = True
        thread.start()

    def _check_worker(self, url):
        try:
            info = self.updater.check(url)
            self._queue("checked", info)
        except Exception as exc:
            self._queue("error", exc)



    def install_update(self):
        if self._busy:
            return
        if not self.manifest:
            self.check_update()
            return
        if not self.manifest.get("newer"):
            try:
                from Screens.MessageBox import MessageBox
                self.session.openWithCallback(
                    self._reinstall_answer, MessageBox,
                    T("Version %s is already installed.") % __version__ + "\n\n" + T("Reinstall it from the online server?"),
                    MessageBox.TYPE_YESNO, default=False)
                return
            except Exception:
                return
        self._start_download()

    def _reinstall_answer(self, answer):
        if answer:
            self._start_download()

    def _start_download(self):
        self._busy = True
        self["status"].setText(T("Downloading update..."))
        self["help_status"].setText(T("Downloading"))
        thread = threading.Thread(target=self._download_worker)
        thread.daemon = True
        thread.start()

    def _download_worker(self):
        try:
            path, _sha, _size = self.updater.download(self.manifest, progress=lambda d, t: self._queue("progress", (d, t)))
            self._queue("downloaded", path)
        except Exception as exc:
            self._queue("error", exc)

    def _install_worker(self):
        try:
            self.updater.install(self.downloaded_ipk)
            self._queue("installed", True)
        except Exception as exc:
            self._queue("error", exc)

    def _ask_restart(self):
        try:
            from Screens.MessageBox import MessageBox
            self.session.openWithCallback(
                self._restart_answer, MessageBox,
                T("EPG Manager was updated successfully.") + "\n\n" + T("Restart the receiver interface now?"),
                MessageBox.TYPE_YESNO, default=True)
        except Exception:
            pass

    def _restart_answer(self, answer):
        if not answer:
            return
        try:
            from Screens.Standby import TryQuitMainloop
            self.session.open(TryQuitMainloop, 3)
        except Exception:
            pass


# Universal receiver UI: adapt FHD-authored skin to active Enigma2 desktop.
for _epgm_screen in (OnlineUpdateScreen,):
    try:
        _epgm_screen.skin = adapt_skin(_epgm_screen.skin)
    except Exception:
        pass
try:
    del _epgm_screen
except Exception:
    pass
