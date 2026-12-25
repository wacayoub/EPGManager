# -*- coding: utf-8 -*-
"""rc109: the usual name and the logo of a satellite position.

rc119: the plugin brings the logo of the operator, made for a dark card and
without the position, which the card already shows. For the other positions the
logo comes from the receiver (piconSat folder). Nothing is downloaded.
"""
from __future__ import print_function

import os

from .source_logo import ROOTS

NAMES = {-300: "Hispasat", -150: "Telstar 12", -80: "Eutelsat 8W", -70: "Nilesat", -73: "Nilesat", -50: "Eutelsat 5W",
         -40: "Amos", -8: "Thor", 19: "BulgariaSat", 30: "Eutelsat 3", 48: "Astra 4A", 49: "Astra 4A", 70: "Eutelsat 7",
         90: "Eutelsat 9", 100: "Eutelsat 10", 130: "Hotbird", 160: "Eutelsat 16", 192: "Astra 1", 215: "Eutelsat 21",
         235: "Astra 3", 255: "Es'hail", 260: "Badr", 282: "Astra 2", 284: "Astra 2", 305: "Arabsat 5A", 315: "Astra 5",
         330: "Eutelsat 33", 360: "Eutelsat 36", 390: "Hellas Sat", 420: "Türksat", 450: "Azerspace", 460: "Azerspace",
         520: "TürkmenÄlem", 525: "Yahsat", 549: "Yamal", 685: "Intelsat 20", 750: "ABS", 800: "Express",
         -450: "Intelsat 14", -248: "Alcomsat 1", -245: "Alcomsat 1", -345: "Intelsat 35e", -220: "SES-4", -140: "Express", 500: "Türksat 4B", 515: "Belintersat",
         530: "Express", 660: "Intelsat 17", 705: "Eutelsat 70"}

ICONS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "icons", "satellites")
OPERATORS = {
    "abs": (-30, 749, 750), "alcomsat": (-245, -248), "amos": (-40,), "arabsat": (260, 305), "astra": (48, 49, 192, 235, 282, 284, 315),
    "azercosmos": (450, 460), "belintersat": (515,), "bulgariasat": (19,), "eshailsat": (255,),
    "eutelsat": (-125, -80, -50, 30, 31, 70, 90, 100, 160, 215, 216, 330, 360, 705),
    "gazprom": (490, 549, 550, 900), "hellassat": (390,), "hispasat": (-610, -300), "hotbird": (130,),
    "intelsat": (-580, -555, -530, -450, -430, -345, -315, -275, -180, 600, 620, 660, 685),
    "intersputnik": (-140, -110, 400, 530, 800, 965, 1400), "nilesat": (-73, -70), "ses": (-220, -200, 50, 570),
    "telenor": (-10, -9, -8), "telesat": (-630, -375, -150), "turkmenalem": (520,), "turksat": (310, 420, 500), "yahsat": (525,)}
OPERATOR = dict((place, name) for name, places in OPERATORS.items() for place in places)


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
    """Path of the logo: ours, else the one of this receiver, "" without any."""
    value = tenths(orbital)
    if value is None:
        return ""
    ours = os.path.join(ICONS, OPERATOR.get(value, "") + ".png")
    if value in OPERATOR and exists(ours):
        return ours
    stem = "%02d%s" % (abs(value), "W" if value < 0 else "E")
    for root in roots:
        for ending in (".png", ".PNG"):
            path = "%s/piconSat/%s%s" % (root, stem, ending)
            if exists(path):
                return path
    return ""
