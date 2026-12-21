# -*- coding: utf-8 -*-
"""rc92 GUIDE tab: one channel's programmes, laid out like the official
OSN / beIN / Canal+ guide pages (logo, days, programme list, details).

It reads the receiver's EPG cache, so it works for every channel and every
country, whatever filled the guide (EPG Manager, satellite EIT, ...).
"""
from __future__ import print_function

import time

from enigma import eEPGCache, eListboxPythonMultiContent, eServiceCenter, eServiceReference, gFont, \
    RT_HALIGN_LEFT, RT_HALIGN_RIGHT, RT_VALIGN_CENTER, eTimer
from Screens.Screen import Screen
from Screens.MessageBox import MessageBox
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.MenuList import MenuList
from Components.Pixmap import Pixmap
from Components.ProgressBar import ProgressBar

from . import theme
from .compat import MultiContentEntryText, adapt_skin
from ..core import guide_data
from ..core.logger import get_logger

log = get_logger(__name__)

_DAY_X, _DAY_W, _DAY_STEP = 40, 165, 180


def _day_skin():
    out = []
    for i in range(guide_data.DAYS):
        x = _DAY_X + i * _DAY_STEP
        out.append('<widget name="day%d" position="%d,232" size="%d,48" font="Regular;21" halign="center" '
                   'valign="center" foregroundColor="%s" backgroundColor="%s" transparent="0" />'
                   % (i, x, _DAY_W, theme.MUTED_TEXT, theme.CARD))
    return "\n      ".join(out)


class GuideList(MenuList):
    ROW_H = 104

    def __init__(self):
        MenuList.__init__(self, [], False, eListboxPythonMultiContent)
        self.l.setFont(0, gFont("Regular", 27))
        self.l.setFont(1, gFont("Regular", 20))
        self.l.setFont(2, gFont("Regular", 30))
        self.l.setFont(3, gFont("Regular", 18))
        self.l.setItemHeight(self.ROW_H)

    def set_rows(self, rows, now):
        out = []
        for row in rows:
            if row.get("_empty"):
                out.append([row, MultiContentEntryText(pos=(24, 0), size=(1000, self.ROW_H), font=1,
                            flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER, text=row["text"],
                            color=theme.MUTED_TEXT_INT, color_sel=theme.WHITE_INT)])
                continue
            past = row["end"] <= now
            title_color = theme.MUTED_TEXT_INT if past else theme.WHITE_INT
            sub = row.get("short") or guide_data.duration_text(row["end"] - row["begin"])
            entry = [row,
                     MultiContentEntryText(pos=(24, 14), size=(130, 40), font=2, flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER,
                                           text=guide_data.clock(row["begin"]),
                                           color=theme.ACCENT_SECONDARY_INT, color_sel=theme.ACCENT_SECONDARY_INT),
                     MultiContentEntryText(pos=(24, 58), size=(130, 30), font=1, flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER,
                                           text=guide_data.clock(row["end"]),
                                           color=theme.DIM_TEXT_INT, color_sel=theme.MUTED_TEXT_INT),
                     MultiContentEntryText(pos=(170, 10), size=(760 if row.get("now") else 880, 44), font=0,
                                           flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER, text=row["title"],
                                           color=title_color, color_sel=theme.WHITE_INT),
                     MultiContentEntryText(pos=(170, 56), size=(880, 34), font=1, flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER,
                                           text=sub[:110], color=theme.DIM_TEXT_INT, color_sel=theme.MUTED_TEXT_INT)]
            if row.get("now"):
                entry.append(MultiContentEntryText(pos=(940, 16), size=(110, 32), font=3,
                                                   flags=RT_HALIGN_RIGHT | RT_VALIGN_CENTER, text="ON NOW",
                                                   color=theme.STATUS_RED_INT, color_sel=theme.STATUS_RED_INT))
            out.append(entry)
        self.setList(out)


