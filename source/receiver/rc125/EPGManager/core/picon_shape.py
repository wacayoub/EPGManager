# -*- coding: utf-8 -*-
"""rc124: a picon that shows another channel is replaced.

A picon is named after the numbers of a channel. The numbers get a new channel
and the old picture stays: beIN SERIES 2 had the logo of beIN MOVIES 2. Many
picon sets also have a file with the name of the channel (beinseries2.png).
When both exist and their shapes are different, the name is right. Short names
(NTV, SBC) belong to several channels and prove nothing. For a worker thread:
one comparison takes about 0.3 s on a receiver.
"""
from __future__ import print_function

import os
import re
import struct
import unicodedata
import zlib

from .logger import get_logger

log = get_logger(__name__)
COLS, ROWS = 22, 12
SAME, LONG_ENOUGH = 0.5, 8
_CHECKED = {}


def file_names(name):
    """The files that carry this name; none for a name that is too short."""
    text = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode("ascii").lower()
    key = re.sub("[^a-z0-9]", "", text.replace("&", "and").replace("+", "plus").replace("*", "star"))
    short = re.sub("(uhd|fhd|hd|4k)$", "", key)
    return [x + ".png" for x in dict.fromkeys((key, short, short + "hd"))] if len(short) >= LONG_ENOUGH else []


def grid(path):
    """How much of each cell of the picture is painted, or None when the file
    is not one of the usual kinds of PNG."""
    with open(path, "rb") as handle:
        data = handle.read(400000)
    if len(data) == 400000 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    at, packed, clear, head = 8, b"", b"", None
    while at + 8 <= len(data):
        size, kind = struct.unpack(">I4s", data[at:at + 8])
        body = data[at + 8:at + 8 + size]
        at += 12 + size
        if kind == b"IHDR":
            head = struct.unpack(">IIBBBBB", body)
        elif kind == b"tRNS":
            clear = body
        elif kind == b"IDAT":
            packed += body
    if not head or head[2] != 8 or head[6] or head[3] not in (3, 6) or head[0] * head[1] > 200000:
        return None
    wide, high, step = head[0], head[1], 4 if head[3] == 6 else 1
    raw, size, last, at = zlib.decompress(packed), wide * step, bytearray(wide * step), 0
    alpha, cells = (clear + b"\xff" * 256)[:256], [[0] * COLS for _row in range(ROWS)]
    for y in range(high):
        kind, line = raw[at], bytearray(raw[at + 1:at + 1 + size])
        at += 1 + size
        if kind == 1:
            for i in range(step, size):
                line[i] = (line[i] + line[i - step]) & 255
        elif kind == 2:
            for i in range(size):
                line[i] = (line[i] + last[i]) & 255
        elif kind == 3:
            for i in range(size):
                line[i] = (line[i] + (((line[i - step] if i >= step else 0) + last[i]) >> 1)) & 255
        elif kind == 4:
            for i in range(size):
                a, b, c = (line[i - step], last[i], last[i - step]) if i >= step else (0, last[i], 0)
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - c - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        last, row = line, cells[y * ROWS // high]
        for x in range(0, wide, 2):
            row[x * COLS // wide] += line[x * 4 + 3] if step == 4 else alpha[line[x]]
    return [value for row in cells for value in row]


def alike(one, two):
    """1 for the same shape, about 0 for two pictures that share nothing."""
    middle = lambda cells: sum(cells) / float(len(cells))
    a, b = middle(one), middle(two)
    both = sum((x - a) * (y - b) for x, y in zip(one, two))
    size = (sum((x - a) ** 2 for x in one) * sum((y - b) ** 2 for y in two)) ** 0.5
    return both / size if size else 1.0


def known(path, name):
    """The right picture when it was checked before, else the one given."""
    return _CHECKED.get((path, name), path)


def check(path, name, folders):
    """The picture to show for this channel. Its file name wins over its
    numbers only when the two pictures are clearly different."""
    if (path, name) not in _CHECKED:
        best = path
        try:
            named = next((p for n in file_names(name) for d in folders for p in (
                "%s/picon/%s" % (d, n), "%s/picon/logos/%s" % (d, n)) if os.path.isfile(p)), "")
            if named and named != path:
                if not path:
                    best = named
                else:
                    one, two = grid(path), grid(named)
                    if one and two and alike(one, two) < SAME:
                        best = named
        except Exception:
            log.exception("The picon could not be compared")
        if len(_CHECKED) > 5000:
            _CHECKED.clear()
        _CHECKED[(path, name)] = best
    return _CHECKED[(path, name)]
