# -*- coding: utf-8 -*-
"""EPGManager rc70 global settings.

Remote EPG generation is handled by GitHub. The receiver owns one independent
Native Auto Import scheduler, which consumes the prepared/direct feeds.
"""
from __future__ import print_function

import time

from Components.ActionMap import ActionMap

from . import cinema, theme
from ..core import auto_fix
from .compat import adapt_skin
from ..core import i18n
from ..core.i18n import T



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
        return (T("Your receiver runs on UTC. If that is not your local time, "
                "set your time zone in the time settings of the receiver."))
    # rc88: name the real zone. A zone at UTC+0 today (Africa/Casablanca,
    # Europe/London in winter, Europe/Lisbon) is not "running on UTC".
    where = _format_offset(offset) if offset else "UTC+0"
    if zone and not _is_utc_zone(zone):
        where = "%s, %s" % (zone, where)
    return T("Shown on the clock of this receiver (%s).") % where


class _RepairSwitch(object):
    """The automatic repair as a settings value (kept in its own small file)."""
    def __init__(self):
        self.value = auto_fix.enabled()

    def save(self):
        auto_fix.set_enabled(bool(self.value))


class _LanguageChoice(object):
    """The language as a settings value: "" = as the receiver."""
    def __init__(self):
        self.value = i18n.choice()

    def save(self):
        i18n.set_choice(self.value)
        i18n.start()


class _GoodGuide(object):
    """One switch for the three guards that keep the last good guide."""
    FIELDS = ("safe_source_replacement", "reject_abnormal_drop")

    def __init__(self, config):
        self._elements = [getattr(config, name) for name in self.FIELDS if getattr(config, name, None) is not None]

    @property
    def value(self):
        return all(bool(x.value) for x in self._elements)

    @value.setter
    def value(self, on):
        for element in self._elements:
            element.value = bool(on)


