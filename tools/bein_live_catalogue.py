#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Read which channel is on which slot of the official beIN guide.

The guide identifies a channel by its position (``entertainment#17``) and beIN
moves the positions when a channel joins or leaves the package. A fixed list of
positions then silently gives a channel the programmes of its neighbour. The
logo is the only thing on the page that always names the real channel, so every
slot gets its XMLTV ID from the logo. An unknown logo is reported and left out:
no guide is better than the guide of another channel.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from html import unescape
from pathlib import Path
import json
import re
import time
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup
import requests

PAGES = {"ar": "25344", "en": "25356"}
MINIMUM = {"entertainment": 20, "sports": 20}
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/140 Safari/537.36"

# Logo file name (lower case, letters and digits only) -> XMLTV ID, name.
# The first rule that matches wins.
ENTERTAINMENT = [
    (r"^movies1", "beINMovies1Premiere.qa@SD", "beINMOVIES1"),
    (r"^movies2", "beINMovies2Action.qa@SD", "beINMOVIES2"),
    (r"^movies3", "beINMovies3Drama.qa@SD", "beINMOVIES3"),
    (r"^movies4", "beINMovies4Family.qa@SD", "beINMOVIES4"),
    (r"boxoffice1", "beINBoxOffice1.qa@SD", "beIN BOX OFFICE 1"),
    (r"boxoffice2", "beINBoxOffice2.qa@SD", "beIN BOX OFFICE 2"),
    (r"^series1", "beINSeries1.qa@SD", "beINSERIES1"),
    (r"^series2", "beINMENA.beinseries2", "beINSERIES2"),
    (r"^drama", "beINMENA.beindrama", "beINDRAMA"),
    (r"gourmet", "beINGourmet.qa@SD", "beINGOURMET"),
    (r"^staraction", "StarAction.us@MENA", "Star Action"),
    (r"^starmovies", "StarMoviesMiddleEast.ae@SD", "Star Movies"),
    (r"^starworld", "StarWorldMiddleEast.ae@SD", "Star World"),
    (r"foodnetwork", "FoodNetworkEMEA.us@SD", "Food Network"),
    (r"hgtv", "HGTVArabia.us@SD", "HGTV"),
    (r"fatafeat", "Fatafeat.ae@SD", "Fatafeat"),
    (r"bloomberg", "BloombergTV.us@MiddleEast", "Bloomberg"),
    (r"ngw|natgeowild|geographicwild", "NationalGeographicWildMiddleEast.uk@SD", "Nat Geo Wild"),
    (r"natgeo|nationalgeographic", "NationalGeographicMiddleEast.uk@SD", "National Geographic"),
    (r"bbcearth", "BBCEarth.uk@SD", "BBC Earth"),
    (r"cbeebies", "CBeebiesMiddleEast.uk@SD", "CBeebies"),
    (r"cnnarabic", "CNNArabic.ae@SD", "CNN Arabic"),
    (r"cnninternational", "CNNInternational.us@MENA", "CNN International"),
    (r"euronews", "EuronewsEnglish.fr@SD", "Euronews English"),
    (r"^discovery(logo|channel|hd)", "DiscoveryChannelMiddleEastAfrica.us@SD", "Discovery Channel"),
    (r"bejunior", "BeJunior.qa@SD", "beJunior"),
    (r"jeem", "JeemTV.qa@SD", "Jeem TV"),
    (r"bara3em|baraem", "Baraem.qa@SD", "Baraem"),
    (r"cartoonnetworkarabic", "CartoonNetworkArabic.ae@SD", "Cartoon Network Arabic"),
    (r"awgcnbrandlogo|cartoonnetwork", "CartoonNetworkMENA.uk@SD", "Cartoon Network"),
    (r"cartoonito", "CartoonitoMENA.uk@SD", "Cartoonito"),
    (r"^dcblue|disneychannel", "DisneyChannelEMEA.uk@MENA", "Disney Channel"),
    (r"^dj$|disneyj", "DisneyJuniorMENA.uk@SD", "Disney Junior"),
    (r"babytv", "BabyTV.uk@SD", "Baby TV"),
    (r"aljazeeradocumentary", "AlJazeeraDocumentary.qa@SD", "Al Jazeera Documentary"),
    (r"aljazeeraen", "AlJazeera.qa@English", "Al Jazeera English"),
    (r"aljazeera(hd|\d|$)", "AlJazeera.qa@Arabic", "Al Jazeera"),
    (r"^alarabytv", "AlArabyTV.qa@SD", "Al Araby TV"),
    (r"^trtwor", "TRTWorld.tr@SD", "TRT World"),
    (r"^trtarabi", "TRTArabi.tr@SD", "TRT Arabi"),
    (r"^f24arabic", "France24.fr@Arabic", "France 24 Arabic"),
    (r"^f24english", "France24.fr@English", "France 24 English"),
    (r"^f24franc", "France24.fr@French", "France 24 French"),
]
ALKASS = ["One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight"]
_MENA = {1: "beINSportsXtra1.qa@SD", 2: "beINSportsXtra2.qa@SD"}


def logo_key(url: str) -> str:
    name = unescape(url or "").split("?")[0].rsplit("/", 1)[-1]
    name = re.sub(r"(\.(png|jpe?g|svg|webp|gif))+$", "", name, flags=re.I)
    name = re.sub(r"-\d+x\d+(-\d+)?$", "", name)
    return re.sub(r"[^a-z0-9]+", "", re.sub(r"^\d{4}_", "", name.casefold()))


def identify(category: str, url: str) -> tuple[str, str] | None:
    key = logo_key(url)
    if category == "entertainment":
        return next(((cid, name) for rule, cid, name in ENTERTAINMENT if re.search(rule, key)), None)
    found = re.search(r"alkass(\d)", key)
    if found and 1 <= int(found.group(1)) <= 8:
        number = int(found.group(1))
        return f"Alkass{ALKASS[number - 1]}.qa@SD", f"Al Kass {number}"
    found = re.search(r"sportsxtra(?:digital)?0?(\d)", key)
    if found:
        number = int(found.group(1))
        return _MENA.get(number, f"beINMENA.beinsportsxtra{number}"), f"beINSPORTSXTRA{number}"
    found = re.search(r"sportsmax0?(\d)", key)
    if found:
        return f"beINSportsMax{found.group(1)}.qa@MENA", f"beINSPORTSMAX{found.group(1)}"
    found = re.search(r"sports(\d)(english|french)", key)
    if found:
        short = found.group(2)[:2]
        return f"beINMENA.beinsports{short}{found.group(1)}", f"beINSPORTS{found.group(1)}{short.upper()}"
    if re.search(r"^news", key):
        return "beINSportsNews.qa@SD", "beINSPORTSNews"
    if re.search(r"sportsfta", key):
        return "beINSports.qa@MENA", "beINSPORTS"
    if re.search(r"^(bein)?4k", key):
        return "beIN4K.qa@SD", "beIN 4K"
    if "afc" in key:
        return None
    # "SPORTS66" is the official file name of the beIN SPORTS 6 logo.
    found = re.search(r"beinsports(\d)\1?(?!\d)", key)
    return (f"beINSports{found.group(1)}.qa@MENA", f"beINSPORTS{found.group(1)}") if found else None


def slots(html: str) -> list[tuple[str, str]]:
    """[(slot number, logo address)] in page order."""
    out = []
    for row in BeautifulSoup(html or "", "html.parser").select("[id^=channels_]"):
        number = row["id"][len("channels_"):]
        if number.isdigit():
            image = row.find("img", src=True)
            out.append((number, image["src"] if image else ""))
    return out


def read_page(category: str, lang: str, html: str) -> tuple[dict, list[str]]:
    """({XMLTV ID: (site_id, name)}, unknown logos)"""
    known, unknown = {}, []
    for number, logo in slots(html):
        who = identify(category, logo)
        if who is None:
            unknown.append(f"{category}#{number} {lang} {logo_key(logo)}")
        elif who[0] in known:
            unknown.append(f"{category}#{number} {lang} {logo_key(logo)} (second {who[0]})")
        else:
            known[who[0]] = (f"{category}#{number}", who[1])
    return known, unknown


def download(category: str, lang: str, attempts: int = 3) -> str:
    params = {
        "action": "epg_fetch", "category": category, "cdate": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "language": lang.upper(), "loadindex": "0", "mins": "00", "offset": "0", "postid": PAGES[lang],
        "serviceidentity": "bein.net",
    }
    for attempt in range(1, attempts + 1):
        try:
            answer = requests.get(f"https://www.bein.com/{lang}/epg-ajax-template/", params=params,
                                  headers={"User-Agent": UA}, timeout=60)
            answer.raise_for_status()
            return answer.text
        except requests.RequestException as exc:
            print(f"beIN {category} {lang}: attempt {attempt}: {type(exc).__name__}")
            if attempt < attempts:
                time.sleep(5 * attempt)
    return ""


def catalogues(pages: dict) -> tuple[dict, list[str]]:
    """``pages``: {(category, lang): html} -> {lang: {ID: (site_id, name, lang)}}"""
    found, unknown = {"ar": {}, "en": {}}, []
    for (category, lang), html in pages.items():
        known, strange = read_page(category, lang, html)
        unknown += strange
        if len(known) < MINIMUM[category]:
            raise ValueError(f"beIN {category} {lang}: only {len(known)} channels recognised")
        for cid, (site_id, name) in known.items():
            found[lang][cid] = (site_id, name, lang)
    # A channel shown only on the English page still has a real guide.
    for cid, row in found["en"].items():
        found["ar"].setdefault(cid, row)
    return found, unknown


def write(path: Path, rows: dict) -> None:
    root = ET.Element("channels")
    for cid in sorted(rows, key=str.casefold):
        site_id, name, lang = rows[cid]
        ET.SubElement(root, "channel", {"site": "bein.com", "site_id": site_id, "lang": lang,
                                        "xmltv_id": cid}).text = name
    ET.indent(root, space="  ")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-dir", default="output/source-build")
    ap.add_argument("--report", default="reports/bein-slots.json")
    args = ap.parse_args()
    out = Path(args.output_dir)
    for lang in PAGES:
        (out / f"bein_live_{lang}.channels.xml").unlink(missing_ok=True)
    try:
        found, unknown = catalogues({(category, lang): download(category, lang)
                                     for category in MINIMUM for lang in PAGES})
    except ValueError as exc:
        print(f"{exc}; only the beIN-owned channels of the static catalogue are used")
        return 1
    for lang, rows in found.items():
        write(out / f"bein_live_{lang}.channels.xml", rows)
        print(f"beIN live catalogue {lang}: {len(rows)} channels")
    for row in unknown:
        print("beIN unknown logo, channel left out:", row)
    report = Path(args.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps({
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "slots": {lang: {cid: row[0] for cid, row in sorted(rows.items())} for lang, rows in found.items()},
        "unknown_logos": unknown,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
