# -*- coding: utf-8 -*-
"""rc99: the plugin looks for channels without a guide and repairs them itself.

Before every import each TV channel of the receiver (satellite lists and
bouquets) is checked:
  - the channel has no EPG ID, or its automatic ID has no programmes any more;
  - a source the user has switched ON carries the same channel, the matching
    engine marks it safe ("auto") and that ID is proven to have programmes.
Only then the channel gets that ID ("auto-repair" mapping). Channels mapped,
unmapped or ignored by the user are never touched, and every repair can be
undone in one step.

The analysis reads tens of thousands of IPTV channels, so it runs as a separate
low-priority process: the Enigma2 interface stays fluid and the memory is given
back at the end. Nothing is analysed again while the receiver lists, the
sources and their IDs are unchanged.
"""
from __future__ import print_function

import hashlib
import json
import os
import re
import sys
import time

STATE_PATH = "/etc/enigma2/epgmanager_auto_fix.json"
UNDO_PATH = "/etc/enigma2/epgmanager_auto_fix_undo.json"
OFF_PATH = "/etc/enigma2/epgmanager_auto_fix.off"
MODE = "auto-repair"
REASON = "auto-fix rc99"
MIN_CONFIDENCE = 900
MIN_HOURS = 6.0
MIN_FREE_MB = 220
TIMEOUT = 900
KEEP_NAMES = 400
RULES = 2  # raise it when the rules change: forces a new analysis


