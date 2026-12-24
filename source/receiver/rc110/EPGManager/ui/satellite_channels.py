# -*- coding: utf-8 -*-
"""rc109: My channels, second page, two columns: the channels A-Z with their
picons, and the guides of the channel with the focus. The guide in use comes
first and says if it is correct; every guide shows its programme now.
rc110: a channel without a guide is searched on the internet too."""
from __future__ import print_function

from enigma import eTimer
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap

from . import cinema, theme
from .compat import adapt_skin
from .satellites import row_of, rows_of, tally
from ..core import auto_fix, guide_check, guide_now, source_logo, web_search
from ..core.i18n import T, num
from ..core.logger import get_logger

log = get_logger(__name__)
ROWS, TOP, STEP = 9, 180, 88
GUIDES, GTOP, GSTEP = 5, 330, 126
CHANNELS, CHOICES = 0, 1
TINTS = {guide_check.OK: theme.STATUS_GREEN, guide_check.CHECK: theme.STATUS_ORANGE, guide_check.EMPTY: theme.STATUS_RED,
         guide_check.NONE: theme.DIM_TEXT, guide_check.OFF: theme.DIM_TEXT}
DARK = {guide_check.OK: "#0B6B43", guide_check.CHECK: "#9A4A00", guide_check.EMPTY: "#A3182B"}
LETTERS = {2: "abc", 3: "def", 4: "ghi", 5: "jkl", 6: "mno", 7: "pqrs", 8: "tuv", 9: "wxyz"}
WITHOUT = (guide_check.NONE, guide_check.OFF, guide_check.EMPTY)      # searched on the internet
WEB_LINES = 12
PROBLEMS_FIRST = (guide_check.EMPTY, guide_check.CHECK, guide_check.NONE, guide_check.OFF, guide_check.OK)


def state_word(state):
    return {guide_check.OK: T("Correct"), guide_check.CHECK: T("To check"), guide_check.EMPTY: T("Empty guide"),
            guide_check.OFF: T("Removed")}.get(state) or T("No guide")


def seen(rows, only="", search="", problems_first=False):
    """The channels that pass the filter, A-Z or with the problems first."""
    wanted = {"check": (guide_check.CHECK, guide_check.EMPTY), "missing": (guide_check.NONE, guide_check.OFF)}.get(only)
    out = [r for r in rows if (not wanted or r["_state"] in wanted) and (only != "web" or r.get("_web")) and (not search or search in str(r.get("name") or "").casefold())]
    return sorted(out, key=lambda r: PROBLEMS_FIRST.index(r["_state"])) if problems_first else out


def days(guide):
    """How long the guide is, in words."""
    hours = guide.get("_guide_hours")
    if not guide.get("_guide_label") or hours is None:
        return ""
    return T("%d days") % int(round(float(hours) / 24)) if float(hours) >= 36 else T("%d hours") % int(float(hours)) if float(hours) >= 1 else ""


def jump(rows, index, number):
    """Phone keys: 2 goes to the next channel in A, then B, then C."""
    if number not in LETTERS and number not in (0, 1):
        return index
    first = [str(r.get("name") or " ").strip().casefold()[:1] for r in rows]
    group = [x for x in LETTERS.get(number, "0123456789") if x in first]
    if not group:
        return index
    if number not in LETTERS:
        return next(i for i, x in enumerate(first) if x in group)
    here = first[index]
    return first.index(group[(group.index(here) + 1) % len(group)] if here in group else group[0])


def sure(guide):
    return str(guide.get("_precision_grade") or "").upper() in ("SAFE", "PROVEN", "EXACT")


def web_lines(found, have, on):
    """The guides from the internet that are not shown yet: first the sources
    that are on, then one of each file, then the others."""
    known = set((str(e.get("source_id")).lower(), str(e.get("channel_id")).lower()) for e in have)
    rows, files = [], set()
    for e in found:
        if (e["source_id"].lower(), e["channel_id"].lower()) not in known:
            rows.append((e["source_id"] not in on, e["_web"] in files, len(rows), e))
            files.add(e["_web"])
    return [dict(row[3], _used=False) for row in sorted(rows, key=lambda r: r[:3])[:WEB_LINES]]


