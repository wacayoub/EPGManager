# -*- coding: utf-8 -*-
"""Zero-preflight Native EPGImport path used by Import All.

Remote feeds are handed directly to the installed OE-Alliance EPGImport
engine. Local EPGManager generators use their already prepared XML file.
The direct runner itself remains mapping-read-only: it consumes persistent
Service-Reference maps and MappingStore manual locks exactly as saved. RC9 may
auto-prepare a missing first-use source *before* this runner is constructed; once
here, Import All never rebuilds or republishes mapping ownership.
"""
from __future__ import print_function
import os
import time
import threading
from xml.etree import ElementTree as ET

from . import channel_mapper, channel_registry, source_catalog, srp_channel_map, source_priority, source_fast_status, source_variant_policy, external_sources, source_channel_cache, native_importer
from . import programme_feed_policy, service_epg_sanitizer, precision_match_engine, openepg_arabic_overlay, epg_priority_guard
from .native_epgimport_bridge import (EPGImportLocalRunner, LocalEPGSource, _source_aliases,
                                      CountingEPGCacheProxy, _load_epgimport_class, load_rytec_native_source)
from .logger import get_logger

log = get_logger(__name__)

_MAP_FILE_CACHE = {}
_CANON_REF_CACHE = {}


def _canon_ref(ref):
    """Canonicalize hot-path ServiceRefs once per Enigma2 process.

    The same receiver refs can occur hundreds of thousands of times across
    selected source maps.  canonical_service_ref() performs IPTV classification,
    splitting and upper-casing every time; caching the result is both safe and a
    major RC20 CPU reduction.
    """
    raw = str(ref or "").strip()
    if not raw:
        return ""
    cached = _CANON_REF_CACHE.get(raw)
    if cached is not None:
        return cached
    value = channel_registry.canonical_service_ref(raw) or raw
    if len(_CANON_REF_CACHE) >= 100000:
        _CANON_REF_CACHE.clear()
    _CANON_REF_CACHE[raw] = value
    return value


def _store_rows(store):
    """Get one read-only MappingStore snapshot without copying 75k+ rows."""
    if store is None:
        return {}
    try:
        getter = getattr(store, "all_readonly", None)
        if getter is not None:
            rows = getter()
        else:
            rows = store.all()
        return rows if isinstance(rows, dict) else {}
    except Exception:
        return {}


_STRICT_KEY_CACHE = {}


def _strict_service_key(name):
    """Identity for duplicate DVB expansion: semantic feed stays significant.

    rc83: a pure function of the name, memoised. RC82 recomputed it for every
    seed ref of every source (about 200k calls, a fifth of the plan time).
    """
    cache_key = str(name or "")
    cached = _STRICT_KEY_CACHE.get(cache_key)
    if cached is not None:
        return cached
    value = _strict_service_key_uncached(name)
    if len(_STRICT_KEY_CACHE) >= 100000:
        _STRICT_KEY_CACHE.clear()
    _STRICT_KEY_CACHE[cache_key] = value
    return value


def _strict_service_key_uncached(name):
    try:
        family, variant = programme_feed_policy._known_family_variant(name)
    except Exception:
        family = variant = ""
    if family:
        return "family:%s:%s" % (family, variant or "base")
    try:
        tokens = programme_feed_policy._tokens(name)
        technical = set(programme_feed_policy._TECHNICAL)
    except Exception:
        tokens = str(name or "").casefold().split(); technical = set()
    tokens = [x for x in tokens if x not in technical]
    return "name:" + " ".join(tokens) if tokens else ""


def _equivalent_registry_index():
    """Build one receiver-only reference index for fast Import All.

    8.1.6 includes both DVB Reception Lists and IPTV bouquets in ``by_ref``.
    The strict equivalent-name expansion remains SAT-only.  This is important:
    provider-wide channels.xml files can contain tens of thousands of Service
    References which do not exist on this receiver.  Import All must never spend
    CPU validating or importing those foreign references.
    """
    try:
        sat_rows, _rebuilt = channel_registry.load_satellite_registry(force=False)
    except Exception:
        sat_rows = []
    try:
        iptv_rows, _rebuilt = channel_registry.load_iptv_registry(force=False)
    except Exception:
        iptv_rows = []
    by_ref, by_key = {}, {}
    for service in list(sat_rows or []) + list(iptv_rows or []):
        raw = str((service or {}).get("ref") or "").strip()
        if not raw:
            continue
        cref = _canon_ref(raw)
        by_ref[cref] = service
        if channel_mapper.classify_service_ref(raw) == "IPTV":
            continue
        key = _strict_service_key((service or {}).get("clean_name") or (service or {}).get("name"))
        if not key:
            continue
        try:
            sat = programme_feed_policy.satellite_family((service or {}).get("orbital"))
        except Exception:
            sat = "UNKNOWN"
        by_key.setdefault((sat, key), []).append(service)
    return by_ref, by_key


def _expand_equivalent_refs(mapping, registry_index):
    """Add strict same-feed receiver duplicates after ownership selection."""
    by_ref, by_key = registry_index or ({}, {})
    if not by_ref or not by_key:
        return {k: list(v) for k, v in (mapping or {}).items()}, 0
    out, added = {}, 0
    equiv_cache = {}
    for cid, refs in (mapping or {}).items():
        keep = []
        seen = set()
        seeds = []
        for ref in refs or []:
            raw = str(ref or "").strip()
            if not raw or raw in seen:
                continue
            seen.add(raw)
            keep.append(raw)
            seeds.append(_canon_ref(raw))
        for cref in seeds:
            candidates = equiv_cache.get(cref)
            if candidates is None:
                candidates = []
                service = by_ref.get(cref)
                if service is not None:
                    key = _strict_service_key((service or {}).get("clean_name") or (service or {}).get("name"))
                    try:
                        sat = programme_feed_policy.satellite_family((service or {}).get("orbital"))
                    except Exception:
                        sat = "UNKNOWN"
                    for candidate in by_key.get((sat, key)) or []:
                        raw = str((candidate or {}).get("ref") or "").strip()
                        if raw:
                            candidates.append(raw)
                equiv_cache[cref] = candidates
            for raw in candidates:
                if raw not in seen:
                    seen.add(raw)
                    keep.append(raw)
                    added += 1
        if keep:
            out[str(cid)] = keep
    return out, added



def _filter_semantic_ref_conflicts(mapping, registry_index, source=None):
    """Drop automatic channel-id -> SRP rows that violate programme-feed identity.

    This is the final defense after every mapper/provider cache.  It deliberately
    runs before manual overrides, so a user manual mapping remains authoritative.
    Opaque provider IDs pass; only proven family/feed conflicts are rejected.
    """
    by_ref = (registry_index or ({}, {}))[0] or {}
    if not by_ref:
        return {k:list(v) for k,v in (mapping or {}).items()}, []
    out, rejected = {}, []
    for cid, refs in (mapping or {}).items():
        keep=[]
        for ref in refs or []:
            raw=str(ref or '').strip()
            if not raw:
                continue
            if channel_mapper.classify_service_ref(raw) == 'IPTV':
                if raw not in keep: keep.append(raw)
                continue
            cref=_canon_ref(raw)
            service=by_ref.get(cref)
            if service is None:
                if raw not in keep: keep.append(raw)
                continue
            try:
                allowed, reason, _local_fb = programme_feed_policy.feed_compatible_with_source(
                    service, candidate_name=str(cid or ''), display_name=str(cid or ''), source=source)
            except Exception:
                allowed, reason = False, 'semantic guard exception'
            if not allowed:
                rejected.append({'channel_id':str(cid),'ref':raw,'service':str(service.get('name') or ''),'reason':str(reason or '')})
                continue

            # beta121 final source-context firewall for generated maps.  Old
            # channels.xml files can survive package upgrades; therefore Import
            # All must not trust a stale 2M->Egypt or Al Aoula->Belgium SRP just
            # because the file predates the new matcher. Provider-owned native
            # SRP maps pass ``source=None`` and remain authoritative.
            if source is not None:
                try:
                    route_ok, _route_score, route_reason = programme_feed_policy.route(
                        service, source, {'channel_id': str(cid or ''), 'display_name': str(cid or '')})
                except Exception:
                    route_ok, route_reason = False, 'source-context guard exception'
                if not route_ok:
                    rejected.append({'channel_id':str(cid),'ref':raw,'service':str(service.get('name') or ''),
                                     'reason':str(route_reason or 'source-context mismatch')})
                    continue
                try:
                    verdict = precision_match_engine.evaluate(
                        service, source, {'source_id': str(source_catalog.mapping_source_id(source) or ''),
                                          'channel_id': str(cid or ''), 'display_name': str(cid or '')}, balanced=True)
                except Exception as exc:
                    verdict = {'auto': False, 'reason': 'precision filter error: %s' % exc}
                if not verdict.get('auto'):
                    rejected.append({'channel_id':str(cid),'ref':raw,'service':str(service.get('name') or ''),
                                     'reason':str(verdict.get('reason') or 'not precision-proven')})
                    continue
            if raw not in keep:
                keep.append(raw)
        if keep:
            out[str(cid)] = keep
    return out, rejected