# ------------------------------------------------------------ small files
def _read(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


def load_state(path=None):
    return _read(path or STATE_PATH)


def enabled(path=None):
    return not os.path.exists(path or OFF_PATH)


def set_enabled(on, path=None):
    path = path or OFF_PATH
    try:
        if on:
            if os.path.exists(path):
                os.unlink(path)
        else:
            with open(path, "w") as fh:
                fh.write("off\n")
    except OSError:
        pass
    return enabled(path)


# --------------------------------------------------------- where it airs
# The guides with a proven ID are Arabic / MENA feeds. Discovery, Cartoon
# Network, beIN or CBC exist all over the world with other programmes, so a
# worldwide name is only repaired in an Arabic list or on an Arabic satellite.
_MENA_CODES = set("ar ara mena ma dz tn ly eg sa ksa qa ae uae ps lb jo iq kw bh om ye sy".split())
_ARAB_LIST = re.compile(
    r"\b(?:arab\w*|mena|maghr\w*|maro[ck]\w*|morocc\w*|alg[eé]ri\w*|tunisi\w*|egypt\w*|[eé]gypt\w*|"
    r"golfe|gulf|khal\w*|saudi\w*|emirat\w*|qatar\w*|kuwait\w*|oman\w*|bahrain\w*|jordan\w*|leban\w*|liban\w*|"
    r"iraq\w*|syri\w*|yemen\w*|liby\w*|palestin\w*|nilesat|badr|bein|osn\+?|shahid|mbc|rotana|stc|thmanyah)\b|\bar$|[\u0621-\u064a]")
_ARAB_NAME = re.compile(
    r"\b(?:rotana|osn\w*|al ?jazeera|al ?arabiya|al ?hadath|ar+yadia|al ?aoula|2m|medi ?1|shahid|thmanyah|spacetoon|"
    r"dubai|abu dhabi|al ?quran|al ?sunnah|saudi\w*|ksa|oman|qatar|kuwait|bahrain|jordan|lebanon|sharjah|fujairah|asharq|arabia|arabic|arabiya|"
    r"zee (?:aflam|alwan)|mbc (?:\d|action|drama|masr|max|bollywood|iraq|persia|mood|variety))\b|[\u0621-\u064a]")
_ARAB_ORBITS = ((-8.5, -6.5), (25.0, 26.5))
# "ONE" is not the Egyptian channel "ON E".
_VAGUE = set(("one", "channelone", "onechannel"))


def arabic_place(group, service):
    """True when this channel of this list can carry an Arabic / MENA guide."""
    name = str((service or {}).get("name") or "").casefold()
    core = re.sub(r"[^a-z]|(?<![a-z])(?:hd|sd|fhd|uhd|hevc)(?![a-z])", "", name)
    if core in _VAGUE and not name.startswith("on e"):
        return False
    if (group or {}).get("kind") == "sat":
        try:
            orbital = float(service.get("orbital"))
        except (TypeError, ValueError):
            orbital = 999.0
        if any(low <= orbital <= high for low, high in _ARAB_ORBITS):
            return True
        return bool(_ARAB_NAME.search(name))
    label = str((group or {}).get("label") or "").casefold().strip()
    code = re.match(r"([a-z]{2,4})(?=\s*[|:\-]|\s)", label)
    if code and code.group(1) in _MENA_CODES:
        return True
    foreign = bool(code and len(code.group(1)) == 2)  # "FR beIN", "MY MALAYSIA"
    if not foreign and _ARAB_LIST.search(label):
        return True
    return bool(_ARAB_NAME.search(name))


# -------------------------------------------------------------- decision
def pick(rows, min_confidence=MIN_CONFIDENCE):
    """Classify the ranked matches of one channel without a guide.

    Returns (kind, row): "fix" = safe and proven, "review" = the user has to
    choose, "none".
    """
    rows = [r for r in rows or [] if not r.get("_suggestion_current")]
    alive = [r for r in rows if int(r.get("_guide_class", 1)) < 3]
    for row in alive:
        if not row.get("_precision_auto") or int(row.get("_precision_confidence") or 0) < int(min_confidence):
            continue
        hours = row.get("_guide_hours")
        if row.get("_suggestion_active") and row.get("_guide_label") and float(hours or 0) >= MIN_HOURS:
            return "fix", row
    return ("review", alive[0]) if alive else ("none", None)


def live_index(index, active, strength):
    """The name index limited to IDs that can be used for a repair: sources
    that are ON, with a proven guide. Row numbers stay the same."""
    if int((index or {}).get("_format") or 0) != 2:
        return None
    rows = index.get("rows") or ()
    good = set()
    for pos, row in enumerate(rows):
        sid = str((row or {}).get("source_id") or "")
        if sid not in active:
            continue
        klass, hours, known = strength(sid, (row or {}).get("channel_id"))
        if known and int(klass) < 3 and float(hours or 0) >= MIN_HOURS:
            good.add(pos)
    buckets = {}
    for key, positions in (index.get("buckets") or {}).items():
        keep = [p for p in positions if int(p) in good]
        if keep:
            buckets[key] = keep
    return dict(index, buckets=buckets)


def analyse(engine, empty_class=3, has_candidate=None):
    """Check every TV channel once. Returns (report, records)."""
    counts = dict.fromkeys(("channels", "ok", "off", "dead", "fix", "review", "none"), 0)
    seen, records, names = set(), {}, []
    known_names = {}
    cache = {}
    key_of = engine.store._canonical_ref_key
    for group in engine.groups:
        for service in engine.services(group):
            ref = str(service.get("ref") or "")
            key = key_of(ref)
            if not key or key in seen:
                continue
            seen.add(key)
            counts["channels"] += 1
            if engine.is_blocked(ref) or engine.store.is_ignored(ref):
                counts["off"] += 1
                continue
            owner = engine.owner(service)
            if owner:
                klass, _hours, known = engine._guide_strength(owner.get("source_id"), owner.get("channel_id"))
                if not known or int(klass) != int(empty_class) or \
                        str(owner.get("mode") or "").lower() == "manual":
                    counts["ok"] += 1
                    continue
                counts["dead"] += 1
            if not arabic_place(group, service):
                counts["none"] += 1
                continue
            if has_candidate is not None:
                label = str(service.get("clean_name") or service.get("name") or "")
                if label not in known_names:
                    known_names[label] = bool(has_candidate(service))
                if not known_names[label]:
                    counts["none"] += 1
                    continue
            if owner:
                kind, row = pick(engine.matches(service, limit=8))
            else:
                # The same name in the same list always gives the same answer:
                # IPTV lists repeat a channel in many qualities and folders.
                memo = (str(service.get("name") or ""), str(group.get("key") or ""))
                if memo not in cache:
                    cache[memo] = pick(engine.matches(service, limit=8))
                kind, row = cache[memo]
            counts[kind] += 1
            if kind != "fix":
                continue
            sid, cid = str(row["source_id"]), str(row["channel_id"])
            rec = records.setdefault((sid.lower(), cid.lower()), {
                "source_id": sid, "channel_id": cid,
                "display_name": str(row.get("display_name") or cid),
                "confidence": int(row.get("_precision_confidence") or 0), "refs": []})
            rec["refs"].append(ref)
            if len(names) < KEEP_NAMES:
                names.append([str(service.get("name") or ""), rec["display_name"],
                              str(row.get("_suggestion_source_label") or sid), str(group.get("label") or "")])
        cache.clear()
    report = dict(counts)
    # "ok" of the saved state means the run itself succeeded.
    report["with_guide"] = report.pop("ok")
    report["names"] = names
    return report, list(records.values())


# -------------------------------------------------------------- writing
def apply(store, records):
    """Save the repairs in one write. Returns ({key: [refs added]}, count).

    MappingStore.bulk_assign_auto_exclusive compares every reference with every
    other one; with a few thousand IPTV channels that takes minutes on a box.
    """
    canon = store._canonical_ref_key
    mappings = store._data.setdefault("mappings", {})
    protected = set(canon(r) for r in list(store.blocked_refs() or []) + list(store.ignored_refs() or []))
    for rec in mappings.values():
        if str((rec or {}).get("mode") or "manual").lower() == "manual":
            protected.update(canon(r) for r in (rec or {}).get("refs") or [])
    wanted = {}
    for rec in sorted(records, key=lambda r: -int(r.get("confidence") or 0)):
        for ref in rec.get("refs") or []:
            key = canon(ref)
            if key and key not in protected and key not in wanted:
                wanted[key] = (rec, str(ref))
    # Channels that already use this very ID need no repair.
    for key, (rec, _ref) in list(wanted.items()):
        now = mappings.get(store._key(rec["source_id"], rec["channel_id"])) or {}
        if any(canon(r) == key for r in now.get("refs") or []):
            wanted.pop(key)
    if not wanted:
        return {}, 0
    before = {}
    # A repaired channel leaves its old automatic ID: one channel, one guide.
    for mkey in list(mappings):
        rec = mappings[mkey] or {}
        if str(rec.get("mode") or "manual").lower() == "manual":
            continue
        refs = list(rec.get("refs") or [])
        keep = [r for r in refs if canon(r) not in wanted]
        if len(keep) != len(refs):
            before[mkey] = dict(rec, refs=refs)
            if keep:
                mappings[mkey] = dict(rec, refs=keep)
            else:
                mappings.pop(mkey)
    added = {}
    for rec, ref in wanted.values():
        mkey = store._key(rec["source_id"], rec["channel_id"])
        old = mappings.get(mkey)
        if old is None:
            old = {"refs": [], "mode": MODE, "display_name": rec.get("display_name") or rec["channel_id"],
                   "confidence": int(rec.get("confidence") or 0), "reason": REASON}
            before.setdefault(mkey, None)
        elif mkey not in before:
            before[mkey] = dict(old, refs=list(old.get("refs") or []))
        if str(old.get("mode") or "manual").lower() == "manual":
            # Never add channels to a choice of the user under his name.
            if before.get(mkey) == old:
                before.pop(mkey, None)
            continue
        mappings[mkey] = dict(old, refs=list(old.get("refs") or []) + [ref])
        added.setdefault(mkey, []).append(ref)
    count = sum(len(v) for v in added.values())
    if count:
        store._data.setdefault("history", []).append({
            "ts": int(time.time()), "action": "manual_delta", "label": "Auto fix",
            "affected_keys": sorted(before), "before_records": before, "generated_backups": []})
        store._data["history"] = store._data["history"][-40:]
        store._save()
    return added, count


def undo(store=None, state_path=None, undo_path=None, off_path=None):
    """Take back every automatic repair and stop repairing until turned on."""
    if store is None:
        from .mapping_store import MappingStore
        store = MappingStore()
    done = _read(undo_path or UNDO_PATH).get("added") or {}
    canon = store._canonical_ref_key
    mappings = store._data.setdefault("mappings", {})
    count = 0
    for mkey, refs in done.items():
        rec = mappings.get(mkey)
        if not rec or str(rec.get("mode") or "").lower() != MODE:
            continue
        drop = set(canon(r) for r in refs)
        keep = [r for r in rec.get("refs") or [] if canon(r) not in drop]
        count += len(rec.get("refs") or []) - len(keep)
        if keep:
            mappings[mkey] = dict(rec, refs=keep)
        else:
            mappings.pop(mkey)
    if count:
        store._save()
    set_enabled(False, off_path)
    _write(undo_path or UNDO_PATH, {"added": {}})
    state = load_state(state_path)
    state.update(fixed_total=0, fix=0, names=[], signature="", undone=count)
    _write(state_path or STATE_PATH, state)
    return count


# ------------------------------------------------------------- signature
def signature():
    """Changes when the channel lists, the sources or their live IDs change."""
    from . import github_direct_sync
    from .source_preferences import SourcePreferences
    digest = hashlib.sha1(("rules%d" % RULES).encode())
    base = "/etc/enigma2"
    try:
        names = sorted(n for n in os.listdir(base) if n == "lamedb" or n.endswith(".tv"))
    except OSError:
        names = []
    for name in names:
        try:
            st = os.stat(os.path.join(base, name))
            # Enigma2 rewrites lamedb on every restart without changing it.
            stamp = 0 if name == "lamedb" else int(st.st_mtime)
            digest.update(("%s:%d:%d;" % (name, stamp, st.st_size)).encode("utf-8", "replace"))
        except OSError:
            pass
    try:
        digest.update(json.dumps(sorted(str(x) for x in SourcePreferences().selected_mapping_ids())).encode())
    except Exception:
        pass
    data = github_direct_sync.load() or {}
    live = []
    for stem, rows in (data.get("id_monitor") or {}).items():
        for row in rows or []:
            if int((row or {}).get("future_programmes") or 0) > 0:
                live.append("%s/%s" % (stem, (row or {}).get("id")))
    digest.update("|".join(sorted(live)).encode("utf-8", "replace"))
    return digest.hexdigest()


# --------------------------------------------------------------- running
def run(force=False, dry=False):
    """Analyse and repair in this process. Returns the saved state."""
    started = time.time()
    old = load_state()
    sig = signature()
    if not force and old.get("signature") == sig and old.get("ok"):
        return dict(old, unchanged=True)
    from .simple_mapping_engine import MappingEngine
    from . import id_quality, manual_match_lite, smart_boot_name_index, smart_mapping_warm_cache
    engine = MappingEngine(None).load(wait=240.0)
    if not engine.groups:
        raise RuntimeError("the receiver channel lists are not ready")
    engine.refine_owners()
    index = smart_boot_name_index.snapshot() or (smart_mapping_warm_cache.snapshot() or {}).get("smart_name_index") or {}
    index = live_index(index, engine._auto_allowed_source_ids(), engine._guide_strength)
    if not index or not index.get("buckets"):
        raise RuntimeError("the guide sources are not ready")
    # This process only does the repair: the matching engine reads the small
    # index (live IDs of the sources that are ON) instead of every source.
    smart_boot_name_index.snapshot = lambda *_a, **_k: index
    report, records = analyse(engine, id_quality.EMPTY,
                              lambda service: manual_match_lite.candidate_rows(service, index, limit=4))
    if dry:
        return dict(report, records=records, elapsed=round(time.time() - started, 1))
    # The interface may have saved a choice meanwhile: work on the newest file.
    from .mapping_store import MappingStore
    added, count = apply(MappingStore(), records)
    saved = _read(UNDO_PATH).get("added") or {}
    if added:
        for key, refs in added.items():
            for other in list(saved):  # a channel repaired again has moved
                saved[other] = [r for r in saved[other] if r not in set(refs)]
            saved[key] = list(saved.get(key) or []) + refs
        saved = dict((k, v) for k, v in saved.items() if v)
        _write(UNDO_PATH, {"added": saved})
    state = dict(report, ok=True, ts=int(time.time()), signature=sig, fix=count,
                 fixed_total=sum(len(v) for v in saved.values()),
                 elapsed=round(time.time() - started, 1))
    if not count:
        state["names"] = old.get("names") or []
    elif old.get("names"):
        state["names"] = (report["names"] + old["names"])[:KEEP_NAMES]
    _write(STATE_PATH, state)
    return state


def _free_mb():
    try:
        with open("/proc/meminfo") as fh:
            for line in fh:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except Exception:
        pass
    return None


def run_process(force=False, timeout=TIMEOUT):
    """Run the analysis in its own low-priority process; never raises."""
    import subprocess
    from .logger import get_logger
    log = get_logger(__name__)
    if not enabled():
        return {"ok": True, "skipped": "off"}
    try:
        if not force:
            old = load_state()
            now = signature()
            if (old.get("ok") and old.get("signature") == now) or old.get("too_slow") == now:
                return dict(old, unchanged=True)
        free = _free_mb()
        if free is not None and free < MIN_FREE_MB:
            log.warning("Auto fix skipped: only %d MB free", free)
            return {"ok": False, "skipped": "memory"}
        plugin_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cmd = [sys.executable or "python3", os.path.abspath(__file__), plugin_dir] + (["force"] if force else [])
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                preexec_fn=lambda: os.nice(15), close_fds=True)
        end = time.time() + timeout
        while proc.poll() is None:
            if time.time() > end:
                proc.kill()
                proc.wait()
                log.warning("Auto fix stopped before the end")
                # Too slow for this receiver: wait for new lists before retrying.
                state = load_state()
                state.update(ok=False, error="too slow on this receiver", ts=int(time.time()), too_slow=signature())
                _write(STATE_PATH, state)
                return {"ok": False, "skipped": "timeout"}
            time.sleep(0.5)
        if proc.returncode:
            log.warning("Auto fix failed: %s", load_state().get("error") or proc.returncode)
            return {"ok": False, "skipped": "error"}
        state = load_state()
        log.info("Auto fix: %d channels checked, %d repaired, %d to choose, %.0fs", int(state.get("channels") or 0),
                 int(state.get("fix") or 0), int(state.get("review") or 0), float(state.get("elapsed") or 0))
        return state
    except Exception:
        log.exception("Auto fix could not run")
        return {"ok": False, "skipped": "error"}


def _main(argv):
    plugin_dir = argv[1]
    # .../Plugins/Extensions/EPGManager: import the package by its short name,
    # without Enigma2's own Plugins package.
    sys.path[:] = [p for p in sys.path if os.path.abspath(p or ".") != os.path.dirname(os.path.abspath(__file__))]
    sys.path.insert(0, os.path.dirname(plugin_dir))
    import importlib
    module = importlib.import_module(os.path.basename(plugin_dir) + ".core.auto_fix")
    try:
        module.run(force="force" in argv[2:])
        return 0
    except Exception as exc:
        state = module.load_state()
        state.update(ok=False, error="%s: %s" % (type(exc).__name__, str(exc)[:160]), ts=int(time.time()))
        module._write(module.STATE_PATH, state)
        return 1


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
