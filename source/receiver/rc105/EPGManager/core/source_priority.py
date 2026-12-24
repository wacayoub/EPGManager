# -*- coding: utf-8 -*-
"""Low-cost source ownership and curated MENA coverage overlay.

This module does not change the frozen beta1/beta12 mapper.  It only resolves
cases where more than one already-selected source maps the same receiver
Service Reference, and adds a very small set of exact, known provider IDs for
well-known services that the generic name matcher cannot recognise.

No network access and no receiver scan are performed here.  The optional
coverage overlay reads the already cached SAT registry once and persists its
result. Manual mappings always win.
"""
from __future__ import print_function
import json
import re

from . import channel_registry, source_catalog
from .logger import get_logger

log = get_logger(__name__)
_MENA = set("MA DZ TN LY EG SA AE QA KW BH OM JO LB PS IQ SY YE MENA".split())
_EUROPE = set("FR BE NL DE AT CH IT ES PT UK IE GR TR RO BG HR RS SI SK CZ DK SE NO FI PL".split())
OVERLAY_PATH = "/etc/enigma2/epgmanager_mena_overlay.json"
OVERLAY_VERSION = 4

# IDs verified against the corresponding provider catalogues.  Arabic IDs are
# preferred where the provider publishes parallel AR/EN variants.
_OVERLAY_SPECS = {
    "ext_epgshare_bein": [
        (("beinsportsnews", "beinsportsnewshd"), ("NEWS_DIGITAL_Mono_AR.bein",)),
        (("beinsports", "beinsportsfta"), ("bein_SPORTS_FTA_DIGITAL_Mono_AR.bein",)),
        (("beinsportsxtra1",), ("beIN_SPORTS_XTRA1_Digital_Mono_AR.bein",)),
        (("beinsportsxtra2",), ("beIN_SPORTS_XTRA2_Digital_Mono_AR.bein",)),
        (("beinsportsxtra3",), ("logos-_beINSPORTSXTRA3_AR.bein",)),
        (("beinsportsxtra4",), ("beIN_SPORTS_XTRA_04_bein.com_AR.bein",)),
        (("beinsportsxtra5",), ("beIN_SPORTS_XTRA_05_bein.com_AR.bein",)),
        (("beinsportsxtra6",), ("beIN_SPORTS_XTRA_06_bein.com_AR.bein",)),
        (("beinsportsxtra7",), ("beIN_SPORTS_XTRA_07_bein.com_AR.bein",)),
        (("beinsportsxtra8",), ("beIN_SPORTS_XTRA_08_Bein.com_AR.bein",)),
        (("beinsportsxtra9",), ("beIN_SPORTS_XTRA_Digital_09_Bein.com_AR.bein",)),
        (("bein4k", "bein4kuhd", "beinsports4k", "beinsports4khdr"), ("4k_DIGITAL_Mono_AR.bein",)),
    ],
    "ext_epgshare_united_arab_emirates": [
        # Keep the Arabic Al Jazeera service distinct from English.  This is
        # especially important for receiver labels such as "Al Jazeera HD".
        (("aljazeera", "aljazeerahd", "aljazeeraarabic"), ("Al.Jazeera.HD.ae",)),
        (("aljazeeradocumentary",), ("Al.Jazeera.Documentary.HD.ae",)),
        (("aljazeeramubasher", "aljazeeramobasher"), ("Al.Jazeera.Mobasher.HD.ae",)),
        (("aljazeeramubasher2", "aljazeeramobasher2"), ("Al.Jazeera.Mobasher.2.HD.ae",)),
        (("attaqafia", "arrabiaa", "arrabia"), ("AlThaqafeya.HD.ae",)),
        (("abudhabi", "abudhabitv", "abudhabitvhd"), ("Abu.Dhabi.HD.ae",)),
        (("adsport1", "adsports1", "abudhabisport1", "abudhabisports1"), ("AD.Sports.1.HD.ae",)),
        (("adsport2", "adsports2", "abudhabisport2", "abudhabisports2"), ("AD.Sports.2.HD.ae",)),
        (("dubaitv", "dubai", "dubaitvhd"), ("Dubai.HD.ae", "Dubai.ae")),
        (("dubaione", "dubaionehd"), ("Dubai.One.HD.ae",)),
        (("dubaisports1", "dubaisport1"), ("Dubai.Sports.1.HD.ae", "Dubai.Sports.1.ae")),
        (("dubaisports2", "dubaisport2"), ("Dubai.Sports.2.ae",)),
        (("alhayat", "elhayat", "alhayattv"), ("Al.Hayat.ae", "El.Hayat.TV.ae")),
        (("alkahirawalnas", "alqahirawalnas", "cairowalnas"), ("Al.Kahera.Wal.Nas.ae",)),
        (("alkahirawalnas2", "alqahirawalnas2", "cairowalnas2"), ("Al.Kahera.Wal.Nas.2.ae",)),
        (("alrasheed", "alrasheedtv"), ("Al.Rasheed.TV.HD.ae",)),
        (("cbc", "cbchd"), ("CBC.ae",)),
        (("cbcdrama",), ("CBC.Drama.ae",)),
        (("cbcsofra",), ("CBC.Sofra.ae",)),
        (("dubairacing1",), ("Dubai.Racing.1.HD.ae",)),
        (("dubairacing2",), ("Dubai.Racing.2.ae",)),
        (("dwarabia", "dwarabic", "dwarabiya"), ("DW.Arabia.HD.ae",)),
        (("trtarabi", "trtarabiya", "trtarabic"), ("TRT.Arabiya.ae",)),
        (("tunisia nat1", "tunisianat1", "watania1"), ("Tunisia.Nat.1.ae",)),
        (("tunisia nat2", "tunisianat2", "watania2"), ("Tunisia.Nat.2.ae",)),
        (("sudantv", "sudan"), ("Sudan.TV.ae",)),
        (("syriatv", "syria"), ("Syria.TV.HD.ae",)),
        (("duachannel", "duaachannel"), ("Dua.Channel.ae",)),
        (("echorouknews",), ("Echorouk.News.ae",)),
        (("echorouktv",), ("Echorouk.TV.HD.ae",)),
        (("afaqtv",), ("Afaq.TV.ae",)),
        (("aghapytv",), ("Aghapy.TV.ae",)),
        (("ajmantv", "ajman"), ("Ajman.TV.HD.ae",)),
        (("adentv",), ("Aden.TV.ae",)),
        (("adenalmustakilla", "adenalmustakillah"), ("Aden.Almustakillah.HD.ae",)),
        (("cima",), ("Cima.ae",)),
        (("cnarabia", "cnarabic"), ("CN.Arabic.ae",)),
        (("taha",), ("Taha.ae",)),
        (("tanasuhtv", "altanasuhtv"), ("Al.Tanasuh.TV.ae",)),
        (("spacetoon", "spacetoontv"), ("Space.Toon.ae",)),
        (("toyoraljanah", "toyoraljanahtv"), ("Toyor.Aljanah.TV.ae",)),
        (("taybatv",), ("Tayba.TV.ae",)),
        (("tchadtv", "teletchad"), (u"Télé.Tchad.ae",)),
    ],
    # France is intentionally fallback-only. These two services are useful when
    # no selected MENA/local source owns the same receiver reference.
    "ext_epgshare_france": [
        # France is always lower priority than local/MENA. These Moroccan IDs
        # are therefore used only when the selected Arabic/local source has no
        # actual programme rows for the same receiver service.
        (("telemaroc",), (u"Télé.Maroc.fr",)),
        (("alaoula", "alaoulainter", "alaoulainterhd"), ("Al.Aoula.fr",)),
        (("almaghribia", "almaghribiya"), ("Al.Maghribia.fr",)),
        (("attaqafia", "arrabiaa", "arrabia"), (u"Arrabiâ.fr",)),
        (("assadisa", "assadissa"), ("Assadissa.fr",)),
        (("arryadia", "arryadiahd", "arryadiatnt"), ("Arryadia.fr",)),
        (("2mmaroc", "2mmonde", "2mnational", "2m"), ("2M.Maroc.fr",)),
        (("medi1tv",), ("Medi1TV.fr",)),
        (("dreamworks",), ("DREAMWORKS.fr",)),
    ],
    "snrt": [
        (("tamazight",), ("Tamazight",)),
        (("almaghribia", "almaghribiya"), ("AlMaghribiya",)),
        (("attaqafia", "arrabiaa", "arrabia"), ("Arrabiaa",)),
        (("assadisa", "assadissa"), ("Assadisa",)),
        (("alaoula",), ("AlAoula",)),
    ],
}


