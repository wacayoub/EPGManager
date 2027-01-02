# -*- coding: utf-8 -*-
"""rc109: My channels, second page, two columns: the channels A-Z with their
picons, and the guides of the channel with the focus. The guide in use comes
first and says if it is correct; every guide shows its programme now.
rc110: a channel without a guide is searched on the internet too.
rc111: several channels can be selected, to search their guides one after the
other or to give one guide to all of them.
rc112: the logo of the channel, its place on the satellite, its programme now
and next, how long its guide is, a sign for each state and the filters."""
from __future__ import print_function

import time

from enigma import eTimer
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap

from . import cinema, theme
from .compat import adapt_skin
from .satellites import row_of, rows_of, tally
from ..core import auto_fix, channel_info, guide_check, guide_now, picon_names, satellite_names, source_logo, web_search
from ..core.i18n import T, num
from ..core.logger import get_logger

log = get_logger(__name__)
ROWS, TOP, STEP = 9, 180, 88
GUIDES, GTOP, GSTEP = 5, 380, 122
CHANNELS, CHOICES = 0, 1
TINTS = {guide_check.OK: theme.GUIDE_GOOD, guide_check.CHECK: theme.GUIDE_CHECK, guide_check.EMPTY: theme.GUIDE_CHECK,
         guide_check.NONE: theme.GUIDE_NONE, guide_check.OFF: theme.DIM_TEXT}
DARK = {guide_check.OK: "#0B6B43", guide_check.CHECK: "#8A4B00", guide_check.EMPTY: "#8A4B00", guide_check.NONE: "#B3261E"}
SIGNS = {guide_check.OK: "sign_ok", guide_check.CHECK: "sign_check", guide_check.EMPTY: "sign_check",
         guide_check.NONE: "sign_none", guide_check.OFF: "sign_off"}
FILTERS = ("", "ok", "check", "missing")      # the row above the list, LEFT goes to the next one
LETTERS = {2: "abc", 3: "def", 4: "ghi", 5: "jkl", 6: "mno", 7: "pqrs", 8: "tuv", 9: "wxyz"}
WITHOUT = (guide_check.NONE, guide_check.OFF, guide_check.EMPTY)      # searched on the internet
WEB_LINES = 12
PROBLEMS_FIRST = (guide_check.EMPTY, guide_check.CHECK, guide_check.NONE, guide_check.OFF, guide_check.OK)


def state_word(state):
    return {guide_check.OK: T("Correct"), guide_check.CHECK: T("To check"), guide_check.EMPTY: T("Empty guide"),
            guide_check.OFF: T("Removed")}.get(state) or T("No guide")


def seen(rows, only="", search="", problems_first=False):
    """The channels that pass the filter, A-Z or with the problems first."""
    wanted = {"check": (guide_check.CHECK, guide_check.EMPTY), "missing": (guide_check.NONE, guide_check.OFF),
              "ok": (guide_check.OK,), "without": WITHOUT}.get(only)
    out = [r for r in rows if (not wanted or r["_state"] in wanted) and (only != "web" or r.get("_web")) and
           (only != "picked" or r.get("_picked")) and (not search or search in str(r.get("name") or "").casefold())]
    return sorted(out, key=lambda r: PROBLEMS_FIRST.index(r["_state"])) if problems_first else out


def days(guide):
    """How long the guide is, in words."""
    hours = guide.get("_guide_hours")
    if not guide.get("_guide_label") or hours is None:
        return ""
    return T("%d days") % int(round(float(hours) / 24)) if float(hours) >= 36 else T("%d hours") % int(float(hours)) if float(hours) >= 1 else ""


def place_of(channel, tuner):
    """Satellite, frequency and provider of a channel, in one line."""
    orbital = channel.get("orbital")
    if not tuner:
        return "IPTV" if "%3a" in str(channel.get("ref") or "").lower() else str(channel.get("provider_name") or "")
    where, name = satellite_names.position(orbital), satellite_names.name(orbital)
    return "   ".join(x for x in ("" if name == where else name, where, tuner, str(channel.get("provider_name") or "")) if x)


