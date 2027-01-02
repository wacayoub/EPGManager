# -*- coding: utf-8 -*-
"""rc112: the last count of the satellite channels, for the home screen."""
from __future__ import print_function

import json
import os
import time

PATH = "/etc/enigma2/epgmanager_results.json"
MAX_AGE = 86400


def load(path=None):
    try:
        with open(path or PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(values, path=None):
    path = path or PATH
    data = dict(values, made=int(time.time()))
    try:
        with open(path + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        os.replace(path + ".tmp", path)
    except OSError:
        pass
    return data


def due(data, changed, now=None):
    """Count again: after a change of the guides, and once a day."""
    made = float((data or {}).get("made") or 0)
    now = time.time() if now is None else now
    return not made or changed > made or not 0 <= now - made < MAX_AGE
