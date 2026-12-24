# -*- coding: utf-8 -*-
"""Draw the home screen pictures ("Aurora" look): aurora_art.py <folder>.

A glowing sphere, glass buttons lit by their own colour and thin neon rings. Our own drawings: no channel logo is shipped.
"""
import math
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

X = 4                                   # supersampling
BG = (10, 10, 18)
HERO = (1240, 620)
TILE = (328, 290)
RING, STEPS = 196, 30                   # size of the ring, number of positions
LOGO = (110, 66)
TILES = ("#8B5CFF", "#2E9BFF", "#FF3D9A", "#FF8A1C", "#14D8C4")   # one colour per button
HALO = ((64, 52, 190), (190, 44, 120))   # light behind the sphere, left and right
CORE, GLASS, RIM = (22, 14, 48), (27, 24, 42), (205, 190, 255)
NEON = ((0.0, (56, 226, 255)), (0.45, (139, 92, 255)), (0.8, (255, 92, 184)), (1.0, (255, 160, 110)))


def rgb(value):
    return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))


def blend(stops, t):
    for (a, low), (b, high) in zip(stops, stops[1:]):
        if t <= b:
            f = (t - a) / (b - a)
            return tuple(int(low[i] + (high[i] - low[i]) * f) for i in range(3))
    return stops[-1][1]


def dithered(pixels):
    """Float picture to 8 bit without visible steps in the dark parts."""
    noise = np.random.RandomState(7).rand(pixels.shape[0], pixels.shape[1], 1) - 0.5
    return Image.fromarray(np.clip(pixels + noise + 0.5, 0, 255).astype("uint8"), "RGB")