def _dvb_triplet(ref):
    """Parse Service Reference to eEPGCache.flushEPG(sid,onid,tsid)."""
    raw = str(ref or "").strip()
    if not raw or channel_mapper.classify_service_ref(raw) == "IPTV":
        return None
    parts = raw.split(":")
    if len(parts) < 6:
        return None
    try:
        return int(parts[3], 16), int(parts[5], 16), int(parts[4], 16)
    except Exception:
        return None


# Titles that sources send when they have no schedule. A channel without a
# guide is better: the broadcaster's own guide stays, and nobody is misled.
NO_SCHEDULE = frozenset((
    u"\u062c\u062f\u0648\u0644 \u0627\u0644\u0628\u0631\u0627\u0645\u062c \u063a\u064a\u0631 \u0645\u062a\u0627\u062d",  # "programme schedule not available" (Shahid)
    "programme schedule not available", "program schedule not available", "schedule not available",
    "no programme information", "no program information", "no information available", "no epg available"))


def is_no_schedule(event):
    return len(event) > 2 and str(event[2] or "").strip().casefold() in NO_SCHEDULE


class FirstWriteFlushProxy(CountingEPGCacheProxy):
    """Flush stale events for one DVB service only when fresh events exist.

    This is deliberately first-write, not pre-import: a dead/empty source can
    never blank a working service.  One runner tracks triplets globally, so a
    second selected source can merge additional events without flushing the
    first source again. IPTV refs are never selectively flushed.
    """
    def __init__(self, cache, enabled=False, days=0):
        CountingEPGCacheProxy.__init__(self, cache)
        # rc105: "Days of guide" of Settings. Programmes that start later are
        # not written, which keeps the guide and the memory small.
        self.last_start = self._now + int(days) * 86400 if days else None
        self.too_far = self.no_schedule = 0
        self.selective_flush_enabled = bool(enabled and hasattr(cache, "flushEPG"))
        self.flushed_triplets = set()
        self.flush_failures = 0

    def _flush_services(self, services):
        if not self.selective_flush_enabled:
            return
        values = services if isinstance(services, (list, tuple, set)) else [services]
        for ref in values:
            triplet = _dvb_triplet(ref)
            if not triplet or triplet in self.flushed_triplets:
                continue
            try:
                self._cache.flushEPG(*triplet)
                self.flushed_triplets.add(triplet)
            except Exception:
                self.flush_failures += 1
                if self.flush_failures <= 4:
                    log.exception("Selective eEPGCache flush failed for %s", ref)

    def _near(self, events):
        """The real programmes that start within the days the user asked for."""
        if not events:
            return events
        try:
            if isinstance(events[0], (int, float)):
                real = () if is_no_schedule(events) else events
            else:
                real = type(events)(e for e in events if not is_no_schedule(e))
                self.no_schedule += len(events) - len(real)
            events = real
        except Exception:
            pass
        if self.last_start is None or not events:
            return events
        try:
            if isinstance(events[0], (int, float)):  # one event, not a list
                keep = events if float(events[0]) <= self.last_start else ()
                self.too_far += 0 if keep else 1
                return keep
            keep = [e for e in events if float(e[0]) <= self.last_start]
        except Exception:
            return events
        self.too_far += len(events) - len(keep)
        return events if len(keep) == len(events) else type(events)(keep)

    def importEvents(self, services, events):
        events = self._near(events)
        if not events:
            return None
        self._flush_services(services)
        return CountingEPGCacheProxy.importEvents(self, services, events)

    def importEvent(self, service, events):
        events = self._near(events)
        if not events:
            return None
        self._flush_services(service)
        return CountingEPGCacheProxy.importEvent(self, service, events)


def _direct_row(index, source_id):
    rows = index.get("sources") or {}
    for alias in _source_aliases(source_id):
        row = rows.get(alias) or rows.get(str(alias).lower())
        if row:
            return row
    return None


def _channel_items_for(row, only_iptv=False):
    path = str((row or {}).get("map_path") or "")
    if not path or not os.path.isfile(path):
        return {}
    # beta54: parsing the same channels.xml files on every Import Source/All
    # wastes CPU. Cache by mtime+size; any map rebuild invalidates naturally.
    try:
        st = os.stat(path)
        sig = (int(st.st_mtime), int(st.st_size), bool(only_iptv))
    except Exception:
        sig = None
    cached = _MAP_FILE_CACHE.get(path) if sig is not None else None
    if cached and cached[0] == sig:
        # Callers treat this mapping as immutable and immediately build a pruned
        # result.  Returning the cached object avoids cloning tens of thousands
        # of lists on every Import All.
        return cached[1]
    parsed = srp_channel_map.parse_channels_xml(path)
    out = {}
    for channel_id, refs in (parsed or {}).items():
        clean = []
        for ref in refs or []:
            ref = str(ref or "").strip()
            if not ref:
                continue
            if only_iptv and channel_mapper.classify_service_ref(ref) != "IPTV":
                continue
            if ref not in clean:
                clean.append(ref)
        if clean:
            out[str(channel_id).lower()] = clean
    if sig is not None:
        # Keep the cache bounded on low-memory receivers.
        if len(_MAP_FILE_CACHE) >= 32 and path not in _MAP_FILE_CACHE:
            try:
                _MAP_FILE_CACHE.pop(next(iter(_MAP_FILE_CACHE)))
            except Exception:
                _MAP_FILE_CACHE.clear()
        _MAP_FILE_CACHE[path] = (sig, {k: list(v) for k, v in out.items()})
    return out


def _local_path(item, epg_dir):
    filename = str((item or {}).get("output_file") or "")
    if filename:
        return os.path.join(epg_dir, filename)
    mid = source_catalog.mapping_source_id(item)
    for fn, pair in channel_mapper.SOURCE_OUTPUT_FILES.items():
        if pair[0] == mid:
            return os.path.join(epg_dir, fn)
    return ""


def _manual_ref_targets(store, store_rows=None):
    """Return service-ref -> exact MANUAL (source_id, channel_id) targets.

    A manual source selection is not merely a provider preference.  It locks the
    receiver service to one exact XMLTV ID.  Import All must therefore suppress
    every competing automatic ID, including a second ID from the SAME source.
    """
    targets = {}
    if store is None:
        return targets
    rows = store_rows if isinstance(store_rows, dict) else _store_rows(store)
    for key, record in rows.items():
        if "::" not in str(key) or not isinstance(record, dict):
            continue
        if str(record.get("mode") or "").lower() != "manual":
            continue
        mid, cid = str(key).split("::", 1)
        target = (str(mid or "").strip().lower(), str(cid or "").strip().lower())
        if not target[0] or not target[1]:
            continue
        for ref in record.get("refs") or []:
            raw = str(ref or "").strip()
            if not raw:
                continue
            canon = _canon_ref(raw)
            for value in (raw, canon):
                if value:
                    targets.setdefault(str(value), set()).add(target)
    return targets


def _persisted_ref_targets(store, store_rows=None):
    """Return canonical service-ref -> persisted exact owner candidates."""
    targets = {}
    if store is None:
        return targets
    rows = store_rows if isinstance(store_rows, dict) else _store_rows(store)
    seen_by_ref = {}
    for key, record in rows.items():
        if "::" not in str(key) or not isinstance(record, dict):
            continue
        mid, cid = str(key).split("::", 1)
        mid = str(mid or "").strip().lower()
        cid = str(cid or "").strip().lower()
        if not mid or not cid:
            continue
        mode = str(record.get("mode") or "").strip().lower()
        candidate = {
            "source_id": mid,
            "channel_id": cid,
            "mode": mode,
            "confidence": int(record.get("confidence") or 0),
        }
        sig = (mid, cid, mode)
        for ref in record.get("refs") or []:
            raw = str(ref or "").strip()
            if not raw:
                continue
            canon = _canon_ref(raw)
            if not canon:
                continue
            seen = seen_by_ref.setdefault(canon, set())
            if sig in seen:
                continue
            seen.add(sig)
            targets.setdefault(canon, []).append(dict(candidate))
    return targets


def _persisted_target_rank(candidate, source_score):
    """Best-first deterministic lock rank for legacy duplicate saved owners."""
    candidate = candidate or {}
    mode = str(candidate.get("mode") or "").lower()
    if mode == "manual":
        cls = 3
    elif mode in ("auto-repair", "smartmatch-iptv", "smartmatch", "auto"):
        cls = 2
    else:
        cls = 1
    sid = str(candidate.get("source_id") or "").lower()
    return (cls, int(candidate.get("confidence") or 0), source_score,
            sid, str(candidate.get("channel_id") or ""))


def _without_sisters(parsed, chosen_map):
    """rc122: {source: {ID: services}} that the choices of the user pushed
    out of an ID. They stay with it when nobody else fills them."""
    lost = {}
    for mid, channels in (chosen_map or {}).items():
        for cid, refs in channels.items():
            saved = set(_canon_ref(ref) for ref in refs)
            rest = [ref for ref in (parsed.get(mid) or {}).get(cid) or [] if _canon_ref(ref) not in saved]
            if rest:
                lost.setdefault(mid, {})[cid] = rest
    return lost


