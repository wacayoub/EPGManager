"""Recognize explicit generated schedule rows, not merely repeated real shows."""
import re

VIEWER_CATEGORY = "Viewer-reported recurring schedule"
VIEWER_SOURCE = "viewer-reported-arryadia-hourly-grand-format"
SMART_CATEGORY = "Smart estimated programme"
BOTOLA_CATEGORY = "Estimated Botola broadcast"
SMART_SOURCE = "arryadia-smart-estimate"
BOTOLA_SOURCE = "arryadia-botola-estimate"
AUTO_CATEGORY = "Automatic fallback schedule"
AUTO_SOURCE = "morocco-auto-fallback"


def viewer_reported_schedule(node):
    return any((x.text or '').strip() == VIEWER_CATEGORY for x in node.findall('category'))


def smart_estimated_schedule(node):
    return any((x.text or '').strip() in (SMART_CATEGORY,BOTOLA_CATEGORY) for x in node.findall('category'))


def automatic_fallback_schedule(node):
    return any((x.text or '').strip() == AUTO_CATEGORY for x in node.findall('category'))


def estimated_schedule(node):
    return viewer_reported_schedule(node) or smart_estimated_schedule(node) or automatic_fallback_schedule(node)


def schedule_source(node):
    categories={(x.text or '').strip() for x in node.findall('category')}
    if AUTO_CATEGORY in categories:return AUTO_SOURCE
    if BOTOLA_CATEGORY in categories:return BOTOLA_SOURCE
    if SMART_CATEGORY in categories:return SMART_SOURCE
    return VIEWER_SOURCE if VIEWER_CATEGORY in categories else 'old'


def generated_placeholder(title):
    title = re.sub(r"\s+", " ", str(title or "")).strip().casefold()
    return title in {
        "arryadia programme", "programme arryadia",
        "برامج قناة السابعة aflam",
    }


UNAVAILABLE_DESCRIPTIONS = (
    "دليل البرامج غير متوفر", "جدول البرامج غير متوفر",
    "program guide not available", "epg not available",
    "program information unavailable", "programme information unavailable",
)


# "A programme shown on the beIN channels." says nothing about the programme.
# tools/bein_hybrid.py wrote one of these on nine beIN rows out of ten.
_CHANNEL_FILLER = re.compile(
    r"^(?:Live \| )?(?:برنامج يُعرض ضمن باقة beIN(?: باللغة العربية)?"
    r"|(?:برنامج(?: رياضي| ترفيهي للأطفال)?|مسلسل أو برنامج درامي|فيلم) يُعرض على قنوات beIN(?: SPORTS| Movies)?"
    r"|برنامج طبخ وترفيه يُعرض على قناة beIN Gourmet"
    r"|برنامج إخباري رياضي من beIN SPORTS NEWS يعرض الأخبار والتقارير الرياضية)\.?$", re.I)


def channel_filler_description(text):
    """True when a description only names the channel."""
    return bool(_CHANNEL_FILLER.match((text or "").strip()))


def normalize_label(value):
    return re.sub(r"[\W_]+", "", str(value or "").casefold(), flags=re.UNICODE)


# "No schedule" sentences that providers send as if they were programmes.
# Shahid sends the first one for about 30 channels, one row of 24 h per day.
UNAVAILABLE_TITLES = (
    "جدول البرامج غير متاح", "جدول البرامج غير متوفر",
    "دليل البرامج غير متاح", "دليل البرامج غير متوفر",
    "الجدول غير متوفر", "الجدول غير متاح",
    "program guide not available", "programme guide not available",
    "program schedule not available", "programme schedule not available",
    "schedule not available", "epg not available", "no epg available",
    "no program information", "no programme information",
    "no information available",
)


def placeholder_title(title, channel_names=()):
    """Reject explicit filler and long exact channel labels, not real repeats."""
    normalized = normalize_label(title)
    folded = re.sub(r"\s+", " ", str(title or "")).strip().casefold()
    return (generated_placeholder(title)
            or folded == "program guide"
            or any(phrase in folded for phrase in UNAVAILABLE_TITLES)
            or (len(normalized) >= 7 and normalized in
                {normalize_label(name) for name in channel_names}))


def clean_programme(node, channel_names=()):
    """Return a copy with genuine programme data, or None for a filler row.

    A genuine bilingual title wins over a placeholder in another language.
    Missing descriptions stay missing; repeated real programmes stay intact.
    """
    from xml.etree import ElementTree as ET
    titles = [(t.text or "").strip() for t in node.findall("title") if (t.text or "").strip()]
    if not titles or all(placeholder_title(t, channel_names) for t in titles):
        return None
    result = ET.fromstring(ET.tostring(node, encoding="utf-8"))
    for title in result.findall("title"):
        if placeholder_title(title.text, channel_names):
            result.remove(title)
    for desc in result.findall("desc"):
        if (any(phrase in (desc.text or "").casefold() for phrase in UNAVAILABLE_DESCRIPTIONS)
                or channel_filler_description(desc.text)):
            result.remove(desc)
    return result


_NAME_NOISE = {"hd", "sd", "uhd", "fhd", "4k", "tv", "channel", "live", "قناة"}


def _tokens(value):
    return {t for t in re.findall(r"[^\W_]+", str(value or "").casefold(), flags=re.UNICODE)
            if t not in _NAME_NOISE}


def channel_name_rows(titles, channel_names=()):
    """Positions of rows that only repeat the channel's own name.

    Some STC guides hold one title for the whole week ("MTV" on MTV Lebanon).
    Such a guide says nothing, and it must not win over a real one. Rows are
    given up only when they make up at least 80 % of a guide of 10 rows or
    more, so a real programme named like its channel stays.
    """
    names = set()
    for name in channel_names:
        names |= _tokens(name)
    titles = list(titles)
    rows = [i for i, title in enumerate(titles) if _tokens(title) and _tokens(title) <= names]
    return rows if len(titles) >= 10 and len(rows) >= 0.8 * len(titles) else []


def strict_arabic_channel(cid):
    return str(cid).casefold() == "nationalgeographicabudhabi.ae@sd"


def arabic_title(title):
    return bool(re.search(r"[\u0600-\u06ff]", title or ""))
