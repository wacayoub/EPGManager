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
    "BR": ("Brazil", "br brazil brasil bresil bresiliennes brasileiro"), "IN": ("India", "in india inde indiennes"),
}
# rc125: known in lists; the Guide sources screen keeps its own groups.
MORE = {
    "US": ("USA", "us usa u.s.a etats-unis america american americaines"), "MX": ("Mexico", "mx mexico mexique mexican"),
    "ZA": ("South Africa", "za dstv"), "AL": ("Albania", "al albania albanie albanaises shqiptar"),
    "BA": ("Bosnia", "bosnia bosnie"), "LT": ("Lithuania", "lt lithuania lituanie lithaunia"),
    "LV": ("Latvia", "lv latvia lettonie"), "EE": ("Estonia", "ee estonia estonie"),
    "UA": ("Ukraine", "ua ukraine"), "RU": ("Russia", "ru russia russie russes russian"),
    "MT": ("Malta", "mt malta malte"), "NZ": ("New Zealand", "nz zealand"),
    "ID": ("Indonesia", "id indonesia indonesie"), "VN": ("Vietnam", "vn vietnam"),
    "PH": ("Philippines", "ph philippines"), "MY": ("Malaysia", "malaysia malaisie"),
    "TH": ("Thailand", "th thailand thailande"), "KR": ("South Korea", "kr korea coree"),
    "JP": ("Japan", "jp japan japon"), "HK": ("Hong Kong", "hk hongkong"), "SG": ("Singapore", "sg singapore singapour"),
    "IL": ("Israel", "israel"), "PK": ("Pakistan", "pk pakistan"), "NG": ("Nigeria", "nigeria"), "KE": ("Kenya", "kenya"),
    "AR_COUNTRY": ("Argentina", "argentina argentine"), "CL": ("Chile", "chile chili"), "CO": ("Colombia", "colombia colombie"),
    "PE": ("Peru", "peru perou"), "UY": ("Uruguay", "uruguay"), "EC": ("Ecuador", "ecuador equateur"),
    "CR": ("Costa Rica", "costarica"), "PA": ("Panama", "panama"), "LU": ("Luxembourg", "luxembourg"), "CY": ("Cyprus", "cyprus chypre"),
}
# Lists that mix the channels of several countries.
REGIONS = (
    (r"scandinavi|nordic|nordique", "SE DK NO FI"), (r"balkan|yougoslav|yugoslav|\bex[ -]yu\b", "HR RS SI BA AL"),
    (r"\bbaltes?\b|\bbaltics?\b", "LT LV EE"), (r"amerique du nord|north america", "US CA MX"),
    (r"amerique latine|latin america|\blatinos?\b|\blatam\b|south america|amerique du sud", "BR MX AR_COUNTRY CL CO PE UY EC CR PA"),
    (r"oceanie|oceania", "AU NZ"), (r"south africa|sud[ -]afrique|afrique du sud", "ZA"), (r"new zealand", "NZ"),
    (r"^\s*(?:asie|asia)\s*$", "IN PK PH MY ID TH VN KR JP HK SG IL"), (r"^\s*(?:afrique|africa)\s*$", "ZA NG KE"),
)
_WORDS = dict((word, code) for code, (_name, words) in list(COUNTRIES.items()) + list(MORE.items()) for word in words.split())


def fold(text):
    """Lower case, no accents."""
    text = unicodedata.normalize("NFKD", str(text or "").casefold())
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def code_of(country):
    code = str(country or "").upper()
    return "GB" if code == "UK" else code


def name_of(country):
    return (COUNTRIES.get(code_of(country)) or MORE.get(code_of(country)) or (str(country or ""),))[0]


def list_country(label):
    """'FR | FRANCE HEVC' -> 'FR', 'pTV ITALY' -> 'IT', unsure -> ''."""
    text = fold(label)
    if "arab" in text or re.match(r"\s*(?:ar|ma|eg|dz|tn)\b", text):
        return ""
    found = list_countries(text)
    return found[0] if len(found) == 1 else ""


def list_countries(label):
    """Every country a list can carry: 'Allemagne et Autriche' -> ['AT', 'DE'],
    'Scandinavie' -> the four of them, 'Sport' -> []."""
    text = fold(label)
    if "arab" in text or re.match(r"\s*(?:ar|ma|eg|dz|tn)\b", text):
        return []
    prefix = re.match(r"\s*([a-z]{2})\s*(?:[|:\-]|\s)", text)
    if prefix and prefix.group(1) in _WORDS:
        return [_WORDS[prefix.group(1)]]
    found = set(_WORDS[w] for w in re.findall(r"u\.k|u\.s\.a|\busa\b|[a-z][a-z\-]{3,}", text) if w in _WORDS)
    for pattern, codes in REGIONS:
        if re.search(pattern, text):
            if "america" in pattern or "afrique" in pattern:
                found -= set(("US", "ZA")) - set(codes.split())
            found.update(codes.split())
    return sorted(found)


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
    drop = set((COUNTRIES.get(country) or MORE.get(country) or ("", ""))[1].split())
    words = [w for w in re.findall(r"[^\W_]+", text) if w not in _NOISE and w not in drop]
    words = [_NUMBERS.get(w, w) for w in words]
    key = "".join(w.lstrip("0") or w if w.isdigit() else w for w in words)
    for noise in ("hd", "tv"):
        if key.endswith(noise) and len(key) > len(noise) + 2:
            key = key[:-len(noise)]
    return key


# Names that many countries use for channels of their own, and brands with other
# programmes in every country: a list of several countries cannot settle these.
_PLAIN = set("sport sports news music musica movies movie film films filmi cine cinema kino kanal canal canale kids "
             "action comedy drama family life live plus max one first classic info novelas series extra premium "
             "history nature travel food gold star world metro national capital prime super total extreme".split())
_BRANDS = re.compile(r"discovery|nationalgeographic|natgeo|disney|nick|cartoon|boomerang|boing|mtv|vh1|hbo|cinemax|axn|amc|fox|fx|"
                     r"espn|eurosport|bein|history|tlc|investigation|animalplanet|paramount|comedycentral|sony|universal|warner|"
                     r"tnt|cnn|bbc|bloomberg|cnbc|skynews|euronews|film|crime|lifetime|studiouniversal|babytv|duck|pluto|rakuten|"
                     r"redbull|fashion|travel|food|hgtv|dmax|viasat|epic|motorvision|trace|mezzo|stingray|love ?nature|curiosity")


def telling(name):
    """True when this name alone says which of several countries is meant."""
    words = [w for w in re.findall(r"[^\W_]+", fold(name)) if w not in _NOISE and not w.isdigit()]
    own = [w for w in words if w not in _PLAIN]
    return sum(len(w) for w in own) >= 4 and not _BRANDS.search(name_key(name))


def same_name(channel, guide, country=""):
    """True when both names are the same channel, whatever the quality."""
    a, b = name_key(channel, country), name_key(guide, country)
    return bool(a) and a == b