def smooth(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def hero():
    """A sphere of light on the right, fading exactly into the page colour."""
    w, h = HERO
    y, x = np.mgrid[0:h, 0:w].astype("float32")
    page = np.array(BG, "float32")
    out = np.tile(page, (h, w, 1))
    cx, cy, r = 850.0, 285.0, 205.0
    far = np.hypot((x - cx) / 1.25, y - cy)
    halo = np.exp(-(far / 260.0) ** 2)[..., None]
    side = smooth((x - cx + 420) / 840.0)[..., None]
    tint = np.array(HALO[0], "float32") * (1 - side) + np.array(HALO[1], "float32") * side
    out += (tint - page) * halo * 0.62
    dx, dy = (x - cx) / r, (y - cy) / r
    d = np.hypot(dx, dy)
    z = np.sqrt(np.clip(1 - d * d, 0, 1))
    body = np.tile(np.array(CORE, "float32"), (h, w, 1))
    # ribbons of light turning inside the sphere
    for color, turn, wave, place, wide, power in (
            (NEON[0][1], -0.5, 2.6, 0.42, 0.20, 1.0), (NEON[1][1], 0.2, 2.1, 0.05, 0.34, 1.0),
            (NEON[2][1], 0.9, 2.4, -0.30, 0.24, 1.0), (NEON[3][1], 1.3, 2.0, -0.62, 0.16, 0.9)):
        u = dx * math.cos(turn) + dy * math.sin(turn)
        v = -dx * math.sin(turn) + dy * math.cos(turn)
        band = np.exp(-((v - place - 0.22 * np.sin(wave * u + turn * 3)) / wide) ** 2)
        body += np.array(color, "float32") * (band * power * (0.35 + 0.65 * z))[..., None] * 0.8
    rim = np.exp(-((d - 0.985) / 0.035) ** 2) * (0.35 + 0.65 * smooth((-dy - dx * 0.4 + 1) / 2))
    shine = np.exp(-(((dx + 0.38) / 0.30) ** 2 + ((dy + 0.50) / 0.17) ** 2)) * 0.42
    body = 255 * (1 - np.exp(-body / 190.0))
    # a calm dark centre: the numbers are written there
    calm = np.exp(-((np.abs(dx) / 0.86) ** 4 + (np.abs(dy) / 0.76) ** 4))[..., None] * 0.90
    body = body * (1 - calm) + np.array(CORE, "float32") * calm
    body += np.array(RIM, "float32") * (rim * 0.55 + shine)[..., None]
    inside = smooth((1 - d) * r / 2.0 + 0.5)[..., None]
    out = out * (1 - inside) + body * inside
    edge = smooth(x / 380.0) * smooth((h - 1 - y) / 150.0)
    return dithered(page + (out - page) * edge[..., None])


def rounded(w, h, r, hole=0):
    shape = Image.new("L", (w * X, h * X), 0)
    draw = ImageDraw.Draw(shape)
    draw.rounded_rectangle((0, 0, w * X - 1, h * X - 1), r * X, fill=255)
    if hole:
        draw.rounded_rectangle((hole * X, hole * X, (w - hole) * X - 1, (h - hole) * X - 1), (r - hole) * X, fill=0)
    return shape.resize((w, h), Image.LANCZOS)


def tinted(alpha, color=(255, 255, 255)):
    out = Image.new("RGBA", alpha.size, color + (0,))
    out.putalpha(alpha)
    return out


def icon(number):
    """White drawing of a button; none for the one that shows a number."""
    s = 336
    sheet = Image.new("L", (s, s), 0)
    draw = ImageDraw.Draw(sheet)
    if number == 0:                     # a turning arrow
        c, r, wide = s / 2.0, 118, 38
        draw.arc((c - r - wide / 2, c - r - wide / 2, c + r + wide / 2, c + r + wide / 2), 0, 285, fill=255, width=wide)
        t = math.radians(285)
        px, py, tx, ty = c + r * math.cos(t), c + r * math.sin(t), -math.sin(t), math.cos(t)
        draw.polygon([(px + tx * 78, py + ty * 78), (px + ty * 58, py - tx * 58), (px - ty * 58, py + tx * 58)], fill=255)
    elif number == 1:                   # a list
        for k in range(3):
            y = 66 + k * 84
            draw.ellipse((26, y, 70, y + 44), fill=255)
            draw.rounded_rectangle((104, y + 4, 310, y + 40), 18, fill=255)
    elif number == 3:                   # waves of a transmitter
        draw.ellipse((138, 228, 198, 288), fill=255)
        for r in (110, 190):
            draw.arc((168 - r, 258 - r, 168 + r, 258 + r), 222, 318, fill=255, width=36)
    elif number == 4:                   # sliders
        for k, x in enumerate((222, 112, 190)):
            y = 84 + k * 84
            draw.rounded_rectangle((26, y - 9, 310, y + 9), 9, fill=255)
            draw.ellipse((x - 32, y - 32, x + 32, y + 32), fill=255)
    return tinted(sheet.resize((84, 84), Image.LANCZOS))


def tile(number):
    """Dark glass button, lit from below by its own colour."""
    w, h = TILE
    y, x = np.mgrid[0:h, 0:w].astype("float32")
    color, glass = np.array(rgb(TILES[number]), "float32"), np.array(GLASS, "float32")
    low = np.exp(-(((x - w / 2.0) / 270.0) ** 2 + ((y - h - 10) / 160.0) ** 2))[..., None]
    pix = glass + (color - glass) * low * 0.62
    pix += (np.clip(1 - y / 70.0, 0, 1) * 14)[..., None]
    border = np.asarray(rounded(w, h, 32, 2), "float32")[..., None] / 255.0
    pix = pix + (255 - pix) * border * (0.30 - 0.20 * y / h)[..., None]
    out = dithered(pix).convert("RGBA")
    out.alpha_composite(icon(number), (26, 32))
    out.putalpha(rounded(w, h, 32))
    return out


def ring(step):
    """Thin neon ring that starts at the top; ``step`` of ``STEPS`` lit."""
    size, c, r, wide = RING * X, RING * X / 2.0, (RING / 2.0 - 16) * X, 9 * X
    track = Image.new("RGBA", (size, size), (255, 255, 255, 0))
    ImageDraw.Draw(track).ellipse((c - r - wide / 2.0, c - r - wide / 2.0, c + r + wide / 2.0, c + r + wide / 2.0),
                                  outline=(255, 255, 255, 30), width=wide)
    light = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(light)
    total = 360.0 * step / STEPS

    def dot(angle, radius, color):
        a = math.radians(angle - 90)
        px, py = c + r * math.cos(a), c + r * math.sin(a)
        draw.ellipse((px - radius, py - radius, px + radius, py + radius), fill=color)

    for k in range(int(total * 2) + 1 if step else 0):
        dot(k / 2.0, wide / 2.0, blend(NEON, k / 720.0) + (255,))
    glow = light.filter(ImageFilter.GaussianBlur(6 * X))
    glow.putalpha(glow.getchannel("A").point(lambda v: min(255, int(v * 1.1))))
    if step:
        dot(total, wide * 0.36, (255, 255, 255, 255))
    out = Image.alpha_composite(Image.alpha_composite(track, glow), light)
    return out.resize((RING, RING), Image.LANCZOS)


def reel():
    """Drawing for a receiver without a logo, and for elCinema: a film reel."""
    w, h = LOGO[0] * X, LOGO[1] * X
    sheet = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(sheet)
    c, m, r = w / 2.0, h / 2.0, h / 2.0
    draw.ellipse((c - r, m - r, c + r, m + r), fill=240)
    for k in range(5):
        a = math.radians(-90 + 72 * k)
        px, py, q = c + r * 0.58 * math.cos(a), m + r * 0.58 * math.sin(a), r * 0.25
        draw.ellipse((px - q, py - q, px + q, py + q), fill=0)
    draw.ellipse((c - r * .11, m - r * .11, c + r * .11, m + r * .11), fill=0)
    return tinted(sheet.resize(LOGO, Image.LANCZOS))


def pill(w, h, alpha, color=(255, 255, 255)):
    return tinted(rounded(w, h, h // 2).point(lambda v: v * alpha // 255), color)


if __name__ == "__main__":
    save = lambda image, name: image.save("%s/%s.png" % (sys.argv[1], name), optimize=True)
    save(hero(), "hero")
    for i in range(len(TILES)):
        save(tile(i), "tile%d" % (i + 1))
    for i in range(STEPS + 1):
        save(ring(i), "dial%d" % i)
    save(reel(), "reel")
    save(tinted(rounded(TILE[0] + 16, TILE[1] + 16, 40, 5)), "tile_focus")
    save(pill(78, 34, 255, (16, 13, 28)), "percent")
