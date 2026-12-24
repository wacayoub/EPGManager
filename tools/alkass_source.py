#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Direct Al Kass 1-8 XMLTV scraper from the official broadcast guide."""
from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path
import re
import time
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

import requests

try:
    from programme_authenticity import placeholder_title
except ModuleNotFoundError:
    from tools.programme_authenticity import placeholder_title

BASE="https://www.alkass.net/schedule"
# The site was rebuilt in December 2026: its schedule page reads this service.
API="https://shoofapi.alkass.net/Mix/tv-guide-web.php"
TZ=ZoneInfo("Asia/Qatar")
UA="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/140 Safari/537.36 EPGManager-AlKass/1.0"
CHANNELS=[
 ("AlkassOne.qa@SD","Al Kass 1"),
 ("AlkassTwo.qa@SD","Al Kass 2"),
 ("AlkassThree.qa@SD","Al Kass 3"),
 ("AlkassFour.qa@SD","Al Kass 4"),
 ("AlkassFive.qa@SD","Al Kass 5"),
 ("AlkassSix.qa@SD","Al Kass 6"),
 ("AlkassSeven.qa@SD","Al Kass 7"),
 ("AlkassEight.qa@SD","Al Kass 8"),
]
KEYS=("one","two","three","four","five","six","seven","eight")


def lang_for(text:str)->str:
    return "ar" if re.search(r"[\u0600-\u06ff]",text or "") else "en"


def parse_rows(payload, dates):
    """Programmes of one channel for the given Qatar dates, with their own times."""
    items=[]
    for row in payload or []:
        title=" ".join(str(row.get("name") or "").split())
        if not title or placeholder_title(title):
            continue
        try:
            start=datetime.strptime(row["start_time"],"%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ)
            stop=datetime.strptime(row["end_time"],"%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ)
        except (KeyError,TypeError,ValueError):
            continue
        # The service answers with today's grid when it does not know the day.
        if start.date() not in dates or not timedelta(0)<stop-start<=timedelta(hours=12):
            continue
        items.append({"title":title,"start":start,"stop":stop,
                      "desc":" ".join(str(row.get("body") or "").split())})
    return items


def fetch_channel(session, key, dates):
    rows=[];errors=[]
    for params in ({"channel_name":key},{"channel_name":key,"day":"next"}):
        for attempt in range(3):
            try:
                r=session.get(API,params=params,timeout=30)
                r.raise_for_status()
                rows+=parse_rows(r.json(),dates)
                break
            except (requests.RequestException,ValueError) as exc:
                if attempt==2:
                    errors.append(type(exc).__name__)
                else:
                    time.sleep(2*(attempt+1))
    return rows,errors


def main()->int:
    now=datetime.now(TZ)
    today=now.date()
    tomorrow=today+timedelta(days=1)
    sess=requests.Session()
    sess.headers.update({"User-Agent":UA,"Accept-Language":"ar,en;q=0.8"})

    fetched={cid:fetch_channel(sess,key,(today,tomorrow)) for (cid,_),key in zip(CHANNELS,KEYS)}

    root=ET.Element("tv",{"generator-info-name":"EPGManager Al Kass direct","generator-info-url":BASE})
    cat=ET.Element("channels")
    for cid,name in CHANNELS:
        c=ET.SubElement(root,"channel",{"id":cid})
        ET.SubElement(c,"display-name",{"lang":"en"}).text=name
        cc=ET.SubElement(cat,"channel",{"site":"alkass.net","site_id":name.split()[-1],"lang":"ar","xmltv_id":cid})
        cc.text=name

    report={"generated_qatar":now.isoformat(),"channels":{},"programmes":0,
            "provider_date_options":["today","tomorrow"],
            "provider_official_schedule_days":2,
            "third_day_not_published_by_official_guide":True,
            "synthetic_programmes_added":0,
            "last_programme_stop_is_inferred_if_no_next_start":False}
    for cid,name in CHANNELS:
        rows,errors=fetched[cid]
        rows.sort(key=lambda x:x["start"])
        # remove exact duplicates
        ded=[]
        seen=set()
        for x in rows:
            k=(x["start"],x["title"])
            if k in seen: continue
            seen.add(k); ded.append(x)
        kept=0
        for i,x in enumerate(ded):
            start=x["start"]
            stop=x["stop"]
            if i+1<len(ded):
                stop=min(stop,ded[i+1]["start"])
            if stop<=start:
                continue
            p=ET.SubElement(root,"programme",{
                "channel":cid,
                "start":start.strftime("%Y%m%d%H%M%S %z"),
                "stop":stop.strftime("%Y%m%d%H%M%S %z"),
            })
            ET.SubElement(p,"title",{"lang":lang_for(x["title"])}).text=x["title"]
            if x["desc"]:
                ET.SubElement(p,"desc",{"lang":lang_for(x["desc"])}).text=x["desc"]
            kept+=1; report["programmes"]+=1
        verified_last_start = max((x["start"] for x in ded),default=None)
        report["channels"][cid]={
            "name":name,"programmes":kept,
            "today":sum(x["start"].date()==today for x in ded),
            "tomorrow":sum(x["start"].date()==tomorrow for x in ded),
            "last_verified_start_qatar":verified_last_start.isoformat() if verified_last_start else None,
            "native_last_start_horizon_hours":(
                round(max(0.0,(verified_last_start-now).total_seconds()/3600.0),2)
                if verified_last_start else 0.0
            ),
            "provider_third_day_unknown":True,
            "errors":errors,
        }

    Path("output/source-build").mkdir(parents=True,exist_ok=True)
    Path("reports").mkdir(exist_ok=True)
    ET.indent(root,space="  "); ET.indent(cat,space="  ")
    Path("output/source-build/alkass.raw.xml").write_bytes(ET.tostring(root,encoding="utf-8",xml_declaration=True))
    Path("output/source-build/alkass.channels.xml").write_bytes(ET.tostring(cat,encoding="utf-8",xml_declaration=True))
    Path("reports/alkass-direct.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False))
    return 0 if report["programmes"] else 3

if __name__=="__main__":
    raise SystemExit(main())
