# -*- coding: utf-8 -*-
"""rc103: Guide sources, by country, with suggestions made from your channels.
rc114: three columns: the countries, the sources of the country with a switch,
and what the source gives: its state, its numbers and its programmes now.
rc115: the third column is a list too: every channel (ID) of the source, OK
opens the programmes of one."""
from __future__ import print_function

import os
import re
import time

from enigma import eTimer
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap

from . import cinema, theme
from .compat import adapt_skin
from ..core import picon_names
from ..core import (auto_fix, auto_readiness, github_direct_sync, guide_now, source_board, source_catalog, source_channel_cache,
                    source_details, source_fast_status, source_logo)
from ..core.background import Worker
from ..core.mapping_store import MappingStore
from ..core.source_preferences import SourcePreferences
from ..core.logger import get_logger
from ..core import i18n
from ..core.i18n import T, num

log = get_logger(__name__)
ROWS, TOP, STEP = 10, 130, 84
LINES, LTOP, LSTEP = 6, 434, 86              # the channels of the source
PART = 452                                   # width of the bar under a programme
COUNTRY, SOURCE, CHANNEL = 0, 1, 2
CX, SX, DX = 90, 536, 1206                   # left side of the columns
WAIT = 0.4                                   # seconds on a source before it is read
TIPS = "Suggestions"
SIGNS = {"good": "sign_ok", "late": "sign_check", "bad": "sign_none", "unknown": "sign_off"}
TINTS = {"good": theme.GUIDE_GOOD, "late": theme.GUIDE_CHECK, "bad": theme.GUIDE_NONE, "unknown": theme.DIM_TEXT}
FLAGS = {source_board.ARABIC: "arabic", source_board.WORLD: "world", TIPS: "tips"}


def flag_of(group):
    """The picture of a country in icons/cinema."""
    return "flag_" + (FLAGS.get(group) or re.sub(r"[^a-z]+", "_", str(group).lower()).strip("_"))


def columns(groups, tips):
    """[(name, sources)]: the suggestions first, then the countries."""
    return ([(TIPS, [x[0] for x in tips])] if tips else []) + [(g[0], list(g[1])) for g in groups]


def two_lines(label, size=22):
    """A long name on two lines, cut after a space or a slash near the middle."""
    label = str(label)
    cuts = [i + 1 for i, x in enumerate(label[:-1]) if x in " /" and label[i + 1] not in " /"]
    if len(label) <= size or not cuts:
        return label
    cut = min(cuts, key=lambda i: max(i, len(label) - i))
    return label[:cut].rstrip() + "\n" + label[cut:]


