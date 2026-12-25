# -*- coding: utf-8 -*-
"""rc103: which country an IPTV list belongs to, and is it the same channel?

A worldwide name (Discovery, Eurosport, Disney) has other programmes in every
country, so a guide of France only goes to a list of France, and only when the
channel has the same name. No Enigma2 import: everything here is unit-tested.
"""
from __future__ import print_function

import re
import unicodedata

COUNTRIES = {
    "FR": ("France", "fr france francais francaise francaises"),
    "GB": ("United Kingdom", "uk gb u.k royaume-uni anglaises england english british"),
    "DE": ("Germany", "de germany german deutschland deutsch allemagne allemandes"),
    "ES": ("Spain", "es spain spanish espana espagne espagnoles"),
    "IT": ("Italy", "it italy italian italia italiana italie italiennes"),
    "PT": ("Portugal", "pt portugal portuguese portugaises"),
    "PL": ("Poland", "pl poland polish polska pologne polonaises"),
    "NL": ("Netherlands", "nl netherlands dutch pays-bas holland nederland"),
    "BE": ("Belgium", "be belgium belgique belges"), "CH": ("Switzerland", "ch switzerland suisse schweiz"),
    "AT": ("Austria", "at austria autriche osterreich"), "GR": ("Greece", "gr greece greek grece grecques"),
    "RO": ("Romania", "ro romania romanian roumanie roumaines"), "BG": ("Bulgaria", "bg bulgaria bulgarie"),
    "HR": ("Croatia", "hr croatia croatie croates hrvatska hrvati"), "RS": ("Serbia", "rs serbia serbie srbija"),
    "SI": ("Slovenia", "si slovenia slovenie"), "SK": ("Slovakia", "sk slovakia slovaquie"),
    "CZ": ("Czech Republic", "cz czech tchequie cesko"), "HU": ("Hungary", "hu hungary hongrie"),
    "SE": ("Sweden", "se sw sweden swedish suede sverige"), "DK": ("Denmark", "dk denmark danemark danmark"),
    "NO": ("Norway", "no norway norvege norge"), "FI": ("Finland", "fi finland finlande suomi"),
    "IE": ("Ireland", "ie ireland irlande"), "TR": ("Turkey", "tr turkey turkish turquie turques turkiye"),
    "AU": ("Australia", "au australia australie"), "CA": ("Canada", "ca canada"),
    "BR": ("Brazil", "br brazil brasil bresil"), "IN": ("India", "in india inde"),
}
_WORDS = dict((word, code) for code, (_name, words) in COUNTRIES.items() for word in words.split())


def fold(text):
    """Lower case, no accents."""
    text = unicodedata.normalize("NFKD", str(text or "").casefold())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def code_of(country):
    code = str(country or "").upper()
    return "GB" if code == "UK" else code


def name_of(country):
    return (COUNTRIES.get(code_of(country)) or (str(country or ""),))[0]


def list_country(label):
    """'FR | FRANCE HEVC' -> 'FR', 'pTV ITALY' -> 'IT', unsure -> ''."""
    text = fold(label)
    if "arab" in text or re.match(r"\s*(?:ar|ma|eg|dz|tn)\b", text):
        return ""
    prefix = re.match(r"\s*([a-z]{2})\s*(?:[|:\-]|\s)", text)
    if prefix:
        return _WORDS.get(prefix.group(1), "")
    found = set(_WORDS[w] for w in re.findall(r"u\.k|[a-z][a-z\-]{3,}", text) if w in _WORDS)
    return found.pop() if len(found) == 1 else ""


_NOISE = set("hd hdr fhd sd uhd 4k 8k hevc h265 h264 raw vip tv television channel chaine canal the la le int hdtv full h s "
             "italian dutch greek romanian polish german french spanish inter".split())
_NUMBERS = {"uno": "1", "un": "1", "one": "1", "due": "2", "dos": "2", "two": "2", "zwei": "2", "ii": "2", "tre": "3",
            "jr": "junior", "three": "3", "drei": "3", "iii": "3", "quattro": "4", "four": "4", "cinque": "5", "five": "5"}


def name_key(name, country=""):
    text = fold(name).replace("&", " and ")
    text = re.sub(r"^\s*\d{2,4}\s+-\s+", "", text)            # "412 - Sky Sports+"
    text = re.sub(r"(?:\s+-\s+\d{2,4})+\s*$", "", text)       # "Sky Crime - 414 - 128"
    text = re.sub(r"\((?:s|a|sr|fr|live only|event only)\)|24/24", " ", text)
    text = re.sub(r"\bnat\.? ?geo\b", "nationalgeographic", text).replace("national geographic", "nationalgeographic")
    text = text.replace("+", " plus ")
    drop = set((COUNTRIES.get(country) or ("", ""))[1].split())
    words = [w for w in re.findall(r"[^\W_]+", text) if w not in _NOISE and w not in drop]
    words = [_NUMBERS.get(w, w) for w in words]
    key = "".join(w.lstrip("0") or w if w.isdigit() else w for w in words)
    for noise in ("hd", "tv"):
        if key.endswith(noise) and len(key) > len(noise) + 2:
            key = key[:-len(noise)]
    return key


def same_name(channel, guide, country=""):
    """True when both names are the same channel, whatever the quality."""
    a, b = name_key(channel, country), name_key(guide, country)
    return bool(a) and a == b
