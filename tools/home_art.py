# -*- coding: utf-8 -*-
"""Draw the pictures of the plugin (since rc112, glass over the TV): home_art.py <folder>.

White, grey and one accent; the states of a channel have a sign and a colour
(the same colours as in ui/theme.py). Our own drawings: no channel logo is shipped.
"""
import math
import sys

import numpy as np
from PIL import Image, ImageDraw

X = 4                                   # supersampling
INK, WHITE, ACCENT, DARK = (11, 13, 18), (255, 255, 255), (255, 177, 153), (20, 23, 29)
RING, STEPS = 150, 30                   # size of the ring, number of positions
CARD = (416, 420)
TINTS = ((255, 138, 101), (108, 140, 255), (53, 201, 165), (192, 132, 252))
SOFT = ((255, 217, 204), (195, 207, 255), (169, 240, 222), (230, 204, 255))


def smooth(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def scrim():
    """The shade under the texts of the home screen; the channel stays
    visible between the cards."""
    y, x = np.mgrid[0:1080, 0:1920].astype("float32")
    sides = 0.80 * (1 - smooth((x - 700) / 700.0)) + 0.80 * smooth((x - 1080) / 300.0)
    low = 0.80 * smooth((y - 620) / 300.0)
    alpha = 1 - (1 - np.minimum(sides, 0.8)) * (1 - low) * (1 - 0.34)
    out = np.zeros((1080, 1920, 4), "uint8")
    out[..., :3] = INK
    out[..., 3] = np.clip(np.minimum(alpha, 0.88) * 255 + 0.5, 0, 255)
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


def drawing(number, one, two, size):
    """The drawing of a button in two tones, on a grid of 64."""
    k = size * X / 64.0
    im = Image.new("RGBA", (size * X, size * X), one + (0,))
    draw = ImageDraw.Draw(im)
    dot = lambda x, y, r, c: draw.ellipse(((x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k), fill=c + (255,))

    def line(points, c, wide=3.6):
        if len(points) <= 5:
            draw.line([(x * k, y * k) for x, y in points], fill=c + (255,), width=int(wide * k + 0.5))
        for x, y in points:
            dot(x, y, wide / 2 - 0.04, c)
    circle = lambda x, y, r, a, b: [(x + r * math.cos(math.radians(t)), y + r * math.sin(math.radians(t)))
                                    for t in np.linspace(a, b, 500)]
    if number == 0:                     # update: a turning arrow that brings the guide
        line(circle(32, 32, 22, -16, -344), one)
        line([(55, 13), (55, 26), (42, 26)], one)
        line([(32, 21), (32, 41)], two)
        line([(23.5, 33), (32, 41.5), (40.5, 33)], two)
    elif number == 1:                   # my channels: a television
        line([(23, 6), (32, 15), (41, 6)], two)
        draw.rounded_rectangle((6 * k, 15 * k, 58 * k, 53 * k), 9 * k, outline=one + (255,), width=int(3.6 * k))
        draw.polygon([(x * k, y * k) for x, y in ((27, 25.5), (41, 34), (27, 42.5))], fill=two + (255,))
        line([(27, 25.5), (41, 34), (27, 42.5), (27, 25.5)], two, 3)
        line([(22, 59), (42, 59)], one)
    elif number == 2:                   # guide sources: a dish
        dish = circle(32.8, 32.2, 25, 204, 66)
        draw.polygon([(x * k, y * k) for x, y in dish], fill=two + (255,))
        line(dish, two, 2.4)
        line([dish[0], dish[-1]], two, 2.4)
        line([(28, 37), (39, 26)], one)
        dot(40, 25, 4.2, one)
        line(circle(40, 25, 11, -90, 0), one)
        line(circle(40, 25, 20, -90, 0), one)
    else:                               # settings: sliders
        for y, x in ((15, 40), (32, 21), (49, 45)):
            line([(8, y), (x - 9.5, y)], one)
            line([(x + 9.5, y), (56, y)], one)
            dot(x, y, 6.2, two)
    return im.resize((size, size), Image.LANCZOS)


def card(number):
    """A tinted glass card with its drawing."""
    w, h = CARD
    y, x = np.mgrid[0:h, 0:w].astype("float32")
    t = (1 - smooth((y * 0.94 + x * 0.34) / (h * 0.98)))[..., None]
    dark, tint = np.array((18, 20, 28), "float32"), np.array(TINTS[number], "float32")
    mix = 0.52 * t
    out = np.zeros((h, w, 4), "uint8")
    out[..., :3] = np.clip(dark * (1 - mix) + tint * mix + 0.5, 0, 255)
    out[..., 3] = shape(w, h, 30, WHITE + (222,)).getchannel("A")
    im = Image.fromarray(out, "RGBA")
    edge = shape(w, h, 30, WHITE + (0,), TINTS[number] + (110,), 2)
    im.alpha_composite(edge)
    im.alpha_composite(drawing(number, WHITE, SOFT[number], 168), ((w - 168) // 2, 60))
    return im


def pointer():
    """Joins the card with the focus to its details below."""
    im = Image.new("RGBA", (48 * X, 20 * X), DARK + (0,))
    ImageDraw.Draw(im).polygon([(0, 20 * X), (24 * X, 0), (48 * X, 20 * X)], fill=(30, 33, 42, 236))
    return im.resize((48, 20), Image.LANCZOS)


def alert():
    im = Image.new("RGBA", (48 * X, 48 * X), (255, 200, 87, 0))
    draw = ImageDraw.Draw(im)
    draw.ellipse((0, 0, 48 * X - 1, 48 * X - 1), fill=(255, 200, 87, 255))
    draw.rounded_rectangle((21 * X, 10 * X, 27 * X, 28 * X), 3 * X, fill=DARK + (255,))
    draw.ellipse((20.5 * X, 32 * X, 27.5 * X, 39 * X), fill=DARK + (255,))
    return im.resize((48, 48), Image.LANCZOS)


def ring(step):
    """A ring that starts at the top; ``step`` of ``STEPS`` lit."""
    size, wide, gap = RING * X, 10 * X, 4 * X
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
    color = {"ok": (111, 220, 160), "check": (255, 200, 87), "none": (255, 82, 82), "off": (176, 181, 191)}[kind]
    im = Image.new("RGBA", (s, s), color + (0,))
    draw = ImageDraw.Draw(im)
    draw.ellipse((0, 0, s - 1, s - 1), fill=color + (255,))
    ink = (WHITE if kind == "none" else DARK) + (255,)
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


FLAGS = {                               # stripes: "v" side by side, "h" one under the other
    "france": "v 0055A4 FFFFFF EF4135", "italy": "v 009246 FFFFFF CE2B37", "belgium": "v 111111 FAE042 ED2939",
    "romania": "v 002B7F FCD116 CE1126", "ireland": "v 169B62 FFFFFF FF883E", "canada": "v D52B1E FFFFFF FFFFFF D52B1E",
    "germany": "h 111111 DD0000 FFCE00", "netherlands": "h AE1C28 FFFFFF 21468B", "austria": "h ED2939 FFFFFF ED2939",
    "bulgaria": "h FFFFFF 00966E D62612", "hungary": "h CE2939 FFFFFF 477050", "croatia": "h FF0000 FFFFFF 171796",
    "slovenia": "h FFFFFF 005DA4 ED1C24", "slovakia": "h FFFFFF 0B4EA2 EE1C25", "serbia": "h C6363C 0C4076 FFFFFF",
    "poland": "h FFFFFF DC143C", "czech_republic": "h FFFFFF D7141A", "argentina": "h 74ACDF FFFFFF 74ACDF",
    "spain": "h AA151B F1BF00 F1BF00 AA151B", "india": "h FF9933 FFFFFF 138808", "portugal": "v 006600 006600 FF0000 FF0000 FF0000",
    "greece": "h 0D5EAF FFFFFF 0D5EAF FFFFFF 0D5EAF FFFFFF 0D5EAF FFFFFF 0D5EAF",
    "usa": "h " + "B22234 FFFFFF " * 6 + "B22234", "switzerland": "h D52B1E", "turkey": "h E30A17", "brazil": "h 009C3B",
    "sweden": "h 006AA7", "denmark": "h C60C30", "norway": "h BA0C2F", "finland": "h FFFFFF",
    "united_kingdom": "h 012169", "australia": "h 012169", "new_zealand": "h 012169",
    "arabic": "h 39404E", "world": "h 39404E", "tips": "h FFB199",
}
NORDIC = {"sweden": ("FECC00",), "denmark": ("FFFFFF",), "norway": ("FFFFFF", "00205B"), "finland": ("003580",)}


def star(draw, x, y, r, fill, points=5):
    draw.polygon([(x + (r if k % 2 == 0 else r * 0.42) * math.sin(math.pi * k / points),
                   y - (r if k % 2 == 0 else r * 0.42) * math.cos(math.pi * k / points)) for k in range(2 * points)], fill=fill)


def flag(name):
    """A small, simple flag: coats of arms are only hinted at."""
    w, h = 540, 360
    way, tints = FLAGS[name].split()[0], ["#" + c for c in FLAGS[name].split()[1:]]
    im = Image.new("RGBA", (w, h))
    draw = ImageDraw.Draw(im)
    for k, tint in enumerate(tints):
        a, b = k / float(len(tints)), (k + 1) / float(len(tints))
        draw.rectangle((w * a, 0, w * b, h) if way == "v" else (0, h * a, w, h * b), fill=tint)
    disc = lambda x, y, r, fill: draw.ellipse((x - r, y - r, x + r, y + r), fill=fill)

    def jack(w, h):
        for tint, wide in (("#FFFFFF", h // 5), ("#C8102E", h // 14)):
            part = Image.new("RGBA", (w, h))
            pen = ImageDraw.Draw(part)
            pen.line((0, 0, w, h), fill=tint, width=wide)
            pen.line((0, h, w, 0), fill=tint, width=wide)
            im.alpha_composite(part)
        for tint, wide in (("#FFFFFF", h // 3), ("#C8102E", h // 5)):
            draw.rectangle((w / 2 - wide / 2, 0, w / 2 + wide / 2, h), fill=tint)
            draw.rectangle((0, h / 2 - wide / 2, w, h / 2 + wide / 2), fill=tint)
    for tint, wide in zip(NORDIC.get(name, ()), (80, 40)):
        wide = wide if name != "finland" else 96
        draw.rectangle((190 - wide / 2, 0, 190 + wide / 2, h), fill="#" + tint)
        draw.rectangle((0, 180 - wide / 2, w, 180 + wide / 2), fill="#" + tint)
    if name == "united_kingdom":
        jack(w, h)
    elif name in ("australia", "new_zealand"):
        jack(w // 2, h // 2)
        tint = "#FFFFFF" if name == "australia" else "#C8102E"
        for x, y in ((410, 70), (410, 290), (350, 170), (475, 150)):
            star(draw, x, y, 34, tint)
        if name == "australia":
            star(draw, 135, 272, 52, tint, 7)
    elif name == "switzerland":
        draw.rectangle((160, 145, 380, 215), fill="#FFFFFF")
        draw.rectangle((235, 70, 305, 290), fill="#FFFFFF")
    elif name == "turkey":
        disc(200, 180, 96, "#FFFFFF")
        disc(224, 180, 77, "#E30A17")
        star(draw, 336, 180, 48, "#FFFFFF")
    elif name == "czech_republic":
        draw.polygon((0, 0, 270, 180, 0, 360), fill="#11457E")
    elif name == "greece":
        draw.rectangle((0, 0, 200, 200), fill="#0D5EAF")
        draw.rectangle((0, 80, 200, 120), fill="#FFFFFF")
        draw.rectangle((80, 0, 120, 200), fill="#FFFFFF")
    elif name == "usa":
        draw.rectangle((0, 0, 230, 194), fill="#3C3B6E")
        for k in range(9):
            star(draw, 40 + k % 3 * 75, 36 + k // 3 * 61, 22, "#FFFFFF")
    elif name == "brazil":
        draw.polygon((270, 36, 500, 180, 270, 324, 40, 180), fill="#FFDF00")
        disc(270, 180, 84, "#002776")
    elif name == "canada":
        star(draw, 270, 176, 96, "#D52B1E", 7)
        draw.rectangle((262, 230, 278, 300), fill="#D52B1E")
    elif name == "portugal":
        disc(216, 180, 66, "#FFCC00")
        disc(216, 180, 34, "#FF0000")
    elif name == "spain":
        draw.rounded_rectangle((120, 135, 190, 225), 20, fill="#AA151B")
    elif name == "argentina":
        disc(270, 180, 44, "#F6B40E")
    elif name == "india":
        draw.ellipse((222, 132, 318, 228), outline="#000080", width=12)
    elif name in ("slovakia", "slovenia", "serbia", "croatia"):
        x, y = {"slovakia": (180, 180), "slovenia": (150, 120), "serbia": (190, 170), "croatia": (270, 180)}[name]
        draw.rounded_rectangle((x - 58, y - 72, x + 58, y + 72), 30, fill="#FFFFFF")
        draw.rounded_rectangle((x - 48, y - 62, x + 48, y + 62), 24, fill="#005DA4" if name == "slovenia" else "#D7263D")
    elif name == "arabic":                  # a dish
        draw.pieslice((130, 60, 390, 320), 45, 225, fill=WHITE)
        draw.line((260, 190, 370, 80), fill=WHITE, width=20)
        disc(370, 80, 26, ACCENT)
    elif name == "world":
        for box in ((150, 60, 390, 300), (215, 60, 325, 300)):
            draw.ellipse(box, outline=WHITE, width=16)
        draw.line((150, 180, 390, 180), fill=WHITE, width=16)
    elif name == "tips":
        star(draw, 270, 188, 130, DARK)
    corner = Image.new("L", (w, h), 0)
    ImageDraw.Draw(corner).rounded_rectangle((0, 0, w - 1, h - 1), 60, fill=255)
    im.putalpha(corner)
    return im.resize((90, 60), Image.LANCZOS)


def switch(on):
    im = Image.new("RGBA", (66 * X, 36 * X), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle((0, 0, 66 * X - 1, 36 * X - 1), 18 * X, fill=(111, 220, 160, 255) if on else (98, 104, 117, 255))
    x = (34 if on else 4) * X
    draw.ellipse((x, 4 * X, x + 28 * X, 32 * X), fill=(DARK if on else (225, 228, 233)) + (255,))
    return im.resize((66, 36), Image.LANCZOS)


if __name__ == "__main__":
    save = lambda name, image: image.save("%s/%s.png" % (sys.argv[1], name), optimize=True)
    glass, full, idle = WHITE + (24,), WHITE + (255,), WHITE + (70,)
    save("scrim", scrim())
    save("band", band())
    for n in range(4):
        save("card%d" % n, card(n))
    save("card_on", shape(CARD[0], CARD[1], 30, WHITE + (30,), full, 5))
    save("details", shape(1740, 208, 26, (30, 33, 42, 236)))
    save("pointer", pointer())
    save("alert", alert())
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
    for name in FLAGS:
        save("flag_" + name, flag(name))
    save("switch_on", switch(True))
    save("switch_off", switch(False))
    plate = (10, 8, 92, 58)
    for name, w, h, dark in (("country", 420, 74, None), ("source", 640, 74, plate)):
        save(name, shape(w, h, 14, glass, plate=dark))
        save(name + "_on", shape(w, h, 14, full, plate=dark))
        save(name + "_idle", shape(w, h, 14, WHITE + (56,), full, 3, plate=dark))
    save("panel", shape(624, 830, 22, WHITE + (20,)))
    save("show", shape(580, 78, 12, WHITE + (20,), plate=(8, 11, 92, 56)))
    save("show_on", shape(580, 78, 12, full, plate=(8, 11, 92, 56)))
    save("hour", shape(1080, 68, 12, WHITE + (20,)))
    save("hour_on", shape(1080, 68, 12, full))
