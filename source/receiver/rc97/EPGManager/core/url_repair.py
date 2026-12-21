# -*- coding: utf-8 -*-
"""rc90 URL Repair Agent: find and fix dead EPG source addresses by itself.

Scope: only the EPG Manager GitHub feeds (repository wacayoub/EPGManager).
Third-party catalogues (OpenEPG, Rytec, EPGShare...) are never changed.

For every EPG Manager GitHub source the agent:

1. probes each address and keeps only those that really serve XMLTV
   (the first 64 KB are decompressed and must contain ``<tv``);
2. puts working mirrors first so imports stop waiting on dead ones;
3. when no address works, searches for the new address in this order:
   a. the curated fix list published on GitHub (shared by all users),
   b. the same file through GitHub's other doors (github.com/raw, jsDelivr
      CDN) and the repository's other data branches,
   c. simple variants (.gz/.xz/.xml, "osn2" -> "osn"),
   d. the repository's own file list (GitHub API), ranked by how close each
      file name is to the dead one;
4. if the new address is already another source, the dead source is marked
   as replaced and a selected one is swapped for the working source.

Everything runs on the receiver with plain rules: no cloud AI service, no
account and no personal data leave the box. Repairs are stored in
``/etc/enigma2/epgmanager_url_repairs.json`` and can be undone.
"""
from __future__ import print_function

import json
import os
import re
import threading
import time
import zlib

try:
    import lzma
except ImportError:  # pragma: no cover - old images
    lzma = None

try:
    from urllib.request import Request, urlopen
    from urllib.parse import urlsplit
except ImportError:  # pragma: no cover - Python 2
    from urllib2 import Request, urlopen
    from urlparse import urlsplit

PATH = "/etc/enigma2/epgmanager_url_repairs.json"
REMOTE_FIXES_URL = "https://raw.githubusercontent.com/wacayoub/EPGManager/main/config/url_fixes.json"
USER_AGENT = "Mozilla/5.0 (Linux; Enigma2) EPGManager-URL-Repair"
HEAD_BYTES = 65536
TIMEOUT = 12

OWN_REPO = "wacayoub/EPGManager"
RAW_PREFIX = "https://raw.githubusercontent.com/%s/" % OWN_REPO
DATA_BRANCHES = ("main", "epg-data", "mena-data")
API_LISTING = "https://api.github.com/repos/%s/contents/%%s?ref=%%s" % OWN_REPO


def is_own(item):
    """True for sources published from the EPG Manager GitHub repository."""
    if str((item or {}).get("source_repo") or "") == OWN_REPO:
        return True
    urls = list((item or {}).get("original_urls") or []) + list((item or {}).get("urls") or [(item or {}).get("url")])
    return any(str(u or "").startswith(RAW_PREFIX) for u in urls)


def _raw_parts(url):
    """('main', 'feeds/osn.xml.gz') for a raw GitHub URL of our repository."""
    url = str(url or "")
    if not url.startswith(RAW_PREFIX):
        return None, None
    branch, _sep, path = url[len(RAW_PREFIX):].partition("/")
    return (branch, path) if branch and path else (None, None)


def github_doors(url):
    """Same file through github.com/raw, jsDelivr and the other data branches."""
    branch, path = _raw_parts(url)
    if not branch:
        return []
    out = ["https://github.com/%s/raw/%s/%s" % (OWN_REPO, branch, path),
           "https://cdn.jsdelivr.net/gh/%s@%s/%s" % (OWN_REPO, branch, path)]
    out += [RAW_PREFIX + "%s/%s" % (other, path) for other in DATA_BRANCHES if other != branch]
    return out


