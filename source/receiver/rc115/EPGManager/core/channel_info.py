# -*- coding: utf-8 -*-
"""rc112: what the receiver knows about one channel: its programmes in the
guide of the receiver and where it is on the satellite. Nothing is downloaded.
"""
from __future__ import print_function

import time

POLES = {0: "H", 1: "V", 2: "L", 3: "R"}
DAYS = 14


def programmes(ref, now=None):
    """[(start, stop, title)] from now on; the fillers are left out."""
    now = time.time() if now is None else now
    try:
        from enigma import eEPGCache
        rows = eEPGCache.getInstance().lookupEvent(["BDT", (str(ref), 0, int(now), DAYS * 1440)]) or []
    except Exception:
        return []
    return real(rows, now)


def real(rows, now):
    from .direct_native_import import is_no_schedule
    out = []
    for start, length, title in rows:
        title = " ".join(str(title or "").split())
        if start and length and start + length > now and title and not is_no_schedule((start, length, title)):
            out.append((int(start), int(start + length), title))
    return sorted(set(out))


def split(rows, now):
    """(programme on air or None, the next one or None)."""
    here = next((r for r in rows if r[0] <= now < r[1]), None)
    after = next((r for r in rows if r[0] >= (here[1] if here else now)), None)
    return here, after


def part(programme, now):
    """How much of the programme is over, 0.0 to 1.0."""
    return max(0.0, min(1.0, (now - programme[0]) / float(programme[1] - programme[0]))) if programme else 0.0


def frequency(data):
    """"11747 V 27500" from the tuner data of a satellite channel."""
    try:
        return "%d %s %d" % (int(data["frequency"]) // 1000, POLES.get(data.get("polarization"), ""), int(data["symbol_rate"]) // 1000)
    except (KeyError, TypeError, ValueError):
        return ""


def tuner(ref):
    try:
        from enigma import eServiceCenter, eServiceReference, iServiceInformation
        service = eServiceReference(str(ref))
        info = eServiceCenter.getInstance().info(service)
        return frequency(info.getInfoObject(service, iServiceInformation.sTransponderData) or {})
    except Exception:
        return ""


def playing(session):
    """(reference, name) of the channel behind the plugin."""
    try:
        from ServiceReference import ServiceReference
        ref = session.nav.getCurrentlyPlayingServiceReference()
        return (ref.toString(), str(ServiceReference(ref).getServiceName() or "")) if ref else ("", "")
    except Exception:
        return "", ""