def _join_sisters(parsed, sisters, registry_index, store, store_rows):
    """rc123: on its own satellites the ID keeps its place in the comparison
    with the other sources, as if the user had chosen nothing."""
    try:
        from . import loaded_guides
        closed = set(_canon_ref(ref) for ref in (store.blocked_refs() if store is not None else []) or [])
    except Exception:
        log.exception("The channels of a chosen ID could not be compared")
        return
    for rec in (store_rows or {}).values():
        if isinstance(rec, dict) and str(rec.get("mode") or "").lower() == "manual":
            closed.update(_canon_ref(ref) for ref in rec.get("refs") or [])
    receiver = (registry_index or ({}, {}))[0] or {}
    for mid, channels in sisters.items():
        for cid, refs in channels.items():
            for ref in refs:
                canon = _canon_ref(ref)
                if canon not in closed and channel_mapper.classify_service_ref(ref) != "IPTV" and \
                        loaded_guides.near(receiver.get(canon), cid):
                    parsed.setdefault(mid, {}).setdefault(cid, []).append(ref)


def _fill_sisters(parsed, sisters, items, registry_index, source_meta, store, store_rows):
    """Give the pushed out services their ID back, only those without any
    guide. Returns the number of services."""
    if not sisters:
        return 0
    try:
        taken = set(_canon_ref(ref) for ref in (store.blocked_refs() if store is not None else []) or [])
    except Exception:
        log.exception("Could not read the removed channels")
        return 0
    for rec in (store_rows or {}).values():
        if isinstance(rec, dict) and str(rec.get("mode") or "").lower() == "manual":
            taken.update(_canon_ref(ref) for ref in rec.get("refs") or [])
    for channels in parsed.values():
        for refs in channels.values():
            taken.update(_canon_ref(ref) for ref in refs)
    free = {}
    for mid, channels in sisters.items():
        rows, _added = _expand_equivalent_refs(channels, registry_index)
        rows = dict((cid, [ref for ref in refs if _canon_ref(ref) not in taken]) for cid, refs in rows.items())
        rows = dict((cid, refs) for cid, refs in rows.items() if refs)
        meta = source_meta.get(mid) or {"trusted": True, "source": None}
        if rows and not meta.get("trusted"):
            rows, _rejected = _filter_semantic_ref_conflicts(rows, registry_index, source=meta.get("source"))
        if rows:
            free[mid] = rows
    if not free:
        return 0
    free, _stats = _fast_single_owner_maps(items, free, registry_index, store=store, store_rows=store_rows)
    count = 0
    for mid, channels in free.items():
        target = parsed.setdefault(mid, {})
        for cid, refs in channels.items():
            target.setdefault(cid, []).extend(refs)
            count += len(refs)
    return count


def _merge_manual_overrides(parsed, store, only_iptv=False, store_rows=None):
    """Overlay explicit manual mappings onto prepared source maps.

    The frozen Native bridge only falls back to MappingStore when a whole
    source has no channels map. Once SRP Master exists, manual rows therefore
    need to be merged here so manual remains absolute even for populated maps.
    """
    if store is None:
        return parsed
    rows = store_rows if isinstance(store_rows, dict) else _store_rows(store)
    for key, rec in rows.items():
        if not isinstance(rec, dict) or str(rec.get("mode") or "").lower() != "manual":
            continue
        try:
            mid, cid = str(key).split("::", 1)
        except ValueError:
            continue
        mid = str(mid or "").lower().strip(); cid = str(cid or "").lower().strip()
        if not mid or not cid:
            continue
        clean = []
        for ref in rec.get("refs") or []:
            ref = str(ref or "").strip()
            if not ref:
                continue
            if only_iptv and channel_mapper.classify_service_ref(ref) != "IPTV":
                continue
            if ref not in clean:
                clean.append(ref)
        if clean:
            parsed.setdefault(mid, {})[cid] = clean
    return parsed



def _merge_persisted_auto_overrides(parsed, store_rows, store=None, only_iptv=False,
                                    registry_index=None):
    """Project saved AUTO mappings into this import, even after SRP map rebuilds.

    Manual mappings already have an import-time overlay. AUTO records also need
    one: generated channels.xml files are disposable and can be rebuilt from the
    receiver registry, losing otherwise-correct AUTO ownership. This overlay is
    read-only (no changes to MappingStore or channels.xml).
    """
    if not isinstance(store_rows, dict) or not parsed:
        return parsed
    selected_mids = set(str(mid or "").strip().lower() for mid in parsed)
    receiver_by_ref = (registry_index or ({}, {}))[0] or {}
    manually_owned = set()
    for row in store_rows.values():
        if not isinstance(row, dict) or str(row.get("mode") or "").lower() != "manual":
            continue
        for ref in row.get("refs") or []:
            canon = _canon_ref(ref)
            if canon:
                manually_owned.add(canon)
    blocked = set()
    if store is not None:
        try:
            for ref in store.blocked_refs() or []:
                canon = _canon_ref(ref)
                if canon:
                    blocked.add(canon)
        except Exception:
            log.exception("Could not read blocked refs for AUTO import overlay")
            return parsed  # fail closed rather than resurrect an ignored channel

    for key, row in store_rows.items():
        if "::" not in str(key) or not isinstance(row, dict):
            continue
        mode = str(row.get("mode") or "").strip().lower()
        if mode not in ("auto", "auto-repair", "smartmatch", "smartmatch-iptv"):
            continue
        mid, cid = str(key).split("::", 1)
        mid = mid.strip().lower()
        cid = cid.strip().lower()
        # An OFF/unselected feed must never be silently added to Import All.
        if not mid or not cid or mid not in selected_mids:
            continue
        target = parsed[mid].setdefault(cid, [])
        seen = set(_canon_ref(ref) for ref in target)
        for ref in row.get("refs") or []:
            raw = str(ref or "").strip()
            canon = _canon_ref(raw)
            if not raw or not canon or canon in seen or canon in manually_owned or canon in blocked:
                continue
            if receiver_by_ref and canon not in receiver_by_ref:
                continue  # don't import to foreign or removed receiver services
            if only_iptv and channel_mapper.classify_service_ref(raw) != "IPTV":
                continue
            target.append(raw)
            seen.add(canon)
        if not target:
            parsed[mid].pop(cid, None)
    return parsed


def _prune_to_receiver_refs(mapping, registry_index):
    """Drop SRPs which are not present on this receiver before expensive work."""
    by_ref = (registry_index or ({}, {}))[0] or {}
    if not by_ref:
        return {k: list(v) for k, v in (mapping or {}).items()}, 0
    out = {}
    dropped = 0
    for cid, refs in (mapping or {}).items():
        keep = []
        seen = set()
        for ref in refs or []:
            raw = str(ref or "").strip()
            if not raw:
                continue
            cref = _canon_ref(raw)
            if cref not in by_ref:
                dropped += 1
                continue
            if raw not in seen:
                seen.add(raw)
                keep.append(raw)
        if keep:
            out[str(cid)] = keep
    return out, dropped


