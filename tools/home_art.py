# -*- coding: utf-8 -*-
"""Draw the pictures of the plugin (rc112, glass over the TV): home_art.py <folder>.

White, grey and one accent; the states of a channel have a sign and a colour
(the same colours as in ui/theme.py). Our own drawings: no channel logo is shipped.
"""
import math
import sys

import numpy as np
from PIL import Image, ImageDraw

X = 4                                   # supersampling
INK, WHITE, ACCENT, DARK = (11, 13, 18), (255, 255, 255), (255, 177, 153), (20, 23, 29)
RING, STEPS = 196, 30                   # size of the ring, number of positions
TILE = (328, 170)


def smooth(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def scrim():
    """The shade under the texts of the home screen; the top right corner
    stays clear: the channel is there."""
    y, x = np.mgrid[0:1080, 0:1920].astype("float32")
    left = 0.84 * (1 - smooth((x - 560) / 900.0))
    low = 0.82 * smooth((y - 330) / 260.0)
    alpha = 1 - (1 - left) * (1 - low) * (1 - 0.30)
    out = np.zeros((1080, 1920, 4), "uint8")
    out[..., :3] = INK
    out[..., 3] = np.clip(np.minimum(alpha, 0.86) * 255 + 0.5, 0, 255)
    return Image.fromarray(out, "RGBA")


def band():
    """A shade behind the titles: channels write in this corner too."""
    y = np.mgrid[0:200, 0:1920].astype("float32")[0]
    out = np.zeros((200, 1920, 4), "uint8")
    out[..., :3] = INK
    out[..., 3] = (1 - smooth((y - 90) / 110.0)) * 175
    return Image.fromarray(out, "RGBA")


def shape(w, h, r, fill, line=None, width=0, plate=None):
    im = Image.new("RGBA", (w * X, h * X), fill[:3] + (0,))
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle((0, 0, w * X - 1, h * X - 1), r * X, fill=fill)
    if line:
        draw.rounded_rectangle((0, 0, w * X - 1, h * X - 1), r * X, outline=line, width=width * X)
    if plate:                           # dark plate under a channel logo
        a, b, c, d = plate
        draw.rounded_rectangle((a * X, b * X, (a + c) * X, (b + d) * X), 8 * X, fill=DARK + (255,))
    return im.resize((w, h), Image.LANCZOS)


def icon(number, color):
    s = 336
    sheet = Image.new("L", (s, s), 0)
    draw = ImageDraw.Draw(sheet)
    if number == 1:                     # a turning arrow
        c, r, wide = s / 2.0, 118, 34
        draw.arc((c - r - wide / 2, c - r - wide / 2, c + r + wide / 2, c + r + wide / 2), 0, 285, fill=255, width=wide)
        t = math.radians(285)
        px, py, tx, ty = c + r * math.cos(t), c + r * math.sin(t), -math.sin(t), math.cos(t)
        draw.polygon([(px + tx * 78, py + ty * 78), (px + ty * 58, py - tx * 58), (px - ty * 58, py + tx * 58)], fill=255)
    elif number == 2:                   # a list
        for k in range(3):
            y = 66 + k * 84
            draw.ellipse((26, y, 70, y + 44), fill=255)
            draw.rounded_rectangle((104, y + 4, 310, y + 40), 18, fill=255)
    elif number == 4:                   # waves of a transmitter
        draw.ellipse((138, 228, 198, 288), fill=255)
        for r in (110, 190):
            draw.arc((168 - r, 258 - r, 168 + r, 258 + r), 222, 318, fill=255, width=34)
    elif number == 5:                   # sliders
        for k, x in enumerate((222, 112, 190)):
            y = 84 + k * 84
            draw.rounded_rectangle((26, y - 9, 310, y + 9), 9, fill=255)
            draw.ellipse((x - 32, y - 32, x + 32, y + 32), fill=255)
    sheet = sheet.resize((60, 60), Image.LANCZOS)
    out = Image.new("RGBA", sheet.size, color + (0,))
    out.putalpha(sheet)
    return out


def ring(step):
    """A ring that starts at the top; ``step`` of ``STEPS`` lit."""
    size, wide, gap = RING * X, 11 * X, 6 * X
    box = (gap, gap, size - gap, size - gap)
    out = Image.new("RGBA", (size, size), WHITE + (0,))
    draw = ImageDraw.Draw(out)
    draw.ellipse(box, outline=WHITE + (46,), width=wide)
    if step:
        end = -90 + 360.0 * step / STEPS
        draw.arc(box, -90, end, fill=ACCENT + (255,), width=wide)
        r = size / 2.0 - gap - wide / 2.0
        for a in (-90, end):
            px, py = size / 2.0 + r * math.cos(math.radians(a)), size / 2.0 + r * math.sin(math.radians(a))
            draw.ellipse((px - wide / 2.0, py - wide / 2.0, px + wide / 2.0, py + wide / 2.0), fill=ACCENT + (255,))
    return out.resize((RING, RING), Image.LANCZOS)


def sign(kind):
    """The state of a channel: a coloured disc with its own drawing."""
    s = 28 * 8
    color = {"ok": (111, 220, 160), "check": (255, 200, 87), "none": (255, 143, 143), "off": (176, 181, 191)}[kind]
    im = Image.new("RGBA", (s, s), color + (0,))
    draw = ImageDraw.Draw(im)
    draw.ellipse((0, 0, s - 1, s - 1), fill=color + (255,))
    ink = DARK + (255,)
    if kind == "ok":
        draw.line((60, 116, 98, 156, 166, 76), fill=ink, width=28, joint="curve")
    elif kind == "check":
        draw.rounded_rectangle((98, 46, 126, 134), 14, fill=ink)
        draw.ellipse((96, 150, 128, 182), fill=ink)
    elif kind == "none":
        for a, b in (((72, 72), (152, 152)), ((152, 72), (72, 152))):
            draw.line(a + b, fill=ink, width=28)
    else:
        draw.rounded_rectangle((56, 98, 168, 126), 14, fill=ink)
    return im.resize((28, 28), Image.LANCZOS)


def satellite():
    """When the receiver has no logo of a satellite."""
    w, h = 176, 106
    sheet = Image.new("RGBA", (w * X, h * X), WHITE + (0,))
    draw = ImageDraw.Draw(sheet)
    box = lambda a, b, c, d, f: draw.rounded_rectangle((a * X, b * X, c * X, d * X), 3 * X, fill=f)
    for x in (26, 48, 108, 130):
        box(x, 34, x + 19, 62, (176, 181, 191, 255))
    draw.line((30 * X, 48 * X, 146 * X, 48 * X), fill=WHITE + (255,), width=3 * X)
    box(74, 32, 102, 64, WHITE + (255,))
    draw.pieslice((70 * X, 58 * X, 106 * X, 88 * X), 0, 180, fill=ACCENT + (255,))
    return sheet.rotate(-20, resample=Image.BICUBIC, center=(88 * X, 53 * X)).resize((w, h), Image.LANCZOS)


if __name__ == "__main__":
    save = lambda name, image: image.save("%s/%s.png" % (sys.argv[1], name), optimize=True)
    glass, full, idle = WHITE + (24,), WHITE + (255,), WHITE + (70,)
    save("scrim", scrim())
    save("band", band())
    save("tile", shape(TILE[0], TILE[1], 24, WHITE + (30,)))
    save("tile_on", shape(TILE[0], TILE[1], 24, full))
    for n in (1, 2, 4, 5):
        save("icon%d" % n, icon(n, WHITE))
        save("icon%d_on" % n, icon(n, DARK))
    for n in range(STEPS + 1):
        save("dial%d" % n, ring(n))
    save("percent", shape(78, 34, 17, DARK + (255,)))
    for name, w, h, r in (("row", 1740, 84, 14), ("setting", 1090, 76, 14), ("line", 1090, 54, 12), ("guide", 850, 118, 14)):
        save(name, shape(w, h, r, glass))
        save(name + "_on", shape(w, h, r, full))
    save("sat", shape(417, 244, 18, glass))
    save("sat_on", shape(417, 244, 18, WHITE + (40,), WHITE + (255,), 4))
    plate = (8, 6, 108, 64)
    save("chan", shape(850, 76, 14, glass, plate=plate))
    save("chan_on", shape(850, 76, 14, full, plate=plate))
    save("chan_idle", shape(850, 76, 14, idle, plate=plate))
    save("satellite", satellite())
    for kind in ("ok", "check", "none", "off"):
        save("sign_" + kind, sign(kind))
    save("chip", shape(205, 46, 23, glass))
    save("chip_on", shape(205, 46, 23, full))
