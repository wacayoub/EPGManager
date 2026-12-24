#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Look on the site of each source for channels we do not have yet.

beIN, OSN, STC TV and STARZPLAY are read from their live list at every refresh
and need no check. For the others this writes reports/new-channels.json. A
person then decides: config/extra-channels.json, "add" or "ignore".
"""
from __future__ import annotations

from datetime import datetime, timezone
from html import unescape
import json
from pathlib import Path
import re
import sys

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import aljazeera_source  # noqa: E402
import dubaiplus_api_source  # noqa: E402
import live_catalogue  # noqa: E402
import rotana_source  # noqa: E402
import tabie_source  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports" / "new-channels.json"
UPSTREAM = "https://raw.githubusercontent.com/iptv-org/epg/master/sites/"


def page(url: str) -> str:
    answer = requests.get(url, headers={"User-Agent": live_catalogue.UA}, timeout=40)
    if not answer.ok and "rotana" not in url:   # Rotana sends its page with a 403
        answer.raise_for_status()
    return answer.text


def upstream(name: str) -> set[str]:
    return set(re.findall(r'site_id="([^"]+)"', page(UPSTREAM + name)))


def elcinema_channels(html: str) -> dict[str, str]:
    return {sid: unescape(name).strip() for sid, name in
            re.findall(r'href="/(?:en/)?tvguide/(\d+)/">([^<]{2,80})</a>', html)}


def tabie_channels(html: str) -> dict[str, str]:
    found = {}
    for tag in re.findall(r"<[^>]*data-channel-name=[^>]*>", html):
        row = dict(re.findall(r'data-([\w-]+)="([^"]*)"', tag))
        if row.get("is-radio") != "true" and row.get("channel-id"):
            found[row["channel-id"]] = unescape(row.get("channel-label") or row["channel-name"])
    return found


def rotana_channels(html: str) -> dict[str, str]:
    return {sid: unescape(name).strip() for sid, name in
            re.findall(r'href="[^"]*/streams\?channel=(\d+)"[^>]*>(?:\s|<[^>]+>)*([^<]{2,60})', html)}


def dubai_channels() -> dict[str, str]:
    data = dubaiplus_api_source.fetch("en", 6, 30)
    names = [str(e.get("title") or "") for e in dubaiplus_api_source.entries(data[0] if isinstance(data, tuple) else data)]
    return {n: n for n in names if n and "radio" not in n.casefold()}


def sources() -> dict:
    """{source: (function that reads its site, function that gives the known ones)}"""
    return {
        "aljazeera": (lambda: aljazeera_source.live_streams(page(aljazeera_source.BASE + "/video/live")),
                      lambda: set(aljazeera_source.KNOWN_STREAMS)),
        "dubaiplus": (dubai_channels, None),
        "elcinema": (lambda: elcinema_channels(page("https://elcinema.com/ar/tvguide/")),
                     lambda: upstream("elcinema.com/elcinema.com_ar.channels.xml")),
        "rotana": (lambda: rotana_channels(page(rotana_source.BASE)), lambda: set(rotana_source.CHANNELS)),
        "shahid": (live_catalogue.shahid_live, lambda: upstream("shahid.mbc.net/shahid.mbc.net_ar.channels.xml")),
        "tabie": (lambda: tabie_channels(page(tabie_source.BASE + "/Live")), lambda: {str(k) for k in tabie_source.CHANNELS}),
    }


def compare(found: dict, known: set, decided: set) -> dict:
    return {k: v for k, v in sorted(found.items()) if k not in known and k not in decided}


def main() -> int:
    lists = json.loads(live_catalogue.EXTRA.read_text(encoding="utf-8"))
    report = {"generated_utc": datetime.now(timezone.utc).isoformat(), "sources": {}}
    for name, (read, known) in sources().items():
        try:
            decided = set(lists["add"].get(name, {})) | set(lists["ignore"].get(name, {}))
            found = read()
            have = known() if known else {n for n in found if dubaiplus_api_source.spec(n)}
            new = compare(found, have, decided)
            report["sources"][name] = {"on_the_site": len(found), "new": new}
            for key, title in new.items():
                print(f"::warning::{name}: new channel {title} ({key})")
        except Exception as exc:
            report["sources"][name] = {"error": type(exc).__name__}
        print(name, report["sources"][name])
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
