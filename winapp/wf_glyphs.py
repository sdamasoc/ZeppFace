"""
wf_glyphs.py — pictograms drawn by ZeppFace (status, health, weather).

Each drawing fits a 100 × 100 square, drawn large and then reduced.
"""
from __future__ import annotations

import math
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter

ICONS = [("Battery", "battery"), ("Heart", "heart"), ("Steps", "steps"), ("Flame", "flame"), ("Pin", "pin"),
         ("Pulse", "pulse"), ("Person", "person"), ("Target", "target"), ("Drop", "drop"), ("Sun", "sun"),
         ("Wind", "wind"), ("Leaf", "leaf"), ("Mountain", "mountain"), ("Meter", "meter"),
         ("Thermometer", "thermometer"), ("Sunrise", "sunrise"), ("Sunset", "sunset"),
         ("Bluetooth", "bluetooth"), ("Alarm", "alarm"), ("Moon", "moon"), ("Lock", "lock")]
ICON_NAME = {k: n for n, k in ICONS}
S = 4


class _Pen:
    """Draws in black and white on a square of 100 units."""

    def __init__(self, px):
        self.k = px / 100
        self.im = Image.new("L", (px, px), 0)
        self.d = ImageDraw.Draw(self.im)

    def p(self, *pts):
        return [(x * self.k, y * self.k) for x, y in pts]

    def box(self, a, b, c, d):
        return (a * self.k, b * self.k, c * self.k - 1, d * self.k - 1)

    def w(self, v):
        return max(1, round(v * self.k))

    def line(self, *pts, w=9, v=255):
        pts = self.p(*pts)
        self.d.line(pts, fill=v, width=self.w(w), joint="curve")
        r = w * self.k / 2
        for x, y in (pts[0], pts[-1]):          # round ends
            self.d.ellipse((x - r, y - r, x + r, y + r), fill=v)

    def poly(self, *pts, v=255):
        self.d.polygon(self.p(*pts), fill=v)

    def disc(self, *b, v=255):
        self.d.ellipse(self.box(*b), fill=v)

    def ring(self, *b, w=9):
        self.d.ellipse(self.box(*b), outline=255, width=self.w(w))

    def arc(self, *b, a=0, e=360, w=9):
        self.d.arc(self.box(*b), a, e, fill=255, width=self.w(w))
        cx, cy, r = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, (b[2] - b[0]) / 2 - w / 2
        for t in (a, e):
            x, y = cx + r * math.cos(math.radians(t)), cy + r * math.sin(math.radians(t))
            self.disc(x - w / 2, y - w / 2, x + w / 2, y + w / 2)

    def rect(self, *b, r=8, v=255, w=0):
        if w:
            self.d.rounded_rectangle(self.box(*b), r * self.k, outline=v, width=self.w(w))
        else:
            self.d.rounded_rectangle(self.box(*b), r * self.k, fill=v)

    def blob(self, *pts, v=255):
        """Smooth outline through the points."""
        out, n = [], len(pts)
        for i in range(n):
            a, b, c, d = (pts[(i + j) % n] for j in (-1, 0, 1, 2))
            for t in (x / 10 for x in range(10)):
                out.append(tuple(.5 * (2 * b[q] + (c[q] - a[q]) * t + (2 * a[q] - 5 * b[q] + 4 * c[q] - d[q]) * t * t
                                       + (3 * b[q] - a[q] - 3 * c[q] + d[q]) * t ** 3) for q in (0, 1)))
        self.poly(*out, v=v)

    def heart(self, cx=50, cy=47, k=2.7):
        pts = []
        for i in range(60):
            t = i * math.tau / 60
            pts.append((cx + k * 16 * math.sin(t) ** 3, cy - k * (
                13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))))
        self.poly(*pts)

    def rays(self, cx, cy, r1, r2, n=8, w=8, a0=0.0, span=360.0):
        for i in range(n):
            t = math.radians(a0 + i * span / (n if span == 360 else n - 1))
            self.line((cx + r1 * math.cos(t), cy + r1 * math.sin(t)),
                      (cx + r2 * math.cos(t), cy + r2 * math.sin(t)), w=w)