class GuideSourcesScreen(Screen):
    skin = ('<screen name="EPGManagerSourceColumns" position="0,0" size="1920,1080" title="Guide sources" backgroundColor="%s" flags="wfNoBorder">\n' % theme.BG + cinema.BAND +
            cinema.text("title", 90, 36, 1000, 74, 48, bold=True) +
            cinema.text("summary", 1130, 36, 700, 74, 26, theme.MUTED_TEXT, align="right") +
            "".join(cinema.picture("cline%d" % i, CX, TOP + i * STEP, 420, 74, 1) +
                    cinema.picture("flag%d" % i, CX + 16, TOP + i * STEP + 19, 54, 36, 3) +
                    cinema.text("cname%d" % i, CX + 88, TOP + i * STEP, 232, 74, 26, back=theme.CARD) +
                    cinema.text("con%d" % i, CX + 316, TOP + i * STEP, 86, 74, 23, back=theme.CARD, align="right") +
                    cinema.picture("sline%d" % i, SX, TOP + i * STEP, 640, 74, 1) +
                    cinema.picture("logo%d" % i, SX + 14, TOP + i * STEP + 11, 84, 52, 3) +
                    cinema.picture("sflag%d" % i, SX + 29, TOP + i * STEP + 19, 54, 36, 3) +
                    cinema.text("letters%d" % i, SX + 10, TOP + i * STEP + 8, 92, 58, 24, theme.DIM_TEXT, "#0014171D", "center", bold=True) +
                    cinema.text("sname%d" % i, SX + 120, TOP + i * STEP, 292, 74, 24, back=theme.CARD) +
                    cinema.text("count%d" % i, SX + 408, TOP + i * STEP, 104, 74, 22, back=theme.CARD, align="right") +
                    cinema.picture("state%d" % i, SX + 522, TOP + i * STEP + 23, 28, 28, 3) +
                    cinema.picture("switch%d" % i, SX + 560, TOP + i * STEP + 19, 66, 36, 3)
                    for i in range(ROWS)) +
            cinema.picture("panel", DX, TOP, 624, 830, 1) + cinema.picture("logo", DX + 30, 156, 150, 88, 3) +
            cinema.picture("flag", DX + 60, 170, 90, 60, 3) +
            cinema.text("letters", DX + 30, 156, 150, 88, 42, theme.DIM_TEXT, "#0014171D", "center", bold=True) +
            cinema.text("name", DX + 206, 142, 400, 74, 30, bold=True) +
            cinema.picture("state", DX + 206, 224, 28, 28, 3) +
            cinema.text("state_text", DX + 244, 216, 366, 44, 22) +
            cinema.text("fact0", DX + 30, 270, 290, 48, 36, bold=True) + cinema.text("fact1", DX + 330, 270, 280, 48, 36, bold=True) +
            cinema.text("about0", DX + 30, 318, 290, 34, 22, theme.MUTED_TEXT) + cinema.text("about1", DX + 330, 318, 280, 34, 22, theme.MUTED_TEXT) +
            cinema.state_bar_skin("ids", DX + 30, 364, 564, 8) +
            cinema.text("now", DX + 30, 386, 400, 42, 25, bold=True) + cinema.text("place", DX + 400, 386, 194, 42, 22, theme.MUTED_TEXT, align="right") +
            cinema.text("message", DX + 30, 440, 564, 220, 24, theme.MUTED_TEXT, valign="top") +
            "".join(cinema.picture("line%d" % i, DX + 22, LTOP + i * LSTEP, 580, 78, 2) +
                    cinema.picture("picon%d" % i, DX + 34, LTOP + i * LSTEP + 14, 84, 50, 3) +
                    cinema.text("letter%d" % i, DX + 30, LTOP + i * LSTEP + 11, 92, 56, 22, theme.DIM_TEXT, "#0014171D", "center", bold=True) +
                    cinema.text("channel%d" % i, DX + 138, LTOP + i * LSTEP + 4, 292, 36, 23, back=theme.CARD).replace(" />", ' noWrap="1" />') +
                    cinema.text("hours%d" % i, DX + 430, LTOP + i * LSTEP + 4, 160, 36, 20, theme.DIM_TEXT, theme.CARD, "right") +
                    cinema.text("title%d" % i, DX + 138, LTOP + i * LSTEP + 36, 352, 30, 21, theme.MUTED_TEXT, theme.CARD).replace(" />", ' noWrap="1" />') +
                    cinema.text("length%d" % i, DX + 490, LTOP + i * LSTEP + 36, 100, 30, 20, theme.DIM_TEXT, theme.CARD, "right") +
                    "".join('<widget name="%s%d" position="%d,%d" size="%d,4" backgroundColor="%s" zPosition="%d" />\n' % (
                        name, i, DX + 138, LTOP + i * LSTEP + 69, PART, tint, z)
                            for name, tint, z in (("track", theme.PROGRESS_TRACK, 3), ("part", theme.GUIDE_GOOD, 4)))
                    for i in range(LINES)) +
            "".join(theme.key_bar_skin("key_" + key, x, 1002, w, 50, tint, 25).replace(theme.FOOTER_PANEL, theme.BG)
                    for key, x, w, tint in (("red", 90, 180, theme.BTN_RED), ("green", 280, 400, theme.BTN_GREEN), ("yellow", 690, 380, theme.BTN_YELLOW))) +
            cinema.text("status", 1080, 1002, 750, 50, 24, theme.DIM_TEXT, align="right") + "</screen>")

    _logos = {}                              # source: path; kept while Enigma2 runs

    def __init__(self, session, manager, config=None):
        Screen.__init__(self, session)
        self.skinName = ["EPGManagerSourceColumns"]
        self.manager, self.config = manager, config
        self.preferences, self.worker = SourcePreferences(), Worker()
        self.catalogue = [x for x in source_catalog.all_sources() if x.get("id")]
        self._side, self._group, self._index = COUNTRY, 0, 0
        self._changed, self._loading, self._words = False, None, None
        self._minute = int(time.time() // 60)
        self._outcome = None            # rc122: True or False when the source of YELLOW was loaded
        self._rows, self._shown_id, self._due, self._version, self._online = [], None, 0.0, guide_now.version(), False
        self._channel, self._first, self._busy, self._only_off = 0, 0, False, False
        self._art, self._set, self._names = {}, {}, {}
        self._read()
        # The lines stay in place while the user turns sources on and off.
        self.groups = columns(source_board.groups(self.catalogue, self.selected, self.used), self.tips)

        for name in ("title", "summary", "letters", "name", "state_text", "fact0", "fact1", "about0", "about1", "now", "place", "message", "status"):
            self[name] = Label("")
        self["title"].setText(T("Guide sources"))
        for name in ("panel", "logo", "flag", "state"):
            self[name] = Pixmap()
        for i in range(ROWS):
            for name in ("cline", "flag", "sline", "logo", "sflag", "state", "switch"):
                self["%s%d" % (name, i)] = Pixmap()
            for name in ("cname", "con", "letters", "sname", "count"):
                self["%s%d" % (name, i)] = Label("")
        for i in range(LINES):
            self["line%d" % i], self["picon%d" % i] = Pixmap(), Pixmap()
            for name in ("letter", "channel", "hours", "title", "length", "track", "part"):
                self["%s%d" % (name, i)] = Label("")
        for part in ("all", "good", "check"):
            self["ids_" + part] = Label("")
        for key, words in (("red", T("Back")), ("green", ""), ("yellow", "")):
            self["key_%s_bar" % key] = Label("")
            self["key_" + key] = Label(words)
        self["actions"] = ActionMap(["OkCancelActions", "ColorActions", "DirectionActions"], {
            "cancel": self.back, "red": self.back, "ok": self.ok, "green": self.accept_all, "yellow": self.yellow,
            "up": lambda: self._step(-1), "down": lambda: self._step(1), "left": lambda: self._turn(self._side - 1),
            "right": lambda: self._turn(self._side + 1)}, -1)
        try:
            self["pages"] = ActionMap(["ChannelSelectBaseActions"], {
                "nextBouquet": lambda: self._page(-1), "prevBouquet": lambda: self._page(1)}, -1)
        except Exception:
            pass
        self._timer = eTimer()
        cb = self._timer.callback if hasattr(self._timer, "callback") else self._timer.timeout.get()
        cb.append(self._tick)
        self.onLayoutFinish.append(self._begin)
        self.onClose.append(self._end)

    # ---- data --------------------------------------------------------
    def _begin(self):
        self._picture("panel", "panel")
        self._paint()
        self._timer.start(200, False)
        github_direct_sync.sync_async(force=False, min_age=60)
        self._check_status()
        want = [x["id"] for x in self.catalogue if x["id"] not in self._logos]

        def logos():
            store = MappingStore()
            source_logo.learn(store.all_readonly())
            picon_names.load()
            return dict((s, source_logo.find(s, store.all_readonly)) for s in want)
        self.worker.submit("logos", logos, 1)

    def _end(self):
        self._timer.stop()
        self.worker.close()
        guide_now.forget()

    def _read(self):
        state = auto_fix.load_state()
        self.used = dict((str(k), int(v)) for k, v in (state.get("used") or {}).items())
        self.selected = set(self.preferences.selected_catalogue_ids())
        self.direct = (github_direct_sync.load() or {}).get("sources") or {}
        self.fast = source_fast_status.all_rows() or {}
        if not hasattr(self, "tips"):
            self.tips = source_board.suggestions(self.catalogue, self.selected, state.get("advice") or [])
        self._stamp = (source_fast_status._sig(), github_direct_sync.is_running())

    def _check_status(self):
        """Ask the online sources if they answer (no guide is downloaded)."""
        old = [x["id"] for x in self.catalogue if x["id"] in self.selected and x["id"] not in self.direct
               and not source_fast_status.fresh(x["id"], 15 * 60)]
        if old:
            try:
                auto_readiness.refresh_sources_async(self.config, old, on_complete=lambda _rows: None, max_workers=2)
            except Exception:
                log.exception("Source status check failed")

    def _tick(self):
        done = self.worker.take("logos", "details", "icons")
        if done.get("logos") is not None:
            self._logos.update(done["logos"])
            self._paint()
        if done.get("details"):
            self._details(*done["details"])
        if done.get("icons"):
            self._paint_channels()
        if self._due and time.time() >= self._due:
            self._due = 0.0
            self._online = False
            self._ask()
        elif self._online and guide_now.version() != self._version:
            self._version = guide_now.version()
            self._paint_channels()
        elif self._minute != int(time.time() // 60):    # the bars move, the next programme comes
            self._paint_channels()
        if (source_fast_status._sig(), github_direct_sync.is_running()) != self._stamp:
            self._read()
            self._paint()
        self._say()

    def _say(self):
        live = (self.manager.get_cycle_status() if self.manager else {}) or {}
        if live.get("running"):
            words = "%d%%  %s" % (int(live.get("percent") or 0), i18n.progress(live))
        elif self._loading:
            if self._outcome is None:
                return                  # the last lines of the update
            words = (T("%s is loaded") if self._outcome else T("%s could not be loaded")) % self._loading
        elif self._changed:
            words = T("Update now on Home loads your changes")
        else:
            words = T("OK: its programmes") if self._side == CHANNEL else T("Left and right: column   OK: on or off")
        if words != self._words:
            self._words = words
            self["status"].setText(words)

    def _source(self):
        return self.groups[self._group][1][self._index]

    def _ask(self):
        """The channels of the source, prepared in the background."""
        sid = self._source()["id"]

        def work():
            if sid not in self._names:
                self._names[sid] = dict((str(r.get("channel_id")).lower(), str(r.get("display_name") or "")) for r in source_channel_cache.get(sid))
            data = github_direct_sync.load() or {}
            rows = source_details.checked(sid, data, lambda s, c: github_direct_sync.id_health(s, c, data=data))
            rows = source_details.listing(rows, self._names[sid], source_details.mapped(sid, MappingStore().all_readonly()))
            self._icons(rows[:LINES])
            return sid, rows
        self.worker.submit("details", work, 2)

    @staticmethod
    def _icons(rows):
        """Worker thread: find the logos of these channels."""
        picon_names.load()
        for row in rows:
            if row["logo"] is None:
                paths = [source_logo.picon(ref) for ref in row["refs"][:12]]
                row["logo"] = source_details.usual([(p, os.path.getsize(p) if p else 0) for p in paths]) or \
                    source_logo.named(row["name"], source_details.readable(row["id"]))
        return True

    def _details(self, sid, rows):
        if sid == self._source()["id"] and not self._due:
            self._rows, self._busy = rows, False
            self._paint_channels()

    def _shown(self):
        return [r for r in self._rows if r["on"] is False] if self._only_off else self._rows

    def _on_now(self, row):
        """(title, start, stop) on this channel now: the receiver knows it for
        the channels in use, the source for the others."""
        if row["on"] is False:
            return "", 0, 0
        found = next((e for e in (guide_now.event_on(ref) for ref in row["refs"][:3]) if e[0]), None)
        if found:
            return found
        now = time.time()
        here = next((p for p in guide_now.programmes(self._source()["id"], row["id"], now) or () if p[0] <= now), None)
        return (here[2], here[0], here[1]) if here else ("", 0, 0)

    # ---- pictures ----------------------------------------------------
    def _picture(self, name, art):
        """Show a drawing of the plugin; the same one is not loaded again."""
        if self._set.get(name) != art:
            self._set[name] = art
            if art.startswith("flag_"):      # one drawing, two sizes on the screen
                cinema.load_file(self, name, "%s/%s.png" % (cinema.ART, art))
            elif art:
                cinema.load(self, name, art, self._art)
            (self[name].show if art else self[name].hide)()

    def _file(self, name, path):
        """Show a logo of the receiver. True when there is one."""
        if self._set.get(name) != path:
            self._set[name] = path if path and cinema.load_file(self, name, path) else ""
            (self[name].show if self._set[name] else self[name].hide)()
        return bool(self._set[name])

    def _brand(self, item, group, number=""):
        """Logo of the source, else the flag of its country, else its letters."""
        logo = self._file("logo%s" % number, (self._logos.get(item["id"]) or "") if item else "")
        group = source_board.group_of(item) if item and group == TIPS else group
        plain = not item or logo or group == source_board.ARABIC
        self._picture("sflag%s" % number if number != "" else "flag", "" if plain else flag_of(group))
        self["letters%s" % number].setText(source_details.initials(item["name"]) if item and plain and not logo else "")

    # ---- painting ----------------------------------------------------
    def _paint(self):
        self["summary"].setText(T("%d of %d sources on") % (len([x for x in self.catalogue if x["id"] in self.selected]), len(self.catalogue)))
        self._paint_countries()
        self._paint_sources()
        self._paint_source()

    def _paint_countries(self):
        first = self._group // ROWS * ROWS
        for i in range(ROWS):
            name, items = self.groups[first + i] if first + i < len(self.groups) else ("", [])
            here = bool(name) and first + i == self._group
            white = here and self._side == COUNTRY
            self._picture("cline%d" % i, "" if not name else "country_on" if white else "country_idle" if here else "country")
            self._picture("flag%d" % i, flag_of(name) if name else "")
            on = sum(1 for x in items if x["id"] in self.selected)
            self["cname%d" % i].setText(T(name) if name else "")
            self["con%d" % i].setText("%d / %d" % (on, len(items)) if name else "")
            back = theme.WHITE if white else theme.CARD
            cinema.color(self, "cname%d" % i, cinema.DARK_TEXT if white else theme.WHITE, back)
            cinema.color(self, "con%d" % i, cinema.DARK_SOFT if white else theme.GUIDE_GOOD if on else theme.DIM_TEXT, back)

    def _paint_sources(self):
        group, items = self.groups[self._group]
        first = self._index // ROWS * ROWS
        for i in range(ROWS):
            item = items[first + i] if first + i < len(items) else None
            here = item is not None and first + i == self._index
            white = here and self._side == SOURCE
            self._picture("sline%d" % i, "" if not item else "source_on" if white else "source_idle" if here else "source")
            self._brand(item, group, i)
            on = bool(item) and item["id"] in self.selected
            self._picture("switch%d" % i, "" if not item else "switch_on" if on else "switch_off")
            self._picture("state%d" % i, SIGNS[source_board.health(item, self.direct, self.fast)[1]] if item else "")
            self["sname%d" % i].setText(two_lines(source_board.label_of(item)) if item else "")
            self["count%d" % i].setText(self._count(item) if item else "")
            back = theme.WHITE if white else theme.CARD
            cinema.color(self, "sname%d" % i, cinema.DARK_TEXT if white else theme.WHITE, back)
            cinema.color(self, "count%d" % i, cinema.DARK_SOFT if white else theme.MUTED_TEXT, back)

    def _size(self, item):
        """How many channels are in the guide of a source, 0 when not known."""
        sid = item["id"]
        if sid not in self._sizes:
            self._sizes[sid] = len(source_channel_cache.get(sid)) if source_channel_cache.has(sid) else 0
        return self._sizes[sid]
    _sizes = {}

    def _count(self, item):
        with_guide, without = source_board.counts(self.direct, (item["id"],))
        if with_guide + without:
            return "%d / %d" % (with_guide, with_guide + without)
        return num(self._size(item)) if self._size(item) else ""

    def _paint_source(self):
        """The third column."""
        item, group = self._source(), self.groups[self._group][0]
        sid, on = item["id"], item["id"] in self.selected
        word, kind = source_board.health(item, self.direct, self.fast)
        self._brand(item, group)
        self["name"].setText(two_lines(source_board.label_of(item)))
        self._picture("state", SIGNS[kind])
        row = self.direct.get(sid)
        changed = "" if row else source_board.age((self.fast.get(sid) or {}).get("remote_updated"))
        self["state_text"].setText(T("Works, changed %s") % changed if kind == "good" and changed else T("Works") if kind == "good" else word)
        cinema.color(self, "state_text", TINTS[kind])
        ids = source_board.counts(self.direct, (sid,))
        size, used = self._size(item), self.used.get(sid, 0)
        tip = dict((x[0]["id"], x[1]) for x in self.tips).get(sid, 0)
        facts = [(T("%d of %d") % (ids[0], sum(ids)), T("with a guide")) if any(ids) else (num(size), T("channels in its guide")) if size else ("", ""),
                 (num(tip), T("of yours have no guide")) if tip and not used else (num(used), T("of yours use it"))]
        for i, (number, about) in enumerate(facts):
            self["fact%d" % i].setText(number)
            self["about%d" % i].setText(about)
        (self["ids_all"].show if any(ids) else self["ids_all"].hide)()
        cinema.state_bar(self, "ids", DX + 30, 364, 564, 8, (ids[0], 0, ids[1]))
        self._key("green", T("Turn on all suggestions") if group == TIPS and self._side == COUNTRY else "")
        self._key("yellow", (T("Show all") if self._only_off else T("Only OFF") if ids[1] else "") if self._side == CHANNEL else T("Load it now") if on else "")
        if self._shown_id != sid:            # another source: its channels come a moment later
            self._shown_id, self._rows, self._busy, self._due = sid, [], True, time.time() + WAIT
            self._channel, self._first, self._only_off, self._online = 0, 0, False, False
        self._paint_channels()

    def _paint_channels(self):
        rows, focus = self._shown(), self._side == CHANNEL
        self._first = cinema.window(self._channel, self._first, LINES, len(rows))
        page = rows[self._first:self._first + LINES]
        if any(r["logo"] is None for r in page):
            self.worker.submit("icons", lambda: self._icons(page), 1)
        self["now"].setText(T("On its channels now") if rows else "")
        self["place"].setText("" if not rows else T("%d of %d") % (self._channel + 1, len(rows)) if focus else num(len(rows)))
        self["message"].setText("" if rows else T("Reading its programmes…") if self._busy else
                                T("This source sends nothing right now. It is checked again every day.")
                                if source_board.health(self._source(), self.direct, self.fast)[1] == "bad" else
                                T("Its programmes cannot be shown here."))
        missing, sid, clock = False, self._source()["id"], time.time()
        self._minute = int(clock // 60)
        read = self._online and not guide_now.waiting(sid)
        for i in range(LINES):
            row = page[i] if i < len(page) else None
            white = focus and row is not None and self._first + i == self._channel
            title, start, stop = self._on_now(row) if row else ("", 0, 0)
            off = row is not None and row["on"] is False
            missing = missing or bool(row and not off and not title)
            self._picture("line%d" % i, "" if not row else "show_on" if white else "show")
            logo = self._file("picon%d" % i, (row["logo"] or "") if row else "")
            self["letter%d" % i].setText(source_details.initials(row["name"]) if row and not logo else "")
            self["channel%d" % i].setText(row["name"] if row else "")
            self["title%d" % i].setText(title or (T("No programmes") if off else T("Now: nothing on this guide") if row and read else ""))
            self["hours%d" % i].setText("OFF" if off else guide_now.span(start, stop) if stop else "")
            self["length%d" % i].setText(guide_now.length(start, stop) if stop else "")
            part = int(PART * max(0.0, min(1.0, (clock - start) / float(max(1, stop - start))))) if stop else 0
            if part:
                cinema.width(self, "part%d" % i, part, 4)
            (self["part%d" % i].show if part else self["part%d" % i].hide)()
            (self["track%d" % i].show if stop else self["track%d" % i].hide)()
            back = theme.WHITE if white else theme.CARD
            cinema.color(self, "channel%d" % i, cinema.DARK_TEXT if white else theme.WHITE, back)
            cinema.color(self, "title%d" % i, cinema.DARK_SOFT if white else theme.MUTED_TEXT, back)
            cinema.color(self, "hours%d" % i, cinema.DARK_SOFT if white else theme.GUIDE_NONE if off else theme.DIM_TEXT, back)
            cinema.color(self, "length%d" % i, cinema.DARK_SOFT if white else theme.DIM_TEXT, back)
        if missing and not self._online:     # the source itself knows the rest
            self._online, self._version = True, guide_now.version()
            guide_now.request((sid,), only=True)

    def _key(self, name, words):
        self["key_" + name].setText(words)
        (self["key_%s_bar" % name].show if words else self["key_%s_bar" % name].hide)()

    # ---- keys --------------------------------------------------------
    def _move(self, index):
        if self._side == CHANNEL:
            self._channel = index
            return self._paint_channels()
        if self._side == COUNTRY:
            self._group, self._index = index, 0
        else:
            self._index = index
        self._paint()

    def _place(self):
        """(position, number of lines) in the column with the focus."""
        return (self._group, len(self.groups)) if self._side == COUNTRY else \
            (self._index, len(self.groups[self._group][1])) if self._side == SOURCE else (self._channel, len(self._shown()))

    def _step(self, step):
        here, count = self._place()
        self._move((here + step) % count)

    def _page(self, step):
        here, count = self._place()
        self._move(max(0, min(here + step * (LINES if self._side == CHANNEL else ROWS), count - 1)))

    def _turn(self, side):
        if COUNTRY <= side <= CHANNEL and side != self._side and (side != CHANNEL or self._shown()):
            self._side = side
            self._paint()
            self._say()

    def back(self):
        self._turn(self._side - 1) if self._side != COUNTRY else self.close()

    def ok(self):
        if self._side == COUNTRY:
            return self._turn(SOURCE)
        if self._side == CHANNEL:
            row, item = self._shown()[self._channel], self._source()
            from .source_channel import SourceChannelScreen
            return self.session.open(SourceChannelScreen, item["id"], source_board.label_of(item), row, row["logo"] or "")
        self.preferences.toggle_catalogue(self._source()["id"], save=True)
        self._saved()

    def _saved(self):
        self._changed = True
        self.selected = set(self.preferences.selected_catalogue_ids())
        self._paint()
        self._say()

    def accept_all(self):
        if self.groups[self._group][0] != TIPS or self._side != COUNTRY:
            return
        total = sum(x[1] for x in self.tips)
        self.session.openWithCallback(
            self._accept_confirmed, MessageBox,
            T("Turn on %d sources?") % len(self.tips) + "\n\n" + T("%s of your channels get a guide. The daily update takes longer.") % num(total),
            MessageBox.TYPE_YESNO, default=True)

    def _accept_confirmed(self, yes):
        if yes:
            self.preferences.set_selected_catalogue_ids(
                list(self.preferences.selected_catalogue_ids()) + [x[0]["id"] for x in self.tips], save=True)
            self._saved()

    def yellow(self):
        if self._side != CHANNEL:
            return self.load_now()
        if self._only_off or any(r["on"] is False for r in self._rows):
            self._only_off, self._channel, self._first = not self._only_off, 0, 0
            self._paint()

    def load_now(self):
        item = self._source()
        if item["id"] not in self.selected:
            return
        def finished(result):
            self._outcome = bool((result or {}).get("ok"))
        before, self._outcome = self._outcome, None
        if not self.manager.run_catalogue_import_async(item["id"], on_complete=finished):
            self._outcome = before
            self.session.open(MessageBox, T("An update is already running."), MessageBox.TYPE_INFO, timeout=3)
            return
        self._loading = source_board.label_of(item)


GuideSourcesScreen.skin = adapt_skin(GuideSourcesScreen.skin)