def github_listing(url, fetch=None):
    """Feed files in the same repository folder, as raw URLs (GitHub API)."""
    branch, path = _raw_parts(url)
    if not branch:
        return []
    folder = path.rsplit("/", 1)[0] if "/" in path else ""
    status, body = (fetch or _fetch)(API_LISTING % (folder, branch), limit=1024 * 1024)
    if status not in (200, 206):
        return []
    try:
        rows = json.loads(body.decode("utf-8"))
    except Exception:
        return []
    links = []
    for row in rows if isinstance(rows, list) else []:
        name = str((row or {}).get("name") or "")
        if name.lower().endswith(_EXTS):
            links.append(RAW_PREFIX + "%s/%s" % (branch, (folder + "/" if folder else "") + name))
    return links
_EXTS = (".xml.gz", ".xml.xz", ".xml", ".gz", ".xz")

_LOCK = threading.RLock()
_STATE = {"running": False, "done": 0, "total": 0, "current": "", "report": None}


# --------------------------------------------------------------- storage
def load(path=PATH):
    try:
        with open(path, "r") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save(data, path=PATH):
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(data, fh, indent=1, sort_keys=True)
    os.replace(tmp, path)


def apply(sources, data=None):
    """Put stored repairs into catalogue items (in place). Returns count."""
    repairs = ((data if data is not None else load()).get("repairs") or {})
    count = 0
    for item in sources or []:
        fix = repairs.get(str(item.get("id") or ""))
        if not fix or not is_own(item):
            continue
        urls = [u for u in (fix.get("urls") or []) if u]
        if urls:
            item.setdefault("original_urls", list(item.get("urls") or [item.get("url")]))
            item["url"] = urls[0]
            item["urls"] = urls
            count += 1
        if fix.get("replaced_by"):
            item["replaced_by"] = fix["replaced_by"]
    return count


# ------------------------------------------------------------ networking
def _fetch(url, limit=HEAD_BYTES, timeout=TIMEOUT):
    """(status, first bytes). Status is an int or an error string."""
    try:
        req = Request(url, headers={"User-Agent": USER_AGENT, "Range": "bytes=0-%d" % (limit - 1)})
        resp = urlopen(req, timeout=timeout)
        body = resp.read(limit)
        return int(getattr(resp, "status", None) or resp.getcode() or 200), body
    except Exception as exc:
        code = getattr(exc, "code", None)
        return (int(code) if code else (str(exc)[:80] or "error")), b""


def _decode_head(url, body):
    lower = url.lower().split("?", 1)[0]
    if body[:2] == b"\x1f\x8b" or lower.endswith(".gz"):
        try:
            return zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(body)
        except Exception:
            return b""
    if body[:6] == b"\xfd7zXZ\x00" or lower.endswith(".xz"):
        if lzma is None:
            return b"<tv"  # cannot check on this image; trust the server
        try:
            return lzma.LZMADecompressor().decompress(body)
        except Exception:
            return b""
    return body


def is_xmltv(url, body):
    head = _decode_head(url, body)[:HEAD_BYTES].lower()
    return b"<tv" in head and (b"<channel" in head or b"<programme" in head or len(head) < 4096)


def probe(url, fetch=None):
    status, body = (fetch or _fetch)(url)
    if status not in (200, 206):
        return {"url": url, "ok": False, "status": status}
    ok = is_xmltv(url, body)
    return {"url": url, "ok": ok, "status": status if ok else "not XMLTV"}


# --------------------------------------------------------- candidates
def _name(url):
    return os.path.basename(urlsplit(str(url)).path)


def _stem(url):
    name = _name(url).lower()
    for ext in _EXTS:
        if name.endswith(ext):
            return name[:-len(ext)]
    return name


def _tokens(text):
    return [t for t in re.split(r"[^a-z0-9]+", str(text).lower()) if t]