def _compact(value):
    raw = str(value or "").lower()
    raw = raw.replace("é", "e").replace("è", "e").replace("ê", "e").replace("à", "a")
    raw = re.sub(r"[^a-z0-9]+", "", raw)
    # receiver quality suffixes are presentation, not channel identity
    raw = re.sub(r"(?:fullhd|fhd|uhd|hd|sd|hdr|hevc|h265)$", "", raw)
    return raw


def _countries(item):
    return set(str(x or "").upper() for x in ((item or {}).get("countries") or []) if x)


def source_tier(item):
    """Higher wins only when two selected sources claim the same service ref."""
    item = item or {}
    countries = _countries(item)
    lang = str(item.get("language") or "").lower()
    region = str(item.get("region") or "").upper()
    kind = str(item.get("kind") or "").lower()
    provider = str(item.get("provider") or "").upper()
    # Rytec claims already come from provider-supplied exact Service References.
    # Treat them as a strong neutral fallback: below preferred local/MENA Arabic
    # guides, but above generic regional guesses.
    if provider in ("RYTEC", "KOALA"):
        return 700
    mena = bool(countries & _MENA or "MENA" in region or "ARAB" in region)
    europe = bool(countries & _EUROPE or "EUROPE" in region)
    # RC31 Arabic-first MENA ownership.  The cloud generator already chooses
    # native Arabic timelines before English fallbacks; mirror that policy on
    # the receiver when multiple *selected* sources claim the same service.
    # Premium beIN/OSN cloud feeds intentionally have blank language metadata
    # because their visible titles can be hybrid EN/AR while descriptions are AR.
    if item.get("cloud_feed") and mena:
        if lang.startswith("ar"):
            return 1120
        if not lang:
            return 1060
        if lang.startswith("fr"):
            return 1010
        if lang.startswith("en"):
            return 980
        return 960
    if kind == "local" and mena:
        return 1000
    if mena and lang.startswith("ar"):
        return 940
    if mena and not lang:
        return 860
    if mena and lang.startswith("fr"):
        return 820
    if mena and lang.startswith("en"):
        return 780
    if kind == "local":
        return 700
    if europe:
        return 300
    return 500




