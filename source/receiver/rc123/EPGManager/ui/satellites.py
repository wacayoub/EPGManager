# -*- coding: utf-8 -*-
"""rc109: My channels, first page: one card for each satellite, with its logo,
its channels and how many have the right guide. BLUE opens the lists (IPTV)."""
from __future__ import print_function

import time

from enigma import eTimer
from Screens.Screen import Screen
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap

from . import cinema, theme
from .compat import adapt_skin
from ..core import guide_check, guide_now, home_results, satellite_names, web_search
from ..core.background import Worker
from ..core.i18n import T, num
from ..core.logger import get_logger
from ..core.simple_mapping_engine import MappingEngine

log = get_logger(__name__)
COLS, LINES, LEFT, TOP, DX, DY = 4, 3, 90, 176, 441, 264
CARDS = COLS * LINES
# The three numbers of a card: its sign, its text, the picture and the colour.
COUNTS = (("ok", "right", "sign_ok", theme.GUIDE_GOOD), ("warn", "check", "sign_check", theme.GUIDE_CHECK), ("bad", "none", "sign_none", theme.GUIDE_NONE))


def spot(i):
    return LEFT + i % COLS * DX, TOP + i // COLS * DY


def rows_of(engine, group):
    """The channels of a group with their guide and the state of it."""
    rows = []
    for service in engine.services(group):
        rows.append(row_of(engine, service))
    return rows


def row_of(engine, service):
    row, owner = dict(service), engine.owner(service)
    row["_owner"] = owner
    row["_state"] = guide_check.OFF if not owner and engine.is_blocked(service.get("ref")) else guide_check.state(
        service.get("name"), owner, engine._guide_strength(owner.get("source_id"), owner.get("channel_id")) if owner else None)
    return row


def tally(rows):
    """(with the right guide, to check, without a guide)."""
    states = [r["_state"] for r in rows]
    right, check = states.count(guide_check.OK), states.count(guide_check.CHECK) + states.count(guide_check.EMPTY)
    return right, check, len(states) - right - check


def measure(engine, sats=None, internet=False):
    """Count every satellite channel once and keep it for the home screen.
    ``internet``: also search the list of the internet, which takes a minute."""
    rows = {}
    for group in sats if sats is not None else [g for g in engine.groups if g.get("kind") == "sat"]:
        for row in rows_of(engine, group):
            rows[row.get("ref")] = row
    right, check, without = tally(rows.values())
    result = {"right": right, "check": check, "without": without}
    if internet and web_search.ready():
        result["internet"] = 0
        for i, row in enumerate(rows.values()):
            if row["_state"] in (guide_check.NONE, guide_check.OFF, guide_check.EMPTY) and web_search.find(row.get("name")):
                result["internet"] += 1
            if not i % 10:
                time.sleep(0.004)       # the remote goes first
    else:
        before = home_results.load()
        if "internet" in before:
            result["internet"] = min(before["internet"], without + check)
    return home_results.save(result)


def in_order(groups, tallies):
    """The satellites with the most guides first, the others from west to east."""
    return sorted(groups, key=lambda g: (-sum((tallies.get(g["key"]) or (0, 0))[:2]), g["orbital"]))


class GuideLoader(object):
    """Loads the guides found on the internet, one by one, after the pages
    are closed. What it cannot load now comes with the daily update."""
    def __init__(self):
        self._ids, self._manager, self._timer = [], None, None

    def load(self, manager, ids):
        self._ids += [x for x in ids if x not in self._ids]
        self._manager = manager or self._manager
        if self._ids and self._manager:
            if self._timer is None:
                self._timer = eTimer()
                (self._timer.callback if hasattr(self._timer, "callback") else self._timer.timeout.get()).append(self._next)
            self._timer.start(3000, False)

    def _next(self):
        if not self._ids:
            self._timer.stop()
        elif self._manager.run_catalogue_import_async(self._ids[0], on_complete=lambda _result: None):
            self._ids.pop(0)


loader = GuideLoader()