def variants(url):
    """Cheap guesses for a moved file, most likely first."""
    url = str(url or "")
    out = []
    parts = urlsplit(url)
    if not parts.scheme:
        return out
    swapped = ("http" if parts.scheme == "https" else "https") + url[len(parts.scheme):]
    out.append(swapped)
    host = parts.netloc
    if host.startswith("www."):
        out.append(url.replace("//" + host, "//" + host[4:], 1))
    else:
        out.append(url.replace("//" + host, "//www." + host, 1))
    base, name = url.rsplit("/", 1)
    stem = _stem(url)
    for ext in (".xml.gz", ".xz", ".gz", ".xml"):
        out.append("%s/%s%s" % (base, stem, ext))
    plain = re.sub(r"[_-]?\d+$", "", stem)
    if plain and plain != stem:
        for ext in (".xml.gz", ".xz", ".gz", ".xml"):
            out.append("%s/%s%s" % (base, plain, ext))
    seen, result = set([url]), []
    for cand in out:
        if cand not in seen:
            seen.add(cand); result.append(cand)
    return result


def score(dead_url, candidate, item=None):
    """0..1: how likely ``candidate`` is the new home of ``dead_url``."""
    dead = _stem(dead_url)
    cand = _stem(candidate)
    if not dead or not cand:
        return 0.0
    if dead == cand:
        return 1.0
    dead_plain = re.sub(r"[_-]?\d+$", "", dead)
    cand_plain = re.sub(r"[_-]?\d+$", "", cand)
    if dead_plain and dead_plain == cand_plain:
        return 0.9
    dead_compact = "".join(_tokens(dead_plain))
    cand_compact = "".join(_tokens(cand_plain))
    if len(cand_compact) >= 4 and cand_compact in dead_compact:
        return 0.7  # "stc_tv_old" -> "stctv"
    wanted = set(_tokens(dead_plain))
    for word in _tokens((item or {}).get("name")) + _tokens((item or {}).get("country_name")):
        if not word.isdigit():
            wanted.add(word)
    have = set(_tokens(cand_plain))
    if not wanted or not have:
        return 0.0
    common = wanted & have
    if not common:
        return 0.0
    if have <= wanted and any(len(t) >= 4 for t in have):
        return 0.7  # e.g. "egypt_old_v2" -> "egypt": every word of the new name fits
    return 0.4 + 0.4 * len(common) / float(max(len(wanted), len(have)))


def remote_fixes(fetch=None):
    status, body = (fetch or _fetch)(REMOTE_FIXES_URL, limit=512 * 1024)
    if status not in (200, 206):
        return {}
    try:
        data = json.loads(body.decode("utf-8"))
        return dict(data.get("urls") or {})
    except Exception:
        return {}


# ---------------------------------------------------------------- agent
class Agent(object):
    def __init__(self, fetch=None):
        self.fetch = fetch or _fetch
        self._probes = {}
        self._indexes = {}
        self._remote = None

    def check(self, url):
        if url not in self._probes:
            self._probes[url] = probe(url, self.fetch)
        return self._probes[url]

    def remote(self):
        if self._remote is None:
            self._remote = remote_fixes(self.fetch)
        return self._remote

    def provider_candidates(self, item, dead_url):
        key = _raw_parts(dead_url)
        if key not in self._indexes:
            self._indexes[key] = github_listing(dead_url, self.fetch)
        links = self._indexes[key]
        ranked = sorted(((score(dead_url, link, item), link) for link in links), reverse=True)
        return [link for value, link in ranked if value >= 0.6][:6]

    def repair(self, item):
        """Result dict for one catalogue item (no side effects)."""
        urls = [u for u in (item.get("urls") or [item.get("url")]) if u]
        results = [self.check(u) for u in urls]
        working = [r["url"] for r in results if r["ok"]]
        dead = [r for r in results if not r["ok"]]
        base = {"id": item.get("id"), "name": item.get("name"), "provider": item.get("provider"),
                "dead": [(r["url"], str(r["status"])) for r in dead]}
        if working:
            if urls and urls[0] in working:
                return dict(base, status="ok" if not dead else "ok_mirror_down", urls=urls)
            ordered = working + [u for u in urls if u not in working]
            return dict(base, status="reordered", urls=ordered,
                        note="%d dead mirror%s moved last" % (len(dead), "" if len(dead) == 1 else "s"))
        tried = set(urls)
        for dead_url in urls:
            fixed = self.remote().get(dead_url)
            steps = ([("GitHub fix list", fixed)] if fixed else [])
            steps += [("GitHub mirror", d) for d in github_doors(dead_url)]
            steps += [("address variant", v) for v in variants(dead_url) if v.startswith(RAW_PREFIX)]
            steps += [("repository file list", c) for c in self.provider_candidates(item, dead_url)]
            for how, cand in steps:
                if not cand or cand in tried:
                    continue
                tried.add(cand)
                if self.check(cand)["ok"]:
                    return dict(base, status="repaired", urls=[cand], found_by=how,
                                note="%s -> %s" % (_name(dead_url), _name(cand)))
        return dict(base, status="dead", urls=urls, note="no working address found")


