# -*- coding: utf-8 -*-
"""rc107: the real logo of a guide source, from the picons of the receiver.

Nothing is downloaded. The plugin brings the logos of the three services that
are no channel: no picon set has them.
"""
from __future__ import print_function

import os
import re

from . import picon_names as names_of_picons, picon_shape

_COPIES = {}                 # IPTV channel: satellite channels with the same guide
ROOTS = ("/usr/share/enigma2", "", "/media/hdd", "/media/usb", "/media/mmc", "/data")

# source id: (names in the provider picons, channels that show the brand)
_ID = "ext_epgscrapers_"
OWN = dict((_ID + name, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "icons", "logos", name + ".png"))
           for name in ("elcinema", "starzplay", "stctv"))
LOGOS = {
    _ID + "alkass": (("ALKASS SPORTS CHANNELS",), ("alkassone.qa@sd",)),
    _ID + "tabie": (("QATAR TV",), ("qatartelevision.qa@sd",)),
    _ID + "tunisiatv": ((), ("elwatania1.tn@sd",)),
    _ID + "morocco": (("SNRT",), ("laayoune", "alaoula.ma", "alaoulainter.ma")),
    _ID + "bein": (("BEIN", "BEIN SPORTS"), ("beinsports1.qa@mena", "beinmena.beinsports1")),
    _ID + "osn": (("OSN", "OSN SHOWTIME"), ("osnmoviespremiere.ae@sd", "osnyahala.ae@sd")),
    _ID + "dubaiplus": ((), ("dubaitv.ae@sd",)),
    _ID + "aljazeera": ((), ("aljazeera.qa@arabic", "aljazeera.qa@sd")),
    _ID + "shahid": (("MBC",), ("mbc1.ae@sd", "mbc1.ae")),
    _ID + "rotana": (("ROTANA",), ("rotanacinemaegypt.eg@sd", "rotanacinemaksa.sa@sd", "rotanacinema.sa@sd")),
}
# A channel with the brand, for a receiver that has no link to the source yet.
BY_NAME = dict((_ID + k, v) for k, v in (
    ("alkass", "Alkass One"), ("tabie", "Qatar TV"), ("tunisiatv", "Tunisia NAT 1"), ("morocco", "Laayoune"), ("bein", "beIN Sports 1"),
    ("dubaiplus", "Dubai TV"), ("aljazeera", "Al Jazeera"), ("shahid", "MBC 1"), ("rotana", "Rotana Cinema KSA")))
# Services whose own channels are not on satellite: they get the brand.
_BRANDS = (("starzplay", _ID + "starzplay"), ("stc tv", _ID + "stctv"))
# The channel logo is nicer than the provider one for these.
CHANNEL_FIRST = (_ID + "shahid",)


def picon_names(ref):
    """File names Enigma2 uses for a service, also for an IPTV copy of it."""
    parts = str(ref).split(":")
    if len(parts) < 10:
        return []
    names = []
    for kind in (parts[2], "1", "19", "16"):
        name = "_".join(["1", "0", kind] + parts[3:10]).upper() + ".png"
        if name not in names:
            names.append(name)
    return names


def _key(ref):
    return ":".join(str(ref).split(":")[:11]).lower()


def of_another(path, ref):
    """True when the picture is named after another channel: for IPTV channels
    some receivers always answer with the same one."""
    name = os.path.basename(str(path))
    return bool(re.match(r"\d+_\d+_[0-9A-Fa-f]+_", name)) and name.upper() not in [n.upper() for n in picon_names(ref)]


def learn(mappings):
    """IPTV copies have no picon: remember the satellite channels with the same
    guide, their logo is the right one."""
    found = {}
    for row in (mappings or {}).values():
        refs = [str(r) for r in (row or {}).get("refs") or []]
        dvb = [r for r in refs if "%3a" not in r.lower() and "://" not in r][:8]
        if dvb:
            found.update((_key(r), dvb) for r in refs if r not in dvb)
    _COPIES.clear()
    _COPIES.update(found)
    return True


def picon(ref, name="", roots=ROOTS, exists=os.path.isfile):
    """Path of the picon of a channel, "" when the receiver has none."""
    return picon_shape.known(_by_numbers(ref, name, roots, exists), name)


def checked(ref, name):
    """The same for a worker thread: a picon of another channel is replaced."""
    return picon_shape.check(_by_numbers(ref, name, ROOTS, os.path.isfile), name, ROOTS)


def _by_numbers(ref, name, roots, exists):
    path = _picon(ref, roots, exists)
    return path or next((p for p in (_picon(r, roots, exists) for r in _COPIES.get(_key(ref), ())) if p), "") or \
        named(name, roots=roots, exists=exists)


def named(*names, **options):
    """The picon of the satellite channel with one of these names."""
    roots, exists = options.get("roots", ROOTS), options.get("exists", os.path.isfile)
    for name in names:
        path = names_of_picons.find(name, lambda ref: _picon(ref, roots, exists))
        if path:
            return path
    title = str(names[0] or "").lower() if names else ""
    brand = next((OWN[sid] for start, sid in _BRANDS if title.startswith(start)), "")
    return brand if brand and exists(brand) else ""


def _picon(ref, roots, exists):
    """The receiver's own rules come first: they know the folder the user chose."""
    try:
        from Components.Renderer.Picon import getPiconName
        path = getPiconName(str(ref))
        if path and exists(path) and "default" not in os.path.basename(path) and not of_another(path, ref):
            return path
    except Exception:
        pass
    return next((path for name in picon_names(ref) for root in roots
                 for path in ("%s/picon/%s" % (root, name),) if exists(path)), "")


def find(source_id, mappings, roots=ROOTS, exists=os.path.isfile):
    """Path of the logo for one source, or "" when the receiver has none.
    ``mappings()`` gives {"source::channel": {"refs": [...]}}; it is only
    called when it is needed."""
    if exists(OWN.get(source_id, "")):
        return OWN[source_id]
    providers, channels = LOGOS.get(source_id, ((), ()))
    return _channel_logo(channels, mappings, roots, exists) or _provider_logo(providers, roots, exists) \
        if source_id in CHANNEL_FIRST else \
        _provider_logo(providers, roots, exists) or _channel_logo(channels, mappings, roots, exists) or \
        named(BY_NAME.get(source_id, ""), roots=roots, exists=exists)


def _provider_logo(providers, roots, exists):
    for name in providers:
        for root in roots:
            path = "%s/piconProv/%s.png" % (root, name)
            if exists(path):
                return path
    return ""


def _channel_logo(channels, mappings, roots, exists):
    if not channels:
        return ""
    refs = {}
    for key, row in (mappings() or {}).items():
        channel = str(key).split("::", 1)[-1].lower()
        if channel in channels:
            refs.setdefault(channel, []).extend((row or {}).get("refs") or [])
    for channel in channels:
        for ref in refs.get(channel, [])[:80]:
            for name in picon_names(ref):
                for root in roots:
                    path = "%s/picon/%s" % (root, name)
                    if exists(path):
                        return path
    return ""
