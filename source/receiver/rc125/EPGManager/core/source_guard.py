# -*- coding: utf-8 -*-
"""Low-cost last-known-good protection for XMLTV source refreshes.

The XML writers/downloaders are already atomic.  This guard adds one extra
policy layer: a syntactically valid but catastrophically incomplete feed must
not replace a healthy cache.  It uses byte-stream counters instead of parsing
large XML trees, which keeps CPU/RAM usage low on Vu+ receivers.
"""
from __future__ import print_function

import hashlib
import json
import os


from .logger import get_logger

log = get_logger(__name__)
STATE_PATH = "/etc/enigma2/epgmanager_source_guard.json"
MAX_OLD_AGE = 14 * 86400
MIN_PROGRAMMES_FOR_RATIO = 20
MIN_ACCEPTED_RATIO = 0.35
MIN_CHANNEL_RATIO = 0.40


def _count_token(chunk, token):
    return chunk.count(token)


def inspect_xml(path):
    row = {"path": path, "exists": False, "size": 0, "sha256": "", "programmes": 0, "channels": 0, "mtime": 0}
    try:
        if not path or not os.path.isfile(path):
            return row
        row["exists"] = True
        row["size"] = int(os.path.getsize(path))
        row["mtime"] = int(os.path.getmtime(path))
        digest = hashlib.sha256()
        programmes = 0
        channels = 0
        tail = b""
        with open(path, "rb") as fh:
            while True:
                block = fh.read(256 * 1024)
                if not block:
                    break
                digest.update(block)
                scan = tail + block
                programmes += _count_token(scan, b"<programme ") - _count_token(tail, b"<programme ")
                channels += _count_token(scan, b"<channel ") - _count_token(tail, b"<channel ")
                tail = scan[-24:]
        row["sha256"] = digest.hexdigest()
        row["programmes"] = int(programmes)
        row["channels"] = int(channels)
    except Exception as exc:
        row["error"] = str(exc)
    return row


def _load_state():
    try:
        with open(STATE_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def load_state():
    return _load_state()