class SatellitesScreen(Screen):
    skin = ('<screen name="EPGManagerSatellites" position="0,0" size="1920,1080" title="My channels" backgroundColor="%s" flags="wfNoBorder">\n' % theme.BG + cinema.BAND +
            cinema.text("title", 90, 50, 590, 84, 58, bold=True) +
            cinema.text("page", 1370, 50, 460, 84, 26, theme.MUTED_TEXT, align="right") +
            cinema.text("message", 90, 440, 1740, 120, 34, theme.MUTED_TEXT, align="center", z=5) +
            "".join(cinema.picture("card%d" % i, x, y, 417, 244, 1) + cinema.picture("logo%d" % i, x + 20, y + 18, 176, 106, 3) +
                    cinema.text("name%d" % i, x + 208, y + 22, 200, 50, 28, bold=True) +
                    cinema.text("where%d" % i, x + 208, y + 72, 200, 40, 24, theme.MUTED_TEXT) +
                    cinema.text("total%d" % i, x + 24, y + 126, 370, 38, 25) +
                    cinema.state_bar_skin("bar%d" % i, x + 24, y + 172, 369, 10) +
                    "".join(cinema.picture("%s%d" % (sign, i), x + 24 + n * 126, y + 198, 28, 28, 3) +
                            cinema.text("%s%d" % (name, i), x + 60 + n * 126, y + 191, 88, 42, 24, tint, bold=True)
                            for n, (sign, name, _art, tint) in enumerate(COUNTS))
                    for i, (x, y) in enumerate(map(spot, range(CARDS)))) +
            "".join(cinema.picture("key_sign%d" % n, 700 + n * 220, 78, 28, 28, 3) + cinema.text("key_word%d" % n, 738 + n * 220, 71, 178, 42, 24, tint)
                    for n, (_sign, _name, _art, tint) in enumerate(COUNTS)) +
            cinema.picture("focus", LEFT, TOP, 417, 244, 2) +
            "".join(theme.key_bar_skin("key_" + key, x, 1002, w, 50, tint, 25).replace(theme.FOOTER_PANEL, theme.BG)
                    for key, x, w, tint in (("red", 90, 200, theme.BTN_RED), ("green", 300, 340, theme.BTN_GREEN), ("yellow", 650, 190, theme.BTN_YELLOW), ("blue", 850, 260, theme.BTN_BLUE))) +
            cinema.text("hint", 1120, 1002, 710, 50, 24, theme.DIM_TEXT, align="right") + "</screen>")

    def __init__(self, session, config=None, manager=None):
        Screen.__init__(self, session)
        self.skinName = ["EPGManagerSatellites"]
        self.engine, self.worker = MappingEngine(config), Worker()
        self.manager, self._new_sources = manager, []
        self._sats, self._tallies, self._index, self._ready_to_use = [], {}, 0, False
        self._art = {}
        self["title"] = Label(T("My channels"))
        self["message"] = Label(T("Loading channels…"))
        for name in ("page", "hint"):
            self[name] = Label("")
        self["focus"] = Pixmap()
        for i in range(CARDS):
            for name in ("card", "logo", "ok", "warn", "bad"):
                self["%s%d" % (name, i)] = Pixmap()
            for name in ("name", "where", "total", "right", "check", "none"):
                self["%s%d" % (name, i)] = Label("")
            for part in ("all", "good", "check"):
                self["bar%d_%s" % (i, part)] = Label("")
        for n, words in enumerate((T("Correct"), T("To check"), T("No guide"))):
            self["key_sign%d" % n], self["key_word%d" % n] = Pixmap(), Label(words)
        self._filling = cinema.Motion(self, self._paint_bars)
        for key, words in (("red", T("Back")), ("green", T("Find the missing guides")), ("yellow", T("Doctor")), ("blue", T("My lists (IPTV)"))):
            self["key_%s_bar" % key] = Label("")
            self["key_" + key] = Label(words)
        self["actions"] = ActionMap(["OkCancelActions", "ColorActions", "DirectionActions"], {
            "cancel": self.close, "red": self.close, "ok": self.open_one, "green": self.find_missing, "yellow": self.open_doctor, "blue": self.open_lists,
            "up": lambda: self._step(-COLS), "down": lambda: self._step(COLS),
            "left": lambda: self._step(-1), "right": lambda: self._step(1)}, -1)
        try:
            self["pages"] = ActionMap(["ChannelSelectBaseActions"], {
                "nextBouquet": lambda: self._step(-CARDS), "prevBouquet": lambda: self._step(CARDS)}, -1)
        except Exception:
            pass
        self._timer = eTimer()
        cb = self._timer.callback if hasattr(self._timer, "callback") else self._timer.timeout.get()
        cb.append(self._tick)
        self.onLayoutFinish.append(self._begin)
        self.onClose.append(self._stop)

    # ---- data --------------------------------------------------------
    def _begin(self):
        cinema.load(self, "focus", "sat_on")
        for n, (_sign, _name, art, _tint) in enumerate(COUNTS):
            cinema.load(self, "key_sign%d" % n, art, self._art)
        for i in range(CARDS):
            cinema.load(self, "card%d" % i, "sat", self._art)
            for sign, _name, art, _tint in COUNTS:
                cinema.load(self, "%s%d" % (sign, i), art, self._art)
        self._paint()
        self.worker.submit("load", self._load, 0)
        self._timer.start(80, False)

    def _load(self):
        """Worker thread."""
        self.engine.load()
        sats = [dict(g, orbital=self._orbital(g)) for g in self.engine.groups if g.get("kind") == "sat"]
        tallies = self._count(self.engine, sats)
        return in_order(sats, tallies), tallies

    def _orbital(self, group):
        try:
            return float((self.engine.services(group) or [{}])[0].get("orbital"))
        except (TypeError, ValueError):
            return 999.0

    @staticmethod
    def _count(engine, sats):
        """Also when the page was closed meanwhile: it needs no screen."""
        return dict((g["key"], tally(rows_of(engine, g))) for g in sats)

    def _exact(self):
        """The first numbers come from the saved table; these are exact."""
        self.engine.refine_owners()
        sats = list(self._sats)
        measure(self.engine, sats)
        return self._count(self.engine, sats)

    def _tick(self):
        done = self.worker.take("load", "exact", "count")
        if "load" in done:
            self._sats, self._tallies = done["load"] or ([], {})
            self._ready_to_use = True
            self["message"].setText("" if self._sats else T("No satellite on this receiver. The blue key opens your lists."))
            self.worker.submit("exact", self._exact, 4)
        for name in ("exact", "count"):
            if done.get(name):
                self._tallies.update(done[name])
        if done:
            self._paint()
            if "load" in done:
                self._filling.start(0.7)

    def _stop(self):
        self._timer.stop()
        self.worker.close()
        guide_now.forget()
        web_search.forget()
        loader.load(self.manager, self._new_sources)

    # ---- painting ----------------------------------------------------
    def _paint(self):
        total = len(self._sats)
        first = self._index // CARDS * CARDS
        for i in range(CARDS):
            shown = first + i < total
            for name in ("card", "logo", "name", "where", "total", "right", "check", "none"):
                (self["%s%d" % (name, i)].show if shown else self["%s%d" % (name, i)].hide)()
            if not shown:
                for sign, _name, _art, _tint in COUNTS:
                    self["%s%d" % (sign, i)].hide()
                continue
            sat = self._sats[first + i]
            counts = self._tallies.get(sat["key"]) or (0, 0, 0)
            path = satellite_names.logo(sat["orbital"])
            if not path or not cinema.load_file(self, "logo%d" % i, path):
                cinema.load(self, "logo%d" % i, "satellite", self._art)
            self["name%d" % i].setText(satellite_names.name(sat["orbital"], sat["label"]))
            self["where%d" % i].setText(satellite_names.position(sat["orbital"]))
            self["total%d" % i].setText(T("%s channels") % num(sat["count"]))
            for (sign, name, _art, _tint), count in zip(COUNTS, counts):
                (self["%s%d" % (sign, i)].show if count else self["%s%d" % (sign, i)].hide)()
                self["%s%d" % (name, i)].setText(num(count) if count else "")
        pages = (total + CARDS - 1) // CARDS
        self["page"].setText(T("Page %d of %d") % (self._index // CARDS + 1, pages) if pages > 1 else "")
        self._paint_focus()

        if not self._filling.busy():
            self._paint_bars(1.0)

    def _paint_bars(self, t):
        first = self._index // CARDS * CARDS
        for i in range(CARDS):
            sat = self._sats[first + i] if first + i < len(self._sats) else None
            counts = self._tallies.get(sat["key"]) if sat else None
            (self["bar%d_all" % i].show if sat else self["bar%d_all" % i].hide)()
            x, y = spot(i)
            cinema.state_bar(self, "bar%d" % i, x + 24, y + 172, 369, 10, counts or (0, 0, 0), t)

    def _paint_focus(self):
        x, y = spot(self._index % CARDS)
        cinema.place(self, "focus", x, y)
        (self["focus"].show if self._sats else self["focus"].hide)()
        self["hint"].setText(T("OK opens its channels, CH+ and CH- change the page") if self._sats else "")

    # ---- keys --------------------------------------------------------
    def _step(self, step):
        total = len(self._sats)
        if not total:
            return
        before = self._index // CARDS
        new = self._index + step
        if abs(step) == 1:
            new %= total
        elif new < 0:
            new = self._index
        elif new >= total:
            # Down from a full line to a shorter last one.
            new = total - 1 if new // COLS == (total - 1) // COLS or step == CARDS else self._index
        self._index = new
        (self._paint if new // CARDS != before else self._paint_focus)()

    def open_one(self):
        if self._sats:
            sat = self._sats[self._index]
            self._open(sat, "%s %s" % (satellite_names.name(sat["orbital"], sat["label"]), satellite_names.position(sat["orbital"])))

    def _open(self, group, title):
        from .satellite_channels import SatelliteChannelsScreen
        page = self.session.openWithCallback(self._back, SatelliteChannelsScreen, self.engine, self.worker, group, title)
        page.new_sources = self._new_sources

    def find_missing(self):
        """Search a guide for every channel of this satellite without one."""
        if self._sats and self._ready_to_use:
            from .missing_guides import MissingGuidesScreen
            sat = self._sats[self._index]
            self.session.openWithCallback(self._back, MissingGuidesScreen, self.engine, self.worker, sat, None, self._new_sources,
                                          "%s %s" % (satellite_names.name(sat["orbital"], sat["label"]), satellite_names.position(sat["orbital"])))

    def open_doctor(self):
        """Every channel of the receiver whose guide is empty, off or wrong."""
        if self._ready_to_use:
            from .missing_guides import DoctorScreen
            self.session.openWithCallback(self._back, DoctorScreen, self.engine, self.worker, self._new_sources)

    def _back(self, *_args):
        sats, engine, count = list(self._sats), self.engine, self._count
        self.worker.submit("count", lambda: count(engine, sats), 4)

    def open_lists(self, parent=None, selection=0):
        """The lists of the receiver; a list with lists inside opens them."""
        if not self._ready_to_use:
            return
        from .cinema import MenuScreen
        lists = [g for g in self.engine.groups if g.get("kind") == "bouquet"]
        inside = set(g.get("parent") for g in lists if g.get("parent"))
        level = [g for g in lists if (g.get("parent") or None) == (parent or {}).get("key")]
        rows = [(g["label"], g, T("Lists inside") if g["key"] in inside else "") for g in level]
        if parent:
            rows.insert(0, (T("All channels of this list"), parent, ""))
        if not rows:
            rows = [(T("No list on this receiver"), None, "")]

        def chosen(answer):
            group = answer[1] if answer else None
            if not group:
                if answer is None and parent:
                    self.open_lists()
                return
            if group["key"] in inside and group is not parent:
                self.open_lists(group)
            else:
                self._open(group, str(group["label"]))
        self.session.openWithCallback(chosen, MenuScreen, title=(parent or {}).get("label") or T("My lists (IPTV)"), list=rows, selection=selection)


SatellitesScreen.skin = adapt_skin(SatellitesScreen.skin)