def _fast_single_owner_maps(items, parsed, registry_index, store=None, store_rows=None,
                            dead_claim=None, strength_claim=None):
    """Keep one exact source+XMLTV owner per receiver service, CPU-bounded.

    RC20 removes the RC19 quadratic persisted-owner fallback and avoids running
    source-priority scoring for services that already have a valid persisted
    MANUAL/Auto Repair/SmartMatch target.  With mapping health around 97%, this
    eliminates almost all expensive ranking work while preserving identical
    ownership semantics.
    """
    rows = list(items or [])
    item_by_mid = {}
    for item in rows:
        mid = str(source_catalog.mapping_source_id(item) or "").lower()
        if mid:
            item_by_mid[mid] = item
    receiver_by_ref = (registry_index or ({}, {}))[0] or {}
    rank_cache = {}
    # rc83: ownership_rank(item, service) == (source_tier(item) +
    # _preferred_source_bonus(item, service), source_sort_key(item)). The tier
    # and sort key depend on the source only and the bonus on the source plus
    # the service name/provider text, so cache those parts separately. Same
    # result as RC82, without ~450k repeated source_tier/sort_key calls.
    source_base_cache = {}
    bonus_cache = {}

    def _ownership_rank(mid, item, service):
        base = source_base_cache.get(mid)
        if base is None:
            base = (int(source_priority.source_tier(item)), source_catalog.source_sort_key(item))
            source_base_cache[mid] = base
        bkey = (mid, str(service.get("name") or ""), str(service.get("provider_name") or ""))
        bonus = bonus_cache.get(bkey)
        if bonus is None:
            bonus = int(source_priority._preferred_source_bonus(item, service))
            bonus_cache[bkey] = bonus
        return (base[0] + bonus, base[1])

    def owner_score(mid, cref):
        key = (str(mid or "").lower(), cref)
        cached = rank_cache.get(key)
        if cached is not None:
            return cached
        item = item_by_mid.get(key[0]) or {}
        service = receiver_by_ref.get(cref) or {}
        try:
            value = _ownership_rank(key[0], item, service)
        except Exception:
            value = (-1, ())
        rank_cache[key] = value
        return value

    # rc37: within one provider/source, prefer the XMLTV identity that best
    # matches the receiver service.  This prevents generic catch-all IDs such as
    # beINSports.qa@MENA from stealing beIN SPORTS 1/2/3 services.
    display_index = {}
    for mid, item in item_by_mid.items():
        sid = str((item or {}).get("id") or "")
        try:
            for row in source_channel_cache.get(sid) or []:
                cid = str((row or {}).get("channel_id") or "").strip().lower()
                if cid:
                    display_index[(mid, cid)] = str((row or {}).get("display_name") or cid)
        except Exception:
            pass
    # Names are a tie-breaker only. Cache by their actual inputs rather than
    # source/ref claims: dozens of shared Rytec maps repeat the same names.
    # Both caches are confined to this invocation; no user/cache files change.
    identity_score_cache = {}
    def identity_score(mid, cid, cref):
        service = receiver_by_ref.get(cref) or {}
        service_name = str(service.get("clean_name") or service.get("name") or "")
        label = display_index.get((str(mid or "").lower(), str(cid or "").lower())) or str(cid or "")
        key = (label, service_name)
        cached = identity_score_cache.get(key)
        if cached is not None:
            return cached
        try:
            value = int(channel_mapper._token_score(label, service_name) or 0)
        except Exception:
            value = 0
        identity_score_cache[key] = value
        return value

    def claim_score(mid, cid, cref):
        return (owner_score(mid, cref), identity_score(mid, cid, cref))

    # rc82: a direct-feed ID proven to have no future programmes (NO_EPG) must
    # not keep a service when another feed offers the same service with a
    # guide. UNKNOWN and non-direct sources count as live, so nothing changes
    # while the monitor has no verdict.
    dead_cache = {}
    if dead_claim is None:
        try:
            from . import github_direct_sync, source_quality
            monitor = github_direct_sync.load()
            # rc83: id_health() can only answer NO_EPG for a source with a
            # local quality profile or a GitHub monitor stem. Every other
            # source (Rytec, OpenEPG, epgshare: ~95% of claims) is UNKNOWN,
            # i.e. live, so skip the per-ID lookup for it entirely.
            judgeable = {}

            def can_be_dead(mid):
                known = judgeable.get(mid)
                if known is None:
                    try:
                        known = bool(github_direct_sync.source_stem(mid) or
                                     os.path.isfile(source_quality.path_for(mid)))
                    except Exception:
                        known = True
                    judgeable[mid] = known
                return known

            def dead_claim(mid, cid):
                if not can_be_dead(mid):
                    return False
                return bool(github_direct_sync.dead_id(mid, cid, data=monitor))
        except Exception:
            def dead_claim(mid, cid):
                return False

    def is_dead(mid, cid):
        key = (str(mid or "").lower(), str(cid or "").lower())
        cached = dead_cache.get(key)
        if cached is None:
            try:
                cached = bool(dead_claim(key[0], key[1]))
            except Exception:
                cached = False
            dead_cache[key] = cached
        return cached

    # rc85: guide strength. When several feeds carry a valid ID for the same
    # service, a clearly stronger guide wins before the fixed source ranking:
    # STRONG (>= 48 h) > GOOD (12-48 h, or unknown) > THIN (< 12 h) > EMPTY.
    # Same class -> the rc84 order (official/provider, then name) is unchanged.
    strength_cache = {}
    if strength_claim is None:
        try:
            from . import github_direct_sync as _gds, id_quality, source_quality as _sq
            strength_monitor = _gds.load()
            measurable = {}

            def can_measure(mid):
                known = measurable.get(mid)
                if known is None:
                    try:
                        known = bool(_gds.source_stem(mid) or os.path.isfile(_sq.path_for(mid)))
                    except Exception:
                        known = False
                    measurable[mid] = known
                return known

            def strength_claim(mid, cid):
                if not can_measure(mid):
                    return id_quality.GOOD
                return id_quality.strength(mid, cid, data=strength_monitor,
                                           profile_lookup=_sq.get_channel_cached)[0]
        except Exception:
            def strength_claim(mid, cid):
                return 1

    def guide_class(mid, cid):
        key = (str(mid or "").lower(), str(cid or "").lower())
        cached = strength_cache.get(key)
        if cached is None:
            try:
                cached = int(strength_claim(key[0], key[1]))
            except Exception:
                cached = 1
            strength_cache[key] = cached
        return cached

    def better_claim(mid, cid, cref, previous):
        if previous == (mid, cid):
            return False
        current_dead = is_dead(mid, cid)
        previous_dead = is_dead(previous[0], previous[1])
        if current_dead != previous_dead:
            return previous_dead
        current_class = guide_class(mid, cid)
        previous_class = guide_class(previous[0], previous[1])
        if current_class != previous_class:
            return current_class < previous_class
        current_owner = owner_score(mid, cref)
        previous_owner = owner_score(previous[0], cref)
        if current_owner != previous_owner:
            return current_owner > previous_owner
        return identity_score(mid, cid, cref) > identity_score(previous[0], previous[1], cref)

    mapping_rows = store_rows if isinstance(store_rows, dict) else _store_rows(store)
    persisted = _persisted_ref_targets(store, store_rows=mapping_rows)
    # Canonical lookup is enough: _persisted_ref_targets stores both raw and
    # canonical keys, so RC19's per-service full scan of every persisted row was
    # redundant and could become O(receiver_refs * mappings).
    persisted_exact = {}
    for ref_key, candidates in (persisted or {}).items():
        cref = _canon_ref(ref_key)
        bucket = persisted_exact.setdefault(cref, {})
        for cand in candidates or []:
            sid = str((cand or {}).get("source_id") or "").lower()
            cid = str((cand or {}).get("channel_id") or "").lower()
            if not sid or not cid:
                continue
            sig = (sid, cid)
            prev = bucket.get(sig)
            if prev is None or _persisted_target_rank(cand, claim_score(sid, cid, cref)) > \
                    _persisted_target_rank(prev, claim_score(sid, cid, cref)):
                bucket[sig] = cand

    auto_winner = {}
    locked_target = {}
    unresolved_persisted = set()
    claims = 0

    # Pass 1: validate exact persisted targets with dictionary lookups. Services
    # with no persisted candidates can choose their fallback winner immediately.
    for mid, channels in (parsed or {}).items():
        lmid = str(mid or "").lower()
        for cid, refs in (channels or {}).items():
            lcid = str(cid or "").lower()
            for ref in refs or []:
                raw = str(ref or "").strip()
                if not raw:
                    continue
                claims += 1
                cref = _canon_ref(raw)
                exact = persisted_exact.get(cref)
                if exact:
                    cand = exact.get((lmid, lcid))
                    if (cand is not None and str(cand.get("mode") or "").lower() != "manual"
                            and (is_dead(lmid, lcid) or guide_class(lmid, lcid) >= 2)):
                        # rc82: an automatic saved owner without programmes
                        # competes again; the fallback pass below prefers a
                        # live claim and keeps this one if nothing better exists.
                        # rc85: so does one with a THIN guide (< 12 h ahead).
                        unresolved_persisted.add(cref)
                        continue
                    if cand is not None:
                        prev_target = locked_target.get(cref)
                        if prev_target is None:
                            locked_target[cref] = (lmid, lcid, cand)
                        else:
                            prev = prev_target[2]
                            if _persisted_target_rank(cand, claim_score(lmid, lcid, cref)) > \
                                    _persisted_target_rank(prev, claim_score(prev_target[0], prev_target[1], cref)):
                                locked_target[cref] = (lmid, lcid, cand)
                    else:
                        unresolved_persisted.add(cref)
                    continue
                prev = auto_winner.get(cref)
                if prev is None or better_claim(lmid, lcid, cref, prev):
                    auto_winner[cref] = (lmid, lcid)

    # Persisted candidates can all be stale/disabled. Rank only that small subset
    # as fallback instead of scoring every claim up front.
    need_fallback = set(cref for cref in unresolved_persisted if cref not in locked_target)
    if need_fallback:
        for mid, channels in (parsed or {}).items():
            lmid = str(mid or "").lower()
            for cid, refs in (channels or {}).items():
                lcid = str(cid or "").lower()
                for ref in refs or []:
                    raw = str(ref or "").strip()
                    if not raw:
                        continue
                    cref = _canon_ref(raw)
                    if cref not in need_fallback:
                        continue
                    prev = auto_winner.get(cref)
                    if prev is None or better_claim(lmid, lcid, cref, prev):
                        auto_winner[cref] = (lmid, lcid)

    locked_simple = dict((cref, (row[0], row[1])) for cref, row in locked_target.items())
    out = {}
    suppressed = 0
    kept_refs = set()
    shared_cache = {}

    def shared_rytec(left, right):
        key = (left, right)
        value = shared_cache.get(key)
        if value is None:
            value = bool(_shared_rytec_map(item_by_mid, left, right))
            shared_cache[key] = value
        return value
    for mid, channels in (parsed or {}).items():
        lmid = str(mid or "").lower()
        dst = {}
        for cid, refs in (channels or {}).items():
            lcid = str(cid or "").lower()
            keep = []
            seen = set()
            for ref in refs or []:
                raw = str(ref or "").strip()
                if not raw:
                    continue
                cref = _canon_ref(raw)
                target = locked_simple.get(cref) or auto_winner.get(cref)
                if target != (lmid, lcid):
                    # Rytec feeds share a global ID map, not programme membership.
                    # The native parser must see every official ID in each feed.
                    # Saved exact owners and unrelated provider priorities remain.
                    shared_native = (cref not in locked_simple and target and
                                     shared_rytec(lmid, target[0]))
                    if not shared_native:
                        suppressed += 1
                        continue
                if raw not in seen:
                    seen.add(raw)
                    keep.append(raw)
                    kept_refs.add(cref)
            if keep:
                dst[str(cid)] = keep
        if dst:
            out[lmid] = dst
    return out, {
        "ownership_claims": int(claims),
        "single_owner_services": int(len(kept_refs)),
        "persisted_locked_services": int(len(set(cref for cref in kept_refs if cref in locked_simple))),
        "suppressed_duplicate_refs": int(suppressed),
        "rank_cache_entries": int(len(rank_cache)),
        "stale_persisted_fallback_services": int(len(need_fallback)),
    }


