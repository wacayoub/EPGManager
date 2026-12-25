# -*- coding: utf-8 -*-
"""rc109: is the guide of a channel the right one?

Two proofs: the name of the guide, and what the guides show now. The title on
the channel itself proves little, because it often comes from the same guide;
another source with the same programme at the same time is a real proof.
"""
from __future__ import print_function

import json
import os
import re

from . import guide_now, id_quality, same_channel
from .i18n import T
from .logger import get_logger

log = get_logger(__name__)
CONFIRMED_PATH = "/etc/enigma2/epgmanager_confirmed.json"
OK, CHECK, EMPTY, NONE, OFF = "ok", "check", "empty", "none", "off"
# These owners were found with the plugin's own table of names.
_KNOWN = ("canonical-alias", "exact-normalized")
_ARAB_ID = re.compile(r"\.(?:qa|ae|sa|eg|ma|dz|tn|ly|kw|bh|om|jo|lb|iq|sy|ye|ps|sd)(?:@|$)", re.I)
_OTHER_ALPHABET = re.compile(u"[\u0370-\u052f]")          # Greek and Cyrillic
_BEIN_4K = re.compile(r"\bbein\s*sports?\s*(?:4k|uhd)\b", re.I)
_CONFIRMED = {"stamp": None, "rows": set()}


def words_of_id(channel_id):
    """"AlHadath.sa@SD" -> "AlHadath"; "" for an ID made of numbers."""
    parts = [p for p in re.split(r"[@.]", str(channel_id or "")) if p]
    stem = parts[1] if len(parts) > 1 and parts[0].lower() == "beinmena" else parts[0] if parts else ""
    if not re.search(r"[a-z]{3}", stem, re.I) or stem.lower() in ("stctv", "starzplay", "osn", "elcinema"):
        return ""
    stem = re.sub(r"(?<=[a-z]{4})(one|two|three|four|five|six)$", r" \1", stem, flags=re.I)
    return re.sub(r"(?<=[a-z])(?:television|tv|hd)(?=\d*$)", " ", stem, flags=re.I)


def _bones(name):
    """The consonants: "Hadramout" and "hadhramaut" are written alike."""
    tokens = [t for t in same_channel._tokens(name) if t not in ("al", "el")]
    letters = re.sub(r"^(?:al|el)(?=[a-z]{4})", "", "".join(t for t in tokens if not t.isdigit()))
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiouyhw]", "", letters)), [t for t in tokens if t.isdigit()]


# One word, written in several ways by the lists and by the guides.
_ONE_WORD = {"ksa": "saudi", "saudia": "saudi", "saudiya": "saudi", "egy": "egypt", "masr": "egypt", "misr": "egypt",
             "national": "nat", "watania": "nat", "wataniya": "nat", "culture": "culture", "thakafeyah": "culture", "thaqafiya": "culture",
             "mubashir": "live", "mubasher": "live", "junior": "jr", "nationalgeographic": "natgeo",
             "nationalgeographicabudhabi": "abudhabinatgeo"}
_EMPTY_WORDS = ("al", "el", "ch", "for", "general", "tunisia", "tunisie")


def _plain(name):
    """The name with one spelling: "Tunisia Nat1" and "ElWatania1" are alike."""
    letters, numbers = "", []
    for token in same_channel._tokens(name):
        if token.isdigit():
            numbers.append(token)
        elif token not in _EMPTY_WORDS:
            short = re.sub(r"^(?:al|el)(?=[a-z]{4})", "", token)
            letters += _ONE_WORD.get(token) or _ONE_WORD.get(short) or short
    if not letters and numbers and re.search("tunisi", str(name), re.I):
        letters = "nat"                                    # "Tunisia 1" is El Watania 1
    return letters.replace("sports", "sport"), numbers


def same_name(name, guide_name, channel_id=""):
    """True, None (perhaps) or False."""
    # rc121: beIN SPORTS 4K is a channel of its own, not the 4K picture of beIN SPORTS.
    if _BEIN_4K.search(str(name or "")) and not re.search("4k", "%s %s" % (guide_name, channel_id), re.I):
        return False
    guides = [g for g in (guide_name if guide_name != channel_id else "", words_of_id(channel_id)) if g]
    if not guides:
        return None
    found = [same_channel.compare(name, g) for g in guides]
    if "same" in found or any(same_channel.likely(name, g) for g in guides):
        return True
    plain = _plain(name)
    if plain[0] and any(plain == _plain(g) for g in guides):
        return True
    mine = _bones(name)
    if len(mine[0]) >= 3 and any(mine == _bones(g) for g in guides):
        return True
    return None if "ask" in found else False


