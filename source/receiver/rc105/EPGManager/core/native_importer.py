# -*- coding: utf-8 -*-
"""Native XMLTV -> Enigma2 EPG cache importer.

This module is independent from EPG-Importer.  Parsing/mapping can be unit tested
on a normal Python installation; the actual eEPGCache import is loaded lazily and
therefore only runs on a receiver.
"""
from __future__ import print_function

import calendar
import os
import re
from collections import defaultdict
from xml.etree import ElementTree as ET

from . import channel_mapper
from .logger import get_logger
from .mapping_store import MappingStore

log = get_logger(__name__)

_TZ_RE = re.compile(r"^([+-])(\d{2}):?(\d{2})$")


def parse_xmltv_time(value):
    """Return UTC epoch seconds for common XMLTV timestamps.

    Handles YYYYMMDDHHMMSS, optional timezone offsets (+0100/+01:00), and Z.
    """
    if not value:
        return None
    parts = str(value).strip().split()
    raw = parts[0]
    if len(raw) < 12:
        return None
    raw = raw[:14].ljust(14, "0")
    try:
        year = int(raw[0:4]); month = int(raw[4:6]); day = int(raw[6:8])
        hour = int(raw[8:10]); minute = int(raw[10:12]); second = int(raw[12:14])
        epoch = calendar.timegm((year, month, day, hour, minute, second, 0, 0, 0))
    except Exception:
        return None

    if len(parts) > 1:
        tz = parts[1].strip()
        if tz.upper() == "Z":
            return int(epoch)
        match = _TZ_RE.match(tz)
        if match:
            sign = 1 if match.group(1) == "+" else -1
            offset = (int(match.group(2)) * 60 + int(match.group(3))) * 60
            epoch -= sign * offset
    return int(epoch)


def _first_text(elem, tag):
    for node in elem.findall(tag):
        if node.text:
            return node.text.strip()
    return ""


def _category_code(text):
    """Small conservative DVB content-nibble approximation.

    0 means unknown/general and is accepted by eEPGCache.  Using a small map
    avoids incorrectly categorising content when providers use free-form XMLTV
    categories.
    """
    value = (text or "").lower()
    if any(w in value for w in ("sport", "football", "soccer", "tennis")):
        return 0x40
    if any(w in value for w in ("news", "journal", "actualité", "actualite")):
        return 0x20
    if any(w in value for w in ("movie", "film", "cinema")):
        return 0x10
    if any(w in value for w in ("kids", "children", "cartoon", "enfant")):
        return 0x50
    if any(w in value for w in ("documentary", "documentaire")):
        return 0xA0
    return 0


def _map_key(source_id, channel_id):
    return "%s::%s" % (str(source_id or "").lower(), str(channel_id or "").lower())

def _local_tag(tag):
    """Return an XML local-name, accepting providers that use namespaces."""
    value = str(tag or "")
    return value.split("}", 1)[-1] if "}" in value else value


def build_mapping(epg_dir, bouquet_dir=channel_mapper.BOUQUET_DIR, min_score=82, store=None, adaptive=True, source_ids=None):
    """Build source-aware XMLTV -> service mapping.

    v6.1 keeps source_id in the key so identical channel IDs from different
    providers cannot overwrite each other.  The legacy channel-id-only key is
    also populated when it is unambiguous for backward compatibility.
    """
    store = store or MappingStore()
    epg_channels = channel_mapper.list_epg_channels(epg_dir=epg_dir)
    if source_ids:
        selected = set(str(x) for x in source_ids)
        aliases = {"local_medi1tv":"medi1tv", "local_chada_2m":"chada_2m", "local_snrt":"snrt",
                   "local_bein_sports":"bein_sports", "local_arryadia":"arryadia"}
        selected |= set(aliases.get(x, x) for x in list(selected))
        epg_channels = [x for x in epg_channels if x.get("source_id") in selected]
    catalog = channel_mapper.scan_bouquets(bouquet_dir=bouquet_dir)
    results = channel_mapper.smart_match_channels(epg_channels, catalog, min_score=min_score, store=store)
    mapping = defaultdict(list)
    legacy_seen = {}
    for item in results:
        sid = item.get("source_id")
        cid = item.get("channel_id")
        refs = []
        for match in item.get("matches", []):
            ref = match.get("ref")
            if ref and ref not in refs:
                refs.append(ref)
        if refs:
            mapping[_map_key(sid, cid)] = refs
            key = str(cid or "").lower()
            if key not in legacy_seen:
                legacy_seen[key] = refs
            elif legacy_seen[key] != refs:
                legacy_seen[key] = None
    for key, refs in legacy_seen.items():
        if refs:
            mapping[key] = refs
    return results, dict(mapping)