def cover(rows):
    """How many programmes the receiver has, and until when."""
    if not rows:
        return ""
    return T("%s programmes, until %s") % (num(len(rows)), time.strftime("%d/%m %H:%M", time.localtime(rows[-1][1])))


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
    skin = ('<screen name="EPGManagerSatelliteChannels" position="0,0" size="1920,1080" title="My channels" backgroundColor="%s" flags="wfNoBorder">\n' % theme.BG + cinema.BAND +
            cinema.text("title", 90, 30, 610, 74, 46, bold=True) +
            cinema.text("summary", 700, 34, 240, 74, 24, theme.MUTED_TEXT, align="right") +
            "".join(cinema.picture("chip%d" % i, 90 + i * 215, 108, 205, 46, 1) +
                    cinema.text("chip_name%d" % i, 90 + i * 215 + (44 if i else 0), 108, 156 if i else 205, 46, 22, back=theme.CARD, align="left" if i else "center") +
                    (cinema.picture("chip_sign%d" % i, 90 + i * 215 + 10, 117, 28, 28, 4) if i else "")
                    for i in range(len(FILTERS))) +
            cinema.state_bar_skin("states", 90, 165, 850, 7) +
            cinema.text("message", 90, 440, 850, 100, 30, theme.MUTED_TEXT, align="center", z=5) +
            cinema.picture("focus", 90, TOP, 850, 76, 2) +
            "".join(cinema.picture("line%d" % i, 90, TOP + i * STEP, 850, 76, 1) +
                    cinema.picture("picon%d" % i, 101, TOP + i * STEP + 8, 102, 60, 4) +
                    cinema.text("letter%d" % i, 98, TOP + i * STEP + 6, 108, 64, 26, theme.DIM_TEXT, "#0014171D", "center", bold=True) +
                    cinema.text("name%d" % i, 222, TOP + i * STEP, 440, 76, 28, back=theme.CARD) +
                    cinema.text("state%d" % i, 664, TOP + i * STEP, 218, 76, 23, back=theme.CARD, align="right") +
                    cinema.picture("sign%d" % i, 892, TOP + i * STEP + 24, 28, 28, 4)
                    for i in range(ROWS)) +
            cinema.text("channel", 980, 32, 630, 56, 40, bold=True) + cinema.picture("logo", 1636, 32, 194, 116, 3) +
            cinema.text("where", 980, 88, 630, 34, 22, theme.DIM_TEXT) +
            cinema.text("on_air", 980, 126, 630, 40, 25, theme.WHITE) +
            '<widget name="bar_track" position="980,172" size="850,5" backgroundColor="%s" zPosition="3" />\n' % theme.PROGRESS_TRACK +
            '<widget name="bar" position="980,172" size="850,5" backgroundColor="%s" zPosition="4" />\n' % theme.ACCENT_PRIMARY +
            cinema.text("next", 980, 186, 850, 34, 23, theme.MUTED_TEXT) +
            cinema.text("cover", 980, 222, 850, 34, 23, theme.MUTED_TEXT) +
            cinema.text("verdict", 980, 264, 850, 70, 28, bold=True) +
            cinema.text("guides", 980, 338, 850, 36, 23, theme.MUTED_TEXT) +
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
        self._facts, self._over = {}, 0.0                          # what the receiver knows about it
        self._side, self._delay, self._version, self._on_air = CHANNELS, 0, 0, ""
        self._only, self._search, self._problems_first = "", "", False
        self._typed, self._wait_web, self._web_seen = "", False, ""   # words the user typed for the internet
        self.new_sources = []                                      # guides from the internet, to load after this page
        self._last, self._note = None, ""                          # (channels, guides they had, undo number)
        self._marking, self._group, self._go_right = False, "", False   # group: "each" or "all" of the selected channels
        self._art, self._picons, self._painted = {}, {}, {}
        self._unchecked, self._checking = {}, False      # logos to compare with the name of the channel
        self._names_read = False
        self["title"] = Label(title)
        self["message"] = Label(T("Loading channels…"))
        for name in ("summary", "channel", "where", "on_air", "bar_track", "bar", "next", "cover", "verdict", "guides", "hint"):
            self[name] = Label("")
        self["focus"], self["gfocus"], self["logo"] = Pixmap(), Pixmap(), Pixmap()
        self._bar = cinema.Motion(self, self._paint_bar)
        for i in range(ROWS):
            self["line%d" % i], self["picon%d" % i], self["sign%d" % i] = Pixmap(), Pixmap(), Pixmap()
            for name in ("letter", "name", "state"):
                self["%s%d" % (name, i)] = Label("")
        for part in ("all", "good", "check"):
            self["states_" + part] = Label("")
        for i in range(len(FILTERS)):
            self["chip%d" % i], self["chip_name%d" % i] = Pixmap(), Label("")
            if i:
                self["chip_sign%d" % i] = Pixmap()
        for i in range(GUIDES):
            self["gline%d" % i] = Pixmap()
            for name in ("gname", "gtag", "gnow", "gwhere"):
                self["%s%d" % (name, i)] = Label("")
        for key, words in (("red", T("Back")), ("green", T("Use the best guide")), ("yellow", T("Remove its guide")), ("blue", T("Options"))):
            self["key_%s_bar" % key] = Label("")
            self["key_" + key] = Label(words)
        actions = {"cancel": self.back, "red": self.red, "ok": self.ok, "green": self.green, "yellow": self.yellow,
                   "blue": self.open_options, "menu": self.open_options, "up": lambda: self._step(-1), "down": lambda: self._step(1),
                   "left": self._left, "right": lambda: self._turn(CHOICES)}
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
        for i, name in enumerate(("", "sign_ok", "sign_check", "sign_none")):
            if name:
                cinema.load(self, "chip_sign%d" % i, name, self._art)
        self.worker.take("channels", "matches", "web", "add", "save", "logos")
        self._read()
        self._paint_filters()
        self._paint()
        self._paint_guides()
        self._timer.start(60, False)

    def _read(self):
        engine, group = self.engine, self.group
        self.worker.submit("channels", lambda: rows_of(engine, group), 1)

    def _tick(self):
        done = self.worker.take("channels", "matches", "web", "add", "save", "logos")
        if "logos" in done:
            self._checking = False
            self._check_logos(done["logos"] or {})
        if self._unchecked and not self._checking:
            names, self._unchecked, self._checking = self._unchecked, {}, True
            self.worker.submit("logos", lambda: dict((ref, source_logo.checked(ref, name)) for ref, name in names.items()), 6)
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
                self._to_guides()
        if done.get("web") is not None:
            for row in self._all:
                row["_web"] = row.get("ref") in done["web"]
            self._wait_web, self._only, self._search = False, "web", ""
            self._sort()
        if done.get("add"):
            self._added(*done["add"])
        if done.get("save"):
            self._stored(*done["save"])
        if web_search.state() != self._web_seen:
            self._web_seen = web_search.state()
            self._add_web()
            if self._wait_web:
                self._show_web()
            self._paint_guides()
            self._to_guides()
        if self._lines and guide_now.version() != self._version:
            self._paint_guides()
        if self._delay:
            self._delay -= 1
            channel = self._channel()
            if not self._delay and channel:
                engine, service, ref = self.engine, dict(channel), channel.get("ref")
                self._read_facts(channel)
                if self._typed:
                    service.update(name=self._typed, clean_name=self._typed)
                self.worker.submit("matches", lambda: (ref, engine.matches(service, limit=12)), 2)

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
            self._facts = {}
            self._lines = guide_lines(channel["_owner"], [])
        self._paint()
        self._paint_guides()

    def _to_guides(self):
        """After a selection the focus goes to the guides by itself."""
        if self._go_right and self._lines and not self._waiting:
            self._go_right = False
            self._turn(CHOICES)

    # ---- several channels --------------------------------------------
    def _picked(self):
        return [r for r in self._all if r.get("_picked")]

    def _keys(self):
        words = (T("Cancel"), T("Search their guides"), T("Select all"), "") if self._marking else \
            (T("Back"), T("Use the best guide")) + (("", T("Another name")) if self._group == "all" else (T("Remove its guide"), T("Options")))
        for key, text in zip(("red", "green", "yellow", "blue"), words):
            self["key_" + key].setText(text)

    def _start_marking(self):
        for row in self._all:
            row["_picked"] = False
        self._marking, self._group, self._side = True, "", CHANNELS
        if self._only not in ("web", "missing") and not self._search:
            self._only = "without"
        self._keys()
        self._sort(self._channel())

    def _leave_group(self, note=""):
        for row in self._all:
            row["_picked"] = False
        channel, self._marking, self._group, self._go_right = self._channel(), False, "", False
        self._only, self._side = "", CHANNELS
        self._keys()
        self._sort(channel)
        if note:
            self._say(note)

    def _mark(self):
        channel = self._channel()
        if channel:
            channel["_picked"] = not channel.get("_picked")
            if self._index + 1 < len(self._rows):
                self._index += 1
                self._changed()
            else:
                self._paint()

    def _mark_all(self):
        every = not all(r.get("_picked") for r in self._rows)
        for row in self._rows:
            row["_picked"] = every
        self._paint()

    def _search_picked(self):
        picked = self._picked()
        if not picked:
            self._say(T("Select a channel first, with OK."))
            return
        rows = [(T("Find the missing guides"), "auto", T("The plugin does it by itself")),
                (T("Each channel with its name"), "each", T("One after the other")),
                (T("One guide for all of them"), "all", T("You type the name to search"))]
        self.session.openWithCallback(self._search_as, cinema.MenuScreen, title=T("%d selected channels") % len(picked), list=rows)

    def _search_as(self, answer):
        key = answer[1] if answer else None
        if key == "auto":
            self._find_missing(self._picked())
        elif key == "each":
            self._open_group("each")
        elif key == "all":
            self._ask_name(str(self._picked()[0].get("name") or ""))

    def _find_missing(self, channels=None):
        from .missing_guides import MissingGuidesScreen
        self.session.openWithCallback(self._found_missing, MissingGuidesScreen, self.engine, self.worker, self.group, channels, self.new_sources,
                                      self["title"].getText())

    def _found_missing(self, changed=False):
        if self._marking:
            self._leave_group()
        if changed:
            self._last = None
            self._read()

    def _ask_name(self, text):
        from Screens.VirtualKeyBoard import VirtualKeyBoard
        self.session.openWithCallback(lambda answer: self._open_group("all", answer) if answer and str(answer).strip() else None, VirtualKeyBoard,
                                      title=T("Name of the guide to search"), text=text)

    def _open_group(self, group, text=""):
        self._side = CHANNELS
        self._marking, self._group, self._only, self._search = False, group, "picked", ""
        self._keys()
        self._sort()
        if group == "all":
            self._type(text)
        self._go_right = True

    def _type(self, text):
        """Search these words instead of the name of the channel."""
        self._typed = str(text).strip()
        self._lines, self._pick, self._waiting, self._delay = [], 0, True, 1
        self._paint_guides()

    # ---- the channel itself ------------------------------------------
    def _read_facts(self, channel):
        """Its logo, its place and its programmes, once the focus rests."""
        ref, now = channel.get("ref"), time.time()
        rows = channel_info.programmes(ref, now)
        here, after = channel_info.split(rows, now)
        self._facts = {"where": place_of(channel, channel_info.tuner(ref)), "here": here, "next": after, "cover": cover(rows)}
        self._paint_facts()
        self._over = channel_info.part(here, now)
        self._bar.start(0.4)

    def _paint_bar(self, t):
        cinema.width(self, "bar", 850 * self._over * t, 5)

    def _paint_facts(self):
        facts = {} if self._group == "all" else self._facts
        here, after = facts.get("here"), facts.get("next")
        self["where"].setText(facts.get("where") or "")
        self["next"].setText(T("At %s: %s") % (guide_now.clock(after[0]), after[2]) if after else "")
        self["cover"].setText(facts.get("cover") or "")
        for name in ("bar", "bar_track"):
            (self[name].show if here else self[name].hide)()
        channel = self._channel()
        path = source_logo.picon(channel.get("ref"), channel.get("name")) if facts and channel else ""
        (self["logo"].show if path and cinema.load_file(self, "logo", path) else self["logo"].hide)()

    def _check_logos(self, found):
        """Replace the logos that show another channel."""
        wrong = [ref for ref, path in found.items() if path != self._picons.get(ref)]
        for ref in wrong:
            self._picons[ref] = found[ref]
            for slot in [s for s, shown in self._painted.items() if shown == ref]:
                self._painted[slot] = None
                if cinema.load_file(self, "picon%d" % slot, found[ref]):
                    self["picon%d" % slot].show()
                    self["letter%d" % slot].setText("")
                    self._painted[slot] = ref
        if str((self._channel() or {}).get("ref") or "") in wrong:
            self._paint_facts()

    # ---- painting ----------------------------------------------------
    def _picon(self, slot, row):
        ref = str(row.get("ref") or "")
        if self._painted.get(slot) == ref:
            return
        self._painted[slot] = ref
        if not self._picons.get(ref) and (ref not in self._picons or not self._names_read):
            self._names_read = picon_names.ready()
            if len(self._picons) > 2000:
                self._picons.clear()
            self._picons[ref] = source_logo.picon(ref, row.get("name"))
            self._unchecked[ref] = row.get("name")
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
                self["sign%d" % i].hide()
                for name in ("letter", "name", "state"):
                    self["%s%d" % (name, i)].setText("")
                continue
            row = self._rows[pos]
            self._picon(i, row)
            white = active and self._side == CHANNELS
            back = theme.WHITE if white else theme.CARD
            self["name%d" % i].setText(str(row.get("name") or ""))
            state = row.get("_shown", row["_state"])
            if self._marking:
                state = guide_check.OK if row.get("_picked") else guide_check.NONE
            self["state%d" % i].setText((T("Selected") if row.get("_picked") else "") if self._marking else state_word(state))
            cinema.color(self, "name%d" % i, cinema.DARK_TEXT if white else theme.WHITE, back)
            tint = DARK.get(state, cinema.DARK_SOFT) if white else TINTS[state]
            cinema.color(self, "state%d" % i, tint, back)
            cinema.load(self, "sign%d" % i, SIGNS[state], self._art)
            (self["sign%d" % i].show if row.get("_picked") or not self._marking else self["sign%d" % i].hide)()
        cinema.load(self, "focus", "chan_on" if self._side == CHANNELS else "chan_idle", self._art)
        cinema.place(self, "focus", 90, TOP + self._index % ROWS * STEP)
        (self["focus"].show if total else self["focus"].hide)()
        if self._all:
            self["summary"].setText(T("%d selected") % len(self._picked()) if self._marking else
                                    T("%s shown") % num(total) if self._search or self._only not in FILTERS else "")
            self._paint_filters()
        self["hint"].setText(T("OK selects the channel") if self._marking else "" if self._group == "all" and self._side == CHANNELS else (T("OK: this guide is correct") if (self._line() or {}).get("_used") else T("OK: use this guide"))
                             if self._side == CHOICES else T("Left: filter   OK: its guides   2 to 9: letters"))

    def _paint_filters(self):
        cinema.state_bar(self, "states", 90, 165, 850, 7, tally(self._all))
        names = (T("All"), T("Correct"), T("To check"), T("No guide"))
        for i, count in enumerate((len(self._all),) + tally(self._all)):
            on = FILTERS[i] == ("missing" if self._only == "without" else self._only) and not self._search
            cinema.load(self, "chip%d" % i, "chip_on" if on else "chip", self._art)
            self["chip_name%d" % i].setText("%s %s" % (names[i], num(count)))
            cinema.color(self, "chip_name%d" % i, cinema.DARK_TEXT if on else theme.WHITE, theme.WHITE if on else theme.CARD)

    def _left(self):
        """Back to the channels; in the channels, the next filter."""
        if self._side == CHOICES:
            self._turn(CHANNELS)
        elif self._all and not self._marking and not self._group:
            counts = dict(zip(FILTERS, (1,) + tally(self._all)))
            here = FILTERS.index(self._only) if self._only in FILTERS and not self._search else -1
            self._only, self._search = next(f for f in (FILTERS[here + 1:] + FILTERS) if counts[f]), ""
            self._sort(self._channel())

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
                words, tint = self._note, theme.WHITE
            if self._group == "all" and not self._note:
                words, tint = T("Choose the guide for these channels."), theme.WHITE
        self["channel"].setText((self._typed if self._group == "all" else str(channel.get("name") or "")) if channel else "")
        self["on_air"].setText("" if not channel else T("One guide for %d channels") % len(self._rows) if self._group == "all" else T("Now: %s, until %s") % (self._facts["here"][2], guide_now.clock(self._facts["here"][1])) if self._facts.get("here") else
                               T("On this channel now: %s") % self._on_air if self._on_air else T("This channel shows no programme now"))
        if not self._facts or self._group == "all":
            self._paint_facts()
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
        back, text_, soft = (theme.WHITE, cinema.DARK_TEXT, cinema.DARK_SOFT) if active else (theme.CARD, theme.WHITE, theme.MUTED_TEXT)
        self["gname%d" % i].setText(str(guide.get("display_name") or cid or ""))
        self["gtag%d" % i].setText(tag)
        self["gnow%d" % i].setText(now + (T(", the same programme") if same else ""))
        self["gwhere%d" % i].setText("   ".join(x for x in (str(guide.get("_suggestion_source_label") or self.engine.source_label(sid)),
                                                            days(guide), "ID: %s" % cid) if x))
        cinema.color(self, "gname%d" % i, text_, back)
        cinema.color(self, "gtag%d" % i, (DARK if active else TINTS)[state], back)
        cinema.color(self, "gnow%d" % i, text_, back)
        cinema.color(self, "gwhere%d" % i, soft, back)

    # ---- keys --------------------------------------------------------
    def _step(self, step):
        if self._side == CHOICES:
            if self._lines:
                self._note = ""
                self._pick = (self._pick + step) % len(self._lines)
                self._paint()
                self._paint_guides()
        elif self._rows and self._group != "all":
            self._index = (self._index + step) % len(self._rows)
            self._changed()

    def _page(self, step):
        if self._rows and self._group != "all":
            self._side = CHANNELS
            self._index = max(0, min(self._index + step * ROWS, len(self._rows) - 1))
            self._changed()

    def _letter(self, number):
        if self._rows and self._group != "all":
            self._side = CHANNELS
            self._index = jump(self._rows, self._index, number)
            self._changed()

    def _turn(self, side):
        if side == self._side or self._marking or (side == CHOICES and not self._lines) or (side == CHANNELS and self._group == "all"):
            return
        self._side = side
        self._paint()
        self._paint_guides()

    def red(self):
        self.back() if self._marking or self._group else self.close()

    def green(self):
        self._search_picked() if self._marking else self.use_best()

    def yellow(self):
        if self._marking:
            self._mark_all()
        elif self._group != "all":
            self.remove()

    def back(self):
        if self._marking or self._group == "all" or (self._group and self._side == CHANNELS):
            self._leave_group()
        elif self._side == CHOICES:
            self._turn(CHANNELS)
        else:
            self.close()

    def ok(self):
        if self._marking:
            self._mark()
            return
        if self._group == "all" and not self._lines and not self._waiting:
            self._ask_name(self._typed)
            return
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
        self._saved([channel], "")

    def _use(self, guide):
        if self._group == "all":
            words = T("Use this guide for %d channels?") % len(self._rows) + "\n\n" + str(guide.get("display_name") or guide.get("channel_id"))
            self.session.openWithCallback(lambda yes: self._take(guide) if yes else None, MessageBox, words, MessageBox.TYPE_YESNO, default=True)
        else:
            self._take(guide)

    def _take(self, guide):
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
        if source["id"] not in self.new_sources:
            self.new_sources.append(source["id"])
        self._save(dict(guide, source_id=source["id"]), T("Saved. Its programmes come a few minutes after you leave My channels."))

    def _save(self, guide, note=""):
        """Save for the channel, or for all the selected ones (worker thread)."""
        engine, channels = self.engine, list(self._rows) if self._group == "all" else [self._channel()]
        note = note or T("Saved: %s") % (guide.get("display_name") or guide.get("channel_id"))

        def save():
            try:
                return channels, engine.assign_many(channels, guide), note, None
            except Exception as exc:
                log.exception("The guide could not be saved")
                return channels, None, note, exc
        if len(channels) == 1:
            self._stored(*save())
        else:
            self._say(T("Saving…"))
            self.worker.submit("save", save, 0)

    def _stored(self, channels, info, note, problem):
        if problem:
            self.session.open(MessageBox, T("The guide could not be saved.") + "\n\n%s" % problem, MessageBox.TYPE_ERROR)
        elif info:
            self._last = ([dict(c) for c in channels], [dict(c["_owner"]) if c["_owner"] else None for c in channels], info.get("_history"))
            self._saved(channels, note)

    def _saved(self, channels, words):
        """Show the new guide of these channels; the list keeps its place."""
        fresh = dict((c.get("ref"), row_of(self.engine, c)) for c in channels)
        for rows in (self._all, self._rows):
            rows[:] = [fresh.get(row.get("ref"), row) for row in rows]
        if words and self._group == "all":
            self._leave_group(words)
            return
        self._side = CHANNELS
        if words and self._group == "each":
            if self._index + 1 < len(self._rows):
                self._index, self._go_right = self._index + 1, True
            else:
                words = T("Finished: it was the last selected channel.")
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
        self._last = ([dict(channel)], [dict(channel["_owner"])], None)
        self._saved([channel], "")

    def undo(self):
        """Give the channels back the guide they had before the last change."""
        (channels, befores, history), self._last = self._last, None
        try:
            for channel, before in [] if self.engine.take_back(channels, befores, history) else zip(channels, befores):
                if before:
                    self.engine.assign(channel, before)
                else:
                    self.engine.unmap(channel)
                    self.engine.unblock(channel)
        except Exception as exc:
            log.exception("The change could not be undone")
            self.session.open(MessageBox, T("The change could not be undone.") + "\n\n%s" % exc, MessageBox.TYPE_ERROR)
            return
        self._saved(channels, "")

    # ---- options -----------------------------------------------------
    def open_options(self):
        if self._group == "all":
            self._ask_name(self._typed)
        if self._marking or self._group == "all":
            return
        rows = [(T("Show all channels"), "all", "")] if self._only or self._search else []
        right, check, none = tally(self._all) if self._all else (0, 0, 0)
        without = sum(1 for r in self._all if r["_state"] in WITHOUT)
        if without:
            rows.insert(0, (T("Find the missing guides"), "find", num(without)))
        rows += [(T("Only channels to check"), "check", num(check)), (T("Only channels without a guide"), "missing", num(none)),
                 (T("Only channels with a guide on the internet"), "web", T("Among those without a guide")),
                 (T("Select several channels"), "mark", T("To search their guides together")),
                 (T("Search with another name"), "type", str((self._channel() or {}).get("name") or "")[:40]),
                 (T("Search a channel"), "search", T("In the list you opened")),
                 (T("Order from A to Z") if self._problems_first else T("Problems first"), "order", "")]
        waiting = len(auto_fix.questions())
        if waiting:
            rows.append((T("Channels to choose"), "choose", num(waiting)))
        if self._last:
            rows.append((T("Undo the last change"), "undo", str(self._last[0][0].get("name"))[:40] if len(self._last[0]) == 1 else T("%d channels") % len(self._last[0])))
        self.session.openWithCallback(self._option, cinema.MenuScreen, title=T("Options"), list=rows)

    def _option(self, answer):
        key = answer[1] if answer else None
        if key == "find":
            self._find_missing()
        elif key == "search":
            from Screens.VirtualKeyBoard import VirtualKeyBoard
            self.session.openWithCallback(self._searched, VirtualKeyBoard, title=T("Search a channel"), text=self._search)
        elif key == "choose":
            from .choose_list import ChooseListScreen
            self.session.openWithCallback(self._chosen, ChooseListScreen)
        elif key == "undo":
            self.undo()
        elif key == "web":
            self._group = ""
            self._show_web()
        elif key == "mark":
            self._start_marking()
        elif key == "type" and self._channel():
            from Screens.VirtualKeyBoard import VirtualKeyBoard
            self.session.openWithCallback(self._searched_web, VirtualKeyBoard, title=T("Search with another name"),
                                          text=str(self._channel().get("name") or ""))
        elif key == "order":
            self._problems_first = not self._problems_first
            self._sort()
        elif key:
            self._group = ""
            self._only, self._search = "" if key == "all" else key, ""
            self._sort(self._channel())

    def _searched(self, text):
        if text is not None:
            self._only, self._search = "", str(text).strip().casefold()
            self._sort()

    def _searched_web(self, text):
        if text and str(text).strip():
            self._type(text)

    def _chosen(self, *_args):
        """Answers given in Channels to choose are in the store, not here yet."""
        engine, group = self.engine, self.group

        def again():
            engine.load()
            engine.refine_owners()
            return rows_of(engine, group)
        self.worker.submit("channels", again, 1)


SatelliteChannelsScreen.skin = adapt_skin(SatelliteChannelsScreen.skin)