def impossible(name, guide_name, channel_id):
    """An automatic link that cannot be right: only a number in common
    ("TV 2" and Qatar TV 2, "Test 1" and One TV), or a Russian name on the guide of an Arab channel."""
    name = str(name or "")
    if not name:
        return False
    if _OTHER_ALPHABET.search(name) and _ARAB_ID.search(str(channel_id or "")):
        return True
    mine = same_channel._tokens(name)
    while len(mine) > 1 and (mine[0] in same_channel._FRONT or mine[0] in same_channel._ABROAD):
        mine = mine[1:]
    guides = [t for t in (same_channel._tokens(g) for g in (guide_name, words_of_id(channel_id)) if g) if t]
    if not mine or not guides:
        return False
    letters = lambda tokens: any(not t.isdigit() for t in tokens)
    return all(letters(g) != letters(mine) for g in guides)


# ---- the user said "this guide is right" ---------------------------------
def _key(name, owner):
    return "%s|%s|%s" % (same_channel.key(name), str(owner.get("source_id") or "").lower(), str(owner.get("channel_id") or "").lower())


def confirmed(path=None):
    path = path or CONFIRMED_PATH
    try:
        stamp = (path, os.stat(path).st_mtime_ns)
    except OSError:
        return set()
    if _CONFIRMED["stamp"] != stamp:
        try:
            with open(path, encoding="utf-8") as fh:
                _CONFIRMED["rows"] = set(json.load(fh))
        except Exception:
            log.exception("The confirmed guides could not be read")
            _CONFIRMED["rows"] = set()
        _CONFIRMED["stamp"] = stamp
    return _CONFIRMED["rows"]


def confirm(name, owner, path=None):
    path = path or CONFIRMED_PATH
    rows = sorted(confirmed(path) | {_key(name, owner)})
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False)
    os.replace(path + ".tmp", path)
    _CONFIRMED["stamp"] = None


# ---- the answers -----------------------------------------------------------
def state(name, owner, strength=None):
    """The dot in the list, from the name alone: ok, check, empty or none."""
    if not owner:
        return NONE
    if strength and strength[2] and int(strength[0]) == id_quality.EMPTY:
        return EMPTY
    if _key(name, owner) in confirmed():
        return OK
    same = same_name(name, owner.get("display_name"), owner.get("channel_id"))
    if same is None and str(owner.get("mode") or "").lower() in _KNOWN + ("manual",):
        same = True
    return OK if same else CHECK


def is_wrong(name, owner):
    """The guide belongs to another channel. Never what the user chose or
    confirmed himself, and nothing is said when the names prove nothing."""
    if not owner or str(owner.get("mode") or "").lower() == "manual" or _key(name, owner) in confirmed():
        return False
    shown, cid = owner.get("display_name"), owner.get("channel_id")
    return impossible(name, shown, cid) or same_name(name, shown, cid) is False


def _arabic(text):
    return bool(re.search(u"[\u0621-\u064a]", str(text or "")))


def verdict(name, owner, quick, on_air, rows, now=None):
    """(state, sentence) with the programmes too. ``quick``: state() of the
    channel; ``rows``: the guides of the other sources for the same channel."""
    if quick == NONE or not owner:
        return NONE, T("This channel has no guide. Choose one.")
    if quick == OFF:
        return OFF, T("You removed its guide. Choose one to use it again.")
    if quick == EMPTY:
        return EMPTY, T("This guide is empty now. Choose another one.")
    if _key(name, owner) in confirmed():
        return OK, T("You confirmed this guide.")
    sid, cid = owner.get("source_id"), owner.get("channel_id")
    _words, title = guide_now.words(sid, cid, now)
    for row in rows or []:
        if title and str(row.get("source_id")) != str(sid) and guide_now.same_title(title, guide_now.words(row.get("source_id"), row.get("channel_id"), now)[1]) \
                and (str(row.get("_precision_grade") or "").upper() in ("SAFE", "PROVEN", "EXACT") or
                     same_name(name, row.get("display_name"), row.get("channel_id"))):
            return OK, T("Correct: %s shows the same programme now.") % (row.get("_suggestion_source_label") or row.get("source_name") or row.get("source_id"))
    if quick == CHECK:
        return CHECK, T("To check: the guide has another name.")
    near = [p[2] for p in (guide_now.programmes(sid, cid, now) or [])[:2]]
    if on_air and title and _arabic(on_air) == _arabic(title) and not any(guide_now.same_title(on_air, t) for t in near):
        return CHECK, T("To check: the channel shows another programme.")
    if on_air and guide_now.same_title(on_air, title):
        return OK, T("Correct: the name and the programme match.")
    return OK, T("Correct: the name matches.")