# beta23: provider/satellite-aware guard.  The golden mapper is unchanged;
# this layer only rejects a source claim that is incompatible with the DVB
# provider/orbital position of the already-known receiver service.
_EUROPE_PROVIDER_TOKENS = (
    "sky italia", "sky deutschland", "sky uk", "cyfrowy", "polsat", "platforma canal",
    "canal+", "canalsat", "nc+", "tivusat", "rai", "mediaset", "m7", "hd+",
    "movistar", "orange france", "orange polska", "tvn", "telenor", "viasat",
    "nova", "total tv", "upc", "freeview", "freesat"
)
_MENA_PROVIDER_TOKENS = (
    "snrt", "bein", "be in", "osn", "mbc", "rotana", "abu dhabi", "dubai",
    "al jazeera", "alkass", "ksa", "saudi", "qatar", "nilesat", "arabsat",
    "shahid", "ssc", "etisalat", "ooredoo"
)
# Only strong DVB-provider signatures are used for European country routing.
# Generic names such as "CANAL+" are deliberately not classified here unless
# the satellite/provider string makes the country unambiguous.
_PROVIDER_COUNTRY_HINTS = (
    (("cyfrowy polsat", "polsat", "platforma canal+", "nc+", "tvn"), {"PL"}),
    (("sky italia", "tivusat", "tivùsat", "mediaset", "rai"), {"IT"}),
    (("sky deutschland", "hd+", "austriasat"), {"DE", "AT"}),
    (("movistar", "digital+ esp", "canal+ esp"), {"ES"}),
    (("canal digitaal", "canaldigitaal"), {"NL"}),
    (("telesat belg", "tv vlaanderen"), {"BE"}),
    (("freesat", "freeview", "sky uk", "bbc sat"), {"UK", "IE"}),
)
_AMBIGUOUS_GLOBAL_BRANDS = (
    "disney", "discovery", "national geographic", "nat geo", "bein sports",
    "cartoon network", "nickelodeon", "cnn", "bbc", "sky news", "animal planet"
)
_EXPLICIT_MENA_NAMES = (
    "al jazeera", "mbc", "rotana", "abu dhabi", "dubai sports", "dubai racing",
    "dw arabia", "trt arabi", "sky news arabia", "cnbc arabia", "2m", "al aoula",
    "tamazight", "al maghribia", "assadissa", "attaqafia", "arryadia", "medi1"
)
_REGISTRY_CACHE_SIG = None
_REGISTRY_CACHE = {}
_LOCAL_EVENT_CACHE = {}

