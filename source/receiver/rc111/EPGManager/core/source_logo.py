# -*- coding: utf-8 -*-
"""rc107: the real logo of a guide source, from the picons of the receiver.

Nothing is downloaded and no logo is shipped with the plugin. A receiver
without picons shows a film reel.
"""
from __future__ import print_function

import os

ROOTS = ("/usr/share/enigma2", "", "/media/hdd", "/media/usb", "/media/mmc", "/data")

# source id: (names in the provider picons, channels that show the brand)
_ID = "ext_epgscrapers_"
LOGOS = {
    _ID + "morocco": (("SNRT",), ("laayoune", "alaoula.ma", "alaoulainter.ma")),
    _ID + "bein": (("BEIN", "BEIN SPORTS"), ("beinsports1.qa@mena", "beinmena.beinsports1")),
    _ID + "osn": (("OSN", "OSN SHOWTIME"), ("osnmoviespremiere.ae@sd", "osnyahala.ae@sd")),
    _ID + "dubaiplus": ((), ("dubaitv.ae@sd",)),
    _ID + "aljazeera": ((), ("aljazeera.qa@arabic", "aljazeera.qa@sd")),
    _ID + "shahid": (("MBC",), ("mbc1.ae@sd", "mbc1.ae")),
    _ID + "rotana": (("ROTANA",), ("rotanacinemaegypt.eg@sd", "rotanacinemaksa.sa@sd", "rotanacinema.sa@sd")),
}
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


def picon(ref, roots=ROOTS, exists=os.path.isfile):
    """Path of the picon of a channel, "" when the receiver has none. The
    receiver's own rules come first: they know the folder the user chose."""
    try:
        from Components.Renderer.Picon import getPiconName
        path = getPiconName(str(ref))
        if path and exists(path) and "default" not in os.path.basename(path):
            return path
    except Exception:
        pass
    return next((path for name in picon_names(ref) for root in roots
                 for path in ("%s/picon/%s" % (root, name),) if exists(path)), "")


def find(source_id, mappings, roots=ROOTS, exists=os.path.isfile):
    """Path of the logo for one source, or "" when the receiver has none.
    ``mappings()`` gives {"source::channel": {"refs": [...]}}; it is only
    called when it is needed."""
    providers, channels = LOGOS.get(source_id, ((), ()))
    return _channel_logo(channels, mappings, roots, exists) or _provider_logo(providers, roots, exists) \
        if source_id in CHANNEL_FIRST else \
        _provider_logo(providers, roots, exists) or _channel_logo(channels, mappings, roots, exists)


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
