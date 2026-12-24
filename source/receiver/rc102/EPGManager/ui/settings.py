# -*- coding: utf-8 -*-
"""EPGManager rc70 global settings.

Remote EPG generation is handled by GitHub. The receiver owns one independent
Native Auto Import scheduler, which consumes the prepared/direct feeds.
"""
from __future__ import print_function

import time

from Screens.Screen import Screen
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap

from . import cinema, theme
from ..core import auto_fix
from .compat import adapt_skin



def _utc_offset_minutes():
    """Receiver local offset from UTC, in minutes (0 when the box runs on UTC)."""
    try:
        return int(round(time.localtime().tm_gmtoff / 60.0))
    except Exception:
        return 0


def _format_offset(minutes):
    sign = "+" if minutes >= 0 else "-"
    hours, mins = divmod(abs(int(minutes)), 60)
    return "UTC%s%d" % (sign, hours) + (":%02d" % mins if mins else "")


_UTC_ZONES = ("", "UTC", "UCT", "GMT", "Universal", "Zulu", "GMT0", "GMT+0", "GMT-0", "Greenwich")


def _receiver_zone():
    """IANA zone name of the receiver clock, e.g. 'Africa/Casablanca' ('' if unknown)."""
    try:
        import os
        target = os.path.realpath("/etc/localtime")
        if "/zoneinfo/" in target:
            return target.split("/zoneinfo/", 1)[1]
    except Exception:
        pass
    return ""


def _is_utc_zone(zone):
    return str(zone or "").replace("Etc/", "") in _UTC_ZONES