def _loaded_alone(items):
    """rc123: one source is loaded by hand while others are on too."""
    if len(items or []) != 1:
        return False
    try:
        from .source_preferences import SourcePreferences
        return len(list(SourcePreferences().selected_catalogue_ids())) > 1
    except Exception:
        return False


def _note_loaded(items, parsed, registry_index):
    """rc123: tell My channels where the import takes another guide."""
    try:
        from . import loaded_guides, srp_master_engine
        table = dict((_canon_ref(ref), rows) for ref, rows in
                     ((srp_master_engine.load_state() or {}).get("service_map") or {}).items()
                     if channel_mapper.classify_service_ref(ref) != "IPTV")
        plan = {}
        for mid, channels in parsed.items():
            for cid, refs in channels.items():
                for ref in refs:
                    canon = _canon_ref(ref)
                    if canon in table:
                        plan.setdefault(canon, set()).add("%s::%s" % (str(mid).lower(), str(cid).lower()))
        by_mid = dict((str(source_catalog.mapping_source_id(x)).lower(), x) for x in items or [])
        receiver, listed = (registry_index or ({}, {}))[0] or {}, {}

        def names(mid):
            if mid not in listed:
                listed[mid] = dict((str((row or {}).get("channel_id") or "").lower(), str((row or {}).get("display_name") or ""))
                                   for row in source_channel_cache.get(str((by_mid.get(mid) or {}).get("id") or "")) or [])
            return listed[mid]

        def rank(ref, guide):
            mid, cid = guide.split("::", 1)
            service = receiver.get(ref) or {}
            name = str(service.get("clean_name") or service.get("name") or "")
            return (cid in names(mid), channel_mapper._token_score(cid.rsplit(".", 1)[0], name),
                    source_priority.ownership_rank(by_mid.get(mid) or {}, service))
        def best(ref, guides):
            guide = guides[0] if len(guides) == 1 else max(guides, key=lambda g: rank(ref, g))
            mid, cid = guide.split("::", 1)
            return guide, names(mid).get(cid) or cid
        loaded_guides.remember(loaded_guides.differences(table, plan, best))
    except Exception:
        log.exception("The loaded guides could not be compared")


