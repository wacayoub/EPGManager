# -*- coding: utf-8 -*-
"""rc95: data side of the simple MAPPING screen.

No widgets. The suggestion, owner and reference helpers below are copied
verbatim from ChannelMappingScreen (the advanced screen), so both screens
give the same EPG matches and the same current owner. Everything here can
run in a worker thread; the screen only paints the results.
"""
from __future__ import print_function

import os
import re
import threading
import time
import unicodedata

from . import (channel_registry, source_catalog, smart_mapping_warm_cache,
               smart_boot_name_index, manual_match_lite, smart_context_match,
               unified_channel_identity, id_mapping_engine, github_match_health,
               id_quality, source_quality, github_direct_sync, source_priority,
               source_variant_policy, bouquet_lazy, channel_mapper)
try:
    from . import verified_epg_match
except ImportError:
    verified_epg_match = None
try:
    from . import verified_epg_refresh
except ImportError:
    verified_epg_refresh = None
from .mapping_store import MappingStore
from .source_preferences import SourcePreferences
from .logger import get_logger

log = get_logger("simple_mapping")


def _alpha_text(value):
    """Stable case/accent-insensitive sort key for receiver/EPG channel names."""
    text = str(value or "").strip()
    try:
        text = unicodedata.normalize("NFKD", text)
        text = "".join(ch for ch in text if not unicodedata.combining(ch))
    except Exception:
        pass
    text = text.casefold()
    # Natural numeric ordering (Almajd 2 before Almajd 10).
    return tuple(int(part) if part.isdigit() else part for part in re.split(r"(\d+)", text))