class EPGManagerSettingsScreen(cinema.PanelScreen):
    """rc103: every setting and tool in one list, no expert page."""
    ROWS, STEP, ART = 14, 56, "line"
    skin = cinema.panel_skin("EPGManagerSettingsList", "Settings", 14, 56, 54, (
        ("red", 90, 220, theme.BTN_RED), ("green", 330, 220, theme.BTN_GREEN), ("blue", 570, 420, theme.BTN_BLUE)))

    # key: (name, explanation)
    TEXTS = {
        "native_import_schedule_enabled": ("Update every day", "Downloads the guide and repairs the channels once a day, by itself."),
        "native_import_time": ("Time of the update", "Choose a moment when the receiver is on or in standby."),
        "auto_fix": ("Repair channels by itself", "A channel without a guide gets the right one when a source has it and the match is safe. The guides you chose yourself never change."),
        "epg_days": ("Days of guide", "How many days to ask from the sources. Most sources give up to 7."),
        "native_long_desc_days": ("Days with full descriptions", "Long descriptions use memory. Beyond these days only the title and short text are kept."),
        "performance_mode": ("Speed", "Gentle keeps the receiver light. Balanced suits most receivers. Fast downloads more at the same time."),
        "good_guide": ("Keep the last good guide", "If a source sends an empty or broken guide, the last good one stays in use."),
        "language": ("Language", "The plugin speaks the language of the receiver, or the one you choose here."),
        "native_import_only_iptv": ("Guide for IPTV channels only", "Yes leaves the satellite channels with the guide of the broadcaster."),
        "native_clear_before_import": ("Empty the guide before an update", "No keeps the current guide and adds the new one. Choose Yes only if old programmes stay on screen."),
        "sources": ("Guide sources", "Where your guide comes from, by country, with suggestions for the channels that have none."),
        "repaired": ("Repaired channels", "The channels that got a guide by themselves. You can also put them back as they were."),
        "check": ("Check the receiver", "Clock, time zone, sources and duplicates, with the logs for support."),
        "update": ("Update the plugin", "Look for a new version and install it."),
    }
    SETTINGS = ("native_import_schedule_enabled", "native_import_time", "auto_fix", "epg_days", "native_long_desc_days",
                "performance_mode", "good_guide", "native_import_only_iptv", "native_clear_before_import", "language")
    # Lines that open a screen instead of changing a value.
    ACTIONS = ("sources", "repaired", "check", "update")
    SPEEDS = (("low", "Gentle"), ("balanced", "Balanced"), ("fast", "Fast"))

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

    def __init__(self, session, config, manager=None):
        cinema.PanelScreen.__init__(self, session, T("Settings"), (
            ("red", T("Cancel")), ("green", T("Save")), ("blue", T("Recommended values"))))
        self.skinName = ["EPGManagerSettingsList"]
        self.epg_config = config
        self.manager = manager
        self._repair = _RepairSwitch()
        self._repair_seen = self._repair.value
        self._language = _LanguageChoice()
        self._original = self._take_snapshot()
        native = self._native_config()
        self.entries = []
        for key in self.SETTINGS:
            element = {"auto_fix": self._repair, "language": self._language, "good_guide": _GoodGuide(native)}.get(key) or getattr(native, key, None)
            if element is not None:
                self.entries.append((key, element))
        self.entries += [(key, None) for key in self.ACTIONS]
        self["actions"] = ActionMap(["ColorActions", "OkCancelActions", "DirectionActions"], {
            "cancel": self.cancel, "red": self.cancel, "green": self.save, "blue": self.recommended,
            "up": lambda: self.go(-1), "down": lambda: self.go(1),
            "left": lambda: self._change(-1), "right": lambda: self._change(1), "ok": self._ok}, -1)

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

    @classmethod
    def in_words(cls, key, value):
        """The value of a setting in words."""
        if key == "native_import_time":
            return _local_clock(value)
        if key in ("epg_days", "native_long_desc_days"):
            return T("1 day") if int(value) == 1 else T("%d days") % int(value)
        if key == "language":
            return i18n.NAMES.get(value) or "%s (%s)" % (T("As the receiver"), i18n.NAMES.get(i18n.receiver_language(), "English"))
        if key == "performance_mode":
            return T(dict(cls.SPEEDS).get(str(value), str(value)))
        return T("Yes") if value else T("No")

    @classmethod
    def next_value(cls, key, value, step):
        """The value after LEFT (-1) or RIGHT (1)."""
        if key == "native_import_time":
            total = (int(value[0]) * 60 + int(value[1]) + step * 5) % 1440
            return [total // 60, total % 60]
        if key == "epg_days":
            return max(1, min(14, int(value) + step))
        if key == "native_long_desc_days":
            return max(0, min(14, int(value) + step))
        if key == "language":
            codes = [""] + sorted(i18n.NAMES)
            return codes[((codes.index(value) if value in codes else 0) + step) % len(codes)]
        if key == "performance_mode":
            names = [x[0] for x in cls.SPEEDS]
            return names[((names.index(str(value)) if str(value) in names else 1) + step) % len(names)]
        return not bool(value)

    def list_rows(self):
        out = []
        for i, (key, element) in enumerate(self.entries):
            active = i == self._index
            if element is None:
                out.append((T(self.TEXTS[key][0]), T("OK opens") if active else "", None))
            else:
                value = self.in_words(key, element.value)
                out.append((T(self.TEXTS[key][0]), "\u2039  %s  \u203a" % value if active else value, None))
        return out

    def explain(self):
        key = self.entries[self._index][0]
        name, words = [T(x) for x in self.TEXTS[key]]
        return name, words + ("\n\n" + _import_time_local_note() if key == "native_import_time" else "")

    def _change(self, step):
        key, element = self.entries[self._index]
        if element is not None:
            try:
                element.value = self.next_value(key, element.value, step)
            except Exception:
                pass
            self.paint_list()

    def _ok(self):
        key, element = self.entries[self._index]
        if element is None:
            return self._open(key)
        self._change(1)

    def _open(self, key):
        if key == "sources":
            from .sources import GuideSourcesScreen
            self.session.openWithCallback(self._came_back, GuideSourcesScreen, self.manager, self.epg_config)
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
        self.paint_list()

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
        self.paint_list()

    def save(self):
        self._repair.save()
        self._language.save()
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


EPGManagerSettingsScreen.skin = adapt_skin(EPGManagerSettingsScreen.skin)