def prepare_direct_sources(items, epg_dir, only_iptv=False, store=None):
    """Prepare a receiver-only, single-owner Native EPGImport plan.

    8.1.6 deliberately makes Import All an *import* operation again.  It does
    not re-run PrecisionMatch over every row from every selected provider.
    Current SRP Master v8 and provider-native maps are trusted persistent
    knowledge, pruned to services that actually exist on the receiver, then
    deduplicated to one preferred source owner per service.  Only genuinely
    legacy generated maps still pass the older semantic firewall.
    """
    started = time.time()
    original_items = list(items or [])
    suppressed_parallel = 0
    if len(original_items) > 1:
        by_sid = dict((str((x or {}).get("id") or ""), x) for x in original_items)
        keep_ids = set(source_variant_policy.normalize_selected([x for x in by_sid if x]))
        filtered = []
        for item in original_items:
            sid = str((item or {}).get("id") or "")
            if sid and sid not in keep_ids:
                suppressed_parallel += 1
                continue
            filtered.append(item)
        items = filtered
    else:
        items = original_items

    # Keep the historical import ordering: weak/generic first, preferred local
    # or Arabic/MENA last.  _fast_single_owner_maps uses this same ordering.
    items = source_priority.sort_for_import(items)
    timings = {}
    phase = time.time()
    index = srp_channel_map.load_index() or {}
    parsed = {}
    provider_map_cache = {}
    pruned_map_cache = {}
    source_meta = {}
    registry_index = _equivalent_registry_index()
    receiver_service_count = len((registry_index or ({}, {}))[0] or {})
    timings["registry_ms"] = int((time.time() - phase) * 1000.0)
    expanded_equivalent_refs = 0
    receiver_pruned_refs = 0
    semantic_rejected = []
    trusted_sources = 0
    legacy_validated_sources = 0

    phase = time.time()
    _source_build_started = time.time()
    for item in items or []:
        mid = source_catalog.mapping_source_id(item)
        key = str(mid).lower()
        row = _direct_row(index, mid)
        path = str((row or {}).get("map_path") or "")
        native = bool((item or {}).get("native_srp")) or bool((row or {}).get("official"))
        mapping_mode = str((row or {}).get("mapping_mode") or "").lower()
        trusted = bool(native or mapping_mode == "srp_master_v8")
        route_source = None if native else item

        # Parse shared provider maps once, and more importantly prune an identical
        # shared channels.xml only once. RC19 could re-walk the same huge Rytec map
        # for every selected country/source that referenced it.
        if native:
            if path not in provider_map_cache:
                provider_map_cache[path] = _channel_items_for(row, only_iptv=only_iptv)
            base_map = provider_map_cache.get(path) or {}
        else:
            base_map = _channel_items_for(row, only_iptv=only_iptv)
        prune_key = (path, bool(only_iptv))
        if path and prune_key in pruned_map_cache:
            pruned, dropped = pruned_map_cache[prune_key]
        else:
            pruned, dropped = _prune_to_receiver_refs(base_map, registry_index)
            if path:
                pruned_map_cache[prune_key] = (pruned, dropped)
        receiver_pruned_refs += int(dropped or 0)

        # RC20 defers strict same-feed duplicate expansion until AFTER ownership
        # arbitration. Expanding every competing source first was the major claim
        # explosion behind 200k+ linked refs and multi-minute PREPARE times.
        if trusted:
            safe, rejected = pruned, []
            trusted_sources += 1
        else:
            safe, rejected = _filter_semantic_ref_conflicts(
                pruned, registry_index, source=route_source)
            legacy_validated_sources += 1
        if rejected:
            semantic_rejected.extend(rejected)
        parsed[key] = safe
        source_meta[key] = {"trusted": trusted, "source": route_source}
    timings["map_load_prune_ms"] = int((time.time() - phase) * 1000.0)

    mapping_rows = _store_rows(store)
    manual_keys = set()
    for mk, mrec in (mapping_rows or {}).items():
        if not isinstance(mrec, dict) or str(mrec.get("mode") or "").lower() != "manual":
            continue
        try:
            mmid, mcid = str(mk).split("::", 1)
            manual_keys.add((mmid.strip().lower(), mcid.strip().lower()))
        except Exception:
            continue

    phase = time.time()
    sisters = _without_sisters(parsed, _merge_manual_overrides({}, store, only_iptv=only_iptv, store_rows=mapping_rows))
    # Not for Rytec: its adapters build their own map (_rytec_map_transform).
    rytec = set(str(source_catalog.mapping_source_id(x)).lower() for x in items or []
                if str(x.get("provider") or "").upper() == "RYTEC")
    sisters = dict((mid, channels) for mid, channels in sisters.items() if mid not in rytec)
    parsed = _merge_manual_overrides(parsed, store, only_iptv=only_iptv, store_rows=mapping_rows)
    _join_sisters(parsed, sisters, registry_index, store, mapping_rows)
    parsed = _merge_persisted_auto_overrides(
        parsed, mapping_rows, store=store, only_iptv=only_iptv, registry_index=registry_index)
    parsed, seed_owner_stats = _fast_single_owner_maps(
        items, parsed, registry_index, store=store, store_rows=mapping_rows)
    timings["seed_ownership_ms"] = int((time.time() - phase) * 1000.0)

    # Persisted AUTO ownership has already passed the automatic mapping
    # engine and single-owner arbitration. Do not send those exact locks back
    # through the unrelated legacy fuzzy/semantic validator: manual locks
    # previously survived this second pass while equally valid AUTO locks
    # were silently lost (OSN Comedy/Crime/Premiere receiver reproduction).
    persisted_auto_keys = set()
    for mk, mrec in (mapping_rows or {}).items():
        if not isinstance(mrec, dict):
            continue
        if str(mrec.get("mode") or "").strip().lower() not in (
                "auto", "auto-repair", "smartmatch", "smartmatch-iptv"):
            continue
        if not (mrec.get("refs") or []):
            continue
        try:
            am, ac = str(mk).split("::", 1)
        except ValueError:
            continue
        persisted_auto_keys.add((am.strip().lower(), ac.strip().lower()))

    # Expand only the already-winning automatic targets. This preserves the same
    # final duplicate-service coverage while keeping the arbitration set close to
    # receiver size instead of source_count x receiver_size. Manual exact rows are
    # deliberately not expanded, matching the RC19 ordering.
    phase = time.time()
    exact_refs = set(_canon_ref(ref) for channels in parsed.values() for refs in channels.values() for ref in refs)
    expanded_parsed = {}
    for mid, channels in (parsed or {}).items():
        meta = source_meta.get(str(mid).lower()) or {"trusted": True, "source": None}
        dst = {}
        auto_rows = {}
        for cid, refs in (channels or {}).items():
            exact_key = (str(mid).lower(), str(cid).lower())
            if exact_key in manual_keys or exact_key in persisted_auto_keys:
                # These are already persisted/exclusive user or vetted AUTO
                # decisions. Never reclassify them as new fuzzy candidates.
                dst[str(cid)] = list(refs or [])
            else:
                auto_rows[str(cid)] = list(refs or [])
        if auto_rows:
            expanded, added = _expand_equivalent_refs(auto_rows, registry_index)
            expanded_equivalent_refs += int(added or 0)
            if not meta.get("trusted"):
                expanded, rejected = _filter_semantic_ref_conflicts(
                    expanded, registry_index, source=meta.get("source"))
                if rejected:
                    semantic_rejected.extend(rejected)
            dst.update(expanded)
        if dst:
            expanded_parsed[str(mid).lower()] = dst
    parsed = expanded_parsed

    if expanded_equivalent_refs:
        parsed, final_owner_stats = _fast_single_owner_maps(
            items, parsed, registry_index, store=store, store_rows=mapping_rows)
        owner_stats = dict(final_owner_stats or {})
        owner_stats["suppressed_duplicate_refs"] = (
            int((seed_owner_stats or {}).get("suppressed_duplicate_refs") or 0) +
            int((final_owner_stats or {}).get("suppressed_duplicate_refs") or 0))
        owner_stats["seed_ownership_claims"] = int((seed_owner_stats or {}).get("ownership_claims") or 0)
    else:
        owner_stats = seed_owner_stats
    if _loaded_alone(items):
        from . import loaded_guides
        parsed = loaded_guides.only_its_own(
            parsed, exact_refs, _canon_ref, lambda ref: channel_mapper.classify_service_ref(ref) != "IPTV")
    sister_refs = _fill_sisters(parsed, sisters, items, registry_index, source_meta, store, mapping_rows)
    if len(items or []) > 1 and not only_iptv:
        _note_loaded(items, parsed, registry_index)
    timings["winner_expand_ms"] = int((time.time() - phase) * 1000.0)

    priority_stats = {
        "suppressed_lower_priority_refs": int(owner_stats.get("suppressed_duplicate_refs") or 0),
        "curated_overlay_refs": 0,
        "cached_exact_overlay_refs": 0,
        "provider_rejected_refs": 0,
        "local_empty_fallback_refs": 0,
        "quality_scored_claims": 0,
        "quality_zero_program_claims": 0,
        "quality_placeholder_claims": 0,
        "precision_claims": 0,
        "precision_ambiguous_refs": 0,
        "precision_suppressed_refs": 0,
        "hard_feed_rejected_refs": 0,
    }

    # 8.1.9 MAPPING LOCK: Import All is an EPG injection path only.
    # Never save/publish a new Smart Mapping ownership snapshot here.  The
    # persistent mapping/SRP build and explicit Smart Mapping choices are the
    # sole owners of mapping state, so importing programmes cannot make a
    # receiver channel appear to switch source/ID afterwards.

    native_context = (_rytec_map_context(items, parsed, registry_index, store, mapping_rows)
                      if any(str(x.get("provider") or "").upper() == "RYTEC" for x in items) else None)
    sources = []
    stats = {
        "total_files": len(original_items or []), "ready_sources": 0, "empty_files": 0,
        "unreadable_files": 0, "unmapped_sources": 0, "mapped_channel_ids": 0,
        "mapped_service_refs": 0, "skipped_source_names": [],
        "direct_remote_sources": 0, "local_sources": 0,
        "arabic_overlay_sources": 0, "arabic_overlay_programmes": 0,
        "arabic_overlay_titles": 0, "arabic_overlay_descriptions": 0,
        "arabic_overlay_fallbacks": 0,
        "suppressed_lower_priority_refs": int(priority_stats.get("suppressed_lower_priority_refs") or 0),
        "curated_overlay_refs": 0, "cached_exact_overlay_refs": 0,
        "provider_rejected_refs": 0, "local_empty_fallback_refs": 0,
        "quality_scored_claims": 0, "quality_zero_program_claims": 0,
        "quality_placeholder_claims": 0,
        "suppressed_parallel_language_sources": int(suppressed_parallel),
        "expanded_equivalent_service_refs": int(expanded_equivalent_refs),
        "semantic_rejected_refs": int(len(semantic_rejected)),
        "semantic_rejected_samples": list(semantic_rejected[:12]),
        "receiver_service_count": int(receiver_service_count),
        "receiver_pruned_refs": int(receiver_pruned_refs),
        "single_owner_services": int(owner_stats.get("single_owner_services") or 0),
        "persisted_locked_services": int(owner_stats.get("persisted_locked_services") or 0),
        "suppressed_duplicate_refs": int(owner_stats.get("suppressed_duplicate_refs") or 0),
        "trusted_map_sources": int(trusted_sources),
        "legacy_validated_sources": int(legacy_validated_sources),
        "prepare_elapsed": round(max(0.0, time.time() - started), 3),
        "prepare_stage_ms": dict(timings),
        "mapping_state_mutated": False,
        "sister_service_refs": int(sister_refs),
        "mode": "receiver-only-single-owner-v4-deferred-expand-fast",
    }
    for item in items or []:
        mid = source_catalog.mapping_source_id(item)
        key = str(mid).lower()
        name = str(item.get("name") or mid)
        channel_items = parsed.get(key) or {}
        native_rytec = str(item.get("provider") or "").upper() == "RYTEC"
        if not channel_items and not native_rytec:
            stats["unmapped_sources"] += 1
            stats["skipped_source_names"].append(name)
            continue
        if item.get("kind") == "local":
            url = _local_path(item, epg_dir)
            try:
                if not url or not os.path.isfile(url) or os.path.getsize(url) <= 32:
                    stats["empty_files"] += 1
                    stats["skipped_source_names"].append(name)
                    continue
            except Exception:
                stats["unreadable_files"] += 1
                stats["skipped_source_names"].append(name)
                continue
            stats["local_sources"] += 1
        else:
            # EPG-Scrapers XMLTV: stream the HTTPS GitHub feed through EPGImport.
            # Receiver-side *.xml / *.lastgood are never used for direct sources.
            if item.get("direct_feed"):
                url = str(item.get("url") or "")
                if not (url.startswith("https://raw.githubusercontent.com/wacayoub/EPGManager/main/feeds/")
                        and url.endswith(".xml.gz")):
                    stats["unreadable_files"] += 1
                    stats["skipped_source_names"].append(name)
                    continue
                stats["direct_remote_sources"] += 1
            else:
                # Keep the old grouped-provider and Rytec behaviour unchanged.
                local_direct = (external_sources.local_xml_path(item, epg_dir)
                                if item.get("grouped_feed") else "")
                if local_direct and os.path.isfile(local_direct) and os.path.getsize(local_direct) > 32:
                    url = local_direct
                    stats["local_sources"] += 1
                else:
                    fast = source_fast_status.get(item.get("id")) or {}
                    if fast.get("online") and fast.get("url"):
                        url = str(fast.get("url"))
                    else:
                        url = str(item.get("url") or "")
                    stats["direct_remote_sources"] += 1
            if not url:
                stats["unreadable_files"] += 1
                stats["skipped_source_names"].append(name)
                continue
        overlay_meta = {}
        if item.get("kind") != "local" and key == "ext_openepg_qatar_1":
            try:
                url, overlay_meta = openepg_arabic_overlay.build_transient_overlay(
                    key, name, url, channel_items, registry_index)
            except Exception as exc:
                overlay_meta = {"fallback": True, "reason": str(exc)}
            if overlay_meta.get("enabled"):
                stats["arabic_overlay_sources"] += 1
                stats["arabic_overlay_programmes"] += int(overlay_meta.get("translated_programmes") or 0)
                stats["arabic_overlay_titles"] += int(overlay_meta.get("translated_titles") or 0)
                stats["arabic_overlay_descriptions"] += int(overlay_meta.get("translated_descriptions") or 0)
            elif overlay_meta.get("fallback"):
                stats["arabic_overlay_fallbacks"] += 1

        if native_rytec:
            transform = _rytec_map_transform(item, items, parsed, registry_index,
                                            store, mapping_rows, only_iptv, context=native_context)
            source = load_rytec_native_source(item, channel_items, transform)
        else:
            source = LocalEPGSource(mid, name, url, channel_items)
        if overlay_meta.get("temp_path"):
            source._epgmanager_temp_path = str(overlay_meta.get("temp_path") or "")
            source._epgmanager_overlay_meta = dict(overlay_meta)
        sources.append(source)
        stats["ready_sources"] += 1
        stats["mapped_channel_ids"] += len(channel_items)
        stats["mapped_service_refs"] += sum(len(v) for v in channel_items.values())

    timings["source_build_overlay_ms"] = int(max(0.0, time.time() - _source_build_started) * 1000)
    stats["prepare_stage_ms"] = dict(timings)
    stats["prepare_elapsed"] = round(max(0.0, time.time() - started), 3)
    log.info(
        "Fast Import plan ready in %.2fs: %d receiver services, %d mapped IDs, %d refs; "
        "%d foreign refs pruned, %d duplicate claims suppressed, %d source(s) ready; stages=%s",
        stats["prepare_elapsed"], stats["receiver_service_count"],
        stats["mapped_channel_ids"], stats["mapped_service_refs"],
        stats["receiver_pruned_refs"], stats["suppressed_duplicate_refs"],
        stats["ready_sources"], stats.get("prepare_stage_ms"))
    return sources, stats


