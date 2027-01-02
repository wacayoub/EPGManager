# -*- coding: utf-8 -*-
"""rc99: the plugin looks for channels without a guide and repairs them itself.

Before every import each TV channel of the receiver (satellite lists and
bouquets) is checked:
  - the channel has no EPG ID, or its automatic ID has no programmes any more;
  - a source the user has switched ON carries the same channel, the matching
    engine marks it safe ("auto") and that ID is proven to have programmes.
  - rc120: the automatic guide belongs to a channel with another name, or its
    ID was taken out of the source. It is changed only for a safe one.
  - rc103: a channel of a foreign IPTV list gets the guide of a source of the
    same country, when the name is the same. The same matches in sources that
    are OFF become suggestions for the Guide sources screen.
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

try:
    from . import list_country, same_channel
except ImportError:  # started as a script: _main() loads the package
    list_country = same_channel = None

STATE_PATH = "/etc/enigma2/epgmanager_auto_fix.json"
UNDO_PATH = "/etc/enigma2/epgmanager_auto_fix_undo.json"
OFF_PATH = "/etc/enigma2/epgmanager_auto_fix.off"
CHOOSE_PATH = "/etc/enigma2/epgmanager_to_choose.json"   # the questions and the "no" of the user
MODE = "auto-repair"
REASON = "auto-fix rc99"
MIN_CONFIDENCE = 900
MIN_HOURS = 6.0
MIN_FREE_MB = 220
TIMEOUT = 900
MAX_SECONDS = 600         # then the rest waits for the next update
KEEP_NAMES = 400
MIN_FOREIGN_CONFIDENCE = 940
MAX_FOREIGN = 6000        # channels, on a receiver with enough memory
RULES = 7  # raise it when the rules change: forces a new analysis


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
    r"moyen[ -]orient|middle[ -]east|afrique du nord|north africa|iraq\w*|syri\w*|yemen\w*|liby\w*|palestin\w*|nilesat|badr|bein|osn\+?|shahid|mbc|rotana|stc|thmanyah)\b|\bar$|[\u0621-\u064a]")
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
def pick(rows, min_confidence=MIN_CONFIDENCE, name="", refused=()):
    """Classify the ranked matches of one channel without a guide.

    ``name``: the channel, to settle by its name what the engine is not sure
    of. ``refused``: the guides the user said no to, see refusal().

    Returns (kind, row): "fix" = safe and proven, "source_off" = the same in a
    source that is OFF, "review" = the user has to choose, "none".
    """
    rows = [r for r in rows if refusal(name, r) not in refused] if refused else rows
    rows = [r for r in rows or [] if not r.get("_suggestion_current")]
    alive = [r for r in rows if int(r.get("_guide_class", 1)) < 3]
    off = None
    for row in alive:
        if not row.get("_precision_auto") or int(row.get("_precision_confidence") or 0) < int(min_confidence):
            continue
        hours = row.get("_guide_hours")
        if row.get("_guide_label") and float(hours or 0) >= MIN_HOURS:
            if row.get("_suggestion_active"):
                return "fix", row
            off = off or row
    if off:
        return "source_off", off
    maybe = []
    for row in alive:
        verdict = same_channel.compare(name, row.get("display_name"))
        if verdict == "other" or str(row.get("_precision_grade") or "").upper() == "NO EPG":
            continue
        if verdict == "same" and row.get("_suggestion_active") and row.get("_guide_label") and \
                float(row.get("_guide_hours") or 0) >= MIN_HOURS:
            return "fix", row
        maybe.append(row)
    return ("review", dict(maybe[0], _choices=maybe[:3])) if maybe else ("none", None)


def refusal(name, row):
    """The memory of one "no": this guide is not for a channel of this name."""
    return "%s|%s|%s" % (same_channel.key(name), str(row.get("source_id") or "").lower(),
                         str(row.get("channel_id") or "").lower())


# ------------------------------------------------------ the user decides
def questions(path=None):
    """The channels waiting for a choice of the user, the most useful first:
    [{"name", "list", "refs", "choices": [[source, id, name, source name, days]]}]"""
    return [q for q in _read(path or CHOOSE_PATH).get("ask") or [] if q.get("refs") and q.get("choices")]


def refused(path=None):
    return set(_read(path or CHOOSE_PATH).get("no") or [])


def answered(question, no=(), path=None):
    """Take one question off the list; ``no``: the choices the user refused."""
    path = path or CHOOSE_PATH
    data = _read(path)
    data["ask"] = [q for q in data.get("ask") or [] if q.get("refs") != question.get("refs")]
    extra = [refusal(question.get("name"), {"source_id": c[0], "channel_id": c[1]}) for c in no]
    data["no"] = sorted(set(data.get("no") or []) | set(extra))
    _write(path, data)
    return len(data["ask"])


def open_questions(path=None, store=None):
    """questions() without the channels the user settled in My channels."""
    if store is None:
        from .mapping_store import MappingStore
        store = MappingStore()
    canon = store._canonical_ref_key
    done = set(canon(r) for r in list(store.blocked_refs() or []) + list(store.ignored_refs() or []))
    for rec in (store.all_readonly() or {}).values():
        if str((rec or {}).get("mode") or "").lower() == "manual":
            done.update(canon(r) for r in (rec or {}).get("refs") or [])
    out = []
    for question in questions(path):
        left = [r for r in question["refs"] if canon(r) not in done]
        if left:
            out.append(dict(question, refs=left, all_refs=question["refs"]))
    return out


def users_of(source_id, channel_id, limit=8):
    """Channels that already use this guide."""
    from .mapping_store import MappingStore
    store = MappingStore()
    return list(((store.all_readonly() or {}).get(store._key(source_id, channel_id)) or {}).get("refs") or [])[:limit]


def very_likely(question):
    """The choice that leaves almost no doubt, or None: the user decides."""
    return next((c for c in question.get("choices") or [] if same_channel.likely(question.get("name"), c[2])), None)


MAX_ACCEPT = 20  # guides in one go: the undo history keeps 24 changes


def accept_groups(pairs):
    """[(choice, [questions])]: channels that get the same guide are saved together."""
    groups = {}
    for question, choice in pairs:
        groups.setdefault((choice[0], choice[1]), (choice, []))[1].append(question)
    return list(groups.values())[:MAX_ACCEPT]


def accept_many(pairs, path=None):
    """Save [(question, choice)]. Returns the receipt for take_back()."""
    from .mapping_store import MappingStore
    from .source_preferences import SourcePreferences
    receipt = {"saved": [], "failed": 0, "sources": list(SourcePreferences().selected_catalogue_ids() or [])}
    store = MappingStore()
    for choice, group in accept_groups(pairs):
        try:
            history_id = _assign(store, choice, [r for q in group for r in q["refs"]], group[0].get("name"))
        except Exception:
            receipt["failed"] += len(group)
            continue
        receipt["saved"].append((group, history_id))
    _settled([q for group, _id in receipt["saved"] for q in group], path)
    return receipt


def accepted(receipt):
    """How many channels were saved."""
    return sum(len(group) for group, _id in receipt.get("saved") or [])


def can_take_back(receipt, store=None):
    """Not when something else was changed after it."""
    ids = [history_id for _group, history_id in (receipt or {}).get("saved") or [] if history_id]
    if not ids:
        return False
    if store is None:
        from .mapping_store import MappingStore
        store = MappingStore()
    return store.last_history_id() == ids[-1]


def take_back(receipt, path=None, store=None):
    """Undo accept_many(): the channels, the questions and the sources are as
    before. Stops at a newer change of somebody else. Returns how many."""
    if store is None:
        from .mapping_store import MappingStore
        store = MappingStore()
    back, groups = [], 0
    for group, history_id in reversed(receipt.get("saved") or []):
        if history_id:
            if store.last_history_id() != history_id:
                break
            store.undo_last()
        groups += 1
        back = [dict(q, refs=q.get("all_refs") or q.get("refs")) for q in group] + back
    path = path or CHOOSE_PATH
    data = _read(path)
    data["ask"] = [dict((k, v) for k, v in q.items() if k != "all_refs") for q in back] + (data.get("ask") or [])
    _write(path, data)
    if groups and groups == len(receipt.get("saved") or []):
        from .source_preferences import SourcePreferences
        preferences = SourcePreferences()
        if list(preferences.selected_catalogue_ids() or []) != receipt.get("sources"):
            preferences.set_selected_catalogue_ids(receipt.get("sources"), save=True)
    return len(back)


def _settled(asked, path=None):
    path = path or CHOOSE_PATH
    data = _read(path)
    done = [q.get("all_refs") or q.get("refs") for q in asked]
    data["ask"] = [q for q in data.get("ask") or [] if q.get("refs") not in done]
    _write(path, data)
    return len(data["ask"])


def _assign(store, choice, refs, name):
    """Link these channels to a guide and turn its source on. Returns the undo id."""
    from .simple_mapping_engine import MappingEngine
    from .source_preferences import SourcePreferences
    result = store.assign_exclusive(choice[0], choice[1], refs, display_name=choice[2],
                                    label="Choice for %s" % name, defer_generated=True) or {}
    if result.get("sync_job"):
        store.attach_generated_backups(result.get("history_id"), store.sync_generated_assignment(dict(result["sync_job"])) or [])
    engine = MappingEngine(None)
    engine.source_preferences = SourcePreferences()
    engine._activate_source(choice[0])
    return result.get("history_id") if result.get("changed") else None


def answer(question, choice, path=None):
    """Save one answer: ``choice`` is one of the choices, None = none of them."""
    if choice is None:
        return answered(dict(question, refs=question.get("all_refs") or question.get("refs")), question.get("choices") or [], path)
    from .mapping_store import MappingStore
    _assign(MappingStore(), choice, question["refs"], question.get("name"))
    return _settled([question], path)


def add_question(found, service, group, row, source_label):
    """Channels with the same name (HD, 4K...) and the same first guide are one question."""
    choices = row.get("_choices") or [row]
    name = str(service.get("name") or "")
    key = refusal(name, row)
    item = found.setdefault(key, {"name": name, "list": str(group.get("label") or ""), "sat": group.get("kind") == "sat", "refs": [],
                                  "choices": [[str(c.get("source_id") or ""), str(c.get("channel_id") or ""),
                                               str(c.get("display_name") or c.get("channel_id") or ""),
                                               str(c.get("_suggestion_source_label") or source_label(c.get("source_id")) or ""),
                                               int(float(c.get("_guide_hours") or 0))] for c in choices]})
    ref = str(service.get("ref") or "")
    if ref and ref not in item["refs"]:
        item["refs"].append(ref)


def stream_of(ref):
    """The address of an IPTV channel. Lists give other numbers and names to
    the same stream: it is still the same channel."""
    parts = str(ref or "").split(":", 10)
    return parts[10].split(":")[0].lower() if len(parts) > 10 and "%3a//" in parts[10].lower() else ""


def homes(groups, services_of):
    """{stream: countries, or "arab"} from every list it is in. A channel of
    "Sport" or "Documentaries" is French when a French list has it too; the
    list with the fewest countries knows best."""
    found = {}
    for group in groups:
        if group.get("kind") != "bouquet":
            continue
        places = tuple(list_country.list_countries(group.get("label")))
        arab = not places and bool(arabic_place(group, {"name": "-"}))
        if not places and not arab:
            continue
        for service in services_of(group):
            stream = stream_of(service.get("ref"))
            if not stream:
                continue
            old = found.get(stream)
            if arab:
                found.setdefault(stream, "arab")
            elif old is None or old == "arab" or len(places) < len(old):
                found[stream] = places
            elif len(places) == len(old) == 1 and places != old:
                found[stream] = tuple(sorted(set(old) | set(places)))
    return found


def best_lists_first(groups):
    """A channel is checked once: in the list that says most about it. The
    folders of a provider come last, there may not be memory for all of them."""
    def rank(group):
        if group.get("kind") != "bouquet":
            return 0, 0
        folder = 2 if str(group.get("key") or "").startswith("subbouquet.") else 1
        if arabic_place(group, {"name": "-"}):
            return folder, 0
        return folder, len(list_country.list_countries(group.get("label"))) or 99
    return sorted(groups, key=rank)


def one_country(name, places, foreign):
    """Ask each country of the list; the answer counts when only one has a
    channel of this name (or all of them mean the same guide)."""
    if len(places) > 1 and not list_country.telling(name):
        return "none", None
    answers = [a for a in (foreign(place) for place in places) if a[1]]
    guides = set((str(row.get("source_id")).lower(), str(row.get("channel_id")).lower()) for _kind, row in answers)
    return answers[0] if len(guides) == 1 else ("none", None)


def pick_foreign(rows, name, country, countries_of):
    """Like pick() for a list of another country. ``countries_of(source_id)``
    gives the countries of a source; the channel name has to be the same."""
    off = None
    for row in rows or []:
        if row.get("_suggestion_current") or int(row.get("_guide_class", 1)) >= 3:
            continue
        # "exact channel identity", only the country was open: the list says it.
        sure = str(row.get("_precision_reason") or "").startswith("exact channel identity")
        if not (sure or row.get("_precision_auto")) or \
                int(row.get("_precision_confidence") or 0) < (MIN_CONFIDENCE if sure else MIN_FOREIGN_CONFIDENCE):
            continue
        if country not in countries_of(str(row.get("source_id") or "")) or \
                not list_country.same_name(name, row.get("display_name"), country):
            continue
        if row.get("_suggestion_active"):
            return "fix", row
        off = off or row
    return ("source_off", off) if off else ("none", None)


def foreign_budget(free_mb):
    """How many foreign channels the memory allows (about 60 KB for a week)."""
    if free_mb is None:
        return MAX_FOREIGN // 2
    return max(0, min(MAX_FOREIGN, int((free_mb - 300) * 1024 / 60)))


def ask_sources(items, max_age=20 * 3600, timeout=8):
    """Ask the online sources for the date of their file (no download) and
    return the IDs of those with an old guide or without an answer."""
    from concurrent.futures import ThreadPoolExecutor
    from email.utils import parsedate_to_datetime
    from urllib.request import Request, urlopen
    from . import source_fast_status

    def ask(item):
        row = {"online": False, "state": "OFFLINE"}
        for url in [item.get("url")] + list(item.get("mirrors") or []):
            try:
                request = Request(str(url), headers={"User-Agent": "Enigma2 EPGManager"})
                request.get_method = lambda: "HEAD"
                answer = urlopen(request, timeout=timeout)
                stamp = answer.headers.get("Last-Modified")
                answer.close()
                row = {"online": True, "state": "ONLINE"}
                row["remote_updated"] = int(parsedate_to_datetime(stamp).timestamp()) if stamp else 0
                break
            except Exception:
                continue
        return str(item["id"]), dict(source_fast_status.get(item["id"]), **row)

    items = [x for x in items if x.get("url")]
    asked = [x for x in items if not source_fast_status.fresh(x["id"], max_age)]
    if asked:
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows = dict(pool.map(ask, asked))
        if not any(row["online"] for row in rows.values()):
            return set()  # the receiver itself is offline
        source_fast_status.put_many(rows)
    rows = source_fast_status.all_rows()
    return set(str(x["id"]) for x in items if source_fast_status.old_guide(rows.get(str(x["id"])))
               or not (rows.get(str(x["id"])) or {}).get("online"))


def country_index(index, positions):
    """The name index limited to the rows ``positions`` (one country)."""
    buckets = {}
    for key, rows in (index.get("buckets") or {}).items():
        keep = [p for p in rows if int(p) in positions]
        if keep:
            buckets[key] = keep
    return dict(index, buckets=buckets)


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


def analyse(engine, empty_class=3, has_candidate=None, foreign=None, budget=0, useless=(), no=()):
    """Check every TV channel once. Returns (report, records).

    ``foreign(service, country)`` -> (kind, row) for lists of other countries;
    at most ``budget`` of these channels are repaired. ``useless``: sources
    whose guide is old or offline, never used for a repair or a suggestion."""
    from . import guide_check, missing_guides
    counts = dict.fromkeys(("channels", "ok", "off", "dead", "wrong", "fix", "review", "source_off", "none"), 0)
    judged = {}

    def wrong(group, name, owner):
        """An automatic guide with the name of another channel."""
        name = missing_guides.search_name(group, name or "")
        memo = (name, str(owner.get("source_id")), str(owner.get("channel_id")), str(owner.get("mode")))
        if memo not in judged:
            judged[memo] = guide_check.is_wrong(name, owner)
        return judged[memo]
    seen, records, names = set(), {}, []
    used, advice, foreign_fixed = {}, {}, 0
    known_names = {}
    cache, ask = {}, {}
    home = homes(engine.groups, engine.services) if foreign else {}
    guide_of, waiting = {}, []
    key_of = engine.store._canonical_ref_key

    def usable(rows):
        return [r for r in rows if str(r.get("source_id")) not in useless]

    def repair(row, ref, service, group):
        used[str(row["source_id"])] = used.get(str(row["source_id"]), 0) + 1
        sid, cid = str(row["source_id"]), str(row["channel_id"])
        rec = records.setdefault((sid.lower(), cid.lower()), {
            "source_id": sid, "channel_id": cid,
            "display_name": str(row.get("display_name") or cid),
            "confidence": int(row.get("_precision_confidence") or 0), "refs": []})
        rec["refs"].append(ref)
        if len(names) < KEEP_NAMES:
            names.append([str(service.get("name") or ""), rec["display_name"],
                          str(row.get("_suggestion_source_label") or sid), str(group.get("label") or "")])
    for group in best_lists_first(engine.groups):
        listed = tuple(list_country.list_countries(group.get("label"))) if foreign and group.get("kind") == "bouquet" else ()
        for service in engine.services(group):
            ref = str(service.get("ref") or "")
            key = key_of(ref)
            if not key or key in seen:
                continue
            seen.add(key)
            counts["channels"] += 1
            stream = stream_of(ref)
            if engine.is_blocked(ref) or engine.store.is_ignored(ref):
                counts["off"] += 1
                continue
            owner = engine.owner(service)
            if owner:
                klass, _hours, known = engine._guide_strength(owner.get("source_id"), owner.get("channel_id"))
                empty = known and int(klass) == int(empty_class) or str(owner.get("source_id")) in useless
                bad = not empty and wrong(group, service.get("name"), owner)
                if bad:
                    kind, row = pick(usable(engine.matches(service, limit=8)), name=service.get("name"), refused=no)
                    bad = kind == "fix" and guide_check.same_name(service.get("name"), row.get("display_name"), row.get("channel_id")) is True
                    counts["wrong"] += 1 if bad else 0
                if not (empty or bad) or str(owner.get("mode") or "").lower() == "manual":
                    counts["ok"] += 1
                    used[str(owner.get("source_id"))] = used.get(str(owner.get("source_id")), 0) + 1
                    if stream and not (empty or bad):
                        guide_of.setdefault(stream, owner)
                    continue
                counts["dead"] += 1 if empty else 0
            abroad = not arabic_place(group, service)
            places = listed
            if abroad and stream in home:
                if home[stream] == "arab":
                    abroad = bool(listed)
                elif not listed or len(home[stream]) < len(listed):
                    places = home[stream]
            if abroad and not places:
                counts["none"] += 1
                if stream and not owner:
                    waiting.append((stream, ref, service, group, "none"))
                continue
            if has_candidate is not None and not abroad:
                label = str(service.get("clean_name") or service.get("name") or "")
                if label not in known_names:
                    known_names[label] = bool(has_candidate(service))
                if not known_names[label]:
                    counts["none"] += 1
                    if stream and not owner:
                        waiting.append((stream, ref, service, group, "none"))
                    continue
            if abroad:
                memo = (str(service.get("clean_name") or service.get("name") or ""), places)
                if memo not in cache:
                    cache[memo] = one_country(memo[0], places, lambda place: foreign(service, place))
                kind, row = cache[memo]
                if kind == "fix":
                    if foreign_fixed >= budget:
                        kind, row = "none", None
                    foreign_fixed += 1
            elif owner:
                kind, row = pick(usable(engine.matches(service, limit=8)), name=service.get("name"), refused=no)
            else:
                # The same name in the same list always gives the same answer:
                # IPTV lists repeat a channel in many qualities and folders.
                memo = (str(service.get("name") or ""), str(group.get("key") or ""))
                if memo not in cache:
                    cache[memo] = pick(usable(engine.matches(service, limit=8)), name=service.get("name"), refused=no)
                kind, row = cache[memo]
            if row and str(row.get("source_id")) in useless:
                kind, row = "none", None
            counts[kind] += 1
            if kind == "review":
                add_question(ask, service, group, row, getattr(engine, "source_label", str))
            if kind == "source_off":
                tip = advice.setdefault(str(row["source_id"]), [0, []])
                tip[0] += 1
                shown = str(row.get("display_name") or "")
                if len(tip[1]) < 6 and shown not in tip[1]:
                    tip[1].append(shown)
            if kind != "fix":
                if stream and not owner:
                    waiting.append((stream, ref, service, group, kind))
                continue
            if stream:
                guide_of.setdefault(stream, row)
            repair(row, ref, service, group)
        if not listed:
            cache.clear()
    # The same stream in another list has its guide already.
    for stream, ref, service, group, kind in waiting:
        row = guide_of.get(stream)
        if row and row.get("source_id") and row.get("channel_id") and (not foreign or foreign_fixed < budget):
            foreign_fixed += 1
            counts["fix"] += 1
            counts[kind] -= 1
            repair(row, ref, service, group)
    report = dict(counts)
    # "ok" of the saved state means the run itself succeeded.
    report["with_guide"] = report.pop("ok")
    report["names"] = names
    report["used"] = used
    report["ask"] = sorted(ask.values(), key=lambda q: (not q["sat"], -len(q["refs"])))
    report["advice"] = sorted(([sid, tip[0], tip[1]] for sid, tip in advice.items()), key=lambda x: -x[1])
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
    try:  # new ID lists of the sources
        from . import source_channel_cache
        digest.update(str(int(os.stat(source_channel_cache.DIR).st_mtime)).encode())
    except OSError:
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
    free = _free_mb()  # before this process takes its own share, given back at the end
    old = load_state()
    sig = signature()
    if not force and old.get("signature") == sig and old.get("ok"):
        return dict(old, unchanged=True)
    from .simple_mapping_engine import MappingEngine
    from . import (source_catalog, github_direct_sync, id_quality, manual_match_lite, smart_boot_name_index,
                   smart_mapping_warm_cache, smart_name_index_cache)
    engine = MappingEngine(None).load(wait=240.0)
    if not engine.groups:
        raise RuntimeError("the receiver channel lists are not ready")
    engine.refine_owners()
    if smart_name_index_cache.outdated():
        smart_boot_name_index.rebuild_now()
    index = smart_boot_name_index.snapshot() or (smart_mapping_warm_cache.snapshot() or {}).get("smart_name_index") or {}
    everything = index
    direct = set(sid for sid, _label, _stem in github_direct_sync.DIRECT_SOURCES)
    index = live_index(everything, set(engine._auto_allowed_source_ids()) | direct, engine._guide_strength)
    if not index or not index.get("buckets"):
        raise RuntimeError("the guide sources are not ready")

    def countries_of(source_id):
        source = engine._source_by_id(source_id) or {}
        return set(list_country.code_of(c) for c in source.get("countries") or [])

    positions, per_country = {}, {}
    for pos, row in enumerate(everything.get("rows") or ()):
        for country in countries_of(str((row or {}).get("source_id") or "")):
            positions.setdefault(country, set()).add(pos)
    lists = set(c for g in engine.groups if g.get("kind") == "bouquet" for c in list_country.list_countries(g.get("label")))
    # The feeds of EPGManager have their own check, with programme counts.
    useless = ask_sources([x for x in source_catalog.all_sources() if x.get("id") not in direct and
                           lists & set(list_country.code_of(c) for c in x.get("countries") or [])])
    # This process only does the repair: the matching engine reads a small
    # index (proven Arabic IDs, or the sources of one country) at a time.
    using = {"index": index}
    smart_boot_name_index.snapshot = lambda *_a, **_k: using["index"]

    late = []

    def foreign(service, country):
        if time.time() - started > MAX_SECONDS:
            late.append(1)
            return "none", None
        if country not in positions:
            return "none", None
        if country not in per_country:
            per_country[country] = country_index(everything, positions[country])
        mine = per_country[country]
        if not manual_match_lite.candidate_rows(service, mine, limit=2):
            return "none", None
        using["index"] = mine
        try:
            return pick_foreign([r for r in engine.matches(service, limit=12) if str(r.get("source_id")) not in useless], service.get("clean_name") or service.get("name"),
                                country, countries_of)
        finally:
            using["index"] = index

    report, records = analyse(engine, id_quality.EMPTY,
                              lambda service: manual_match_lite.candidate_rows(service, index, limit=4),
                              foreign, foreign_budget(free), useless, refused())
    if dry:
        return dict(report, records=records, elapsed=round(time.time() - started, 1))
    ask = report.pop("ask")
    _write(CHOOSE_PATH, {"ask": ask, "no": sorted(refused())})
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
    state = dict(report, ok=True, ts=int(time.time()), signature="" if late else sig, fix=count,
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