# Small, high-value remote catalogues that can safely contribute exact-name
# mappings from the already-synchronised Channel-ID cache. No network is used
# here; if a cache is absent, the source simply contributes nothing.
_CACHE_EXACT_SOURCE_IDS = set((
    "ext_openepg_morocco_1", "ext_openepg_morocco_2",
    "ext_openepg_egypt_1", "ext_openepg_egypt_2",
    "ext_openepg_saudi_arabia_1", "ext_openepg_saudi_arabia_3", "ext_openepg_saudi_arabia_5",
    "ext_openepg_saudi_arabia_6",
    "ext_openepg_qatar_4", "ext_openepg_uae_6",
    "ext_epgshare_bein", "ext_epgshare_al_jazeera", "ext_epgshare_united_arab_emirates",
    "ext_epgshare_egypt",
))
_SAUDI_PRIORITY_IDS = set(("ext_openepg_saudi_arabia_1", "ext_openepg_saudi_arabia_3", "ext_openepg_saudi_arabia_5"))
_EGYPT_PRIORITY_IDS = set(("ext_openepg_egypt_1", "ext_openepg_egypt_2", "ext_epgshare_egypt"))
_SAUDI_SERVICE_TOKENS = ("saudi", "ksa", "ssc", "quran", "sunnah", "alekhb", "al ekhbar", "thikrayat", "sbc")
_EGYPT_SERVICE_TOKENS = ("egypt", "masr", "maspero", "cbc", "dmc", "on time", "on sport", "al nahar", "el nahar", "al hayat", "cairo", "sada el balad", "mehwar")
_UAE_PRIORITY_IDS = set(("ext_epgscrapers_dubaiplus", "ext_openepg_uae_6", "ext_epgshare_united_arab_emirates"))
_UAE_SERVICE_TOKENS = ("abu dhabi", "abudhabi", "ad sport", "ad sports", "dubai", "ajman", "sharjah", "yas tv", "yas sports")
_EGYPT_TITLE_RESCUE_TOKENS = ("al hayat", "el hayat", "al kahera wal nas", "al qahera wal nas", "al rasheed", "cbc")

# Dynamic aliases: resolve the actual XMLTV ID from the current UAE6 lightweight
# catalogue instead of hard-coding provider IDs.  This keeps AD/Dubai sports
# resilient when OpenEPG changes IDs while still mapping exact service families.
_UAE_CATALOG_ALIAS_GROUPS = (
    (("adsport1", "adsports1", "abudhabisport1", "abudhabisports1"),
     ("adsport1", "adsports1", "abudhabisport1", "abudhabisports1")),
    (("adsport2", "adsports2", "abudhabisport2", "abudhabisports2"),
     ("adsport2", "adsports2", "abudhabisport2", "abudhabisports2")),
    (("dubaisports1", "dubaisport1"), ("dubaisports1", "dubaisport1")),
    (("dubaisports2", "dubaisport2"), ("dubaisports2", "dubaisport2")),
    (("dubairacing1",), ("dubairacing1",)),
    (("dubairacing2",), ("dubairacing2",)),
    (("abudhabitv", "abudhabitvhd"), ("abudhabitv", "abudhabitvhd")),
)

