# -*- coding: utf-8 -*-
"""rc116: the picon of a channel when only its name is known.

Picons are named after the numbers of a satellite channel. The channel list of
the receiver (lamedb) says which numbers belong to which name, so a guide
channel or an IPTV channel finds the picon of the satellite channel with the
same name. Only equal names count: a wrong logo is worse than none.
"""
from __future__ import print_function

import os
import re
import unicodedata

from . import same_channel

LAMEDB = "/etc/enigma2/lamedb"
_TABLE, _STAMP, _FOUND = {}, [None], {}
_LIVE = re.compile(r"(?:\s+-)?\s+live$|\.{2,}$", re.I)

# The name in a guide: the names of the same channel on satellite.
_OTHER = {
    "ال تي في": "LTV", "دبي وان": "Dubai One", "دجلة": "Dijlah TV", "أبو ظبي": "Abu Dhabi TV", "ال دي سي": "LDC|LDC TV",
    "الأردن": "Jordan", "البحرين": "Bahrain", "التلفزيون العربي 2": "AlAraby2|Al Araby 2", "الحياة": "Al Hayat",
    "الرشيد": "Al Rasheed", "السعودية": "Saudi TV", "saudi 1": "Saudi TV", "الشارقة": "Al Sharjah|Sharjah TV",
    "الشرقية": "Al Sharqiya", "العراقية": "Al Iraqia|Iraqia", "الكويت": "Kuwait TV 1|Kuwait Main Program",
    "المحور": "Al Mehwar|Mehwar", "المصرية": "Al Masriyah|Al Masriya", "النهار": "Al Nahar|Al-Nahar One", "al nahar": "Al-Nahar One",
    "القاهرة والناس 2": "Al Kahera Wal Nas 2|Al Kahera Wal Nas +2", "al kahera wal nas 2": "Al Kahera Wal Nas +2",
    "بي إن دراما": "beIN Drama", "بي إن موفيز أكشن": "beIN Movies Action", "بي إن موفيز بريمير": "beIN Movies Premiere",
    "بي إن موفيز دراما": "beIN Movies Drama", "دبي": "Dubai TV", "دبي زمان": "Dubai Zaman", "ذكريات": "Thikrayat|Zekrayat",
    "thekrayat": "Thikrayat|Zekrayat", "رؤيا": "Roya TV|Roya", "roya tv live": "Roya TV|Roya",
    "روتانا سينما مصر": "Rotana Cinema EGY", "rotana cinema egypt": "Rotana Cinema EGY", "rotana cinema masr": "Rotana Cinema EGY",
    "rotana khaleejiah": "Rotana Khalijiah|Rotana Khalijia", "rotana khalejiya": "Rotana Khalijiah|Rotana Khalijia",
    "ستار أكشن": "Star Action", "ستار موفيز": "Star Movies", "صدى البلد دراما": "Sada El Balad Drama", "عمان": "Oman TV General",
    "oman tv mubashir": "Oman TV Live", "oman mubasher": "Oman TV Live", "oman al thakafeyah": "Oman TV Culture",
    "قطر": "Qatar TV", "قناة مصر الأولى": "Al Oula Egypt|Misr 1", "ميكس": "Mix", "ميكس وان": "Mix One", "نسمة": "Nessma",
    "ناشونال جيوجراف": "Nat Geo Abu Dhabi|National Geographic", "ناشيونال جيوجرافيك": "Nat Geo|National Geographic",
    "national geographic abu dhabi": "Nat Geo Abu Dhabi|National Geographic", "nat. geo. ad": "Nat Geo Abu Dhabi|National Geographic",
    "الرسالة": "Al Resala", "الإمارات": "Al Emarat|Emarat TV|Emarat", "الإخبارية": "Al Ekhbaria", "al ekhbariya": "Al Ekhbaria", "السعودية الآن": "Saudia Alaan TV",
    "ksa now": "Saudia Alaan TV", "السنة النبوية": "Saudi CH For Sunnah", "saudi sunnah": "Saudi CH For Sunnah",
    "القرآن الكريم": "Saudi CH For Quran", "saudi quran": "Saudi CH For Quran", "السورية": "Syria TV",
    "saudi sports 1": "KSA Sports 1", "saudi sports 2": "KSA Sports 2", "saudi sports 3": "KSA Sports 3",
    "وناسه": "Wanasah", "إقرأ": "Iqraa", "الوطنية 1": "Tunisia NAT 1|Tunisia Nationale", "الوطنية 2": "Tunisia NAT 2",
    "al hayat musalsalat": "Alhayat Muslsalat", "bahrain sports tv": "Bahrain Sport 1", "wousta from al dhaid": "Al Wousta",
    "al wousta al dhaid": "Al Wousta", "ktv channel 1 hd": "Kuwait TV 1", "attaqafia / arrabiaa": "Athaqafia",
    "arryadia tnt": "Arryadia", "al arabiya business - live": "Al Arabiya Business", "france 24 arabic": "France 24 Arabe|France 24",
    "france 24 french": "France 24", "majid tv": "Majid", "al jazeera mubasher": "Al Jazeera Mubasher|Al Jazeera Live",
}