def _draw(p, name):
    if name == "battery":
        p.rect(4, 26, 86, 74, r=10, w=8)
        p.rect(88, 40, 97, 60, r=4)
        p.rect(17, 39, 58, 61, r=3)
    elif name == "heart":
        p.heart()
    elif name == "steps":
        p.disc(12, 6, 43, 52)
        p.disc(17, 58, 41, 80)
        p.disc(57, 20, 88, 66)
        p.disc(59, 72, 83, 94)
    elif name == "flame":
        p.blob((52, 3), (62, 26), (80, 46), (82, 70), (66, 92), (50, 97), (32, 92), (18, 72), (22, 48), (34, 36),
               (40, 46), (48, 26))
        p.blob((52, 54), (62, 70), (60, 84), (50, 89), (40, 84), (38, 70), v=0)
    elif name == "pin":
        p.disc(18, 4, 82, 68)
        p.poly((23, 51), (50, 97), (77, 51))
        p.disc(37, 23, 63, 49, v=0)
    elif name == "pulse":
        p.line((5, 54), (27, 54), (40, 18), (58, 84), (71, 54), (95, 54), w=10)
    elif name == "person":
        p.disc(36, 3, 64, 31)
        p.rect(31, 35, 69, 68, r=12)
        p.rect(35, 56, 48, 97, r=6)
        p.rect(52, 56, 65, 97, r=6)
    elif name == "target":
        p.ring(5, 5, 95, 95)
        p.ring(25, 25, 75, 75, w=8)
        p.disc(41, 41, 59, 59)
    elif name == "drop":
        p.disc(20, 34, 80, 94)
        p.poly((50, 4), (23, 52), (77, 52))
    elif name == "sun":
        p.disc(29, 29, 71, 71)
        p.rays(50, 50, 34, 44)
    elif name == "wind":
        p.line((6, 36), (56, 36), w=9)
        p.arc(41, 8, 73, 40.5, a=-150, e=90)
        p.line((6, 56), (76, 56), w=9)
        p.arc(62, 51.5, 94, 84, a=-90, e=130)
        p.line((6, 76), (44, 76), w=9)
    elif name == "leaf":
        p.blob((90, 8), (88, 50), (62, 78), (32, 76), (20, 56), (32, 30), (60, 16))
        p.line((10, 94), (34, 66), (62, 38), w=7, v=0)
        p.line((8, 95), (26, 75), w=8)
    elif name == "mountain":
        p.poly((2, 86), (38, 18), (60, 58), (70, 42), (98, 86))
        p.poly((38, 18), (27, 39), (35, 44), (41, 38), (49, 44), (51, 41), v=0)
    elif name == "meter":
        p.arc(5, 8, 95, 98, a=140, e=400)
        p.line((50, 54), (72, 32), w=9)
        p.disc(41, 45, 59, 63)
    elif name == "thermometer":
        p.rect(37, 4, 63, 70, r=13)
        p.disc(28, 54, 72, 98)
        p.rect(45, 12, 55, 60, r=5, v=0)
        p.line((50, 40), (50, 72), w=8)
    elif name in ("sunrise", "sunset"):
        p.disc(27, 41, 73, 87)
        p.rect(0, 66, 100, 100, r=0, v=0)
        p.rays(50, 64, 31, 40, n=5, w=7, a0=180, span=180)
        p.line((6, 74), (94, 74), w=8)
        p.line((26, 91), (74, 91), w=8)
        up = name == "sunrise"
        p.line((38, 14 if up else 4), (50, 4 if up else 14), (62, 14 if up else 4), w=7)
    elif name == "bluetooth":
        p.line((27, 29), (71, 68), (50, 92), (50, 8), (71, 32), (27, 71), w=8)
    elif name == "alarm":
        p.ring(14, 18, 86, 90)
        p.line((50, 34), (50, 56), (65, 64), w=8)
        p.line((7, 25), (25, 8), w=9)
        p.line((93, 25), (75, 8), w=9)
    elif name == "moon":
        p.disc(10, 10, 90, 90)
        p.disc(36, -6, 112, 70, v=0)
    elif name == "lock":
        p.rect(28, 4, 72, 70, r=22, w=10)
        p.rect(14, 42, 86, 95, r=9)
        p.disc(42, 58, 58, 74, v=0)
        p.line((50, 68), (50, 80), w=6, v=0)


@lru_cache(maxsize=256)
def _mask(name, size):
    p = _Pen(size * S)
    _draw(p, name)
    return p.im.resize((size, size), Image.LANCZOS)


def icon(name: str, size: int, color) -> Image.Image:
    im = Image.new("RGBA", (size, size), (*color, 0))
    im.putalpha(_mask(name if name in ICON_NAME else "target", size))
    return im


# -------------------------------------------------------------------- weather
# Order shared by the official faces: (star, cloud, content, amount)
WEATHER = [("sun", 1, "", 0), ("sun", 1, "rain", 2), ("sun", 1, "snow", 2), ("sun", 0, "", 0), ("", 1, "", 0),
           ("", 1, "rain", 1), ("", 1, "snow", 1), ("", 1, "rain", 2), ("", 1, "snow", 2), ("", 1, "snow", 3),
           ("", 1, "rain", 3), ("", 0, "sand", 2), ("", 1, "mix", 3), ("", 0, "fog", 0), ("", 0, "haze", 0),
           ("", 1, "storm", 2), ("", 1, "snow", 4), ("", 0, "sand", 1), ("", 1, "rain", 5), ("", 1, "hail", 3),
           ("", 1, "storm hail", 2), ("", 1, "rain", 4), ("", 0, "sand", 2), ("", 0, "sand", 3), ("", 1, "rain", 4),
           ("", 0, "unknown", 0), ("moon", 1, "", 0), ("moon", 1, "rain", 2), ("moon", 0, "", 0)]