def _preferred_source_bonus(item, service):
    sid = str(source_catalog.mapping_source_id(item) or "").lower()
    text = ("%s %s" % (str((service or {}).get("name") or ""), str((service or {}).get("provider_name") or ""))).lower()
    bonus = 0
    # Tiny generic tie-breaker: Arabic OpenEPG variants requested by the user
    # stay useful, but never outrank a provider/country conflict.
    if sid == "ext_openepg_saudi_arabia_1": bonus += 8
    elif sid == "ext_openepg_saudi_arabia_3": bonus += 6
    elif sid == "ext_openepg_saudi_arabia_5": bonus += 4
    elif sid == "ext_openepg_egypt_1": bonus += 8
    elif sid == "ext_openepg_egypt_2": bonus += 2
    if sid in _SAUDI_PRIORITY_IDS and any(tok in text for tok in _SAUDI_SERVICE_TOKENS):
        bonus += 140
    if sid in _EGYPT_PRIORITY_IDS and any(tok in text for tok in _EGYPT_SERVICE_TOKENS):
        bonus += 140
    if sid in _UAE_PRIORITY_IDS and any(tok in text for tok in _UAE_SERVICE_TOKENS):
        bonus += 180
    # rc55: Dubai+ is the official Dubai Media guide. For Dubai-branded TV,
    # prefer it over Sport24 and generic UAE fallbacks when both are healthy.
    if sid == "ext_epgscrapers_dubaiplus" and any(tok in text for tok in (
            "dubai", "sama dubai", "noor dubai")):
        bonus += 220
    # rc57: STC is intentionally a broad fallback catalogue. It only receives
    # a strong ownership bonus for STC-branded channels, so provider-specific
    # feeds (beIN/OSN/Shahid/Rotana/Dubai+/Sport24) keep precedence.
    if sid == "ext_epgscrapers_stctv" and any(tok in text for tok in (
            "stc tv", "stctv", "stc sports", "stc sport", "stc family",
            "stc cinema", "stc drama", "shabab al bomb")):
        bonus += 230
    # rc61: STARZPLAY GCC is a broad union catalogue. Keep provider-specific
    # feeds authoritative on overlaps; grant STARZPLAY ownership only for its
    # own branded services so it behaves as a useful fallback, not a hijacker.
    if sid == "ext_epgscrapers_starzplay" and any(tok in text for tok in (
            "starzplay", "starz play", "starzplay sports", "starz play sports")):
        bonus += 225
    # rc58: the dedicated Al Jazeera feed owns the Al Jazeera family when
    # healthy. Generic Qatar/OpenEPG remains a fallback, never the first owner.
    if sid == "ext_epgscrapers_aljazeera" and any(tok in text for tok in (
            "al jazeera", "aljazeera", "الجزيرة")):
        bonus += 235
    # rc66: Al Kass 1-8 now have their own official direct source. Keep
    # generic Qatar/Rytec/OpenEPG entries as fallbacks only.
    if sid == "ext_epgscrapers_alkass" and any(tok in text for tok in (
            "al kass", "alkass", "الكاس", "الكأس")):
        bonus += 245
    if sid == "ext_epgshare_united_arab_emirates" and any(tok in text for tok in _EGYPT_TITLE_RESCUE_TOKENS):
        bonus += 190
    # 8.2.1 single-owner provider routing. When several country catalogues carry
    # the exact same pan-MENA channel, the broadcaster/provider context should
    # choose the primary owner instead of a generic alphabetical tie-breaker.
    if "bein" in text:
        if sid == "ext_epgshare_bein":
            bonus += 260
        elif sid.startswith("ext_openepg_qatar_"):
            bonus += 220
    if "osn" in text:
        if sid in ("ext_openepg_uae_6", "ext_epgshare_united_arab_emirates"):
            bonus += 220
        elif sid.startswith("ext_openepg_egypt_"):
            bonus += 80
    if sid == "ext_openepg_egypt_1" and any(tok in text for tok in _EGYPT_TITLE_RESCUE_TOKENS):
        bonus -= 40
    # Strong country-branded UAE services must not drift to Saudi/Egypt feeds.
    if (sid in _SAUDI_PRIORITY_IDS or sid in _EGYPT_PRIORITY_IDS) and any(tok in text for tok in _UAE_SERVICE_TOKENS):
        bonus -= 500
    return bonus

def _source_family(item):
    countries = _countries(item)
    region = str((item or {}).get("region") or "").upper()
    if countries & _MENA or "MENA" in region or "ARAB" in region:
        return "MENA"
    if countries & _EUROPE or "EUROPE" in region:
        return "EUROPE"
    return ""


def _provider_family(value):
    text = str(value or "").lower()
    if any(token in text for token in _MENA_PROVIDER_TOKENS):
        return "MENA"
    if any(token in text for token in _EUROPE_PROVIDER_TOKENS):
        return "EUROPE"
    return ""


