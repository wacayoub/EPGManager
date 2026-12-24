# -*- coding: utf-8 -*-
"""rc109: the usual name and the logo of a satellite position.

The logo comes from the receiver (piconSat folder). Nothing is downloaded and
no logo is shipped with the plugin.
"""
from __future__ import print_function

import os

from .source_logo import ROOTS

NAMES = {-300: "Hispasat", -150: "Telstar 12", -80: "Eutelsat 8W", -70: "Nilesat", -73: "Nilesat", -50: "Eutelsat 5W",
         -40: "Amos", -8: "Thor", 19: "BulgariaSat", 30: "Eutelsat 3", 48: "Astra 4A", 49: "Astra 4A", 70: "Eutelsat 7",
         90: "Eutelsat 9", 100: "Eutelsat 10", 130: "Hotbird", 160: "Eutelsat 16", 192: "Astra 1", 215: "Eutelsat 21",
         235: "Astra 3", 255: "Es'hail", 260: "Badr", 282: "Astra 2", 284: "Astra 2", 305: "Arabsat 5A", 315: "Astra 5",
         330: "Eutelsat 33", 360: "Eutelsat 36", 390: "Hellas Sat", 420: "Türksat", 450: "Azerspace", 460: "Azerspace",
         520: "TürkmenÄlem", 525: "Yahsat", 549: "Yamal", 685: "Intelsat 20", 750: "ABS", 800: "Express"}


def tenths(orbital):
    """-7.0 -> -70; None when the position is not known."""
    try:
        return int(round(float(orbital) * 10))
    except (TypeError, ValueError):
        return None


def position(orbital):
    """-7.0 -> "7.0°W"."""
    value = tenths(orbital)
    return "" if value is None else "%.1f°%s" % (abs(value) / 10.0, "W" if value < 0 else "E")


def name(orbital, label=""):
    """The usual name; the position for a satellite that is not in the table."""
    return NAMES.get(tenths(orbital)) or position(orbital) or str(label or "")


def logo(orbital, roots=ROOTS, exists=os.path.isfile):
    """Path of the logo on this receiver, "" when it has none."""
    value = tenths(orbital)
    if value is None:
        return ""
    stem = "%02d%s" % (abs(value), "W" if value < 0 else "E")
    for root in roots:
        for ending in (".png", ".PNG"):
            path = "%s/piconSat/%s%s" % (root, stem, ending)
            if exists(path):
                return path
    return ""
