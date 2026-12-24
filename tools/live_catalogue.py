#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bring the checked-in channel lists up to date before a source is read.

* ``config/extra-channels.json``: channels we found on the site of a source.
* Shahid gives some channels a new number (Iqraa had one and lost its guide):
  a number that left the live list is replaced by the one of the same title.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import unicodedata
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
EXTRA = ROOT / "config" / "extra-channels.json"
SITES = {
    "elcinema": ("vendor/iptv-org-epg/sites/elcinema.com/elcinema.com_ar.channels.xml",),
    "shahid": ("vendor/iptv-org-epg/sites/shahid.mbc.net/shahid.mbc.net_ar.channels.xml",),
}
SHAHID = "https://api2.shahid.net/proxy/v2.1/product/filter"
COUNTRIES = ("SA", "EG", "AE", "MA", "US")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/140 Safari/537.36"


def same(title: str) -> str:
    """A title without accents, hamza and signs, to compare two of them."""
    text = unicodedata.normalize("NFKD", str(title or "").casefold())
    return "".join(x for x in text if x.isalnum())


def extras(source: str, path: Path = EXTRA) -> tuple[dict, dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("add", {}).get(source, {}), data.get("ids", {}).get(source, {})


def shahid_live(get=None, countries=COUNTRIES) -> dict[str, str]:
    """{number: title} of the live channels Shahid offers now."""
    if get is None:
        import requests
        session = requests.Session()
        session.headers["User-Agent"] = UA
        get = lambda params: session.get(SHAHID, params=params, timeout=30).json()
    found: dict[str, str] = {}
    for country in countries:
        for page in range(10):
            rule = {"pageNumber": page, "pageSize": 100, "productType": "LIVESTREAM", "productSubType": "LIVE_CHANNEL"}
            answer = get({"filter": json.dumps(rule, separators=(",", ":")), "country": country,
                          "language": "ar", "Accept-Language": "ar"}).get("productList") or {}
            for row in answer.get("products") or []:
                found.setdefault(str(row["id"]), str(row.get("title") or ""))
            if not answer.get("hasMore"):
                break
    return found


def renumber(root: ET.Element, live: dict[str, str]) -> dict[str, str]:
    """Give a channel that changed its number the new one. Only when one new
    channel, and one old one, have that title."""
    if len(live) < 20:                       # a broken answer changes nothing
        return {}
    known = {c.get("site_id") for c in root.findall("channel")}
    new: dict[str, list[str]] = {}
    for sid, title in live.items():
        if sid not in known:
            new.setdefault(same(title), []).append(sid)
    old: dict[str, list[ET.Element]] = {}
    for node in root.findall("channel"):
        if node.get("site_id") not in live:
            old.setdefault(same(node.text), []).append(node)
    moved = {}
    for title, nodes in old.items():
        if title and len(nodes) == 1 and len(new.get(title, ())) == 1:
            moved[nodes[0].get("site_id")] = new[title][0]
            nodes[0].set("site_id", new[title][0])
    return moved


def add(root: ET.Element, site: str, rows: dict, ids: dict) -> int:
    known = {c.get("site_id") for c in root.findall("channel")}
    for sid, name in rows.items():
        if sid not in known:
            node = ET.SubElement(root, "channel", {"site": site, "lang": "ar", "xmltv_id": ids.get(sid, ""), "site_id": sid})
            node.text = name
    return len(root.findall("channel")) - len(known)


def update(source: str, path: Path, live: dict[str, str] | None = None) -> tuple[int, dict]:
    tree = ET.parse(path)
    root = tree.getroot()
    moved = renumber(root, live or {})
    site = path.name.split("_")[0]
    count = add(root, site, *extras(source))
    tree.write(path, encoding="utf-8", xml_declaration=True)
    return count, moved


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("source")
    source = ap.parse_args().source
    live = {}
    if source == "shahid":
        try:
            live = shahid_live()
        except Exception as exc:
            print("shahid live list not read:", type(exc).__name__)
    for name in SITES.get(source, ()):
        path = ROOT / name
        if path.exists():
            count, moved = update(source, path, live)
            print(f"{source}: {count} channels added, {len(moved)} renumbered {moved}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