class EPGManagerGuideScreen(Screen):
    skin = ("""
    <screen name="EPGManagerGuideV2" position="0,0" size="1920,1080" title="EPG Manager Guide" backgroundColor="%(BG)s" flags="wfNoBorder">
      <widget name="top" position="0,0" size="1920,90" backgroundColor="%(HEADER)s" />
      <widget name="brand" position="42,22" size="700,44" font="Regular;32" foregroundColor="%(WHITE)s" backgroundColor="%(HEADER)s" transparent="1" />
      <widget name="clock" position="1380,28" size="500,34" font="Regular;24" halign="right" foregroundColor="%(DIM_TEXT)s" backgroundColor="%(HEADER)s" transparent="1" />

      <widget name="logo_bg" position="40,110" size="250,104" backgroundColor="%(CARD)s" />
      <widget name="picon" position="55,116" size="220,92" alphatest="blend" scale="1" />
      <widget name="channel" position="320,112" size="1100,56" font="Regular;42" foregroundColor="%(WHITE)s" backgroundColor="%(BG)s" transparent="1" />
      <widget name="channel_info" position="322,170" size="1100,32" font="Regular;22" foregroundColor="%(DIM_TEXT)s" backgroundColor="%(BG)s" transparent="1" />
      <widget name="channel_keys" position="1420,140" size="460,34" font="Regular;22" halign="right" foregroundColor="%(DIM_TEXT)s" backgroundColor="%(BG)s" transparent="1" />

      %(DAYS)s

      <widget name="list" position="40,305" size="1060,624" scrollbarMode="showOnDemand" backgroundColor="%(CARD)s" backgroundColorSelected="%(NAV_ACTIVE)s" />

      <widget name="detail_bg" position="1120,305" size="760,624" backgroundColor="%(CARD)s" />
      <widget name="detail_rail" position="1120,305" size="760,5" backgroundColor="%(ACCENT_PRIMARY)s" />
      <widget name="detail_title" position="1146,330" size="710,92" font="Regular;32" foregroundColor="%(WHITE)s" backgroundColor="%(CARD)s" transparent="1" />
      <widget name="detail_meta" position="1146,428" size="710,32" font="Regular;22" foregroundColor="%(ACCENT_SECONDARY)s" backgroundColor="%(CARD)s" transparent="1" />
      <widget name="detail_progress" position="1146,470" size="710,6" borderWidth="0" backgroundColor="%(PROGRESS_TRACK)s" foregroundColor="%(ACCENT_PRIMARY)s" />
      <widget name="detail_text" position="1146,494" size="710,420" font="Regular;23" foregroundColor="%(MUTED_TEXT)s" backgroundColor="%(CARD)s" transparent="1" />

      <widget name="footer" position="0,1000" size="1920,80" backgroundColor="%(FOOTER_PANEL)s" />
      <widget name="key_red_bar" position="42,1022" size="6,36" backgroundColor="%(BTN_RED)s" />
      <widget name="key_red" position="62,1015" size="300,50" font="Regular;23" valign="center" foregroundColor="%(WHITE)s" backgroundColor="%(FOOTER_PANEL)s" transparent="1" />
      <widget name="key_green_bar" position="402,1022" size="6,36" backgroundColor="%(BTN_GREEN)s" />
      <widget name="key_green" position="422,1015" size="300,50" font="Regular;23" valign="center" foregroundColor="%(WHITE)s" backgroundColor="%(FOOTER_PANEL)s" transparent="1" />
      <widget name="key_yellow_bar" position="762,1022" size="6,36" backgroundColor="%(BTN_YELLOW)s" />
      <widget name="key_yellow" position="782,1015" size="300,50" font="Regular;23" valign="center" foregroundColor="%(WHITE)s" backgroundColor="%(FOOTER_PANEL)s" transparent="1" />
      <widget name="key_blue_bar" position="1122,1022" size="6,36" backgroundColor="%(BTN_BLUE)s" />
      <widget name="key_blue" position="1142,1015" size="300,50" font="Regular;23" valign="center" foregroundColor="%(WHITE)s" backgroundColor="%(FOOTER_PANEL)s" transparent="1" />
      <widget name="key_hint" position="1440,1015" size="446,50" font="Regular;20" halign="right" valign="center" foregroundColor="%(DIM_TEXT)s" backgroundColor="%(FOOTER_PANEL)s" transparent="1" />
    </screen>""") % dict(theme.__dict__, DAYS=_day_skin())

    def __init__(self, session, config=None, service=None):
        Screen.__init__(self, session)
        self.skinName = ["EPGManagerGuideV2"]
        self.session = session
        self.config = config
        for name in ("top", "logo_bg", "detail_bg", "detail_rail", "footer",
                     "key_red_bar", "key_green_bar", "key_yellow_bar", "key_blue_bar"):
            self[name] = Label("")
        self["brand"] = Label("EPG MANAGER  /  GUIDE")
        self["clock"] = Label("")
        self["picon"] = Pixmap()
        self["channel"] = Label("")
        self["channel_info"] = Label("")
        self["channel_keys"] = Label("CH-  ◄  channel  ►  CH+")
        for i in range(guide_data.DAYS):
            self["day%d" % i] = Label("")
        self["list"] = GuideList()
        self["detail_title"] = Label("")
        self["detail_meta"] = Label("")
        self["detail_progress"] = ProgressBar()
        self["detail_text"] = Label("")
        self["key_red"] = Label("Back")
        self["key_green"] = Label("Record")
        self["key_yellow"] = Label("Remind me")
        self["key_blue"] = Label("Watch now")
        self["key_hint"] = Label("◄ ► day  •  OK details")

        self.day = 0
        self.rows = []
        self.services, self.bouquet_name = self._bouquet_services()
        self.index = self._start_index(service)
        self._week = {}

        self["actions"] = ActionMap(["OkCancelActions", "EPGSelectActions", "DirectionActions"], {
            "cancel": self.close, "red": self.close, "ok": self._details, "info": self._details,
            "left": self._prev_day, "right": self._next_day,
            "nextBouquet": self._next_day, "prevBouquet": self._prev_day,
            "nextService": self._next_channel, "prevService": self._prev_channel,
            "timerAdd": self._record, "yellow": self._remind, "blue": self._watch,
        }, -1)
        self["list"].onSelectionChanged.append(self._paint_detail)
        self._timer = eTimer()
        cb = self._timer.callback if hasattr(self._timer, "callback") else self._timer.timeout.get()
        cb.append(self._tick)
        self.onLayoutFinish.append(self._load)
        self.onClose.append(self._cleanup)

    # ------------------------------------------------------------ channels
    def _bouquet_services(self):
        """Services of the bouquet the channel list is on (else Favourites)."""
        root, name = None, ""
        try:
            from Screens.InfoBar import InfoBar
            root = InfoBar.instance.servicelist.getRoot()
        except Exception:
            root = None
        if root is None or not root.valid():
            root = eServiceReference('1:7:1:0:0:0:0:0:0:0:FROM BOUQUET "userbouquet.favourites.tv" ORDER BY bouquet')
        center = eServiceCenter.getInstance()
        try:
            name = center.info(root).getName(root) or ""
        except Exception:
            name = ""
        services = []
        try:
            content = center.list(root).getContent("SN", True) or []
        except Exception:
            content = []
        for ref, title in content:
            sref = eServiceReference(ref)
            if sref.flags & (eServiceReference.isMarker | eServiceReference.isDirectory):
                continue
            services.append((ref, (title or "").replace("\x86", "").replace("\x87", "")))
        return services, name

    def _start_index(self, service):
        ref = service
        if ref is None:
            try:
                cur = self.session.nav.getCurrentlyPlayingServiceOrGroup()
                ref = cur.toString() if cur else None
            except Exception:
                ref = None
        if ref:
            for idx, (sref, _name) in enumerate(self.services):
                if sref == ref:
                    return idx
            # The channel on screen is not in this bouquet: show it first.
            self.services.insert(0, (ref, ""))
        return 0

    def _current(self):
        if not self.services:
            return None, ""
        ref, name = self.services[self.index % len(self.services)]
        if not name:
            try:
                from ServiceReference import ServiceReference
                name = ServiceReference(ref).getServiceName()
            except Exception:
                name = ref
        return ref, name

    # --------------------------------------------------------------- load
    def _load(self):
        now = int(time.time())
        ref, name = self._current()
        self["clock"].setText(time.strftime("%a %d %b  %H:%M", time.localtime(now)))
        self["channel"].setText(name or "No channel in this bouquet")
        self._paint_picon(ref)
        self._paint_days(now)
        if ref is None:
            self.rows = []
        else:
            if ref not in self._week:
                self._week = {ref: self._lookup_week(ref, now)}
            start, end = guide_data.day_bounds(now, self.day)
            self.rows = guide_data.rows_for_day(self._week[ref], start, end, now)
        total = len(self.services)
        week_count = len(self._week.get(ref) or ())
        info = ["%d / %d" % (self.index + 1, total) if total else ""]
        if self.bouquet_name:
            info.append(self.bouquet_name)
        info.append("%d programmes this week" % week_count if week_count else "no guide on this receiver yet")
        self["channel_info"].setText("  •  ".join(x for x in info if x))
        if self.rows:
            self["list"].set_rows(self.rows, now)
            self["list"].moveToIndex(guide_data.first_row(self.rows) if self.day == 0 else 0)
        else:
            text = ("No programmes for this day." if week_count else
                    "No guide for this channel yet. Map it in EPG Manager > MAPPING, then import.")
            self["list"].set_rows([{"_empty": True, "text": text}], now)
        self._paint_detail()
        self._timer.start(30000, False)

    def _lookup_week(self, ref, now):
        try:
            epg = eEPGCache.getInstance()
            start = guide_data.local_midnight(now)
            minutes = (guide_data.day_bounds(now, guide_data.DAYS - 1)[1] - start) // 60
            return epg.lookupEvent(["IBDTSE", (ref, 0, start, minutes)]) or []
        except Exception:
            log.exception("Guide lookup failed for %s", ref)
            return []

    def _tick(self):
        self["clock"].setText(time.strftime("%a %d %b  %H:%M", time.localtime(time.time())))
        self._paint_detail()

    # -------------------------------------------------------------- paint
    def _paint_picon(self, ref):
        path = ""
        try:
            from Components.Renderer.Picon import getPiconName
            path = getPiconName(ref) if ref else ""
        except Exception:
            path = ""
        try:
            if path:
                from Tools.LoadPixmap import LoadPixmap
                self["picon"].instance.setPixmap(LoadPixmap(path))
                self["picon"].show()
            else:
                self["picon"].hide()
        except Exception:
            self["picon"].hide()

    def _paint_days(self, now):
        for i, text in enumerate(guide_data.day_labels(now)):
            widget = self["day%d" % i]
            widget.setText(text)
            active = i == self.day
            try:
                from enigma import gRGB
                widget.instance.setBackgroundColor(gRGB(int((theme.ACCENT_PRIMARY if active else theme.CARD)[1:], 16)))
                widget.instance.setForegroundColor(gRGB(int((theme.BG if active else theme.MUTED_TEXT)[1:], 16)))
            except Exception:
                pass

    def _selected(self):
        try:
            cur = self["list"].getCurrent()
        except Exception:
            cur = None
        row = cur[0] if isinstance(cur, (list, tuple)) and cur else cur
        return row if isinstance(row, dict) and not row.get("_empty") else None

    def _paint_detail(self):
        now = int(time.time())
        row = self._selected()
        if not row:
            self["detail_title"].setText("")
            self["detail_meta"].setText("")
            self["detail_text"].setText("")
            self["detail_progress"].setValue(0)
            return
        running = row["begin"] <= now < row["end"]
        self["detail_title"].setText(row["title"])
        self["detail_meta"].setText(guide_data.meta_text(dict(row, now=running), now))
        self["detail_progress"].setValue(int(100 * (now - row["begin"]) / max(1, row["end"] - row["begin"])) if running else 0)
        self["detail_text"].setText(guide_data.detail_text(row))

    # ------------------------------------------------------------- keys
    def _next_day(self):
        if self.day < guide_data.DAYS - 1:
            self.day += 1
            self._load()

    def _prev_day(self):
        if self.day > 0:
            self.day -= 1
            self._load()

    def _next_channel(self):
        if self.services:
            self.index = (self.index + 1) % len(self.services)
            self._load()

    def _prev_channel(self):
        if self.services:
            self.index = (self.index - 1) % len(self.services)
            self._load()

    def _details(self):
        row = self._selected()
        if row:
            text = "%s\n%s\n\n%s" % (row["title"], guide_data.meta_text(row, int(time.time())), guide_data.detail_text(row))
            self.session.open(MessageBox, text, MessageBox.TYPE_INFO)

    def _event(self, row):
        ref, _name = self._current()
        try:
            return ref, eEPGCache.getInstance().lookupEventId(eServiceReference(ref), int(row["id"]))
        except Exception:
            return ref, None

    def _timer_entry(self, row, justplay):
        from RecordTimer import RecordTimerEntry, parseEvent
        from ServiceReference import ServiceReference
        ref, event = self._event(row)
        if event is None:
            return None
        begin, end, name, description, eit = parseEvent(event)[:5]
        if justplay:
            end = begin + 60
        return RecordTimerEntry(ServiceReference(ref), begin, end, name, description, eit, justplay=justplay)

    def _record(self):
        row = self._selected()
        if not row or row["end"] <= time.time():
            return
        try:
            from Screens.TimerEntry import TimerEntry
            entry = self._timer_entry(row, False)
            if entry is None:
                return self.session.open(MessageBox, "This programme is no longer in the guide.", MessageBox.TYPE_INFO, timeout=4)
            self.session.openWithCallback(self._timer_done, TimerEntry, entry)
        except Exception:
            log.exception("Guide record failed")

    def _timer_done(self, answer):
        if answer and answer[0]:
            try:
                conflicts = self.session.nav.RecordTimer.record(answer[1])
                if conflicts:
                    self.session.open(MessageBox, "This timer clashes with another one. Check the timer list.",
                                      MessageBox.TYPE_WARNING, timeout=6)
            except Exception:
                log.exception("Guide timer save failed")

    def _remind(self):
        row = self._selected()
        if not row or row["begin"] <= time.time():
            return self.session.open(MessageBox, "Pick a programme that has not started yet.", MessageBox.TYPE_INFO, timeout=3)
        try:
            entry = self._timer_entry(row, True)
            if entry is None:
                return
            conflicts = self.session.nav.RecordTimer.record(entry)
            msg = ("The receiver will switch to this channel at %s." % guide_data.clock(row["begin"])
                   if not conflicts else "A timer already exists at that time.")
            self.session.open(MessageBox, msg, MessageBox.TYPE_INFO, timeout=4)
        except Exception:
            log.exception("Guide reminder failed")

    def _watch(self):
        ref, _name = self._current()
        if not ref:
            return
        try:
            self.session.nav.playService(eServiceReference(ref))
        except Exception:
            log.exception("Guide zap failed")
        self.close()

    def _cleanup(self):
        try:
            self._timer.stop()
        except Exception:
            pass


try:
    EPGManagerGuideScreen.skin = adapt_skin(EPGManagerGuideScreen.skin)
except Exception:
    pass
