# -*- coding: utf-8 -*-
"""Automatic EPG cycle with real stage progress for v6.3.1.

Selected source(s) -> cached beta1 mapping -> OE-Alliance Native Import.  A one-source
cycle stays scoped to that source and does not recalculate the global receiver
coverage report.
"""
from __future__ import print_function
import os
import threading
import time
import gc
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import auto_fix, external_sources, source_catalog, channel_mapper, srp_channel_map, activity_store, source_guard, source_readiness, source_channel_cache
from .source_preferences import SourcePreferences
from .logger import get_logger

log = get_logger(__name__)


# The bar only moves forward: preparation first, then the import, which takes
# about two thirds of the time.
NATIVE_START = 35


class EPGCycleRunner(object):
    def __init__(self, manager, config, on_complete=None, preferences=None, scope_label="FAST IMPORT"):
        self.manager = manager
        self.config = config
        self.on_complete = on_complete
        self.force_download = False
        self.preferences = preferences or SourcePreferences()
        self.scope_label = str(scope_label)
        # rc102: loading one source is not an update of the whole guide. It
        # must not replace the totals of Home nor count as the daily update.
        self.one_source = self.scope_label.upper() == "SOURCE IMPORT"
        self._guide_totals = None
        self.running = False
        self.done = False
        self.stage = "IDLE"
        self.error = None
        self.result = None
        self.started_at = None
        self.import_runner = None
        self._thread = None
        self.progress_percent = 0
        self.progress_detail = ""

    def _progress(self, percent, detail=None, stage=None):
        self.progress_percent = max(0, min(100, int(percent or 0)))
        if detail is not None:
            self.progress_detail = str(detail or "")
        if stage:
            self.stage = str(stage)

    def start(self):
        if self.running or self.manager.is_busy():
            return False
        self.running = True
        self.done = False
        self.stage = "PREPARING"
        self.started_at = time.time()
        if self.one_source:
            self._guide_totals = activity_store.load().get("last_import")
        self._progress(0, "Preparing selected sources", "START")
        self.manager._busy = True
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()
        return True

    def _selected_rows(self):
        by_id = source_catalog.by_catalogue_id()
        return [by_id[sid] for sid in self.preferences.selected_catalogue_ids() if sid in by_id]

    def _run_external(self, item):
        """Refresh one external source directly from its provider URL.

        Universal remote-source policy (8.2.2-rc5): external XMLTV is never
        downloaded to /etc and never read back from a receiver-side XML copy.
        We stream a bounded provider sample, persist only compact channel-ID
        metadata, and build a missing SRP map from a transient /tmp catalogue.
        """
        started = time.time()
        if (item or {}).get("grouped_feed"):
            sid = str((item or {}).get("id") or "")
            mid = str(source_catalog.mapping_source_id(item) or sid)
            name = str((item or {}).get("name") or sid)
            try:
                path = external_sources.download_source(
                    item, self.config.get_epg_output_dir(),
                    retries=max(1, int(self.config.get_retry_count())),
                    timeout=self.config.get_timeout_seconds(), force=self.force_download)
                ids = channel_mapper.read_xmltv_channel_ids_fast(path, mid, name)
                if ids:
                    source_channel_cache.put(
                        sid, name, ids, provider=item.get("provider") or "",
                        region=item.get("region") or "", language=item.get("language") or "",
                        method="grouped-local-xml")
                from .source_preferences import FixedCatalogueSelection
                selection = FixedCatalogueSelection(sid)
                map_report = srp_channel_map.prepare_selected_maps(
                    [item], {sid: {"ok": True, "path": path}}, selection,
                    self.config.get_epg_output_dir(), include_iptv=True, progress_cb=None)
                info = source_guard.inspect_xml(path)
                map_ready = bool(srp_channel_map.map_path_for_source(mid))
                ok = bool(int(info.get("programmes") or 0) > 0 and map_ready)
                source_readiness.put(sid, {
                    "source_id": sid, "source_name": name,
                    "state": "READY" if ok else "MAP NEEDED", "ready": ok,
                    "channels": int(info.get("channels") or len(ids)),
                    "programmes": int(info.get("programmes") or 0),
                    "programmes_partial": False, "complete": True,
                    "map_ready": map_ready,
                    "mapped_refs": int((map_report or {}).get("mapped_service_refs") or 0),
                    "transport": "grouped-local-xml", "local_path": path,
                    "url": str(item.get("url") or "")})
                return {
                    "ok": ok, "path": path, "url": str(item.get("url") or ""),
                    "channels": int(info.get("channels") or len(ids)),
                    "programmes": int(info.get("programmes") or 0),
                    "map_ready": map_ready,
                    "mapped_refs": int((map_report or {}).get("mapped_service_refs") or 0),
                    "transport": "grouped-local-xml", "remote_authoritative": True,
                    "elapsed": max(0.0, time.time() - started),
                    "error": "" if ok else "Grouped XML ready but ServiceRef map has no usable links",
                }
            except Exception as exc:
                log.exception("Grouped XML refresh failed for %s", name)
                return {"ok": False,
                        "path": external_sources.local_xml_path(item, self.config.get_epg_output_dir()),
                        "url": str(item.get("url") or ""), "channels": 0, "programmes": 0,
                        "transport": "grouped-local-xml", "remote_authoritative": True,
                        "elapsed": max(0.0, time.time() - started), "error": str(exc)}
        try:
            row = source_readiness.probe_remote(
                item, self.config.get_epg_output_dir(),
                timeout=self.config.get_timeout_seconds(), prepare_map=True,
                quality_scan=6 * 1024 * 1024, max_programmes=700)
            ok = bool((row or {}).get("ready"))
            return {
                "ok": ok,
                "path": "",  # external feeds never have a persistent local XML path
                "url": str((row or {}).get("url") or item.get("url") or ""),
                "channels": int((row or {}).get("channels") or 0),
                "programmes": int((row or {}).get("programmes") or 0),
                "map_ready": bool((row or {}).get("map_ready")),
                "mapped_refs": int((row or {}).get("mapped_refs") or 0),
                "transport": "remote-stream",
                "remote_authoritative": True,
                "elapsed": max(0.0, time.time() - started),
                "error": "" if ok else str((row or {}).get("state") or "Remote source is not ready"),
            }
        except Exception as exc:
            return {"ok": False, "path": "", "url": str(item.get("url") or ""),
                    "channels": 0, "programmes": 0, "transport": "remote-stream",
                    "remote_authoritative": True,
                    "elapsed": max(0.0, time.time() - started), "error": str(exc)}

    def _import_artifact_state(self, item):
        """Cheap, network-free readiness check used before Import Source/All.

        RC9 contract:
        - external sources never need a local XMLTV copy, but need the compact
          remote Channel-ID shard + SRP map used by Smart Mapping/Native Import.
        Missing first-use artifacts trigger one automatic source-scoped refresh
        before the import continues. Existing prepared sources stay on the fast
        read-only path.
        """
        item = item or {}
        sid = str(item.get("id") or "")
        mid = str(source_catalog.mapping_source_id(item) or "")
        map_path = ""
        try:
            map_path = srp_channel_map.map_path_for_source(mid)
        except Exception:
            map_path = ""
        map_ready = bool(map_path and os.path.isfile(map_path))
        state = {"source_id": sid, "mapping_id": mid, "map_ready": map_ready,
                 "catalog_ready": False, "xml_ready": False, "ready": False,
                 "reason": ""}
        try:
            state["catalog_ready"] = bool(source_channel_cache.has(sid))
        except Exception:
            state["catalog_ready"] = False
        if item.get("grouped_feed"):
            path = external_sources.local_xml_path(item, self.config.get_epg_output_dir())
            state["path"] = path
            try:
                state["xml_ready"] = bool(path and os.path.isfile(path) and os.path.getsize(path) > 32)
            except Exception:
                state["xml_ready"] = False
            state["ready"] = bool(state["xml_ready"] and map_ready)
            if not state["xml_ready"]:
                state["reason"] = "Grouped XML missing"
            elif not map_ready:
                state["reason"] = "Grouped XML ready; ServiceRef map missing"
            return state
        # RC20 FAST IMPORT CONTRACT:
        # Native EPGImport consumes the persistent ServiceRef map + live URL.
        # A compact Channel-ID catalogue is useful for Smart Mapping, but it
        # is NOT an import dependency once the SRP map already exists.  RC19
        # incorrectly required both, so Import All could re-probe dozens of
        # remote XMLTV feeds (up to 6 MB / 700 programmes each) before every
        # import even though their maps were already valid.
        state["ready"] = bool(map_ready)
        if not map_ready:
            state["reason"] = ("ServiceRef map missing; cached Channel-ID catalogue available"
                               if state["catalog_ready"] else
                               "ServiceRef map and Channel-ID catalogue missing")
        return state

    def _auto_prepare_for_import(self, selected):
        """Prepare only missing first-use artifacts before Native Import.

        RC18 multi-import rule:
        - already-ready sources are reused with zero I/O;
        - local EPGManager generators remain sequential to protect RAM/CPU;
        - missing remote catalogues are probed in a small bounded pool;
        - SRP map publication remains sequential because the shared SRP index is
          a single-writer structure;
        - mapping ownership is read-only throughout this stage.

        This gives the user a real multi-source prepare path without ever
        running several Native EPGImport writers against eEPGCache at once.
        """
        selected = list(selected or [])
        report = {"checked": len(selected), "prepared": 0, "already_ready": 0,
                  "failed": 0, "rows": [], "parallel_remote_workers": 0}
        if not selected:
            return report

        total = len(selected)
        completed = 0
        remote_missing = []

        # First pass is cache-only and cheap.  It also means a batch containing
        # ten sources but only two first-use feeds performs network work for two.
        for item in selected:
            sid = str((item or {}).get("id") or "")
            name = str((item or {}).get("name") or sid)
            before = self._import_artifact_state(item)
            # rc36.4: grouped feeds are full receiver XML artefacts. On first
            # import, download the complete group file and publish its SRP map
            # instead of preparing only a transient remote channel header.
            if item.get("grouped_feed") and not before.get("ready"):
                old_force = self.force_download
                try:
                    self.force_download = not bool(before.get("xml_ready"))
                    grouped_result = self._run_external(item)
                finally:
                    self.force_download = old_force
                before = self._import_artifact_state(item)
                if before.get("ready") and (grouped_result or {}).get("ok"):
                    report["prepared"] += 1
                    report["rows"].append({"id": sid, "name": name,
                                           "action": "grouped-full-xml", "ok": True,
                                           "detail": str((grouped_result or {}).get("path") or "READY")})
                    completed += 1
                    continue
            if before.get("ready"):
                report["already_ready"] += 1
                report["rows"].append({"id": sid, "name": name, "action": "reuse", "ok": True})
                completed += 1
                continue
            remote_missing.append((item, before))

        # RC20: first-use remote preparation is CHANNEL-HEADER ONLY.  Import All
        # never needs a programme-quality sample just to construct a missing SRP
        # map.  Reuse an existing compact catalogue with zero network I/O; only
        # truly missing catalogues are harvested concurrently and parsing stops at
        # the first <programme> whenever the feed exposes normal <channel> rows.
        remote_probe = {}
        remote_network = []
        for item, before in remote_missing:
            sid = str((item or {}).get("id") or "")
            if before.get("catalog_ready"):
                remote_probe[sid] = {"item": item, "before": before,
                                     "row": {"state": "CACHED CHANNEL IDS"}, "error": ""}
            else:
                remote_network.append((item, before))

        if remote_network:
            try:
                configured = (self.config.get_effective_parallel_workers()
                              if hasattr(self.config, "get_effective_parallel_workers") else 2)
            except Exception:
                configured = 2
            # Header harvesting is light I/O and does not touch eEPGCache.  Six
            # bounded workers are safe on Zero 4K and drastically shorten first use.
            workers = max(1, min(6, int(configured or 2), len(remote_network)))
            report["parallel_remote_workers"] = int(workers)
            self._progress(3 + int(5.0 * completed / max(1, total)),
                           "%d new remote map(s) • %d fast header worker(s)" % (len(remote_network), workers),
                           "FAST MAP PREPARE")

            def _probe_remote_first_use(item):
                return source_readiness.harvest_remote_catalog_fast(
                    item, timeout=self.config.get_timeout_seconds())

            try:
                with ThreadPoolExecutor(max_workers=workers) as executor:
                    futures = {executor.submit(_probe_remote_first_use, item): (item, before)
                               for item, before in remote_network}
                    for future in as_completed(futures):
                        item, before = futures[future]
                        sid = str((item or {}).get("id") or "")
                        name = str((item or {}).get("name") or sid)
                        try:
                            row = future.result() or {}
                            remote_probe[sid] = {"item": item, "before": before, "row": row, "error": ""}
                        except Exception as exc:
                            remote_probe[sid] = {"item": item, "before": before, "row": {}, "error": str(exc)}
                            log.exception("Fast first-use catalogue harvest failed for %s", name)
                        completed += 1
                        pct = 3 + int(5.0 * completed / max(1, total))
                        self._progress(pct, "%d / %d source(s) prepared" % (completed, total), "FAST MAP PREPARE")
            except Exception:
                log.exception("Fast remote catalogue pool failed")

        # Publish only missing SRP maps, one at a time, from the compact channel
        # shards created above.  No second provider download is needed.
        remote_done = 0
        for item, before in remote_missing:
            sid = str((item or {}).get("id") or "")
            name = str((item or {}).get("name") or sid)
            result = remote_probe.get(sid) or {"row": {}, "error": "Remote preparation did not complete"}
            row = dict(result.get("row") or {})
            detail = str(result.get("error") or row.get("state") or "")
            ok = False
            mapped_refs = 0
            catalog = None
            try:
                after = self._import_artifact_state(item)
                if after.get("catalog_ready") and not after.get("map_ready"):
                    channels = source_channel_cache.get(sid)
                    if channels:
                        self._progress(8 + int(4.0 * remote_done / max(1, len(remote_missing))),
                                       "%s  •  publishing map" % name, "MAP CACHE")
                        catalog = source_readiness._write_temporary_catalog(sid, channels)
                        map_ok, mapped_refs = source_readiness._prepare_map(
                            item, catalog, self.config.get_epg_output_dir())
                        if map_ok:
                            cached = source_readiness.get(sid) or row
                            cached["map_ready"] = True
                            cached["mapped_refs"] = max(int(cached.get("mapped_refs") or 0), int(mapped_refs or 0))
                            if int(cached.get("programmes") or 0) > 0 and not bool(cached.get("placeholder")):
                                cached["state"] = "READY"
                                cached["ready"] = True
                            source_readiness.put(sid, cached)
                after = self._import_artifact_state(item)
                ok = bool(after.get("ready"))
                if not detail:
                    detail = "READY" if ok else str(after.get("reason") or "Not ready")
            except Exception as exc:
                detail = str(exc)
                log.exception("Sequential SRP publication failed for %s", name)
            finally:
                if catalog:
                    try:
                        os.unlink(catalog)
                    except Exception:
                        pass

            report["rows"].append({"id": sid, "name": name, "action": "parallel-auto-refresh",
                                   "ok": bool(ok), "detail": detail, "mapped_refs": int(mapped_refs or 0)})
            if ok:
                report["prepared"] += 1
            else:
                report["failed"] += 1
            remote_done += 1

        return report

    def _worker(self):
        selected = self._selected_rows()
        if not selected:
            self._finalize(False, "No country/source selected")
            return
        # RC9 import contract: Import Source / Import All stays read-only for
        # already-prepared mappings, but a first-use source must not require a
        # separate GREEN Refresh. Missing source-scoped artifacts are prepared
        # automatically, once, immediately before Native Import.  Existing maps
        # are never rebuilt here and MappingStore ownership is never rewritten.
        # rc36.8: Import All always refreshes the selected direct XMLTV feeds
        # from GitHub into /etc/epgmanager_epg before Native Import.
        from . import github_direct_stream
        direct_sync = github_direct_stream.check_selected_sources(selected)
        self._direct_xml_sync = direct_sync
        failed_ids = set(str((r or {}).get("id") or "") for r in
                         (direct_sync or {}).get("rows", []) if not (r or {}).get("ok"))
        ready_selected = [x for x in selected if str((x or {}).get("id") or "") not in failed_ids]
        if not ready_selected:
            self._finalize(False, "GitHub XML download failed for all selected sources",
                           extra={"direct_xml_sync": direct_sync})
            return
        self._progress(3, "Checking ServiceRef maps for fresh XML feeds", "AUTO PREPARE")
        auto_prepare = self._auto_prepare_for_import(ready_selected)
        self._service_map_repair = {
            "ok": not bool(int((auto_prepare or {}).get("failed") or 0)),
            "needed": int((auto_prepare or {}).get("prepared") or 0) + int((auto_prepare or {}).get("failed") or 0),
            "remaining": int((auto_prepare or {}).get("failed") or 0),
            "cache_reused": not bool(int((auto_prepare or {}).get("prepared") or 0)),
            "mapping_locked": True,
            "auto_prepare": auto_prepare,
        }
        # rc99: give channels without a guide a proven ID of these sources.
        # Skipped in a second when nothing changed; never blocks the import.
        if auto_fix.enabled() and not self.one_source:
            self._progress(12, "Looking for channels without a guide", "REPAIR")
            self._auto_fix = auto_fix.run_process()
        if int((auto_prepare or {}).get("prepared") or 0):
            self._progress(28, "%d source(s) auto-prepared" % int(auto_prepare.get("prepared") or 0), "PREPARE")
        else:
            self._progress(28, "Prepared source cache reused", "PREPARE")
        self._start_direct_native_on_main_thread(ready_selected)

    def _start_direct_native_on_main_thread(self, selected):
        """Low-impact Native import.

        All file parsing, channels.xml merging and priority arbitration are
        prepared on the existing EPGCycle worker thread.  Only the tiny
        eEPGCache/EPGImport ``beginImport`` hand-off is posted to Enigma's main
        thread.  This removes the most common pre-import spinner on Vu+ boxes.
        """
        try:
            from .direct_native_import import DirectEPGImportRunner
            self._progress(30, "Building fast receiver-only import plan", "FAST PREPARE")
            runner = DirectEPGImportRunner(
                selected,
                epg_dir=self.config.get_epg_output_dir(),
                only_iptv=self.config.get_native_import_only_iptv(),
                long_desc_days=self.config.get_native_long_desc_days(),
                epg_days=self.config.get_epg_days(),
                on_done=lambda result: self._native_done(result, {}, {"mode":"direct_import_low_impact"}))
            sources, stats = runner.prepare()
            if not sources:
                skipped = list(stats.get("skipped_source_names") or [])
                self._finalize(False,
                    "No mapped source is ready yet" + ((": " + ", ".join(skipped[:4])) if skipped else ""),
                    extra={"import_prepare": stats, "skipped_sources": skipped})
                return
            self._skipped_import_sources = list(stats.get("skipped_source_names") or [])
            self.import_runner = runner
            self._progress(NATIVE_START, "Native EPGImport ready", "NATIVE IMPORT")
        except Exception as exc:
            log.exception("Direct Native Import preparation failed")
            self._finalize(False, "Native Import preparation failed: %s" % exc)
            return

        def start_native():
            try:
                runner.start()
            except Exception as exc:
                log.exception("Direct Native Import could not start")
                self._finalize(False, "Native Import failed to start: %s" % exc)
        try:
            from twisted.internet import reactor
            reactor.callFromThread(start_native)
        except Exception as exc:
            self._finalize(False, "Enigma/Twisted reactor unavailable: %s" % exc)

    def _native_done(self, import_result, downloads, map_report):
        ok = bool((import_result or {}).get("ok"))
        # Only a successful import advances the success timestamp. Failed or
        # zero-event scheduled imports must remain retryable.
        if ok and not self.one_source:
            self.config.set_last_native_import(time.time())
        if self.one_source and self._guide_totals:
            activity_store.update("last_import", self._guide_totals)
        self._progress(100, "%d event(s) imported" % int((import_result or {}).get("imported_events") or 0), "DONE" if ok else "ERROR")
        skipped = list(getattr(self, "_skipped_import_sources", []) or [])
        if ok and skipped:
            message = "EPG import completed; skipped unavailable: %s" % ", ".join(skipped[:4])
        else:
            message = "EPG import completed" if ok else "Native Import completed with no events"
        self._finalize(ok, message,
                       extra={"downloads": downloads, "mapping": map_report, "import": import_result,
                              "skipped_sources": skipped,
                              "direct_xml_sync": dict(getattr(self, "_direct_xml_sync", {}) or {})})

    def _finalize(self, ok, message, extra=None):
        self.running = False
        self.done = True
        self.stage = "DONE" if ok else "ERROR"
        self.error = None if ok else str(message)
        if ok:
            self.progress_percent = 100
        self.manager._busy = False
        result = {"ok": bool(ok), "message": str(message), "stage": self.stage,
                  "scope": self.scope_label, "elapsed": round(max(0.0, time.time() - (self.started_at or time.time())), 2)}
        if extra:
            result.update(extra)
        self.result = result
        if not self.one_source:
            activity_store.record_cycle(ok=bool(ok), message=str(message), stage=self.stage, elapsed=result["elapsed"])
        callback = self.on_complete
        if callback:
            try:
                callback(result)
            except Exception:
                log.exception("EPG cycle completion callback failed")
        # Do not pin the completed import engine / mapping report in RAM.
        # Dashboard state is persisted in activity_store and is enough after
        # completion. This matters on low-memory Vu+ receivers.
        self.on_complete = None
        self.import_runner = None
        self._thread = None
        if getattr(self.manager, "_cycle_runner", None) is self:
            self.manager._cycle_runner = None
        try:
            gc.collect()
        except Exception:
            pass

    def status(self):
        percent = int(self.progress_percent or 0)
        detail = self.progress_detail
        native = None
        if self.running and self.stage == "NATIVE IMPORT" and self.import_runner is not None:
            try:
                native = self.import_runner.status()
                total = int(native.get("total_sources") or 0)
                index = int(native.get("source_index") or 0)
                if total > 0:
                    percent = max(percent, min(99, NATIVE_START + int((99 - NATIVE_START) * index / total)))
                src = native.get("source_name") or "EPG Import"
                detail = "%s  •  %d event(s) imported" % (src, int(native.get("imported_events") or 0))
            except Exception:
                native = None
        return {"running": self.running, "done": self.done, "stage": self.stage, "error": self.error,
                "elapsed": max(0, int(time.time() - (self.started_at or time.time()))), "result": self.result,
                "percent": max(0, min(100, percent)), "detail": detail,
                "native": native}