def best_of(guides, on_air, words):
    """The guide for the green key: the best of the sources. When none is sure:
    the one from the internet that is alone or shows the programme of the channel."""
    best = next((e for e in guides if e.get("_precision_grade")), None)
    web = [e for e in guides if e.get("_web")]
    if (best and (sure(best) or best.get("_used"))) or not web:
        return best
    titles = [words(e["source_id"], e["channel_id"])[1] for e in web]
    return next((e for e, title in zip(web, titles) if title and guide_now.same_title(title, on_air)), web[0] if len(web) == 1 else None)


def guide_lines(owner, matches):
    """The guide in use first, then the best others."""
    same = lambda e: owner and (str(e.get("source_id")).lower(), str(e.get("channel_id")).lower()) == (
        str(owner.get("source_id")).lower(), str(owner.get("channel_id")).lower())
    used = [e for e in matches if same(e)][:1] or ([dict(owner)] if owner else [])
    return [dict(e, _used=True) for e in used] + [dict(e, _used=False) for e in matches if not same(e)]


class SatelliteChannelsScreen(Screen):
    skin = ('<screen name="EPGManagerSatelliteChannels" position="0,0" size="1920,1080" title="My channels" backgroundColor="%s" flags="wfNoBorder">\n' % theme.BG +
            cinema.text("title", 90, 40, 860, 74, 48, bold=True) +
            cinema.text("summary", 90, 112, 850, 44, 25, theme.MUTED_TEXT) +
            cinema.text("message", 90, 440, 850, 100, 30, theme.MUTED_TEXT, align="center", z=5) +
            cinema.picture("focus", 90, TOP, 850, 76, 2) +
            "".join(cinema.picture("line%d" % i, 90, TOP + i * STEP, 850, 76, 1) +
                    cinema.picture("picon%d" % i, 101, TOP + i * STEP + 8, 102, 60, 4) +
                    cinema.text("letter%d" % i, 98, TOP + i * STEP + 6, 108, 64, 26, theme.DIM_TEXT, "#001A1428", "center", bold=True) +
                    cinema.text("name%d" % i, 222, TOP + i * STEP, 480, 76, 28, back=theme.CARD) +
                    cinema.text("state%d" % i, 706, TOP + i * STEP, 218, 76, 23, back=theme.CARD, align="right")
                    for i in range(ROWS)) +
            cinema.text("channel", 980, 40, 850, 74, 42, theme.ACCENT_PRIMARY, bold=True) +
            cinema.text("on_air", 980, 112, 850, 44, 25, theme.WHITE) +
            cinema.text("verdict", 980, 180, 850, 64, 30, bold=True) +
            cinema.text("guides", 980, 270, 850, 44, 25, theme.MUTED_TEXT) +
            cinema.picture("gfocus", 980, GTOP, 850, 118, 2) +
            "".join(cinema.picture("gline%d" % i, 980, GTOP + i * GSTEP, 850, 118, 1) +
                    cinema.text("gname%d" % i, 1006, GTOP + i * GSTEP + 6, 560, 40, 28, back=theme.CARD) +
                    cinema.text("gtag%d" % i, 1570, GTOP + i * GSTEP + 6, 236, 40, 24, back=theme.CARD, align="right") +
                    cinema.text("gnow%d" % i, 1006, GTOP + i * GSTEP + 45, 800, 34, 24, back=theme.CARD) +
                    cinema.text("gwhere%d" % i, 1006, GTOP + i * GSTEP + 79, 800, 32, 22, back=theme.CARD)
                    for i in range(GUIDES)) +
            "".join(theme.key_bar_skin("key_" + key, x, 1002, w, 50, tint, 25).replace(theme.FOOTER_PANEL, theme.BG)
                    for key, x, w, tint in (("red", 90, 200, theme.BTN_RED), ("green", 300, 360, theme.BTN_GREEN),
                                            ("yellow", 670, 330, theme.BTN_YELLOW), ("blue", 1010, 200, theme.BTN_BLUE))) +
            cinema.text("hint", 1220, 1002, 610, 50, 23, theme.DIM_TEXT, align="right") + "</screen>")

    def __init__(self, session, engine, worker, group, title):
        Screen.__init__(self, session)
        self.skinName = ["EPGManagerSatelliteChannels"]
        self.engine, self.worker, self.group = engine, worker, group
        self._all, self._rows, self._index = [], [], 0
        self._lines, self._pick, self._waiting = [], 0, False     # guides of the channel with the focus
        self._side, self._delay, self._version, self._on_air = CHANNELS, 0, 0, ""
        self._only, self._search, self._problems_first = "", "", False
        self._typed, self._wait_web, self._web_seen = "", False, ""   # words the user typed for the internet
        self.new_sources = []                                      # guides from the internet, to load after this page
        self._last, self._note = None, ""                          # (channel, guide it had, undo number)
        self._art, self._picons, self._painted = {}, {}, {}
        self["title"] = Label(title)
        self["message"] = Label(T("Loading channels…"))
        for name in ("summary", "channel", "on_air", "verdict", "guides", "hint"):
            self[name] = Label("")
        self["focus"], self["gfocus"] = Pixmap(), Pixmap()
        for i in range(ROWS):
            self["line%d" % i], self["picon%d" % i] = Pixmap(), Pixmap()
            for name in ("letter", "name", "state"):
                self["%s%d" % (name, i)] = Label("")
        for i in range(GUIDES):
            self["gline%d" % i] = Pixmap()
            for name in ("gname", "gtag", "gnow", "gwhere"):
                self["%s%d" % (name, i)] = Label("")
        for key, words in (("red", T("Back")), ("green", T("Use the best guide")), ("yellow", T("Remove its guide")), ("blue", T("Options"))):
            self["key_%s_bar" % key] = Label("")
            self["key_" + key] = Label(words)
        actions = {"cancel": self.back, "red": self.close, "ok": self.ok, "green": self.use_best, "yellow": self.remove,
                   "blue": self.open_options, "menu": self.open_options, "up": lambda: self._step(-1), "down": lambda: self._step(1),
                   "left": lambda: self._turn(CHANNELS), "right": lambda: self._turn(CHOICES)}
        for n in range(10):
            actions[str(n)] = lambda n=n: self._letter(n)
        self["actions"] = ActionMap(["OkCancelActions", "ColorActions", "DirectionActions", "MenuActions", "NumberActions"], actions, -1)
        try:
            self["pages"] = ActionMap(["ChannelSelectBaseActions"], {
                "nextBouquet": lambda: self._page(-1), "prevBouquet": lambda: self._page(1)}, -1)
        except Exception:
            pass
        self._timer = eTimer()
        cb = self._timer.callback if hasattr(self._timer, "callback") else self._timer.timeout.get()
        cb.append(self._tick)
        self.onLayoutFinish.append(self._begin)
        self.onClose.append(self._timer.stop)

    # ---- data --------------------------------------------------------
    def _begin(self):
        cinema.load(self, "focus", "chan_on")
        cinema.load(self, "gfocus", "guide_on")
        for i in range(ROWS):
            cinema.load(self, "line%d" % i, "chan", self._art)
        for i in range(GUIDES):
            cinema.load(self, "gline%d" % i, "guide", self._art)
        self.worker.take("channels", "matches", "web", "add")
        self._read()
        self._paint()
        self._paint_guides()
        self._timer.start(60, False)

    def _read(self):
        engine, group = self.engine, self.group
        self.worker.submit("channels", lambda: rows_of(engine, group), 1)

    def _tick(self):
        done = self.worker.take("channels", "matches", "web", "add")
        if "channels" in done:
            self._all = done["channels"] or []
            self._sort(self._channel())
        if done.get("matches"):
            ref, matches = done["matches"]
            channel = self._channel()
            if channel and channel.get("ref") == ref:
                self._lines, self._waiting = guide_lines(channel["_owner"], matches), False
                self._pick = min(self._pick, max(0, len(self._lines) - 1))
                guide_now.request((e.get("source_id") for e in self._lines), only=True)
                self._add_web()
                self._paint_guides()
        if done.get("web") is not None:
            for row in self._all:
                row["_web"] = row.get("ref") in done["web"]
            self._wait_web, self._only, self._search = False, "web", ""
            self._sort()
        if done.get("add"):
            self._added(*done["add"])
        if web_search.state() != self._web_seen:
            self._web_seen = web_search.state()
            self._add_web()
            if self._wait_web:
                self._show_web()
            self._paint_guides()
        if self._lines and guide_now.version() != self._version:
            self._paint_guides()
        if self._delay:
            self._delay -= 1
            channel = self._channel()
            if not self._delay and channel:
                engine, service = self.engine, dict(channel)
                self.worker.submit("matches", lambda: (service.get("ref"), engine.matches(service, limit=12)), 2)

    def _add_web(self):
        """The guides on the internet for a channel without one."""
        channel = self._channel()
        if self._waiting or not channel or not (self._typed or channel["_state"] in WITHOUT):
            return
        web_search.request()
        if web_search.ready() and not any(e.get("_web") for e in self._lines):
            found = web_search.search(self._typed) if self._typed else web_search.find(channel.get("name"))
            # The same name on the internet goes before a name that only looks like it.
            first = [e for e in self._lines if e["_used"] or sure(e)]
            self._lines = first + web_lines(web_search.lines(found), self._lines, self.engine.auto_selected_source_ids) + \
                [e for e in self._lines if e not in first]

    def _show_web(self):
        """Only the channels without a guide that the internet has."""
        state = web_search.state()
        if state == "ready":
            names = [(r.get("ref"), r.get("name")) for r in self._all if r["_state"] in WITHOUT]
            self.worker.submit("web", lambda: set(ref for ref, name in names if web_search.find(name)), 1)
        elif state == "failed" and not web_search.request():
            self._wait_web = False
            self._say(T("The internet search did not work. Try again later."))
        else:
            self._wait_web = True
            web_search.request()
            self._say(T("Searching on the internet…"))

    def _sort(self, keep=None):
        """Filter and order again; the focus stays on the same channel."""
        self._rows = seen(self._all, self._only, self._search, self._problems_first)
        ref = (keep or {}).get("ref")
        self._index = next((i for i, r in enumerate(self._rows) if r.get("ref") == ref), 0)
        self["message"].setText("" if self._rows else T("No channel to show"))
        if not self._rows:
            self._side = CHANNELS
        self._changed()

    def _channel(self):
        return self._rows[self._index] if 0 <= self._index < len(self._rows) else None

    def _changed(self):
        """Another channel has the focus."""
        self._lines, self._pick, self._waiting, self._delay = [], 0, True, 3     # 180 ms after the last key
        self._note = self._typed = ""
        channel = self._channel()
        if channel:
            self._on_air = guide_now.on_channel(channel.get("ref"))
            self._lines = guide_lines(channel["_owner"], [])
        self._paint()
        self._paint_guides()

    # ---- painting ----------------------------------------------------
    def _picon(self, slot, row):
        ref = str(row.get("ref") or "")
        if self._painted.get(slot) == ref:
            return
        self._painted[slot] = ref
        if ref not in self._picons:
            if len(self._picons) > 2000:
                self._picons.clear()
            self._picons[ref] = source_logo.picon(ref)
        shown = bool(self._picons[ref]) and cinema.load_file(self, "picon%d" % slot, self._picons[ref])
        (self["picon%d" % slot].show if shown else self["picon%d" % slot].hide)()
        self["letter%d" % slot].setText("" if shown else str(row.get("name") or "").strip()[:3].upper())

    def _paint(self):
        total, first = len(self._rows), self._index // ROWS * ROWS
        for i in range(ROWS):
            pos = first + i
            active = pos == self._index
            (self["line%d" % i].show if pos < total and not active else self["line%d" % i].hide)()
            if pos >= total:
                self._painted[i] = None
                self["picon%d" % i].hide()
                for name in ("letter", "name", "state"):
                    self["%s%d" % (name, i)].setText("")
                continue
            row = self._rows[pos]
            self._picon(i, row)
            white = active and self._side == CHANNELS
            back = theme.WHITE if white else theme.CARD
            self["name%d" % i].setText(str(row.get("name") or ""))
            state = row.get("_shown", row["_state"])
            self["state%d" % i].setText(state_word(state))
            cinema.color(self, "name%d" % i, cinema.DARK_TEXT if white else theme.WHITE, back)
            tint = DARK.get(state, "#5A4458") if white else theme.WHITE if active else TINTS[state]
            cinema.color(self, "state%d" % i, tint, back)
        cinema.load(self, "focus", "chan_on" if self._side == CHANNELS else "chan_idle", self._art)
        cinema.place(self, "focus", 90, TOP + self._index % ROWS * STEP)
        (self["focus"].show if total else self["focus"].hide)()
        if self._all:
            right, check, none = tally(self._all)
            words = T("%d correct, %d to check, %d without a guide") % (right, check, none)
            if self._only or self._search:
                words = T("%s shown") % num(total) + "   /   " + words
            self["summary"].setText(words)
        self["hint"].setText((T("OK: this guide is correct") if (self._line() or {}).get("_used") else T("OK: use this guide"))
                             if self._side == CHOICES else T("OK: its guides, 2 to 9: letters, CH+ and CH-: pages"))

    def _line(self):
        return self._lines[self._pick] if 0 <= self._pick < len(self._lines) else None

    def _paint_guides(self):
        self._version = guide_now.version()
        channel = self._channel()
        words, tint = "", theme.MUTED_TEXT
        if channel:
            state, words = guide_check.verdict(channel.get("name"), channel["_owner"], channel["_state"], self._on_air,
                                               [e for e in self._lines if not e["_used"]])
            tint = TINTS[state]
            if channel.get("_shown", channel["_state"]) != state:
                channel["_shown"] = state       # the programmes said more than the name
                self._paint()
            if self._note:
                words, tint = self._note, theme.STATUS_GREEN
        self["channel"].setText(str(channel.get("name") or "") if channel else "")
        self["on_air"].setText("" if not channel else T("On this channel now: %s") % self._on_air if self._on_air else T("This channel shows no programme now"))
        self["verdict"].setText(words)
        cinema.color(self, "verdict", tint, theme.BG)
        self["guides"].setText(self._count_words(channel))
        first = cinema.window(self._pick, 0, GUIDES, len(self._lines))
        guide_now.request(e.get("source_id") for e in self._lines[first:first + GUIDES] if e.get("_web"))
        for i in range(GUIDES):
            pos = first + i
            shown, active = pos < len(self._lines), self._side == CHOICES and pos == self._pick
            (self["gline%d" % i].show if shown and not active else self["gline%d" % i].hide)()
            if not shown:
                for name in ("gname", "gtag", "gnow", "gwhere"):
                    self["%s%d" % (name, i)].setText("")
                continue
            self._paint_guide(i, self._lines[pos], active)
        cinema.place(self, "gfocus", 980, GTOP + (self._pick - first) * GSTEP)
        (self["gfocus"].show if self._side == CHOICES and self._lines else self["gfocus"].hide)()

    def _count_words(self, channel):
        if not channel or self._waiting:
            return T("Looking for guides…") if channel else ""
        others = sum(1 for e in self._lines if not e["_used"])
        web = sum(1 for e in self._lines if e.get("_web"))
        if web:
            return T("%d guides found on the internet") % web if web > 1 else T("1 guide found on the internet")
        if others or not (self._typed or channel["_state"] in WITHOUT):
            return T("%d other guides to compare") % others if others else T("No other source has a guide for this channel")
        return {"ready": T("No guide with this name, on the internet either"),
                "failed": T("No guide here, and the internet search did not work")}.get(web_search.state()) or T("Searching on the internet…")

    def _paint_guide(self, i, guide, active):
        sid, cid = guide.get("source_id"), guide.get("channel_id")
        now, title = guide_now.words(sid, cid)
        same = guide_now.same_title(title, self._on_air)
        empty = guide_check.id_quality.EMPTY == int(guide.get("_guide_class", 1)) or str(guide.get("_precision_grade") or "").upper() == "NO EPG"
        tag, state = (T("In use"), guide_check.OK) if guide["_used"] else (T("Internet"), guide_check.CHECK) if guide.get("_web") else (T("Empty"), guide_check.EMPTY) if empty else \
            (T("Sure"), guide_check.OK) if sure(guide) else (T("To check"), guide_check.CHECK)
        back, text_, soft = (theme.WHITE, cinema.DARK_TEXT, "#5A4458") if active else (theme.CARD, theme.WHITE, theme.MUTED_TEXT)
        self["gname%d" % i].setText(str(guide.get("display_name") or cid or ""))
        self["gtag%d" % i].setText(tag)
        self["gnow%d" % i].setText(now + (T(", the same programme") if same else ""))
        self["gwhere%d" % i].setText("   ".join(x for x in (str(guide.get("_suggestion_source_label") or self.engine.source_label(sid)),
                                                            days(guide), "ID: %s" % cid) if x))
        cinema.color(self, "gname%d" % i, text_, back)
        cinema.color(self, "gtag%d" % i, (DARK if active else TINTS)[state], back)
        cinema.color(self, "gnow%d" % i, (DARK if active else TINTS)[guide_check.OK] if same else text_, back)
        cinema.color(self, "gwhere%d" % i, soft, back)

    # ---- keys --------------------------------------------------------
    def _step(self, step):
        if self._side == CHOICES:
            if self._lines:
                self._pick = (self._pick + step) % len(self._lines)
                self._paint()
                self._paint_guides()
        elif self._rows:
            self._index = (self._index + step) % len(self._rows)
            self._changed()

    def _page(self, step):
        if self._rows:
            self._side = CHANNELS
            self._index = max(0, min(self._index + step * ROWS, len(self._rows) - 1))
            self._changed()

    def _letter(self, number):
        if self._rows:
            self._side = CHANNELS
            self._index = jump(self._rows, self._index, number)
            self._changed()

    def _turn(self, side):
        if side == self._side or (side == CHOICES and not self._lines):
            return
        self._side = side
        self._paint()
        self._paint_guides()

    def back(self):
        if self._side == CHOICES:
            self._turn(CHANNELS)
        else:
            self.close()

    def ok(self):
        if self._side == CHANNELS:
            self._turn(CHOICES)
            return
        line = self._line()
        if line and line["_used"]:
            self._confirm()
        elif line:
            self._use(line)

    def use_best(self):
        """The best of the others, or nothing when the guide in use is the best."""
        if self._waiting:
            return
        best = best_of(self._lines, self._on_air, guide_now.words)
        if not best:
            if any(e.get("_web") for e in self._lines):
                self._say(T("Several guides have this name. Choose one with OK."))
            return
        if best["_used"]:
            self._say(T("This channel already has the best guide"))
        else:
            self._use(best)

    def _say(self, words):
        self._note = words
        self._paint_guides()

    # ---- saving ------------------------------------------------------
    def _confirm(self):
        channel = self._channel()
        if not channel or channel["_state"] == guide_check.EMPTY:
            return
        try:
            guide_check.confirm(channel.get("name"), channel["_owner"])
        except Exception as exc:
            log.exception("The guide could not be confirmed")
            self.session.open(MessageBox, T("The guide could not be saved.") + "\n\n%s" % exc, MessageBox.TYPE_ERROR)
            return
        self._saved(channel, "")

    def _use(self, guide):
        if guide.get("_web"):
            channel, code = self._channel(), guide["_web"]
            self._say(T("Adding this guide…"))

            def add():
                try:
                    return channel, guide, web_search.add(code), None
                except Exception as exc:
                    log.info("The guide %s was not added: %s", code, type(exc).__name__)
                    return channel, guide, None, exc
            self.worker.submit("add", add, 0)
        else:
            self._save(guide)

    def _added(self, channel, guide, source, problem):
        """The file of this guide is a source now, or could not be one."""
        here = self._channel()
        if not here or here.get("ref") != channel.get("ref"):
            return      # the user went on without waiting
        if not source:
            self._say(T("This guide is too big for the receiver. Choose another one.") if isinstance(problem, web_search.TooBig) else
                      T("This guide does not answer now. Try again later."))
            return
        self.engine._load_sources()
        self._save(dict(guide, source_id=source["id"]))
        if source["id"] not in self.new_sources:
            self.new_sources.append(source["id"])
        self._say(T("Saved. Its programmes come a few minutes after you leave My channels."))

    def _save(self, guide):
        channel = self._channel()
        before = channel["_owner"]
        try:
            info = self.engine.assign(channel, guide)
        except Exception as exc:
            log.exception("The guide could not be saved")
            self.session.open(MessageBox, T("The guide could not be saved.") + "\n\n%s" % exc, MessageBox.TYPE_ERROR)
            return
        if info:
            self._last = (dict(channel), dict(before) if before else None, info.get("_history"))
            self._saved(channel, T("Saved: %s") % (guide.get("display_name") or guide.get("channel_id")))

    def _saved(self, channel, words):
        """Show the new guide of this channel; the list keeps its place."""
        fresh = row_of(self.engine, channel)
        for rows in (self._all, self._rows):
            for i, row in enumerate(rows):
                if row.get("ref") == channel.get("ref"):
                    rows[i] = fresh
        self._side = CHANNELS
        self._changed()
        if words:
            self._say(words)

    def remove(self):
        channel = self._channel()
        if channel and channel["_owner"]:
            self.session.openWithCallback(lambda yes: self._remove(channel) if yes else None, MessageBox,
                                          T("Remove the guide of %s?") % str(channel.get("name"))[:60] + "\n\n" +
                                          T("It stays without a guide until you choose one."), MessageBox.TYPE_YESNO, default=False)

    def _remove(self, channel):
        try:
            self.engine.unmap(channel)
        except Exception as exc:
            log.exception("The guide could not be removed")
            self.session.open(MessageBox, T("The guide could not be removed.") + "\n\n%s" % exc, MessageBox.TYPE_ERROR)
            return
        self._last = (dict(channel), dict(channel["_owner"]), None)
        self._saved(channel, "")

    def undo(self):
        """Give the channel back the guide it had before the last change."""
        (channel, before, history), self._last = self._last, None
        try:
            if self.engine.take_back(channel, before, history):
                pass
            elif before:
                self.engine.assign(channel, before)
            else:
                self.engine.unmap(channel)
                self.engine.unblock(channel)
        except Exception as exc:
            log.exception("The change could not be undone")
            self.session.open(MessageBox, T("The change could not be undone.") + "\n\n%s" % exc, MessageBox.TYPE_ERROR)
            return
        self._saved(channel, "")

    # ---- options -----------------------------------------------------
    def open_options(self):
        rows = [(T("Show all channels"), "all", "")] if self._only or self._search else []
        right, check, none = tally(self._all) if self._all else (0, 0, 0)
        rows += [(T("Only channels to check"), "check", num(check)), (T("Only channels without a guide"), "missing", num(none)),
                 (T("Only channels with a guide on the internet"), "web", T("Among those without a guide")),
                 (T("Search the internet with another name"), "type", str((self._channel() or {}).get("name") or "")[:40]),
                 (T("Search a channel"), "search", T("In the list you opened")),
                 (T("Order from A to Z") if self._problems_first else T("Problems first"), "order", "")]
        waiting = len(auto_fix.questions())
        if waiting:
            rows.append((T("Channels to choose"), "choose", num(waiting)))
        if self._last:
            rows.append((T("Undo the last change"), "undo", str(self._last[0].get("name"))[:40]))
        self.session.openWithCallback(self._option, cinema.MenuScreen, title=T("Options"), list=rows)

    def _option(self, answer):
        key = answer[1] if answer else None
        if key == "search":
            from Screens.VirtualKeyBoard import VirtualKeyBoard
            self.session.openWithCallback(self._searched, VirtualKeyBoard, title=T("Search a channel"), text=self._search)
        elif key == "choose":
            from .choose_list import ChooseListScreen
            self.session.openWithCallback(self._chosen, ChooseListScreen)
        elif key == "undo":
            self.undo()
        elif key == "web":
            self._show_web()
        elif key == "type" and self._channel():
            from Screens.VirtualKeyBoard import VirtualKeyBoard
            self.session.openWithCallback(self._searched_web, VirtualKeyBoard, title=T("Search the internet with another name"),
                                          text=str(self._channel().get("name") or ""))
        elif key == "order":
            self._problems_first = not self._problems_first
            self._sort()
        elif key:
            self._only, self._search = "" if key == "all" else key, ""
            self._sort(self._channel())

    def _searched(self, text):
        if text is not None:
            self._only, self._search = "", str(text).strip().casefold()
            self._sort()

    def _searched_web(self, text):
        if text and str(text).strip():
            self._typed = str(text).strip()
            self._lines, self._pick = [e for e in self._lines if not e.get("_web")], 0
            self._add_web()
            self._paint_guides()

    def _chosen(self, *_args):
        """Answers given in Channels to choose are in the store, not here yet."""
        engine, group = self.engine, self.group

        def again():
            engine.load()
            engine.refine_owners()
            return rows_of(engine, group)
        self.worker.submit("channels", again, 1)


SatelliteChannelsScreen.skin = adapt_skin(SatelliteChannelsScreen.skin)