def _assign_replacements(results, catalogue):
    """A repaired address owned by another source means "replaced by it"."""
    owner = {}
    names = dict((item.get("id"), item.get("name") or item.get("id")) for item in catalogue)
    for item in catalogue:
        for url in item.get("urls") or [item.get("url")]:
            owner.setdefault(url, item.get("id"))
    first_repair = {}
    for res in results:
        if res.get("status") != "repaired":
            continue
        url = res["urls"][0]
        other = owner.get(url)
        if other and other != res["id"]:
            res.update(status="replaced", replaced_by=other)
        elif url in first_repair:
            res.update(status="replaced", replaced_by=first_repair[url])
        else:
            first_repair[url] = res["id"]
    for res in results:
        if res.get("replaced_by"):
            res["replaced_by_name"] = names.get(res["replaced_by"], res["replaced_by"])


def run(sources, selected_ids=None, fetch=None, progress=None, path=PATH, workers=8):
    """Scan ``sources`` (catalogue dicts), store repairs and return a report."""
    agent = Agent(fetch)
    items = [dict(x) for x in sources or [] if x.get("id") and (x.get("url") or x.get("urls")) and is_own(x)]
    results = [None] * len(items)
    lock = threading.Lock()
    counter = [0]
    queue = list(enumerate(items))

    def worker():
        while True:
            with lock:
                if not queue:
                    return
                idx, item = queue.pop(0)
            try:
                res = agent.repair(item)
            except Exception as exc:
                res = {"id": item.get("id"), "name": item.get("name"), "provider": item.get("provider"),
                       "status": "error", "urls": item.get("urls") or [], "note": str(exc)[:80], "dead": []}
            with lock:
                results[idx] = res
                counter[0] += 1
                if progress:
                    try:
                        progress(counter[0], len(items), item.get("name") or "")
                    except Exception:
                        pass
    threads = [threading.Thread(target=worker) for _ in range(max(1, min(workers, len(items))))]
    for t in threads:
        t.daemon = True; t.start()
    for t in threads:
        t.join()
    _assign_replacements(results, items)

    data = load(path)
    own_ids = set(x.get("id") for x in sources or [] if is_own(x))
    other_ids = set(x.get("id") for x in sources or []) - own_ids
    repairs = dict((k, v) for k, v in (data.get("repairs") or {}).items() if k not in other_ids)
    for res in results:
        sid = res.get("id")
        if res["status"] in ("repaired", "reordered"):
            repairs[sid] = {"urls": res["urls"], "status": res["status"], "note": res.get("note", ""),
                            "found_by": res.get("found_by", ""), "time": int(time.time())}
        elif res["status"] == "replaced":
            repairs[sid] = {"urls": res["urls"], "status": "replaced", "replaced_by": res["replaced_by"],
                            "note": res.get("note", ""), "time": int(time.time())}
    swaps = {}
    selected = list(selected_ids or [])
    for res in results:
        if res["status"] == "replaced" and res["id"] in selected:
            swaps[res["id"]] = res["replaced_by"]
    counts = {}
    for res in results:
        counts[res["status"]] = counts.get(res["status"], 0) + 1
    report = {"time": int(time.time()), "checked": len(results), "counts": counts,
              "results": results, "swaps": swaps}
    data.update(repairs=repairs, last_report=report)
    try:
        save(data, path)
    except Exception:
        pass
    return report