class DirectEPGImportRunner(EPGImportLocalRunner):
    def __init__(self, source_items, epg_dir=channel_mapper.EPG_DIR, only_iptv=False,
                 long_desc_days=5, clear_before_import=False, store=None, on_done=None, epg_days=0):
        EPGImportLocalRunner.__init__(self, epg_dir=epg_dir, only_iptv=only_iptv,
                                      long_desc_days=long_desc_days,
                                      clear_before_import=clear_before_import,
                                      source_ids=None, store=store, on_done=on_done)
        self.source_items = list(source_items or [])
        self.epg_days = max(0, int(epg_days or 0))
        self.stale_cleanup = {}

    def prepare(self):
        self.sources, self.stats = prepare_direct_sources(
            self.source_items, self.epg_dir, only_iptv=self.only_iptv, store=self.store)
        return self.sources, self.stats

    def start(self):
        """Start OE-Alliance EPGImport while retaining existing service events.

        Non-destructive imports never flush a service or run stale-event
        migration cleanup. Existing programmes survive unavailable/partial feeds.
        Only an explicit clear-before-import request permits destructive cleanup.
        """
        if self.running:
            return False
        if not self.sources:
            self.prepare()
        if not self.sources:
            skipped = self.stats.get("unmapped_sources", 0)
            empty = self.stats.get("empty_files", 0)
            raise RuntimeError(
                "No mapped XMLTV source is ready for import. %d source(s) have no Service Reference map and %d file(s) are empty." %
                (skipped, empty))

        try:
            from enigma import eEPGCache
        except Exception as exc:
            raise RuntimeError("Enigma2 eEPGCache is unavailable: %s" % exc)
        cache = eEPGCache.getInstance()
        if cache is None:
            raise RuntimeError("Enigma2 EPG cache is not available")

        try:
            Engine, module_name = _load_epgimport_class()
            self.engine_module = module_name
        except Exception as exc:
            log.warning("EPGImport unavailable; using native eEPGCache fallback: %s", exc)
            if self.clear_before_import and hasattr(cache, "flushEPG"):
                try:
                    cache.flushEPG()
                except Exception:
                    log.exception("Could not clear Enigma2 EPG cache before native fallback")
            return self._start_native_fallback(cache)

        if self.clear_before_import and hasattr(cache, "flushEPG"):
            try:
                cache.flushEPG()
            except Exception:
                log.exception("Could not clear Enigma2 EPG cache before import")

        # One-time migration cleanup for semantic variants which are now
        # intentionally UNMAPPED. Mapped services are handled just-in-time below.
        try:
            self.stale_cleanup = (service_epg_sanitizer.sanitize_once(cache, self.sources) if self.clear_before_import else {"skipped": "preserve_existing_epg"})
        except Exception:
            self.stale_cleanup = {"ok": False, "reason": "exception"}
            log.exception("beta117 selective stale-EPG migration failed")

        self.cache_proxy = FirstWriteFlushProxy(cache, enabled=False, days=self.epg_days)
        importer = Engine(self.cache_proxy, lambda _ref: True)
        importer.sources = list(reversed(self.sources))
        importer.onDone = self._on_done
        self.importer = importer
        self.running = True
        self.done = False
        self.error = None
        self.result = None
        self.started_at = time.time()

        long_desc_until = time.time() + self.long_desc_days * 86400
        try:
            importer.beginImport(longDescUntil=long_desc_until)
        except TypeError:
            importer.beginImport(long_desc_until)
        except Exception as exc:
            self.running = False
            self.done = True
            self.error = str(exc)
            try:
                openepg_arabic_overlay.cleanup(self._transient_overlay_paths())
            except Exception:
                pass
            log.exception("Could not start direct EPG Import engine")
            raise
        return True

    def _start_native_fallback(self, cache):
        """Use Enigma2 eEPGCache directly when the EPGImport plugin is absent.

        The exact prepared source.channels map is reused; no fuzzy remapping is
        performed here.  Parsing runs in a daemon worker so the Enigma2 UI stays
        responsive on Vu+ Zero 4K.
        """
        self.engine_module = "Native eEPGCache fallback"
        self.cache_proxy = FirstWriteFlushProxy(cache, enabled=False, days=self.epg_days)
        self.importer = None
        self.running = True
        self.done = False
        self.error = None
        self.result = None
        self.started_at = time.time()
        self._native_fallback_state = {"source_name": "", "source_index": 0,
                                       "events": 0, "failed": 0}
        threading.Thread(target=self._native_fallback_worker,
                         name="EPGM-NativeFallback", daemon=True).start()
        return True

    def _native_fallback_worker(self):
        processed = 0
        bad_time = 0
        unmapped = 0
        transient_paths = self._transient_overlay_paths()
        long_desc_until = time.time() + self.long_desc_days * 86400
        try:
            for pos, source in enumerate(list(self.sources or []), 1):
                path = str(getattr(source, "url", "") or "")
                self._native_fallback_state["source_name"] = str(getattr(source, "description", "") or os.path.basename(path))
                self._native_fallback_state["source_index"] = pos
                if not path or not os.path.isfile(path):
                    continue
                channel_items = getattr(getattr(source, "channels", None), "items", {}) or {}
                try:
                    iterator = ET.iterparse(path, events=("end",))
                    for _event, elem in iterator:
                        if native_importer._local_tag(elem.tag) != "programme":
                            # Keep child text alive until the programme end event.
                            continue
                        processed += 1
                        cid = str(elem.get("channel") or "").strip().lower()
                        refs = channel_items.get(cid) or []
                        if not refs:
                            unmapped += 1; elem.clear(); continue
                        start = native_importer.parse_xmltv_time(elem.get("start"))
                        stop = native_importer.parse_xmltv_time(elem.get("stop"))
                        if start is None or stop is None or stop <= start:
                            bad_time += 1; elem.clear(); continue
                        title = native_importer._first_text(elem, "title") or "Programme"
                        subtitle = native_importer._first_text(elem, "sub-title")
                        desc = native_importer._first_text(elem, "desc")
                        if start > long_desc_until:
                            desc = ""
                        category = native_importer._category_code(native_importer._first_text(elem, "category"))
                        data = (int(start), int(stop-start), title, subtitle, desc, int(category))
                        for ref in refs:
                            try:
                                native_importer.import_event_compat(self.cache_proxy, ref, data)
                            except Exception:
                                self._native_fallback_state["failed"] += 1
                        self._native_fallback_state["events"] = int(getattr(self.cache_proxy, "success_events", 0) or 0)
                        elem.clear()
                except Exception:
                    log.exception("Native fallback XMLTV parse failed for %s", path)
            try:
                if getattr(self.cache_proxy, "success_events", 0) and hasattr(self.cache_proxy, "save"):
                    self.cache_proxy.save()
                elif getattr(self.cache_proxy, "success_events", 0) and hasattr(self.cache_proxy, "timeUpdated"):
                    self.cache_proxy.timeUpdated()
            except Exception:
                log.exception("Native fallback could not save EPG cache")
            proxy = self.cache_proxy
            priority_guard = {}
            try:
                priority_guard = epg_priority_guard.protect_imported_services(
                    getattr(proxy, "mapped_services", set()) or (),
                    past_only_refs=getattr(proxy, "past_only_services", set()) or ())
            except Exception:
                log.exception("Could not persist EPGManager-first EPG priority")
                priority_guard = {"ok": False, "error": "exception"}
            self.finished_at = time.time()
            self.running = False
            self.done = True
            self.result = {
                "ok": int(getattr(proxy, "success_events", 0) or 0) > 0,
                "processed_events": int(processed),
                "imported_events": int(getattr(proxy, "success_events", 0) or 0),
                "failed_events": int(getattr(proxy, "failed_events", 0) or 0),
                "written_services": len(getattr(proxy, "mapped_services", set()) or ()),
                "sources": len(self.sources or []),
                "mapped_channel_ids": int(self.stats.get("mapped_channel_ids", 0) or 0),
                "mapped_service_refs": int(self.stats.get("mapped_service_refs", 0) or 0),
                "empty_files": int(self.stats.get("empty_files", 0) or 0),
                "unmapped_sources": int(self.stats.get("unmapped_sources", 0) or 0),
                "skipped_unmapped_programmes": int(unmapped),
                "skipped_bad_time": int(bad_time),
                "elapsed": max(0.0, self.finished_at - (self.started_at or self.finished_at)),
                "reboot_requested": False,
                "engine": self.engine_module,
                "native_fallback": True,
                "selective_flushed_services": len(getattr(proxy, "flushed_triplets", set()) or ()),
                "selective_flush_failures": int(getattr(proxy, "flush_failures", 0) or 0),
                "epg_priority_guard": dict(priority_guard or {}),
            }
            try:
                from . import activity_store
                activity_store.record_import(**self.result)
            except Exception:
                pass
        except Exception as exc:
            self.finished_at = time.time()
            self.running = False
            self.done = True
            self.error = str(exc)
            self.result = {"ok": False, "error": str(exc), "engine": self.engine_module,
                           "native_fallback": True, "processed_events": int(processed)}
            log.exception("Native eEPGCache fallback failed")
        finally:
            try:
                openepg_arabic_overlay.cleanup(transient_paths)
            except Exception:
                pass
            callback = self.on_done_callback
            self.on_done_callback = None
            result = dict(self.result or {})
            # Keep cache proxy alive until the callback is scheduled; then release
            # large maps to keep Vu+ RAM usage bounded.
            self.sources = []
            self.store = None
            def finish():
                try:
                    if callback:
                        callback(result)
                except Exception:
                    log.exception("Native fallback completion callback failed")
                finally:
                    self.cache_proxy = None
            try:
                from twisted.internet import reactor
                reactor.callFromThread(finish)
            except Exception:
                finish()

    def status(self):
        if getattr(self, "engine_module", "") == "Native eEPGCache fallback" and getattr(self, "running", False):
            state = dict(getattr(self, "_native_fallback_state", {}) or {})
            return {"running": True, "done": False,
                    "source_name": state.get("source_name") or "Native XMLTV",
                    "source_index": int(state.get("source_index") or 0),
                    "total_sources": len(self.sources or []),
                    "events": int(state.get("events") or 0),
                    "imported_events": int(state.get("events") or 0),
                    "failed_events": int(state.get("failed") or 0),
                    "engine": self.engine_module,
                    "elapsed": max(0.0, time.time() - (self.started_at or time.time()))}
        return EPGImportLocalRunner.status(self)

    def _transient_overlay_paths(self):
        out = []
        for source in list(self.sources or []):
            path = str(getattr(source, "_epgmanager_temp_path", "") or "")
            if path and path not in out:
                out.append(path)
        return out

    def _on_done(self, **kwargs):
        # Some forks can signal onDone twice; do not record/finalize twice.
        if self.done and not self.running:
            return
        transient_paths = self._transient_overlay_paths()
        proxy = self.cache_proxy
        flushed = len(getattr(proxy, "flushed_triplets", set()) or ()) if proxy is not None else 0
        flush_failed = int(getattr(proxy, "flush_failures", 0) or 0) if proxy is not None else 0
        # The Golden parent finalizer invokes the UI callback. Hold it briefly so
        # beta117 can append selective-flush diagnostics before the UI sees the
        # result; then invoke exactly once with the complete result.
        callback = self.on_done_callback
        self.on_done_callback = None
        try:
            EPGImportLocalRunner._on_done(self, **kwargs)
        finally:
            self.on_done_callback = callback
        priority_guard = {}
        try:
            priority_guard = epg_priority_guard.protect_imported_services(
                getattr(proxy, "mapped_services", set()) or (),
                past_only_refs=getattr(proxy, "past_only_services", set()) or ()) if proxy is not None else {}
        except Exception:
            log.exception("Could not persist EPGManager-first EPG priority")
            priority_guard = {"ok": False, "error": "exception"}
        if isinstance(self.result, dict):
            self.result["selective_flushed_services"] = flushed
            self.result["too_far_events"] = int(getattr(proxy, "too_far", 0) or 0)
            self.result["no_schedule_events"] = int(getattr(proxy, "no_schedule", 0) or 0)
            self.result["selective_flush_failures"] = flush_failed
            self.result["stale_cleanup"] = dict(self.stale_cleanup or {})
            self.result["epg_priority_guard"] = dict(priority_guard or {})
        try:
            openepg_arabic_overlay.cleanup(transient_paths)
        except Exception:
            pass
        if callback:
            try:
                callback(self.result)
            except Exception:
                log.exception("Direct EPGImport completion callback failed")