def _provider_countries(value):
    text = str(value or "").lower()
    out = set()
    for tokens, countries in _PROVIDER_COUNTRY_HINTS:
        if any(token in text for token in tokens):
            out.update(countries)
    return out


def _explicit_mena_service(name):
    text = str(name or "").lower()
    return any(token in text for token in _EXPLICIT_MENA_NAMES)


def _ambiguous_global_service(name):
    text = str(name or "").lower()
    return any(token in text for token in _AMBIGUOUS_GLOBAL_BRANDS)


def ownership_rank(item, service=None):
    """Deterministic per-service source ownership rank; higher wins.

    Unlike the global import ordering, this adds the already-curated provider /
    country bonus for the concrete receiver service. It is intentionally cheap
    and cache-free so Smart Mapping and Import All can resolve duplicate valid
    source claims to the same single owner without rescanning any EPG data.
    """
    item = item or {}
    return (int(source_tier(item)) + int(_preferred_source_bonus(item, service or {})),
            source_catalog.source_sort_key(item))


def sort_for_import(items):
    """Deterministic merge order: generic fallbacks first, preferred guides last.

    Native EPGImport can merge programme rows from several exact SRP sources.
    Importing higher-priority local/Arabic guides last lets them win overlapping
    events without suppressing useful unique programmes from Rytec/OpenEPG.
    """
    return sorted(list(items or []), key=lambda item: (source_tier(item), source_catalog.source_sort_key(item)))


def _manual_owners(store):
    out = {}
    try:
        rows = store.all() if store is not None else {}
    except Exception:
        rows = {}
    for key, rec in (rows or {}).items():
        if str((rec or {}).get("mode") or "").lower() != "manual":
            continue
        try:
            sid, _cid = str(key).split("::", 1)
        except ValueError:
            continue
        for ref in (rec or {}).get("refs") or []:
            out.setdefault(str(ref), set()).add(str(sid).lower())
    return out


def apply(items, parsed_by_mid, store=None, epg_dir=None):
    """Validate exact SRP claims but keep their programme union.

    beta37 chose a single source owner for each Service Reference. That can
    remove programmes which exist only in a second selected source, explaining
    why Import Source could show events that Import All did not. With Rytec-
    style exact channels.xml maps, duplicate *valid* SRP claims are useful and
    Native EPGImport should receive all of them. Only explicit manual ownership
    suppresses a prepared claim; provider/satellite safety happens at map-build
    time, never again during Import All.
    """
    items = list(items or [])
    by_mid = {str(source_catalog.mapping_source_id(x) or "").lower(): x for x in items}
    maps = {str(k).lower(): {str(cid).lower(): list(refs or []) for cid, refs in (v or {}).items()}
            for k, v in (parsed_by_mid or {}).items()}
    manual = _manual_owners(store)
    # Import All consumes only persistent channels.xml SRP maps. Provider/
    # satellite safety was already applied when those maps were built. Do not
    # reinterpret source-container countries here (e.g. Tunisia 1 can validly
    # live inside OpenEPG Egypt1) or a correct exact SRP gets removed again.
    suppressed = 0
    provider_rejected = 0

    for mid, channels in list(maps.items()):
        item = by_mid.get(mid) or {}
        for cid, refs in list(channels.items()):
            keep = []
            for ref in refs or []:
                raw = str(ref or "").strip()
                if not raw:
                    continue
                cref = channel_registry.canonical_service_ref(raw) or raw
                owners = manual.get(raw) or manual.get(cref) or set()
                # Manual mapping is the only single-owner rule.
                if owners and mid not in owners:
                    suppressed += 1
                    continue
                # No provider/country arbitration during Import All. A row in
                # the persistent SRP map is already validated knowledge; this
                # path must only merge programmes, exactly like Native EPGImport.
                if raw not in keep:
                    keep.append(raw)
            if keep:
                channels[cid] = keep
            else:
                channels.pop(cid, None)

    return maps, {
        "suppressed_lower_priority_refs": suppressed,
        "curated_overlay_refs": 0,
        "cached_exact_overlay_refs": 0,
        "uae_catalog_overlay_refs": 0,
        "provider_rejected_refs": provider_rejected,
        "local_empty_fallback_refs": 0,
        "quality_scored_claims": 0,
        "quality_zero_program_claims": 0,
        "quality_placeholder_claims": 0,
    }
