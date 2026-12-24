# -*- coding: utf-8 -*-
"""Watania2's official 06:00-23:59 broadcast window is not missing EPG."""
from datetime import datetime,timedelta
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

from tools.validate_48h import audit,wataniya2_verified_night_offair
from tools.alkass_source import CHANNELS,KEYS,fetch_channel

TUNIS=ZoneInfo("Africa/Tunis")
QATAR=ZoneInfo("Asia/Qatar")

def dt(day,h,m):
    return datetime(day.year,day.month,day.day,h,m,tzinfo=TUNIS)

def source_file(path, midday_extra_gap=False):
    now=datetime.now(TUNIS)
    tv=ET.Element("tv")
    for cid in ("ElWatania1.tn@SD","ElWatania2.tn@SD"):
        ET.SubElement(ET.SubElement(tv,"channel",{"id":cid}),"display-name").text=cid
    for offset in range(-1,5):
        day=(now+timedelta(days=offset)).date()
        for cid,start,stop in [
            ("ElWatania1.tn@SD",dt(day,0,0),dt(day,23,59)),
            ("ElWatania2.tn@SD",dt(day,6,0),dt(day,23,59)),
        ]:
            periods=[(start,stop)]
            if midday_extra_gap and cid=="ElWatania2.tn@SD" and offset==1:
                periods=[(start,dt(day,10,0)),(dt(day,15,0),stop)]
            for a,b in periods:
                p=ET.SubElement(tv,"programme",{"channel":cid,
                    "start":a.strftime("%Y%m%d%H%M%S %z"),
                    "stop":b.strftime("%Y%m%d%H%M%S %z")})
                ET.SubElement(p,"title",{"lang":"ar"}).text="برنامج تلفزيوني حقيقي"
    path.write_bytes(ET.tostring(tv,encoding="utf-8"))

class FakePage:
    def __init__(self,payload):self.payload=payload
    def raise_for_status(self):pass
    def json(self):return self.payload
class FakeSession:
    def __init__(self,days):self.days=days
    def get(self,url,params=None,**k):
        return FakePage(self.days["next" if "day" in params else "today"])

class TestTunisNightAndAlKassRealSchedule(unittest.TestCase):
    def test_watania2_overnight_only_is_explicit_info_not_fake_programming(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/"tunisiatv.xml.gz"
            # The fixture is XML even if path ends .gz; root() accepts gzip
            # only when suffix gz, so write valid compressed XMLTV.
            import gzip
            raw=f.with_suffix(".xml")
            source_file(raw)
            f.write_bytes(gzip.compress(raw.read_bytes(),mtime=0))
            rep=audit(f,48,90)
            rows={r["id"]:r for r in rep["rows"]}
            self.assertEqual(rows["ElWatania2.tn@SD"]["status"],"INFO",rows["ElWatania2.tn@SD"])
            self.assertEqual(rows["ElWatania2.tn@SD"]["reason"],
                             "OFF_AIR_OVERNIGHT_0000_0600_TUNIS")
            self.assertTrue(rows["ElWatania2.tn@SD"]["verified_regular_off_air"])
            self.assertGreater(rows["ElWatania2.tn@SD"]["max_gap_minutes"],350)
            self.assertEqual(rep["orphan_programmes"],0)
            self.assertEqual(rep["invalid_times"],0)
            self.assertEqual(rep["status"],"PASS")

    def test_unrelated_midday_gap_still_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"tunisiatv.xml.gz"
            import gzip
            f=p.with_suffix(".xml")
            source_file(f,midday_extra_gap=True)
            p.write_bytes(gzip.compress(f.read_bytes(),mtime=0))
            rep=audit(p,48,90)
            row=next(x for x in rep["rows"] if x["id"]=="ElWatania2.tn@SD")
            self.assertEqual(row["status"],"WARN")
            self.assertEqual(row["reason"],"INTERNAL_GAP")
            self.assertFalse(row["verified_regular_off_air"])

    def test_al_kass_keeps_real_rows_with_their_own_times(self):
        self.assertEqual(len(CHANNELS),len(KEYS))
        today=datetime.now(QATAR).date();tomorrow=today+timedelta(days=1)
        def row(day,a,b,name):
            return {"name":name,"start_time":f"{day} {a}:00","end_time":f"{day} {b}:00","body":None}
        first=[row(today,"06:00","06:30","News"),row(today,"06:30","07:00","SCHEDULE NOT AVAILABLE")]
        rows,errors=fetch_channel(FakeSession({"today":first,"next":[row(tomorrow,"10:00","12:00","Match")]}),
                                  "one",(today,tomorrow))
        self.assertEqual(errors,[])
        self.assertEqual([r["title"] for r in rows],["News","Match"])
        self.assertEqual(rows[1]["stop"]-rows[1]["start"],timedelta(hours=2))
        self.assertEqual(rows[0]["start"].utcoffset(),timedelta(hours=3))
        # A day the service does not know: it repeats an old grid.
        old=[row(today-timedelta(days=9),"06:00","07:00","Old")]
        self.assertEqual(fetch_channel(FakeSession({"today":old,"next":old}),"one",(today,tomorrow))[0],[])

if __name__=="__main__":
    unittest.main()