def read(lines):
    """{key of the name: [service reference]}, television first."""
    table, radio, lines = {}, {}, iter(lines)
    for line in lines:
        if line.strip() == "services":
            break
    for line in lines:
        if line.strip() == "end":
            break
        name = next(lines, "").strip()
        next(lines, "")          # the provider
        parts = line.strip().split(":")
        try:
            sid, space, tsid, onid = (int(x, 16) for x in parts[:4])
            kind = int(parts[4])
        except (ValueError, IndexError):
            continue
        if name:
            (radio if kind in (2, 10) else table).setdefault(same_channel.key(name), []).append(
                "1:0:%X:%X:%X:%X:%X:0:0:0:" % (kind, sid, tsid, onid, space))
    for key, refs in radio.items():
        table.setdefault(key, []).extend(refs)
    return table


def load(path=LAMEDB):
    """For a worker thread: it takes some seconds the first time."""
    try:
        stamp = os.stat(path).st_mtime
        if stamp != _STAMP[0]:
            with open(path, encoding="utf-8", errors="ignore") as handle:
                table = read(handle)
            _TABLE.clear()
            _FOUND.clear()
            _TABLE.update(table)
            _STAMP[0] = stamp
    except OSError:
        pass
    return bool(_TABLE)


def ready():
    return _STAMP[0] is not None


def keys(name):
    """The keys to look for: the name, without the prefix of an IPTV list, and
    the other names of the channel."""
    name = " ".join(str(name or "").split())
    names = [name, _LIVE.sub("", name)] + [x for x in re.split(r"^[^|:]{1,8}[|:]+", name)[1:]]
    for text in list(names):
        names.extend(_OTHER.get(unicodedata.normalize("NFKC", text).casefold().rstrip("."), "").split("|"))
    found = []
    for text in names:
        key = same_channel.key(text) if text.strip() else ""
        if key and key not in found:
            found.append(key)
    return found


def find(name, picon):
    """Path of the picon for this name, "" when there is none. ``picon(ref)``
    gives the path for a service."""
    if not name or not _TABLE:
        return ""
    if name not in _FOUND:
        path = ""
        for key in keys(name):
            paths = [p for p in (picon(ref) for ref in _TABLE.get(key, ())[:24]) if p]
            if paths:            # the same logo has the same size for every satellite
                sizes = [os.path.getsize(p) if os.path.isfile(p) else 0 for p in paths]
                path = paths[sizes.index(max(sizes, key=sizes.count))]
                break
        if len(_FOUND) > 5000:
            _FOUND.clear()
        _FOUND[name] = path
    return _FOUND[name]
