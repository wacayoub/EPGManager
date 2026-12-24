# -*- coding: utf-8 -*-
"""Keep the plugin small on the receiver flash (rc101).

Two jobs: say which files hold the choices of the user (backed up before an
update), and once a day remove the plugin's own leftovers. Mappings, settings,
source choices and backups made by hand are never touched.
"""
from __future__ import print_function

import os
import re
import shutil
import time

# User choices, copied before an update of the plugin.
SENSITIVE_RELATIVE = (
    "etc/enigma2/epgmanager.conf",
    "etc/enigma2/epgmanager_mappings.json",
    "etc/enigma2/epgmanager_auto_fix_undo.json",
    "etc/enigma2/epgmanager_source_preferences.json",
    "etc/enigma2/epgmanager_native_settings.json",
    "etc/enigma2/epgmanager_native_sources.json",
    "etc/enigma2/epgmanager_online_update.json",
    "etc/enigma2/epgmanager_smartmatch_learning.json",
)
_MAP_COPY = re.compile(r"^(.+\.channels\.xml)\.pre-(?:bulk|exclusive|exclusive-bulk)-\d+$")
_AUTO_BACKUP = re.compile(r"^(pre-upgrade|pre-online-update)-")
KEEP_MAP_COPIES = 2      # what "undo" can still need
KEEP_BACKUPS = 5         # per kind
FEED_COPY_DAYS = 3       # online guides are read directly, old copies are unused


def _rooted(root, rel):
    return os.path.join(os.path.abspath(root), rel.lstrip("/"))


def _size(path):
    if os.path.isdir(path) and not os.path.islink(path):
        return sum(_size(os.path.join(path, n)) for n in os.listdir(path))
    try:
        return os.lstat(path).st_size
    except OSError:
        return 0


def _remove(path):
    """Bytes given back, 0 when the file could not be removed."""
    size = _size(path)
    try:
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        else:
            os.unlink(path)
        return size
    except OSError:
        return 0


def _names(folder):
    try:
        return sorted(os.listdir(folder))
    except OSError:
        return []


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def _oldest(folder, pattern, keep):
    """Paths matching ``pattern`` beyond the ``keep`` newest of each kind."""
    kinds = {}
    for name in _names(folder):
        match = pattern.match(name)
        if match:
            kinds.setdefault(match.group(1), []).append(os.path.join(folder, name))
    out = []
    for paths in kinds.values():
        out += sorted(paths, key=_mtime, reverse=True)[max(1, int(keep)):]
    return out


def rotate_sensitive_backups(root="/", keep=KEEP_BACKUPS):
    folder = _rooted(root, "etc/epgmanager_epg/backups")
    count = sum(1 for path in _oldest(folder, _AUTO_BACKUP, keep) if _remove(path))
    pointer = os.path.join(folder, "latest")
    try:
        with open(pointer, "r") as fh:
            target = fh.read().strip()
        if not os.path.isdir(_rooted(root, target)):
            os.unlink(pointer)
    except OSError:
        pass
    return count


def clean_leftovers(root="/", stems=(), now=None):
    """Remove old copies the plugin made itself. Returns {"files", "bytes"}."""
    now = time.time() if now is None else now
    epg = _rooted(root, "etc/epgmanager_epg")
    paths = []
    old = now - FEED_COPY_DAYS * 86400
    feeds = set("%s.xml" % str(s).lower() for s in stems)
    for name in _names(epg):
        path = os.path.join(epg, name)
        base = name[:-len(".lastgood")] if name.endswith(".lastgood") else name
        if base.lower() in feeds and os.path.isfile(path) and _mtime(path) < old:
            paths.append(path)
    for folder in (epg, os.path.join(epg, "epgmanager_channels")):
        paths += _oldest(folder, _MAP_COPY, KEEP_MAP_COPIES)
    paths += _oldest(os.path.join(epg, "backups"), _AUTO_BACKUP, KEEP_BACKUPS)
    freed = [_remove(path) for path in paths]
    return {"files": sum(1 for x in freed if x), "bytes": sum(freed)}


def clean_receiver():
    """The daily run on the receiver."""
    from . import github_direct_sync
    return clean_leftovers(stems=[stem for _sid, _label, stem in github_direct_sync.DIRECT_SOURCES])
