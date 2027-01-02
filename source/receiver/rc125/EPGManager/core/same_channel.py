# -*- coding: utf-8 -*-
"""rc105: does this guide have the name of this channel?

The matching engine asks the user as soon as a list looks unusual ("MBC 1 4K",
"MYHD MBC MAX"), although the name is the same. It also offers "MBC Masr 2" for
a list of series called "... 2". compare() settles both by the name alone:
"same" needs no question, "other" is never offered, "ask" is for the user.
"""
from __future__ import print_function

import re
import unicodedata

# Words about the picture, the list or the word "channel" itself.
_NOISE = set("tv television channel hd fhd uhd qhd sd lq hq hevc h265 h264 x265 raw 4k 8k f local exclus exclusive "
             "maroc moroc".split())
# Country and package names that lists put in front of the channel.
_FRONT = set("ar ara ma dz tn ly eg sa ksa qa ae uae lb jo iq kw bh om ye sy myhd my gobx jawy osn general f tnt".split())
# There the same name is often another channel (Al Jazeera is in English).
_ABROAD = set("uk us es ti nz id mt sw zw car lat fr de it nl pt pl tr ca au in dstv".split())
_WORDS = {"english": "en", "eng": "en", "sports": "sport", "one": "1", "two": "2", "three": "3", "four": "4",
          "maser": "masr", "national": "nat", "ad": "abudhabi", "resalah": "resala",
          "arriyadia": "arryadia"}
_ARABIC = re.compile(u"[\u0621-\u064a]")
_SHIFT = re.compile(r"[+\-]\s*\d{1,2}\s*h?\b(?!\s*[a-z])|\btimeshift\b")


def _tokens(name):
    text = unicodedata.normalize("NFKD", str(name or "").casefold())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"\b((?:u|f|q)?hd|sd|4k)\+", r"\1 ", text)          # "FHD+" is a quality
    text = re.sub(r"\b(4k|sd|uhd)\d\b", " ", text)                       # "4K2": the second copy
    text = re.sub(r"\babu\s+dhabi\b", "abudhabi", text).replace("+", " plus ")
    text = re.sub(r"\bhd(\d)\b", r"\1", text)                            # "Arryadia HD1" is a channel
    out = []
    for word in re.findall(r"4k|8k|h26[45]|x265|\d+|[^\W\d_]+", text):
        word = _WORDS.get(word, word)
        if word not in _NOISE:
            out.append(word)
    return out


def _core(tokens):
    """(letters, numbers): spaces and the place of the number do not count."""
    letters = "".join(t for t in tokens if not t.isdigit())
    # "beINSPORTS1EN" is one word in the guide.
    return letters.replace("sports", "sport"), sorted(int(t) for t in tokens if t.isdigit())


def compare(name, guide):
    """"same", "ask" or "other"."""
    if not name or not guide:
        return "ask"
    if " / " in str(guide):  # one guide for two names
        found = [compare(name, part) for part in str(guide).split(" / ")]
        return min(found, key=("same", "ask", "other").index)
    if _SHIFT.search(str(name).casefold()) and not _SHIFT.search(str(guide).casefold()):
        return "other"  # the same programmes, hours later
    mine, theirs = _tokens(name), _tokens(guide)
    want = _core(theirs)
    if bool(_ARABIC.search(str(name))) != bool(_ARABIC.search(str(guide))):
        # Two alphabets: only the numbers and the "+" can be compared.
        return "other" if want[1] or _core(mine)[1] or ("plus" in mine) != ("plus" in theirs) else "ask"
    rest, abroad = list(mine), False
    while True:
        if want[0] and _core(rest) == want:
            return "ask" if abroad and "en" not in rest else "same"
        if len(rest) < 2 or (rest[0] not in _FRONT and rest[0] not in _ABROAD):
            break
        abroad = abroad or rest[0] in _ABROAD
        rest = rest[1:]
    letters, numbers = _core(rest)
    if not letters or not want[0] or (numbers or [1]) != (want[1] or [1]):
        return "other"  # "MBC Masr 1" can be "MBC Masr", never "MBC Masr 2"
    if ("plus" in rest) != ("plus" in theirs):
        return "other"  # "MBC Drama+" is not "MBC Drama"
    if ("en" in rest) != (want[0].endswith("en")):
        return "other"  # the English channel has its own guide
    if letters in want[0] or want[0] in letters:
        return "ask"
    from difflib import SequenceMatcher
    return "ask" if SequenceMatcher(None, letters, want[0]).ratio() >= 0.75 else "other"


# Notes and spellings that do not make another channel. "Live" alone does:
# "Al Jazeera Live" is Mubasher.
_NOTE = re.compile(r"\(\s*(?:live\s+)?events?\s+only\s*\)|\bin\b", re.I)
_SPELL = {"athaqafia": "attaqafia", "thaqafia": "attaqafia", "arrabia": "arrabiaa", "osntv": "osn", "arabia": "arabic"}


def likely(name, guide):
    """True when the name leaves almost no doubt, so that the user can accept
    many of these at once. compare() decides alone only when it is certain."""
    if compare(name, guide) == "same":
        return True
    mine = [_SPELL.get(w, w) for w in _tokens(_NOTE.sub(" ", str(name or ""))) if w != "tnt"]
    parts = [[_SPELL.get(w, w) for w in _tokens(part)] for part in str(guide or "").split(" / ")]
    if len(parts) > 1:  # one guide for two names, in any order
        parts.append([w for part in parts for w in part])
    while mine:
        letters, numbers = "".join(sorted(w for w in mine if not w.isdigit())), [int(w) for w in mine if w.isdigit()]
        for part in parts:
            other = "".join(sorted(w for w in part if not w.isdigit()))
            if letters and (letters == other or (other == "aljazeera" and letters == "".join(sorted(["al", "jazeera", "arabic"])))) and \
                    (sorted(numbers) or [1]) == (sorted(int(w) for w in part if w.isdigit()) or [1]):
                return True
        if mine[0] not in _FRONT and (mine[0] not in _ABROAD or "arabic" not in mine):
            return False
        mine = mine[1:]
    return False


def key(name):
    """The same text for "MBC 1 HD", "MBC 1 4K" and "MBC1"."""
    letters, numbers = _core(_tokens(name))
    return "%s %s" % (letters, " ".join(str(n) for n in numbers)) if letters or numbers else str(name or "").casefold().strip()