COLORS = {"sun": (255, 200, 61), "moon": (246, 228, 165), "cloud": (230, 236, 245), "rain": (96, 178, 255),
          "snow": (255, 255, 255), "bolt": (255, 210, 63), "sand": (222, 174, 98), "fog": (196, 204, 216)}


@lru_cache(maxsize=256)
def weather_icon(code: int, size: int, color=None) -> Image.Image:
    """Weather icon; `color` draws it in a single color."""
    star, cloud, what, count = WEATHER[code]
    px = size * S
    out = Image.new("RGBA", (px, px), (0, 0, 0, 0))

    def layer(fn, name, clear=0):
        p = _Pen(px)
        fn(p)
        if clear:                               # empty outline between the cloud and the star
            hole = p.im.resize((100, 100)).filter(ImageFilter.MaxFilter(clear * 2 + 1)).resize((px, px))
            out.paste((0, 0, 0, 0), (0, 0), hole)
        out.paste((*(color or COLORS[name]), 255), (0, 0), p.im)

    if star == "sun":
        if cloud:
            layer(lambda p: (p.disc(48, 8, 86, 46), p.rays(67, 28, 23, 27, w=4)), "sun")
        else:
            layer(lambda p: (p.disc(27, 27, 73, 73), p.rays(50, 50, 32, 44)), "sun")
    elif star == "moon":
        def moon(p, a=(44, 2, 92, 50) if cloud else (12, 12, 88, 88)):
            w = a[2] - a[0]
            p.disc(*a)
            p.disc(a[0] + w * .32, a[1] - w * .18, a[2] + w * .3, a[3] - w * .24, v=0)
        layer(moon, "moon")
    dy = 0 if what else 12

    def shape(p):
        p.disc(6, 32 + dy, 38, 64 + dy)
        p.disc(24, 14 + dy, 70, 60 + dy)
        p.disc(58, 28 + dy, 94, 64 + dy)
        p.rect(20, 40 + dy, 78, 64 + dy, r=6)
    if cloud:
        layer(shape, "cloud", 5)
    xs = {1: [50], 2: [36, 64], 3: [26, 50, 74], 4: [20, 40, 60, 80], 5: [16, 33, 50, 67, 84]}.get(count, [])
    if what == "rain":
        layer(lambda p: [p.line((x + 4, 73), (x - 4, 93), w=6) for x in xs], "rain")
    elif what in ("snow", "hail", "mix"):
        for i, x in enumerate(xs):
            if what == "mix" and i % 2:
                layer(lambda p, x=x: p.line((x + 4, 73), (x - 4, 93), w=6), "rain")
            elif what == "hail":
                layer(lambda p, x=x, y=(77, 87)[i % 2]: p.disc(x - 6, y - 6, x + 6, y + 6), "snow")
            else:
                layer(lambda p, x=x: [p.line((x - 8 * math.cos(t), 83 - 8 * math.sin(t)),
                                             (x + 8 * math.cos(t), 83 + 8 * math.sin(t)), w=3.5)
                                      for t in (math.pi / 6, math.pi / 2, 5 * math.pi / 6)], "snow")
    elif what.startswith("storm"):
        layer(lambda p: p.poly((54, 54), (36, 80), (48, 80), (42, 99), (66, 73), (53, 73), (62, 54)), "bolt", 4)
        if "hail" in what:
            layer(lambda p: [p.disc(x - 6, 74, x + 6, 86) for x in (22, 80)], "snow")
        else:
            layer(lambda p: [p.line((x + 4, 73), (x - 4, 93), w=6) for x in (22, 82)], "rain")
    elif what == "sand":
        def sand(p):
            _draw(p, "wind")
            for i in range(count * 3):
                x, y = 14 + (i * 31) % 74, (20, 90, 94, 14, 88, 24, 92, 12, 90)[i]
                p.disc(x - 4, y - 4, x + 4, y + 4)
        layer(sand, "sand")
    elif what in ("fog", "haze"):
        if what == "haze":
            layer(lambda p: (p.disc(30, 10, 70, 50), p.rect(0, 40, 100, 100, r=0, v=0)), "sun")
        ys = (24, 41, 58, 75) if what == "fog" else (50, 66, 82)
        layer(lambda p: [p.line((14 + 8 * (i % 2), y), (78 + 8 * (i % 2), y), w=8) for i, y in enumerate(ys)], "fog")
    elif what == "unknown":
        layer(lambda p: (p.ring(8, 8, 92, 92, w=8), p.arc(36, 25, 64, 53, a=180, e=390, w=8),
                         p.line((60, 47), (50, 57), (50, 63), w=8), p.disc(45, 71, 55, 81)), "fog")
    return out.resize((size, size), Image.LANCZOS)
