# -*- coding: utf-8 -*-
"""rc104: the texts of the plugin in the language of the receiver.

T("English text") gives the translation, or the English text when there is
none. The words live in core/languages/<code>.py. The user can also choose a
language in Settings; "" means: the same as the receiver.
"""
from __future__ import print_function

import importlib
import os

CHOICE_PATH = "/etc/enigma2/epgmanager_language"
NAMES = {"en": "English", "fr": "Français", "ar": "العربية"}
_CACHE = {"stamp": None, "code": "en", "words": {}}


def choice(path=None):
    """The language chosen in Settings, "" for the one of the receiver."""
    try:
        with open(path or CHOICE_PATH, "r", encoding="utf-8") as fh:
            code = fh.read().strip().lower()
        return code if code in NAMES else ""
    except (OSError, UnicodeDecodeError):
        return ""


def set_choice(code, path=None):
    path = path or CHOICE_PATH
    try:
        if code in NAMES:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(code + "\n")
        elif os.path.exists(path):
            os.unlink(path)
    except OSError:
        pass


def receiver_language():
    """'fr' for a receiver set to fr_FR; 'en' when it cannot be read."""
    try:
        from Components.Language import language
        return str(language.getLanguage() or "en").replace("-", "_").split("_")[0].lower()
    except Exception:
        return "en"


def _refresh():
    try:
        stamp = os.stat(CHOICE_PATH).st_mtime_ns
    except OSError:
        stamp = 0
    code = choice() or receiver_language()
    if (stamp, code) != _CACHE["stamp"]:
        use(code)
        _CACHE["stamp"] = (stamp, code)


def use(code):
    """Load the words of a language; English when it does not exist."""
    words = {}
    if code in NAMES and code != "en":
        try:
            words = importlib.import_module(".languages." + code, __package__).WORDS
        except ImportError:
            code = "en"
    _CACHE.update(code=code if code in NAMES else "en", words=words)


def start():
    """Call it when a screen opens: follows a change of language."""
    _refresh()
    return _CACHE["code"]


def current():
    return _CACHE["code"]


def T(text):
    return _CACHE["words"].get(text, text)


def num(value):
    """12345 -> 12,345 (or 12 345 in French)."""
    text = "{:,}".format(int(value or 0))
    return text.replace(",", "\u00a0") if _CACHE["code"] == "fr" else text


def progress(live):
    """What the running update does, in words."""
    stage = str((live or {}).get("stage") or "").upper()
    if stage == "REPAIR":
        return T("Looking for channels without a guide")
    if stage == "FAST PREPARE":
        return T("Preparing the guide")
    if stage == "NATIVE IMPORT":
        done = int(((live or {}).get("native") or {}).get("imported_events") or 0)
        return T("Loading the guide, %s programmes") % num(done) if done else T("Loading the guide")
    return T("Checking the sources")