def _local_clock(value):
    """HH:MM on the receiver clock for a time stored in UTC."""
    try:
        total = (int(value[0]) * 60 + int(value[1]) + _utc_offset_minutes()) % 1440
        return "%02d:%02d" % (total // 60, total % 60)
    except Exception:
        return "--:--"


def _import_time_local_note():
    """rc87: say on which clock the time is shown, the plugin is used worldwide."""
    offset = _utc_offset_minutes()
    zone = _receiver_zone()
    if not offset and _is_utc_zone(zone):
        return ("Your receiver runs on UTC. If that is not your local time, "
                "set your time zone in the time settings of the receiver.")
    # rc88: name the real zone. A zone at UTC+0 today (Africa/Casablanca,
    # Europe/London in winter, Europe/Lisbon) is not "running on UTC".
    where = _format_offset(offset) if offset else "UTC+0"
    if zone and not _is_utc_zone(zone):
        where = "%s, %s" % (zone, where)
    return "Shown on the clock of this receiver (%s)." % where


class _RepairSwitch(object):
    """The automatic repair as a settings value (kept in its own small file)."""
    def __init__(self):
        self.value = auto_fix.enabled()

    def save(self):
        auto_fix.set_enabled(bool(self.value))


class EPGManagerSettingsScreen(Screen):
    ROWS = 9
    ROW_X, ROW_Y, ROW_W, ROW_H, ROW_STEP = 90, 210, 1090, 76, 84

    _ROWS_SKIN = "".join(
        cinema.picture("rowbg%d" % i, x, y + i * step, w, h, 1) +
        cinema.text("rowlabel%d" % i, x + 30, y + i * step, 730, h, 28, theme.WHITE, theme.CARD) +
        cinema.text("rowvalue%d" % i, x + 770, y + i * step, 290, h, 28, theme.ACCENT_PRIMARY, theme.CARD, "right")
        for i, (x, y, w, h, step) in enumerate([(90, 210, 1090, 76, 84)] * 9))
    skin = ('<screen name="EPGManagerSettingsCinema" position="0,0" size="1920,1080" title="Settings" backgroundColor="%s" flags="wfNoBorder">\n' % theme.BG +
            cinema.text("title", 90, 60, 1100, 84, 58, bold=True) +
            cinema.picture("focus", ROW_X, ROW_Y, ROW_W, ROW_H, 2) + _ROWS_SKIN +
            cinema.text("help_title", 1260, 210, 570, 60, 36, theme.WHITE, bold=True) +
            cinema.text("help_text", 1260, 290, 570, 560, 27, theme.MUTED_TEXT, valign="top") +
            theme.key_bar_skin("key_red", 90, 1002, 250, 50, theme.BTN_RED, 25).replace(theme.FOOTER_PANEL, theme.BG) +
            theme.key_bar_skin("key_green", 370, 1002, 250, 50, theme.BTN_GREEN, 25).replace(theme.FOOTER_PANEL, theme.BG) +
            theme.key_bar_skin("key_yellow", 650, 1002, 420, 50, theme.BTN_YELLOW, 25).replace(theme.FOOTER_PANEL, theme.BG) +
            theme.key_bar_skin("key_blue", 1100, 1002, 500, 50, theme.BTN_BLUE, 25).replace(theme.FOOTER_PANEL, theme.BG) +
            "</screen>")

    # key: (name of the setting, explanation)
    TEXTS = {
        "native_import_schedule_enabled": ("Update every day", "Downloads the guide and repairs the channels once a day, by itself."),
        "native_import_time": ("Time of the update", "Choose a moment when the receiver is on or in standby."),
        "auto_fix": ("Repair channels by itself", "A channel without a guide gets the right one when a source has it and the match is safe. The guides you chose yourself never change."),
        "epg_days": ("Days of guide", "How many days to ask from the sources. Most sources give up to 7."),
        "performance_mode": ("Speed", "Gentle keeps the receiver light. Balanced suits most receivers. Fast downloads more at the same time."),
        "native_long_desc_days": ("Days with full descriptions", "Long descriptions use memory. Beyond these days only the title and short text are kept."),
        "native_import_only_iptv": ("Guide for IPTV channels only", "Yes leaves the satellite channels with the guide of the broadcaster."),
        "native_clear_before_import": ("Empty the guide before an update", "No keeps the current guide and adds the new one. Choose Yes only if old programmes stay on screen."),
        "safe_source_replacement": ("Refuse an empty guide", "If a source sends an empty or broken file, the last good one stays in use."),
        "reject_abnormal_drop": ("Refuse a guide that shrinks", "If a source suddenly loses most of its programmes, the last good one stays in use."),
        "skip_unchanged_sources": ("Skip sources that did not change", "Saves time and keeps the receiver quiet."),
        "sources": ("Guide sources", "Choose where your guide comes from."),
        "repaired": ("Repaired channels", "The channels that got a guide by themselves. You can also put them back as they were."),
        "check": ("Check the receiver", "Clock, time zone, sources and duplicates, with the logs for support."),
        "update": ("Update the plugin", "Look for a new version and install it."),
        "timeout_seconds": ("Seconds to wait for a source", "Raise it if your internet connection is slow."),
    }
    # Lines that open a screen instead of changing a value.
    ACTIONS = ("sources", "repaired", "check", "update")
    BASIC = ("native_import_schedule_enabled", "native_import_time", "auto_fix", "epg_days", "performance_mode")
    EXPERT = ("native_long_desc_days", "native_import_only_iptv", "native_clear_before_import", "safe_source_replacement",
              "reject_abnormal_drop", "skip_unchanged_sources", "timeout_seconds")

    _ALL_FIELDS = (
        "background_source_updates", "background_local_time",
        "download_schedule_enabled", "schedule_mode", "daily_update_time",
        "weekly_update_day", "monthly_update_day", "update_interval_hours",
        "auto_sync_enabled", "native_import_after_sync", "epg_days", "epg_output_dir",
        "native_import_only_iptv", "native_clear_before_import", "native_long_desc_days", "native_confirm_before_import",
        "parallel_workers", "retry_count", "timeout_seconds", "logging_level", "debug_mode",
        "auto_jump_best_match", "map_next_unmapped", "protect_manual_mappings", "color_id_health",
        "performance_mode", "safe_source_replacement", "reject_abnormal_drop", "skip_unchanged_sources",
        # Legacy switches are deliberately persisted OFF so an old config can
        # never start a second Native Import timer alongside the v6.3 cycle.
        "native_import_schedule_enabled", "native_import_time", "auto_import_after_update",
    )

    def __init__(self, session, config, manager=None, start_key=None):
        Screen.__init__(self, session)
        self.skinName = ["EPGManagerSettingsCinema"]
        self.session = session
        self.epg_config = config
        self.manager = manager
        self._repair = _RepairSwitch()
        self._repair_seen = self._repair.value
        self._advanced = start_key in self.EXPERT
        self._page_indexes = {}
        self._index = 0
        self.entries = []
        self._original = self._take_snapshot()
        self._build_entries()
        for i, entry in enumerate(self.entries):
            if start_key and entry[1] == start_key:
                self._index = i
        self["title"] = Label("Settings")
        self["focus"] = Pixmap()
        self["help_title"] = Label(""); self["help_text"] = Label("")
        for key, name in (("red", "Cancel"), ("green", "Save"), ("yellow", "Expert settings"), ("blue", "Recommended values")):
            self["key_%s_bar" % key] = Label("")
            self["key_%s" % key] = Label(name)
        for i in range(self.ROWS):
            self["rowbg%d" % i] = Pixmap()
            self["rowlabel%d" % i] = Label(""); self["rowvalue%d" % i] = Label("")
        self["actions"] = ActionMap(
            ["SetupActions", "NumberActions", "ColorActions", "OkCancelActions", "DirectionActions"],
            {"cancel": self.cancel, "red": self.cancel, "green": self.save,
             "yellow": self.toggle_advanced, "blue": self.recommended,
             "up": self._up, "down": self._down, "left": self._left,
             "right": self._right, "ok": self._ok}, -1)
        self.onLayoutFinish.append(self._load_art)

    def _load_art(self):
        cinema.load(self, "focus", "setting_on")
        for i in range(self.ROWS):
            cinema.load(self, "rowbg%d" % i, "setting")
        self._render_rows()

    def toggle_advanced(self):
        self._page_indexes[self._advanced] = self._index
        self._advanced = not self._advanced
        self._index = self._page_indexes.get(self._advanced, 0)
        self._build_entries()
        self["title"].setText("Expert settings" if self._advanced else "Settings")
        self["key_yellow"].setText("Back to simple settings" if self._advanced else "Expert settings")
        self._render_rows()

    def _native_config(self):
        return getattr(self.epg_config, "_c", None)

    @staticmethod
    def _clone_value(value):
        return list(value) if isinstance(value, (list, tuple)) else value

    def _take_snapshot(self):
        c = self._native_config(); out = {}
        if c is None: return out
        for name in self._ALL_FIELDS:
            element = getattr(c, name, None)
            if element is not None:
                try: out[name] = self._clone_value(element.value)
                except Exception: pass
        return out

    def _build_entries(self):
        c = self._native_config()
        rows = []
        for key in (self.EXPERT if self._advanced else self.BASIC + self.ACTIONS):
            element = self._repair if key == "auto_fix" else getattr(c, key, None)
            if element is not None or key in self.ACTIONS:
                rows.append((self.TEXTS[key][0], key, element))
        self.entries = rows
        if self._index >= len(rows): self._index = max(0, len(rows) - 1)

    def _display_text(self, key, element):
        try: value = element.value
        except Exception: return ""
        if key == "native_import_time":
            return _local_clock(value)
        if key == "epg_days" or key == "native_long_desc_days":
            return "%d day%s" % (int(value), "" if int(value) == 1 else "s")
        if key in ("daily_update_time", "background_local_time"):
            try: return "%02d:%02d" % (int(value[0]), int(value[1]))
            except Exception: return "--:--"
        if key == "schedule_mode":
            return {"daily":"Daily", "weekly":"Weekly", "monthly":"Monthly", "interval":"Every N hours"}.get(str(value), str(value))
        if key == "weekly_update_day":
            names = ["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"]
            try: return names[int(value) % 7]
            except Exception: return str(value)
        if key in ("auto_fix", "background_source_updates", "download_schedule_enabled", "auto_sync_enabled", "native_import_after_sync", "native_import_schedule_enabled", "debug_mode", "native_import_only_iptv", "native_clear_before_import", "native_confirm_before_import", "auto_jump_best_match", "protect_manual_mappings", "color_id_health", "safe_source_replacement", "reject_abnormal_drop", "skip_unchanged_sources"):
            return "Yes" if bool(value) else "No"
        if key in ("safe_auto_map_threshold", "suggestion_threshold"):
            return "%d%%" % int(value)
        if key == "logging_level": return str(value).title()
        if key == "performance_mode":
            return {"low":"Gentle", "balanced":"Balanced", "fast":"Fast"}.get(str(value), str(value))
        return str(value)

    def _render_rows(self):
        for i in range(self.ROWS):
            shown = i < len(self.entries)
            label, value = "", ""
            if shown:
                label, key, element = self.entries[i]
                value = "" if key in self.ACTIONS else self._display_text(key, element)
            active = shown and i == self._index
            self["rowlabel%d" % i].setText(label)
            self["rowvalue%d" % i].setText("OK opens" if active and key in self.ACTIONS else ("\u2039  %s  \u203a" % value) if active else value)
            back = theme.WHITE if active else theme.CARD
            cinema.color(self, "rowlabel%d" % i, cinema.DARK_TEXT if active else theme.WHITE, back)
            cinema.color(self, "rowvalue%d" % i, cinema.DARK_TEXT if active else theme.ACCENT_PRIMARY, back)
            (self["rowbg%d" % i].show if shown and not active else self["rowbg%d" % i].hide)()
        cinema.place(self, "focus", self.ROW_X, self.ROW_Y + self._index * self.ROW_STEP)
        self._update_help()

    def _current(self): return self.entries[self._index] if self.entries else None
    def _up(self):
        if self.entries: self._index = (self._index - 1) % len(self.entries); self._render_rows()
    def _down(self):
        if self.entries: self._index = (self._index + 1) % len(self.entries); self._render_rows()

    @staticmethod
    def _clamp(value, low, high): return max(low, min(high, value))

    def _adjust_current(self, direction):
        cur = self._current()
        if not cur: return
        _label, key, element = cur
        if key in self.ACTIONS:
            return
        try:
            value = element.value
            if key == "schedule_mode":
                values = ["daily", "weekly", "monthly", "interval"]
                idx = values.index(str(value)) if str(value) in values else 0
                element.value = values[(idx + direction) % len(values)]
                self._build_entries()
            elif key in ("daily_update_time", "background_local_time", "native_import_time"):
                h, m = int(value[0]), int(value[1])
                step = 5 if key == "native_import_time" else 15
                total = (h * 60 + m + direction * step) % 1440
                element.value = [total // 60, total % 60]
            elif key == "weekly_update_day": element.value = str((int(value) + direction) % 7)
            elif key == "monthly_update_day": element.value = self._clamp(int(value) + direction, 1, 28)
            elif key == "update_interval_hours": element.value = self._clamp(int(value) + direction, 1, 24)
            elif key == "safe_auto_map_threshold": element.value = self._clamp(int(value) + direction, 90, 100)
            elif key == "suggestion_threshold": element.value = self._clamp(int(value) + direction, 80, 96)
            elif key == "native_long_desc_days": element.value = self._clamp(int(value) + direction, 0, 14)
            elif key == "epg_days": element.value = self._clamp(int(value) + direction, 1, 14)
            elif key == "parallel_workers": element.value = self._clamp(int(value) + direction, 1, 8)
            elif key == "retry_count": element.value = self._clamp(int(value) + direction, 1, 10)
            elif key == "timeout_seconds": element.value = self._clamp(int(value) + direction * 5, 5, 60)
            elif key == "logging_level":
                values = ["DEBUG", "INFO", "WARNING", "ERROR"]
                idx = values.index(str(value)) if str(value) in values else 1
                element.value = values[(idx + direction) % len(values)]
            elif key == "performance_mode":
                values = ["low", "balanced", "fast"]
                idx = values.index(str(value)) if str(value) in values else 1
                element.value = values[(idx + direction) % len(values)]
            elif key in ("auto_fix", "background_source_updates", "download_schedule_enabled", "auto_sync_enabled", "native_import_after_sync", "native_import_schedule_enabled", "debug_mode", "native_import_only_iptv", "native_clear_before_import", "native_confirm_before_import", "auto_jump_best_match", "map_next_unmapped", "protect_manual_mappings", "color_id_health", "safe_source_replacement", "reject_abnormal_drop", "skip_unchanged_sources"):
                element.value = not bool(value)
            elif key == "epg_output_dir": return
        except Exception:
            pass
        self._render_rows()

    def _left(self): self._adjust_current(-1)
    def _right(self): self._adjust_current(1)

    def _ok(self):
        cur = self._current()
        if not cur: return
        _label, key, element = cur
        if key in self.ACTIONS:
            return self._open(key)
        if key == "epg_output_dir":
            try:
                from Screens.VirtualKeyBoard import VirtualKeyBoard
                self.session.openWithCallback(self._path_edited, VirtualKeyBoard, title="EPG XMLTV directory", text=str(element.value))
            except Exception:
                self["help_text"].setText("Virtual keyboard is unavailable on this image. The directory was not changed.")
            return
        self._adjust_current(1)

    def _open(self, key):
        if key == "sources":
            from .native_sources import SmartSourcesScreen
            self.session.openWithCallback(self._came_back, SmartSourcesScreen, self.manager, self.epg_config)
        elif key == "repaired":
            from .repaired import RepairedChannelsScreen
            self.session.openWithCallback(self._came_back, RepairedChannelsScreen, self.manager)
        elif key == "check":
            from .system_check import SystemCheckScreen
            self.session.openWithCallback(self._came_back, SystemCheckScreen, self.epg_config)
        elif key == "update":
            from .online_update import OnlineUpdateScreen
            self.session.openWithCallback(self._came_back, OnlineUpdateScreen)

    def _came_back(self, *_answer):
        # Undoing the repairs also turns them off: Save must not undo that.
        now = auto_fix.enabled()
        if now != self._repair_seen:
            self._repair.value = self._repair_seen = now
        self._render_rows()

    def _path_edited(self, text):
        if text:
            cur = self._current()
            if cur and cur[1] == "epg_output_dir":
                try: cur[2].value = str(text).strip()
                except Exception: pass
        self._render_rows()

    def _update_help(self):
        cur = self._current()
        if not cur:
            return
        text = self.TEXTS[cur[1]][1]
        if cur[1] == "native_import_time":
            text += "\n\n" + _import_time_local_note()
        self["help_title"].setText(cur[0]); self["help_text"].setText(text)

    def recommended(self):
        """Safe values for everyone. The update time is a personal choice."""
        c = self._native_config()
        if c is None: return
        self._repair.value = True
        values = {
            "background_source_updates": False,
            "download_schedule_enabled": False, "schedule_mode": "daily", "daily_update_time": [6, 0],
            "native_import_schedule_enabled": True,
            "auto_sync_enabled": False,
            "native_import_after_sync": True, "native_import_only_iptv": False, "native_clear_before_import": False,
            "native_long_desc_days": 5, "native_confirm_before_import": True, "epg_days": 7, "parallel_workers": 2,
            "retry_count": 2, "timeout_seconds": 20, "logging_level": "INFO", "debug_mode": False,
            "auto_jump_best_match": True, "map_next_unmapped": False, "protect_manual_mappings": True, "color_id_health": True,
            "performance_mode": "balanced", "safe_source_replacement": True,
            "reject_abnormal_drop": True, "skip_unchanged_sources": True,
        }
        for key, value in values.items():
            element = getattr(c, key, None)
            if element is not None:
                try: element.value = self._clone_value(value)
                except Exception: pass
        self._build_entries(); self._render_rows()

    def save(self):
        self._repair.save()
        c = self._native_config()
        if c is not None:
            # beta51: native_import_schedule_enabled is now a real user setting.
            # Keep the legacy immediate-import switch off to avoid two automatic
            # imports (one after update + one at the configured start time).
            try: c.auto_import_after_update.value = False
            except Exception: pass
            # rc58: receiver-side local source maintenance is retired. EPG
            # source generation runs on GitHub; keep the legacy switch OFF.
            try: c.background_source_updates.value = False
            except Exception: pass
            for name in self._ALL_FIELDS:
                element = getattr(c, name, None)
                if element is not None and hasattr(element, "save"):
                    try: element.save()
                    except Exception: pass
            try:
                from Components.config import configfile
                configfile.save()
            except Exception:
                pass
            try:
                if hasattr(self.epg_config, "save_native_settings"):
                    self.epg_config.save_native_settings()
            except Exception:
                pass
            # rc70: enable/disable/time changes take effect immediately.
            try:
                from .. import plugin as plugin_entry
                plugin_entry.refresh_native_import_scheduler()
            except Exception:
                pass
        self.close(True)

    def cancel(self):
        c = self._native_config()
        if c is not None:
            for name, original in self._original.items():
                element = getattr(c, name, None)
                if element is not None:
                    try: element.value = self._clone_value(original)
                    except Exception: pass
        self.close(False)


# Universal receiver UI: adapt FHD-authored skin to active Enigma2 desktop.
for _epgm_screen in (EPGManagerSettingsScreen,):
    try:
        _epgm_screen.skin = adapt_skin(_epgm_screen.skin)
    except Exception:
        pass
try:
    del _epgm_screen
except Exception:
    pass