def undo(path=PATH):
    """Forget address repairs and give dead-ID channels back. Returns the count."""
    data = load(path)
    count = len(data.get("repairs") or {})
    moves = list(data.get("id_moves") or [])
    if moves:
        try:
            from . import dead_id_agent
            count += dead_id_agent.undo(moves)
        except Exception:
            pass
    data["repairs"] = {}
    data["id_moves"] = []
    save(data, path)
    return count


# ------------------------------------------------- receiver integration
def run_on_receiver(selected_only=False, progress=None):
    """Scan the live catalogue, apply repairs and swap replaced selections."""
    from . import external_sources, source_catalog
    from .source_preferences import SourcePreferences
    prefs = SourcePreferences()
    selected = list(prefs.selected_catalogue_ids())
    catalogue = source_catalog.all_sources()
    pool = [x for x in catalogue if x.get("id") in set(selected)] if selected_only else catalogue
    report = run(pool, selected, progress=progress)
    refresh_catalogue()
    if report.get("swaps"):
        try:
            import shutil
            if os.path.exists(prefs_path()):
                shutil.copy2(prefs_path(), prefs_path() + ".before-url-repair")
        except Exception:
            pass
        new_ids = []
        for sid in selected:
            sid = report["swaps"].get(sid, sid)
            if sid not in new_ids:
                new_ids.append(sid)
        SourcePreferences().set_selected_catalogue_ids(new_ids, save=True, explicit_choice=True)
        selected = new_ids
    report["ids"] = repair_dead_ids(selected)
    data = load()
    data["last_report"] = report
    save(data)
    return report


def repair_dead_ids(selected_ids, path=PATH):
    """Dead-ID step: move receiver channels to a live ID of the same channel."""
    try:
        from . import dead_id_agent
        ids = dead_id_agent.run_on_receiver(selected_ids, apply=True)
    except Exception as exc:
        return {"error": str(exc)[:120], "moves": [], "unresolved": []}
    if ids.get("moves"):
        data = load(path)
        data["id_moves"] = (list(data.get("id_moves") or []) + list(ids["moves"]))[-500:]
        save(data, path)
    return ids


def prefs_path():
    try:
        from .source_preferences import PATH as prefs
        return prefs
    except Exception:
        return "/etc/enigma2/epgmanager_source_preferences.json"


def refresh_catalogue():
    try:
        from . import external_sources, source_catalog
        for item in external_sources.SOURCES:
            if "original_urls" in item:
                item["urls"] = list(item["original_urls"]); item["url"] = item["urls"][0]
                item.pop("replaced_by", None)
        apply(external_sources.SOURCES)
        source_catalog._ALL_SOURCES_CACHE = None
        source_catalog._PROVIDER_BUNDLES_CACHE = None
        source_catalog._SOURCE_OPTIONS_CACHE = {}
        source_catalog._COUNTRY_ROWS_CACHE = None
    except Exception:
        pass


def start_async(selected_only=False):
    """Background run for the Tools screen; poll ``status()``."""
    with _LOCK:
        if _STATE["running"]:
            return False
        _STATE.update(running=True, done=0, total=0, current="", report=None)

    def progress(done, total, name):
        _STATE.update(done=done, total=total, current=name)

    def worker():
        try:
            _STATE["report"] = run_on_receiver(selected_only, progress)
        except Exception as exc:
            _STATE["report"] = {"error": str(exc)[:120], "results": [], "counts": {}}
        finally:
            _STATE["running"] = False
    t = threading.Thread(target=worker, name="EPGManagerURLRepair")
    t.daemon = True
    t.start()
    return True


def status():
    return dict(_STATE)