def preflight(epg_dir, bouquet_dir=channel_mapper.BOUQUET_DIR, source_ids=None,
              only_iptv=False, min_score=94, adaptive=True):
    """Fast diagnostics before an import starts."""
    files = list(channel_mapper.iter_source_xml_files(epg_dir, source_ids=source_ids))
    info = {
        "ok": False, "files": len(files), "selected_sources": len(set(source_ids or [])),
        "readable_files": 0, "empty_files": 0, "xml_errors": 0, "mapped_channels": 0,
        "events_sampled": 0, "warnings": [], "errors": [],
    }
    if not files:
        info["errors"].append("No usable local XMLTV file is available in the EPG directory.")
        return info
    for _sid, _name, path in files:
        try:
            size = os.path.getsize(path)
            if size <= 32:
                info["empty_files"] += 1
                continue
            info["readable_files"] += 1
            # Parse only enough to prove that the document contains programmes.
            seen = 0
            for _event, elem in ET.iterparse(path, events=("end",)):
                if elem.tag == "programme":
                    seen += 1
                    info["events_sampled"] += 1
                    elem.clear()
                    if seen >= 5:
                        break
                else:
                    elem.clear()
        except ET.ParseError:
            info["xml_errors"] += 1
        except Exception as exc:
            info["warnings"].append("%s: %s" % (_name, exc))
    try:
        _rows, mapping = build_mapping(epg_dir, bouquet_dir=bouquet_dir, min_score=min_score, adaptive=adaptive, source_ids=source_ids)
        keys = [k for k in mapping if "::" in k]
        info["mapped_channels"] = len(keys)
    except Exception as exc:
        info["warnings"].append("Mapping scan: %s" % exc)
    if info["empty_files"]:
        info["warnings"].append("%d XMLTV file(s) are empty" % info["empty_files"])
    if info["xml_errors"]:
        info["warnings"].append("%d XMLTV file(s) are malformed" % info["xml_errors"])
    if info["mapped_channels"] == 0:
        info["warnings"].append("No channels are currently mapped")
    info["ok"] = info["readable_files"] > 0 and info["xml_errors"] < info["files"]
    return info


def import_event_compat(cache, service_ref, event):
    """Import one XMLTV event using the same call shape as EPG Import.

    OE-Alliance EPG Import calls ``epgcache.importEvents(service_ref, (event,))``
    for each parsed event.  Keeping the service reference as a plain string and
    the event container to a single tuple avoids SWIG/image-specific crashes
    seen when passing a tuple of service strings or very large event batches.
    """
    ref = str(service_ref)
    event = tuple(event)
    first_error = None
    if hasattr(cache, "importEvents"):
        try:
            cache.importEvents(ref, (event,))
            return "importEvents"
        except Exception as exc:
            first_error = exc
    if hasattr(cache, "importEvent"):
        try:
            try:
                from enigma import eServiceReference
                legacy_ref = eServiceReference(ref)
            except Exception:
                legacy_ref = ref
            cache.importEvent(legacy_ref, (event,))
            return "importEvent"
        except Exception as exc:
            if first_error is None:
                first_error = exc
    raise first_error or RuntimeError("No compatible Enigma2 EPG import API")