class MappingEngine(object):
    """Receiver groups, channel status, EPG matches, save and unmap."""

    def __init__(self):
        self._lock = threading.RLock()
        self._ref_keys_cache = {}
        self._smart_name_index = {}
        self._smart_name_index_ready = False
        self._smart_name_index_building = False
        self._source_lookup = {}
        self._mapped_info_by_ref = {}
        self._blocked = set()
        self._visible_service_by_ref = {}
        self._sat_by_label = {}
        self._bouquet_cache = {}
        self.groups = []
        self.ready = False
        self.store = None
        self.source_preferences = None
        self.auto_selected_source_ids = set()

    # ---- loading (worker thread) ------------------------------------
    def load(self, wait=25.0):
        """Fill groups, sources and the current owners. Worker thread only."""
        snap = smart_mapping_warm_cache.snapshot()
        if snap is None:
            smart_mapping_warm_cache.ensure_async()
            end = time.time() + float(wait)
            while snap is None and time.time() < end:
                time.sleep(0.2)
                snap = smart_mapping_warm_cache.snapshot()
        snap = snap or {}
        self.store = MappingStore()
        try:
            self.source_preferences = SourcePreferences()
            self.auto_selected_source_ids = set(source_variant_policy.normalize_selected(
                self.source_preferences.selected_mapping_ids()))
        except Exception:
            self.auto_selected_source_ids = set()
        self._load_sources()
        self._load_owners(snap)
        self._load_groups(snap)
        self.ready = True
        return self

    def _load_sources(self):
        lookup = {}
        for src in source_catalog.all_sources():
            if src.get("kind") == "local":
                sid = source_catalog.mapping_source_id(src)
                item = {"catalogue_id": src.get("id"), "source_id": sid,
                        "source_name": src.get("name") or sid, "external": False,
                        "provider": src.get("provider"), "region": src.get("region"),
                        "countries": list(src.get("countries") or []),
                        "language": src.get("language") or "", "group": src.get("group")}
            else:
                item = dict(src)
                item.update({"catalogue_id": src.get("id"), "source_id": src.get("id"),
                             "source_name": src.get("name") or src.get("id"), "external": True})
            sid = str(item.get("source_id") or "")
            if sid:
                lookup[sid] = item
        self._source_lookup = lookup

    def _load_owners(self, snap):
        view = dict(snap.get("mapping_view") or {})
        base = {}
        for key, rows in (view.get("mapped_info_by_ref") or {}).items():
            base[key] = [dict(x) for x in (rows or [])]
        self._mapped_info_by_ref = base
        try:
            self._blocked = set(self.store.blocked_refs() or [])
        except Exception:
            self._blocked = set()
        # Manual choices saved after the view cache was built win at once.
        try:
            for key, saved in (self.store.all() or {}).items():
                if "::" not in key or str((saved or {}).get("mode") or "manual").lower() != "manual":
                    continue
                sid, cid = key.split("::", 1)
                self._set_owner(saved.get("refs") or [], {
                    "source_id": sid, "source_name": sid, "channel_id": cid,
                    "display_name": saved.get("display_name") or cid, "mode": "manual"})
        except Exception:
            log.exception("simple mapping: manual owners")

    def _set_owner(self, refs, info):
        for ref in refs or []:
            for key in self._ref_lookup_keys(ref):
                rows = [x for x in self._mapped_info_by_ref.get(key) or []
                        if str(x.get("mode") or "").lower() != "manual"]
                if info:
                    rows.insert(0, dict(info))
                self._mapped_info_by_ref[key] = rows

    def _load_groups(self, snap):
        by_label = {}
        sort_value = {}
        for service in snap.get("sat") or []:
            kind = service.get("service_type") or channel_mapper.classify_service_ref(service.get("ref"))
            if kind != "SAT" or not channel_registry.is_tv_service(service):
                continue
            label = service.get("reception_list") or channel_registry._orbital_label(service.get("orbital"))
            by_label.setdefault(label, []).append(service)
            if label not in sort_value:
                try:
                    sort_value[label] = float(service.get("orbital"))
                except Exception:
                    sort_value[label] = 9999.0
        for label in by_label:
            by_label[label].sort(key=lambda x: (_alpha_text(x.get("name")), str(x.get("ref") or "")))
        self._sat_by_label = by_label
        groups = []
        for label in sorted(by_label, key=lambda x: sort_value.get(x, 9999.0)):
            groups.append({"kind": "sat", "key": label, "label": label,
                           "count": len(by_label[label])})
        for rec in snap.get("all_records") or []:
            bfile = str((rec or {}).get("bouquet_file") or "")
            if not bfile or bfile.startswith("__EPGMANAGER_"):
                continue
            if not str(bfile).endswith(".tv"):
                continue
            groups.append({"kind": "bouquet", "key": bfile,
                           "label": rec.get("bouquet_label") or bfile,
                           "parent": rec.get("parent_file") or rec.get("parent"),
                           "count": int(rec.get("service_count") or rec.get("count") or 0)})
        self.groups = groups

    def services(self, group):
        """TV services of one group, A-Z. Bouquets are read once and cached."""
        if not group:
            return []
        if group.get("kind") == "sat":
            rows = list(self._sat_by_label.get(group.get("key")) or [])
        else:
            bfile = group.get("key")
            with self._lock:
                rows = self._bouquet_cache.get(bfile)
            if rows is None:
                rows = [x for x in bouquet_lazy.load_services(bfile, group.get("label") or bfile,
                                                              group.get("parent"))
                        if channel_registry.is_tv_service(x)]
                rows.sort(key=lambda x: (_alpha_text(x.get("name")), str(x.get("ref") or "")))
                with self._lock:
                    if len(self._bouquet_cache) > 24:
                        self._bouquet_cache.clear()
                    self._bouquet_cache[bfile] = rows
            rows = list(rows)
        for item in rows:
            ref = str(item.get("ref") or "")
            if ref:
                self._visible_service_by_ref[ref] = item
        return rows

    # ---- status ------------------------------------------------------
    def owner(self, service):
        ref = str((service or {}).get("ref") or "")
        if not ref or self.is_blocked(ref):
            return None
        return self._primary_mapping_info_for_ref(ref)

    def is_blocked(self, ref):
        if not self._blocked:
            return False
        return any(key in self._blocked for key in self._ref_lookup_keys(ref))

    def source_label(self, source_id):
        src = self._source_by_id(source_id) or {}
        try:
            return smart_context_match.source_label(src) or src.get("source_name") or source_id
        except Exception:
            return src.get("source_name") or source_id

    def _source_by_id(self, source_id):
        return self._source_lookup.get(str(source_id or ""))

    def matches(self, service, limit=12):
        """Best EPG IDs for one channel (worker thread)."""
        return self._cross_source_suggestion_candidates(service, limit=limit)

    # ---- writes ------------------------------------------------------
    def assign(self, service, epg):
        """Give the channel this EPG ID (manual owner), like the advanced screen."""
        ref = str((service or {}).get("ref") or "").strip()
        sid = str((epg or {}).get("source_id") or "")
        cid = str((epg or {}).get("channel_id") or "")
        if not ref or not sid or not cid:
            return None
        previous = sorted(set(str(x.get("source_id") or "") for x in self._mapping_infos_for_ref(ref)
                              if x.get("source_id")))
        result = self.store.assign_exclusive(
            sid, cid, [ref], display_name=epg.get("display_name"), old_source_ids=previous,
            label="Assign %s -> %s" % (service.get("name") or "channel", epg.get("display_name") or cid),
            defer_generated=True)
        self._activate_source(sid)
        info = {"source_id": sid, "source_name": self.source_label(sid), "channel_id": cid,
                "display_name": epg.get("display_name") or cid, "mode": "manual"}
        for key in self._ref_lookup_keys(ref):
            self._blocked.discard(key)
        self._set_owner([ref], info)
        try:
            smart_mapping_warm_cache.update_ignored_refs(self.store.ignored_refs())
        except Exception:
            pass
        self._sync_generated((result or {}).get("sync_job"))
        return info

    def unmap(self, service):
        """Remove every owner of this channel and keep it unmapped."""
        ref = str((service or {}).get("ref") or "").strip()
        if not ref:
            return 0
        removed = 0
        target = set(self._ref_lookup_keys(ref))
        source_ids = sorted(set(str(x.get("source_id") or "").strip().lower()
                                for x in self._mapping_infos_for_ref(ref) if x.get("source_id")))
        for key, saved in list((self.store.all() or {}).items()):
            refs = list((saved or {}).get("refs") or [])
            if "::" not in key or not any(target.intersection(self._ref_lookup_keys(x)) for x in refs):
                continue
            keep = [x for x in refs if not target.intersection(self._ref_lookup_keys(x))]
            source_id, channel_id = key.split("::", 1)
            if keep:
                self.store.set(source_id, channel_id, keep, mode=(saved or {}).get("mode", "manual"),
                               display_name=(saved or {}).get("display_name"))
            else:
                self.store.remove(source_id, channel_id)
            removed += 1
        for sid in source_ids:
            try:
                MappingStore._prune_generated_source_refs(sid, [ref])
            except Exception:
                pass
        try:
            self.store.block_ref(ref)
        except Exception:
            pass
        self._blocked.update(target)
        self._set_owner([ref], None)
        return removed

    def _activate_source(self, sid):
        try:
            item = source_catalog.by_mapping_id().get(sid) or source_catalog.by_catalogue_id().get(sid)
            if not item or self.source_preferences is None:
                return
            cid = source_catalog.catalogue_source_id(item)
            selected = list(self.source_preferences.selected_catalogue_ids() or [])
            if cid and cid not in selected:
                selected.append(cid)
                self.source_preferences.set_selected_catalogue_ids(selected, save=True, explicit_choice=cid)
            self.auto_selected_source_ids = set(source_variant_policy.normalize_selected(
                self.source_preferences.selected_mapping_ids()))
        except Exception:
            log.exception("simple mapping: activate source %s", sid)

    def _sync_generated(self, job):
        if not job:
            return
        store = self.store

        def worker():
            try:
                backups = store.sync_generated_assignment(dict(job)) or []
                if job.get("history_id") and backups:
                    store.attach_generated_backups(job.get("history_id"), backups)
            except Exception:
                log.exception("simple mapping: channels.xml sync")
        threading.Thread(target=worker, daemon=True).start()

    # ---- copied verbatim from ChannelMappingScreen ----------------------

    def _cross_source_suggestion_candidates(self, service, limit=40):
        """Return one strong candidate per prepared EPG source, RAM-only.

        This is intentionally a *manual suggestion browser*, not an automatic
        mapper.  The global Smart-name index already contains compact
        channel-id/display-name rows for all boot-prepared sources.  We use that
        index directly so entering SUGGESTION never touches XMLTV/network.

        A source-region mismatch may hide a perfectly valid manual alternative
        (for example a Moroccan channel carried by a France/Egypt catalogue).
        Such rows are allowed to remain visible as REVIEW only when the channel
        identity/name evidence itself is exact; they are never promoted to
        SAFE/PROVEN automatic mapping by this browser.
        """
        if not service:
            return []
        # Prefer the process-global boot index because it is rebuilt whenever
        # background Channel-ID discovery adds a source. A screen-local index may
        # be older than the boot catalogue when Smart Mapping was opened early.
        try:
            compact = smart_boot_name_index.snapshot() or {}
        except Exception:
            compact = {}
        if not compact:
            compact = self._smart_name_index if (self._smart_name_index_ready and isinstance(self._smart_name_index, dict)) else {}
        if not compact:
            try:
                compact = (smart_mapping_warm_cache.snapshot() or {}).get("smart_name_index") or {}
            except Exception:
                compact = {}

        # 7.1.0 critical latency rule: if the compact index is not ready, return
        # immediately. 7.0.10's fallback scanned every prepared EPG row on the
        # Enigma2 UI thread; on a Zero 4K that could freeze Al Aoula for nearly a
        # minute. A temporarily empty suggestion pane is preferable to blocking
        # the receiver. The background index repaint fills it when ready.
        if isinstance(compact, dict) and int(compact.get("_format") or 0) == 2:
            if compact is not self._smart_name_index:
                self._smart_name_index = compact
                self._smart_name_index_ready = True
                self._smart_name_index_building = False
            try:
                # Exact/identity index only; keep the candidate pool tightly
                # bounded before the more expensive safety/context evaluator.
                raw_rows = manual_match_lite.candidate_rows(
                    service, compact,
                    limit=max(24, min(80, int(limit or 40) * 2)))
            except Exception:
                raw_rows = []
        else:
            raw_rows = []

        receiver_name = str((smart_context_match.receiver_profile(service) or {}).get("clean_name") or service.get("name") or "")
        try:
            receiver_id = str(unified_channel_identity.canonical_id(receiver_name) or "")
        except Exception:
            receiver_id = ""
        receiver_norm = manual_match_lite.manual_norm(receiver_name)
        receiver_compact = manual_match_lite.manual_compact(receiver_name)

        best_by_source = {}
        try:
            _verified_report = verified_epg_match.load_local_report() if verified_epg_match else None
        except Exception:
            _verified_report = None
        _quality_clock = time.time()
        for raw in raw_rows:
            if not isinstance(raw, dict):
                continue
            epg = dict(raw)
            sid = str(epg.get("source_id") or "")
            cid = str(epg.get("channel_id") or "")
            if not sid or not cid:
                continue
            src = self._source_by_id(sid) or {}
            if not src:
                continue
            epg.setdefault("source_name", src.get("source_name") or sid)
            # Existing RC79.1 feed-specific quality: cached lookup only.
            # The async refresh is queued later, outside candidate ranking.
            try:
                live_health = str(github_match_health.health(sid, cid) or "UNKNOWN").upper()
            except Exception:
                live_health = "UNKNOWN"
            epg["_github_health"] = live_health

            try:
                verdict = id_mapping_engine.evaluate(service, src, epg, learned=False) or {}
            except Exception:
                verdict = {}

            allowed = bool(verdict.get("allowed"))
            auto = bool(verdict.get("auto")) if allowed else False
            confidence = int(verdict.get("confidence") or 0) if allowed else 0
            grade = str(verdict.get("grade") or "REVIEW").upper() if allowed else "REVIEW"
            reason = str(verdict.get("reason") or "") if allowed else ""

            # Strong manual identity proof independent of source geography.
            # This keeps valid Al Aoula/MBC/etc. alternatives visible even when
            # their catalogue is tagged France/Egypt/Europe, while sibling/feed
            # mismatches still fail closed.
            values = [str(epg.get("display_name") or cid), cid]
            try:
                label = id_mapping_engine.source_aware_id_label(cid, src)
                if label:
                    values.append(label)
            except Exception:
                pass
            identity_exact = False
            text_exact = False
            best_manual_score = 0
            for value in values[:8]:
                text = str(value or "").strip()
                if not text:
                    continue
                vn = manual_match_lite.manual_norm(text)
                vc = manual_match_lite.manual_compact(text)
                if receiver_norm and vn and receiver_norm == vn:
                    text_exact = True
                if receiver_compact and vc and receiver_compact == vc:
                    text_exact = True
                try:
                    iid = str(unified_channel_identity.canonical_id(text) or "")
                except Exception:
                    iid = ""
                if receiver_id and iid and receiver_id.casefold() == iid.casefold():
                    identity_exact = True
                # Candidate discovery already came from the compact name index.
                # Exact/canonical proof is enough for ordering here; avoid any
                # fuzzy rescoring loop in the UI thread.
                if identity_exact:
                    best_manual_score = max(best_manual_score, 100)
                elif text_exact:
                    best_manual_score = max(best_manual_score, 98)

            if not allowed:
                if not (identity_exact or text_exact):
                    continue
                # Region/provider policy conflict => visible manual REVIEW only.
                confidence = 940 if identity_exact else 920
                grade = "REVIEW"
                reason = "exact channel identity • source context requires manual confirmation"
            elif grade == "NO EPG":
                # Keep the exact ID visible for diagnosis/manual override, but
                # never present it as a SAFE/PROVEN automatic candidate.
                auto = False
            elif not auto and confidence < 820 and not (identity_exact or text_exact):
                continue

            # RC80: apply genuinely verified on-air EPG evidence BEFORE
            # selecting one candidate per source. This stops an exact-name
            # channel carrying generated/no EPG from hiding a real-ID rival.
            # No verified local snapshot = preserve existing manual choices.
            if _verified_report is not None and verified_epg_match is not None:
                try:
                    _q = verified_epg_match.quality_for_id(
                        sid, cid, report=_verified_report, now=_quality_clock)
                    epg["_verified_epg_health"] = str(_q.get("status") or "UNKNOWN")
                    epg["_verified_epg_rank"] = int(_q.get("rank", 3))
                    if _q.get("status") in ("NO_EPG", "NO_FUTURE_EPG", "DEGRADED_WITH_EPG", "SUSPECT_GENERATED_EPG"):
                        auto = False
                        grade = "NO EPG" if _q.get("status") in ("NO_EPG", "NO_FUTURE_EPG") else "REVIEW"
                except Exception:
                    pass

            # New RC80 per-ID on-air proof outranks older source summaries.
            # When no fresh verified report exists, preserve the working
            # RC79.1 quality fallback instead of presenting 0-EPG as SAFE.
            if "_verified_epg_rank" not in epg:
                live_rank = {"EPG_OK": 1, "EPG_WARN": 2,
                             "SYNTHETIC": 5, "NO_EPG": 5}
                epg["_verified_epg_rank"] = live_rank.get(live_health, 3)
                if live_health in ("SYNTHETIC", "NO_EPG"):
                    auto = False
                    grade = "NO EPG" if live_health == "NO_EPG" else "REVIEW"
            epg["_precision_auto"] = bool(auto)
            epg["_precision_grade"] = grade
            epg["_precision_confidence"] = confidence
            epg["_precision_reason"] = reason
            epg["_suggestion_name_score"] = max(int(round(confidence / 10.0)), int(best_manual_score or 0))
            epg["_suggestion_source_label"] = smart_context_match.source_label(src)
            epg["_suggestion_backend"] = self._source_backend(src)
            epg["_suggestion_active"] = bool(sid in (self.auto_selected_source_ids or set()))

            # One best row per source, exactly as requested in the SUGGESTION
            # browser. SAFE/PROVEN wins, then confidence, then exact identity.
            rank = (
                int(epg.get("_verified_epg_rank", 3)),
                0 if auto else 1,
                -int(confidence),
                0 if identity_exact else 1,
                0 if text_exact else 1,
                0 if epg.get("_suggestion_active") else 1,
                -int(best_manual_score or 0),
                _alpha_text(epg.get("display_name") or cid),
            )
            previous = best_by_source.get(sid)
            if previous is None or rank < previous[0]:
                best_by_source[sid] = (rank, epg)

        # 8.2.1: ONE RECEIVER = ONE ACTIVE EPG OWNER.  Several selected SRP
        # catalogues may know the same channel, but only the deterministic primary
        # owner is GREEN/MAPPED.  Other valid catalogues stay visible above as
        # PROVEN/REVIEW alternatives and can become the owner only after an
        # explicit manual change.
        info = self._primary_mapping_info_for_ref((service or {}).get("ref")) or {}
        sid = str(info.get("source_id") or "")
        cid = str(info.get("channel_id") or "")
        if sid and cid:
            src = self._source_by_id(sid) or {}
            if src:
                mapped = {
                    "source_id": sid,
                    "source_name": str(info.get("source_name") or src.get("source_name") or sid),
                    "channel_id": cid,
                    "display_name": str(info.get("display_name") or cid),
                    "_precision_auto": True,
                    "_precision_grade": "MAPPED",
                    "_precision_confidence": 1000,
                    "_precision_reason": "single active receiver owner",
                    "_suggestion_name_score": 100,
                    "_suggestion_source_label": smart_context_match.source_label(src),
                    "_suggestion_backend": self._source_backend(src),
                    "_suggestion_active": bool(sid in (self.auto_selected_source_ids or set())),
                    "_suggestion_current": True,
                    "_suggestion_manual": str(info.get("mode") or "").lower() == "manual",
                    "_github_health": github_match_health.health(sid, cid),
                }
                # The exact owner replaces any ordinary candidate from the same
                # source. It is the only row allowed to carry the MAPPED label.
                best_by_source[sid] = ((-1, -1000, 0, 0, 0, -100,
                                        _alpha_text(mapped.get("display_name") or cid)), mapped)

        rows = [pair[1] for pair in best_by_source.values()]
        # rc85: guide strength of every candidate (cache-only). Among equally
        # trusted IDs the stronger guide now comes first instead of A-Z order.
        for e in rows:
            g_class, g_hours, g_known = self._guide_strength(e.get("source_id"), e.get("channel_id"))
            e["_guide_class"] = int(g_class)
            e["_guide_hours"] = g_hours
            e["_guide_label"] = id_quality.label(g_class, g_hours) if g_known else ""
        best_class = min([int(e.get("_guide_class", 1)) for e in rows] or [1])

        def owner_pin(e):
            if not e.get("_suggestion_current"):
                return 1
            if e.get("_suggestion_manual"):
                return 0
            # rc85: an automatic owner is not pinned on top of a stronger guide.
            if int(e.get("_guide_class", 1)) > best_class:
                return 1
            return 0 if int(e.get("_verified_epg_rank", 3)) <= 2 else 2

        rows.sort(key=lambda e: (
            owner_pin(e),
            # rc85: the verified rank only separates usable IDs (live / warning /
            # unknown) from generated or empty ones; among usable IDs the
            # name verdict and then the stronger guide decide.
            0 if int(e.get("_verified_epg_rank", 3)) <= 3 else 1,
            0 if e.get("_precision_auto") else 1,
            # Compare the name verdict at the percentage the user sees: rows
            # all shown as "Match 100%" are equal, so the guide decides.
            -min(100, int(round(int(e.get("_precision_confidence") or 0) / 10.0))),
            int(e.get("_guide_class", 1)),
            int(e.get("_verified_epg_rank", 3)),
            -float(e.get("_guide_hours") or 0.0),
            -int(e.get("_precision_confidence") or 0),
            0 if e.get("_suggestion_active") else 1,
            _alpha_text(e.get("_suggestion_source_label") or e.get("source_name") or e.get("source_id") or ""),
            _alpha_text(e.get("display_name") or e.get("channel_id") or ""),
        ))
        # RC80 optional per-ID evidence bridge: read-only disk snapshot only.
        # No XML/network, no mapping writes; saved owner stays first.
        # On a missing/stale report every candidate remains visible as REVIEW.
        try:
            if verified_epg_match is not None:
                rows = verified_epg_match.annotate_suggestions(rows)
        except Exception:
            pass
        # Preview-only background work is explicitly disabled until receiver
        # CPU/GUI/recovery acceptance. Queueing has no network/disk on UI.
        try:
            if verified_epg_refresh is not None:
                verified_epg_refresh.queue_background(
                    [epg.get("source_id") for epg in rows],
                    enabled=(os.environ.get("EPGMGR_RC80_EVIDENCE_BG") == "1"))
        except Exception:
            pass
        return rows[:max(1, int(limit or 40))]

    @staticmethod
    def _mapping_mode_class(mode):
        """Higher means a more authoritative persisted ownership decision."""
        value = str(mode or "").lower()
        if value == "manual":
            return 3
        if value in ("auto-repair", "smartmatch-iptv", "smartmatch", "auto"):
            return 2
        return 1

    def _single_owner_source_item(self, source_id):
        """Return cached source metadata used by the one-owner resolver."""
        cached = getattr(self, "_single_owner_source_items", None)
        if not isinstance(cached, dict):
            try:
                cached = dict((str(k or "").lower(), v) for k, v in (source_catalog.by_mapping_id() or {}).items())
            except Exception:
                cached = {}
            self._single_owner_source_items = cached
        return cached.get(str(source_id or "").lower()) or {}

    def _mapping_info_rank(self, info, service=None):
        """Best-first rank for duplicate claims on one receiver ServiceRef."""
        info = info or {}
        mode = str(info.get("mode") or "").lower()
        owner_class = self._mapping_mode_class(mode)
        sid = str(info.get("source_id") or "").lower()
        item = self._single_owner_source_item(sid)
        try:
            source_rank = source_priority.ownership_rank(item, service or {})
        except Exception:
            source_rank = (-1, ())
        confidence = int(info.get("confidence") or 0)
        # Explicit MANUAL always wins. A durable AUTO choice then wins over raw
        # SRP claims. For plain SRP claims, use the same provider/country-aware
        # source ownership rank as Import All, then confidence as tie-breaker.
        if owner_class >= 2:
            return (owner_class, confidence, source_rank,
                    str(info.get("source_id") or ""), str(info.get("channel_id") or ""))
        return (owner_class, source_rank, confidence,
                str(info.get("source_id") or ""), str(info.get("channel_id") or ""))

    def _ref_lookup_keys(self, ref):
        raw = str(ref or "").strip()
        if not raw:
            return []
        cached = self._ref_keys_cache.get(raw)
        if cached is not None:
            return cached
        out = [raw]
        short = raw.rstrip(":").strip()
        if short and short not in out:
            out.append(short)
        try:
            canon = str(channel_registry.canonical_service_ref(raw) or "").strip()
            if canon and canon not in out:
                out.append(canon)
        except Exception:
            pass
        # 8.1.1: satellite receivers can easily expose >8k services across
        # Reception Lists. Clearing the whole cache at 8192 caused severe cache
        # thrashing while moving between satellites. Keep a larger bounded cache;
        # it is invalidated explicitly when the receiver snapshot changes.
        # rc84: 16384 was below the 12k services + mapped-view keys touched on
        # open, so the cache emptied itself mid-way. Keys depend only on the
        # ref text, so a larger bound is safe.
        if len(self._ref_keys_cache) > 65536:
            self._ref_keys_cache.clear()
        self._ref_keys_cache[raw] = out
        return out

    def _mapping_infos_for_ref(self, ref):
        rows = []
        seen = set()
        for key in self._ref_lookup_keys(ref):
            for info in self._mapped_info_by_ref.get(key) or []:
                sig = (str(info.get("source_id") or ""),
                       str(info.get("channel_id") or ""),
                       str(info.get("mode") or ""))
                if sig in seen:
                    continue
                seen.add(sig)
                rows.append(info)
        # 8.2.1: a receiver channel can have several *candidate* SRP claims but
        # only one active owner. Keep diagnostics available while putting the
        # same deterministic primary owner first everywhere in the UI.
        service = {}
        try:
            service = (self._visible_service_by_ref or {}).get(str(ref or "")) or {}
        except Exception:
            service = {}
        rows.sort(key=lambda info: self._mapping_info_rank(info, service), reverse=True)
        return rows

    def _primary_mapping_info_for_ref(self, ref):
        rows = self._mapping_infos_for_ref(ref)
        return rows[0] if rows else None

    def _source_backend(self, src):
        return str((src or {}).get("provider") or "EPG").upper().strip() or "EPG"

    _DIRECT_SHORT_NAMES = {
        "ext_epgscrapers_morocco": "Morocco",
        "ext_epgscrapers_bein": "beIN",
        "ext_epgscrapers_elcinema": "ElCinema",
        "ext_epgscrapers_osn": "OSN",
        "ext_epgscrapers_sport24": "Sport24",
        "ext_epgscrapers_dubaiplus": "Dubai+",
        "ext_epgscrapers_starzplay": "STARZPLAY GCC",
        "ext_epgscrapers_shahid": "Shahid/MBC",
        "ext_epgscrapers_rotana": "Rotana",
        "ext_epgscrapers_stctv": "STC TV",
        "ext_epgscrapers_aljazeera": "Al Jazeera",
        "ext_epgscrapers_alkass": "Al Kass",
        "ext_epgscrapers_tunisiatv": "TunisiaTV",
        "ext_epgscrapers_tabie": "Tabie QMC",
    }

    def _guide_strength(self, source_id, channel_id):
        """rc85: guide strength of one candidate ID (cache-only, no network)."""
        now = time.time()
        snap = getattr(self, "_guide_monitor", None)
        if snap is None or now - float(getattr(self, "_guide_monitor_at", 0) or 0) > 600:
            try:
                snap = github_direct_sync.load() or {}
            except Exception:
                snap = {}
            self._guide_monitor = snap
            self._guide_monitor_at = now
        try:
            return id_quality.strength(source_id, channel_id, data=snap,
                                       profile_lookup=source_quality.get_channel_cached)
        except Exception:
            return id_quality.GOOD, None, False