def _shared_rytec_map(items_by_mid, left, right):
    a = items_by_mid.get(str(left).lower()) or {}
    b = items_by_mid.get(str(right).lower()) or {}
    return (str(a.get("provider") or "").upper() == "RYTEC" and
            str(b.get("provider") or "").upper() == "RYTEC" and
            bool(a.get("channels_name")) and
            a.get("channels_name") == b.get("channels_name"))


def _rytec_map_context(items, parsed, registry_index, store, mapping_rows):
    """Source-specific protection around the native, shared provider map."""
    selected = {str(source_catalog.mapping_source_id(x)).lower(): x for x in items}
    manual = _manual_ref_targets(store, store_rows=mapping_rows)
    persisted = _persisted_ref_targets(store, store_rows=mapping_rows)
    receiver = (registry_index or ({}, {}))[0] or {}
    locked = {}
    for ref, candidates in persisted.items():
        eligible = [x for x in candidates if x.get("source_id") in selected]
        if not eligible:
            continue
        def rank(x):
            try:
                score = source_priority.ownership_rank(selected[x["source_id"]], receiver.get(_canon_ref(ref)) or {})
            except Exception:
                score = (-1, ())
            return _persisted_target_rank(x, score)
        winner = max(eligible, key=rank)
        locked[_canon_ref(ref)] = (winner["source_id"], winner["channel_id"])
    owners = {}
    for owner, channels in parsed.items():
        for cid, refs in channels.items():
            for ref in refs:
                owners.setdefault(_canon_ref(ref), set()).add((str(owner).lower(), str(cid).lower()))
    return {"selected": selected, "manual": manual, "locked": locked,
            "owners": owners, "receiver": receiver}


def _rytec_map_transform(item, items, parsed, registry_index, store, mapping_rows, only_iptv,
                         context=None):
    # One shared context per Import All; do not duplicate all receiver claims
    # in every Rytec adapter on a low-memory receiver.
    if context is None:
        context = _rytec_map_context(items, parsed, registry_index, store, mapping_rows)
    mid = str(source_catalog.mapping_source_id(item)).lower()
    selected = context["selected"]
    manual = context["manual"]
    locked = context["locked"]
    owners = context["owners"]
    receiver = context["receiver"]
    overlay = {}
    for key, row in mapping_rows.items():
        if not isinstance(row, dict) or "::" not in str(key):
            continue
        owner, cid = str(key).split("::", 1)
        if owner.lower() == mid and str(row.get("mode") or "").lower() in (
                "manual", "auto", "auto-repair", "smartmatch", "smartmatch-iptv"):
            overlay[cid.lower()] = list(row.get("refs") or [])

    def transform(native_items):
        combined = {str(cid).lower(): list(refs or []) for cid, refs in (native_items or {}).items()}
        combined.update(overlay)
        result = {}
        for cid, refs in combined.items():
            keep = []
            for ref in refs:
                raw = str(ref or "").strip()
                if not raw or (only_iptv and channel_mapper.classify_service_ref(raw) != "IPTV"):
                    continue
                canon = _canon_ref(raw)
                exact = (mid, cid)
                user_targets = manual.get(raw) or manual.get(canon)
                if user_targets:
                    if exact not in user_targets:
                        continue
                elif canon in locked:
                    if exact != locked[canon]:
                        continue
                elif owners.get(canon):
                    if exact not in owners[canon] and not any(
                            _shared_rytec_map(selected, mid, owner) for owner, _ in owners[canon]):
                        continue
                if receiver and canon not in receiver and cid not in overlay:
                    continue
                if raw not in keep:
                    keep.append(raw)
            if keep:
                result[cid] = keep
        return result
    return transform
