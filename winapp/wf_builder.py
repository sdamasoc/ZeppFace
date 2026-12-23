"""
wf_builder.py — builds UIHH v2 watch faces for the Amazfit GTR 2e.

Uses the structure validated with main.exe (AmazFit Watchface Editor):
88-byte header, TLV parameters 3/4/5/10, aligned BGRA resources.
Does not depend on the Windows editor: Pillow only.
"""
from __future__ import annotations

import binascii
import hashlib
import json
import math
import os
import struct
import zlib
from dataclasses import dataclass, field
from functools import lru_cache
from typing import List, Tuple

from PIL import Image, ImageDraw, ImageFont, ImageOps

SIZE = 454
PREVIEW_SIZE = 306

HOUR_W, HOUR_H, HOUR_PX, HOUR_PY = 27, 166, 13, 148
MIN_W, MIN_H, MIN_PX, MIN_PY = 27, 230, 13, 212
SEC_W, SEC_H, SEC_PX, SEC_PY = 7, 217, 3, 204

# type -> (label, category, numeric type, sample value)
WIDGET_TYPES = {
    "Day":       ("Date (day)", "date", 2, "20"),
    "Month":     ("Date (month)", "date", 1, "12"),
    "Year":      ("Date (year)", "date", 0, "26"),
    "HeartRate": ("Heart rate", "activity", 4, "72"),
    "Steps":     ("Steps", "activity", 2, "8452"),
    "Battery":   ("Battery", "activity", 1, "86"),
    "Calories":  ("Calories", "activity", 3, "420"),
    "Distance":  ("Distance", "activity", 6, "5.2"),
    "PAI":       ("PAI", "activity", 5, "35"),
    "StandUp":   ("Standing hours", "activity", 7, "9"),
    "Stress":    ("Stress", "activity", 16, "38"),
}

HAND_STYLES = ["Classic", "Thin", "Baton", "Capsule"]
FONT_DESIGNS = ["System", "Rounded", "Mono", "Serif"]
FONT_WEIGHTS = ["Light", "Regular", "Bold", "Black"]
ALIGNMENTS = ["Left", "Center", "Right"]

PRESETS = [
    ("Night",      (0x07, 0x0B, 0x1E), (0x1E, 0x2A, 0x5A)),
    ("Dusk", (0x1B, 0x10, 0x35), (0xC0, 0x5A, 0x3E)),
    ("Ocean",      (0x02, 0x1B, 0x29), (0x0E, 0x7C, 0x86)),
    ("Forest",     (0x07, 0x16, 0x0E), (0x2C, 0x6E, 0x49)),
    ("Steel",      (0x10, 0x12, 0x16), (0x46, 0x56, 0x6E)),
    ("Rose",       (0x24, 0x08, 0x1B), (0x8E, 0x2F, 0x63)),
    ("Black",      (0x00, 0x00, 0x00), (0x18, 0x18, 0x18)),
]


@dataclass
class Widget:
    type: str = "Day"
    enabled: bool = False
    x: int = 40
    y: int = 300
    size: int = 30
    spacing: int = 1
    align: int = 0
    padding: bool = False

    @property
    def label(self) -> str:
        return WIDGET_TYPES.get(self.type, (self.type,))[0]

    @property
    def sample(self) -> str:
        s = WIDGET_TYPES.get(self.type, ("", "", 0, "0"))[3]
        if self.padding and len(s) == 1:
            s = "0" + s
        return s


@dataclass
class Design:
    device_id: int = 64
    hand_style: int = 0
    font_design: int = 1
    font_weight: int = 2
    show_seconds: bool = True
    hand_color: Tuple[int, int, int] = (255, 255, 255)
    digit_color: Tuple[int, int, int] = (255, 255, 255)
    bg_dim: float = 0.0
    bg_source: str = "preset"          # "preset" or "photo"
    preset: int = 0
    language: str = "English"          # of the days and months
    photo_path: str = ""
    widgets: List[Widget] = field(default_factory=list)

    def widget(self, wtype: str) -> Widget | None:
        for w in self.widgets:
            if w.type == wtype:
                return w
        return None

    @classmethod
    def from_dict(cls, d: dict) -> "Design":
        design = cls()
        for k, v in d.items():
            if k == "widgets":
                design.widgets = [Widget(**w) for w in v]
            elif k in design.__dataclass_fields__:
                setattr(design, k, v)
        design.hand_color = tuple(design.hand_color)
        design.digit_color = tuple(design.digit_color)
        if not design.widgets:
            design.widgets = default_design().widgets
        return design


def default_design() -> Design:
    d = Design()
    d.widgets = [
        Widget("Day", True, 338, 158, 46, 1, 0, True),
        Widget("HeartRate", True, 296, 336, 30, 1, 0, False),
        Widget("Steps", True, 36, 336, 30, 1, 0, False),
        Widget("Battery", True, 36, 60, 28, 1, 0, False),
        Widget("Calories", False, 296, 60, 28, 1, 0, False),
    ]
    return d


# --------------------------------------------------------------------------- TLV
def _varint(v: int) -> bytes:
    v &= (1 << 64) - 1
    out = bytearray()
    while v >= 0x80:
        out.append((v & 0x7F) | 0x80)
        v >>= 7
    out.append(v)
    return bytes(out)


def I(fid: int, v: int) -> bytes:
    return bytes([(fid << 3) & 0xFF]) + _varint(int(v))


def F(fid: int, v: float) -> bytes:
    return bytes([((fid << 3) | 5) & 0xFF]) + struct.pack("<f", float(v))


def C(fid: int, *kids: bytes) -> bytes:
    body = b"".join(kids)
    return bytes([((fid << 3) | 2) & 0xFF]) + _varint(len(body)) + body


# --------------------------------------------------------------------- Resources
def _resource(im: Image.Image) -> bytes:
    im = im.convert("RGBA")
    return (b"BM\xff\xff" + struct.pack("<IIIII", im.width, im.height, 32, 24, 1)
            + im.tobytes("raw", "BGRA"))


def pack_uiHH(images: List[Image.Image], params: List[Tuple[int, bytes]],
              name: str = "zeppface", device_id: int = 64) -> bytes:
    streams = []
    entries = []
    off = 0
    maxlen = 0
    for pid, b in params:
        maxlen = max(maxlen, len(b))
        entries.append(C(pid, I(1, off), I(2, len(b))))
        off += len(b)
        streams.append(b)
    params_blob = b"".join(streams)
    offs = C(1, I(1, off), I(2, len(images) + 1)) + b"".join(entries)

    h = bytearray(b"\xff" * 88)
    h[0:4] = b"UIHH"
    h[4] = 2
    h[5] = 0
    h[11] = 1
    h[14] = 0
    h[15] = 0
    h[17] = 0
    h[20] = 0
    h[21] = 0
    h[25] = 0
    hh = hashlib.shake_128(name.encode("utf-8")).digest(7)
    h[12:14] = hh[0:2]
    h[16] = device_id & 0xFF
    h[18:20] = hh[2:4]
    h[22:25] = hh[4:7]
    h[32:36] = struct.pack("<I", 0)
    h[75] = 1
    h[76:80] = struct.pack("<I", maxlen)
    h[80:84] = struct.pack("<I", len(offs))
    h[84:88] = struct.pack("<I", 0x30)

    head = bytes(h) + offs + params_blob
    encoded = [_resource(im) for im in images]
    table_pos = len(head)
    resources_offset = table_pos + 4 * len(images)
    num_pad = 4 - (resources_offset % 4)
    cur = num_pad
    table = bytearray()
    for e in encoded:
        table += struct.pack("<I", cur)
        cur += len(e)
    out = bytearray(head) + table + b"\xff" * num_pad + b"".join(encoded)
    out[32:36] = struct.pack("<I", len(out) - 40)
    return bytes(out)


def crc16_ccitt(data: bytes) -> int:
    return binascii.crc_hqx(data, 0xFFFF)


# ------------------------------------------------------------------------ Fonts
def _fonts_dir() -> str:
    return os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")


FONT_FILES = {
    0: {0: "arial.ttf", 1: "arial.ttf", 2: "arialbd.ttf", 3: "ariblk.ttf"},
    1: {0: "segoeuil.ttf", 1: "segoeui.ttf", 2: "segoeuib.ttf", 3: "seguibl.ttf"},
    2: {0: "consola.ttf", 1: "consola.ttf", 2: "consolab.ttf", 3: "consolab.ttf"},
    3: {0: "georgia.ttf", 1: "georgia.ttf", 2: "georgiab.ttf", 3: "georgiab.ttf"},
}


def font_path(design: Design, weight: int | None = None) -> str:
    w = design.font_weight if weight is None else weight
    w = max(0, min(3, int(w)))
    name = FONT_FILES.get(int(design.font_design), FONT_FILES[0]).get(w, "arial.ttf")
    p = os.path.join(_fonts_dir(), name)
    if os.path.exists(p):
        return p
    for alt in ("arial.ttf", "segoeui.ttf", "consola.ttf", "georgia.ttf"):
        p = os.path.join(_fonts_dir(), alt)
        if os.path.exists(p):
            return p
    return ""


@lru_cache(maxsize=96)
def load_font(path: str, size: int):
    if path:
        try:
            return ImageFont.truetype(path, max(4, int(size)))
        except OSError:
            pass
    try:
        return ImageFont.load_default(size=max(4, int(size)))
    except TypeError:
        return ImageFont.load_default()


def digit_metrics(design: Design, widget: Widget):
    font = load_font(font_path(design), max(8, int(widget.size)))
    cw = max(1, int(math.ceil(max(font.getlength(str(d)) for d in range(10)))))
    asc, desc = font.getmetrics()
    ch = max(8, asc + desc)
    return cw, ch, font


def _supersample(w: int, h: int, fn, scale: int = 4) -> Image.Image:
    im = Image.new("RGBA", (w * scale, h * scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    fn(d, scale)
    return im.resize((w, h), Image.LANCZOS)


def digit_image(ch: str, design: Design, widget: Widget, cw: int, cell_h: int) -> Image.Image:
    color = tuple(design.digit_color) + (255,)
    path = font_path(design)
    size = max(8, int(widget.size))
    font4 = load_font(path, size * 4)

    def draw(d: ImageDraw.ImageDraw, s: int):
        w = font4.getlength(ch)
        d.text(((cw * s - w) / 2.0, 0), ch, font=font4, fill=color, anchor="la")

    return _supersample(cw, cell_h, draw)


# ------------------------------------------------------------------------ Hands
def _scale(points, s):
    return [(x * s, y * s) for x, y in points]


def render_hand(style: int, color, w: int, h: int, pivot_y: int, second: bool = False) -> Image.Image:
    c = tuple(color) + (255,)
    cx = w / 2.0

    if second:
        def draw(d, s):
            d.line([(cx * s, 4 * s), (cx * s, pivot_y * s)], fill=c, width=max(1, int(round(2.2 * s))))
            d.line([(cx * s, pivot_y * s), (cx * s, (pivot_y + 11) * s)], fill=c, width=max(1, int(round(3.6 * s))))
            r = 2.2
            d.ellipse([(cx - r) * s, (pivot_y + 3 - r) * s, (cx + r) * s, (pivot_y + 3 + r) * s], fill=c)
        return _supersample(w, h, draw)

    if style == 1:  # Thin
        def draw(d, s):
            d.line([(cx * s, 4 * s), (cx * s, (pivot_y + 1) * s)], fill=c,
                   width=max(2, int(round(max(4.0, w * 0.19) * s))))
            r = 3.6
            d.ellipse([(cx - r) * s, (pivot_y + 4) * s, (cx + r) * s, (pivot_y + 4 + 2 * r) * s], fill=c)
            r = 2.4
            d.ellipse([(cx - r) * s, (2.5) * s, (cx + r) * s, (2.5 + 2 * r) * s], fill=c)
        return _supersample(w, h, draw)

    if style == 2:  # Baton
        bw = w * 0.46
        tw = w * 0.30

        def draw(d, s):
            d.rounded_rectangle([(cx - bw / 2) * s, 2 * s, (cx + bw / 2) * s, (pivot_y + 2) * s],
                                radius=bw * 0.3 * s, fill=c)
            d.rounded_rectangle([(cx - tw / 2) * s, (pivot_y - 2) * s, (cx + tw / 2) * s, h * s],
                                radius=tw * 0.35 * s, fill=c)
            d.line([((cx - bw * 0.22) * s, 10 * s), ((cx - bw * 0.22) * s, (pivot_y - 4) * s)],
                   fill=(255, 255, 255, 60), width=max(1, int(s)))
        return _supersample(w, h, draw)

    if style == 3:  # Capsule
        bw = w * 0.56

        def draw(d, s):
            d.rounded_rectangle([(cx - bw / 2) * s, 4 * s, (cx + bw / 2) * s, (pivot_y + 6) * s],
                                radius=bw / 2 * s, fill=c)
            r = 4.4
            d.ellipse([(cx - r) * s, (pivot_y + 1) * s, (cx + r) * s, (pivot_y + 1 + 2 * r) * s], fill=c)
            d.line([((cx - bw * 0.16) * s, 16 * s), ((cx - bw * 0.16) * s, (pivot_y - 10) * s)],
                   fill=(255, 255, 255, 70), width=max(1, int(1.4 * s)))
        return _supersample(w, h, draw)

    # Classic (leaf)
    tip = 3.0

    def draw(d, s):
        pts = [
            (cx, tip),
            (cx + w * 0.10, tip + (pivot_y - tip) * 0.26),
            (cx + w * 0.31, pivot_y - pivot_y * 0.36),
            (cx + w * 0.30, pivot_y - pivot_y * 0.14),
            (cx + w * 0.115, pivot_y + 8),
            (cx + w * 0.18, pivot_y + 14),
            (cx, pivot_y + 18),
            (cx - w * 0.18, pivot_y + 14),
            (cx - w * 0.115, pivot_y + 8),
            (cx - w * 0.30, pivot_y - pivot_y * 0.14),
            (cx - w * 0.31, pivot_y - pivot_y * 0.36),
            (cx - w * 0.10, tip + (pivot_y - tip) * 0.26),
        ]
        d.polygon(_scale(pts, s), fill=c)
        d.line([(cx * s, (tip + 14) * s), (cx * s, (pivot_y + 10) * s)],
               fill=(255, 255, 255, 80), width=max(1, int(1.2 * s)))
    return _supersample(w, h, draw)


def render_cover(color) -> Image.Image:
    c = tuple(color) + (255,)

    def draw(d, s):
        d.ellipse([0.5 * s, 0.5 * s, 18.5 * s, 18.5 * s], fill=c)
        d.ellipse([6.5 * s, 6.5 * s, 12.5 * s, 12.5 * s], fill=(20, 20, 20, 255))
        d.ellipse([1.2 * s, 1.2 * s, 17.8 * s, 17.8 * s], outline=(255, 255, 255, 90), width=max(1, int(0.8 * s)))
    return _supersample(19, 19, draw)


# --------------------------------------------------------------------------- Background
_VIGNETTE = None


def _vignette_mask() -> Image.Image:
    global _VIGNETTE
    if _VIGNETTE is None:
        px = bytearray(SIZE * SIZE)
        for y in range(SIZE):
            for x in range(SIZE):
                dist = math.hypot(x - 227, y - 227) / 330.0
                a = max(0.0, min(0.55, (dist - 0.25) * 0.85))
                px[y * SIZE + x] = int(a * 255)
        _VIGNETTE = Image.frombytes("L", (SIZE, SIZE), bytes(px))
    return _VIGNETTE


def _gradient(c1, c2) -> Image.Image:
    data = bytearray()
    for y in range(SIZE):
        t = y / (SIZE - 1)
        r = int(c1[0] + (c2[0] - c1[0]) * t)
        g = int(c1[1] + (c2[1] - c1[1]) * t)
        b = int(c1[2] + (c2[2] - c1[2]) * t)
        data += bytes((r, g, b)) * SIZE
    return Image.frombytes("RGB", (SIZE, SIZE), bytes(data))


def preset_background(index: int) -> Image.Image:
    index = max(0, min(len(PRESETS) - 1, int(index)))
    _, c1, c2 = PRESETS[index]
    im = _gradient(c1, c2).convert("RGBA")
    im.paste(Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 255)), (0, 0), _vignette_mask())
    ticks = Image.new("RGBA", im.size, (0, 0, 0, 0))    # separate: drawn on `im`, they would punch holes in it
    d = ImageDraw.Draw(ticks)
    for i in range(60):
        a = i * math.pi / 30.0
        r1 = 196 if i % 5 == 0 else 205
        r2 = 214
        width = 3 if i % 5 == 0 else 1
        d.line([(227 + math.sin(a) * r1, 227 - math.cos(a) * r1),
                (227 + math.sin(a) * r2, 227 - math.cos(a) * r2)],
               fill=(255, 255, 255, 42), width=width)
    return Image.alpha_composite(im, ticks)


def crop_background(path: str) -> Image.Image:
    im = Image.open(path)
    im = ImageOps.exif_transpose(im)
    return ImageOps.fit(im.convert("RGB"), (SIZE, SIZE), method=Image.LANCZOS, centering=(0.5, 0.5))


def render_background(design: Design) -> Image.Image:
    if design.bg_source == "photo" and design.photo_path and os.path.exists(design.photo_path):
        try:
            bg = crop_background(design.photo_path).convert("RGBA")
        except Exception:
            bg = preset_background(design.preset)
    else:
        bg = preset_background(design.preset)
    if design.bg_dim > 0.001:
        bg = Image.blend(bg, Image.new("RGBA", bg.size, (0, 0, 0, 255)), min(0.95, design.bg_dim))
    return bg


# ------------------------------------------------------------------------- Preview
def paste_hand(base: Image.Image, hand: Image.Image, pivot, angle_deg: float):
    R = 250
    canvas = Image.new("RGBA", (2 * R, 2 * R), (0, 0, 0, 0))
    canvas.alpha_composite(hand, (R - int(pivot[0]), R - int(pivot[1])))
    canvas = canvas.rotate(-angle_deg, resample=Image.BICUBIC, center=(R, R))
    base.alpha_composite(canvas, (227 - R, 227 - R))


def widget_sample_images(design: Design):
    out = []
    for w in design.widgets:
        if not w.enabled or w.type not in WIDGET_TYPES:
            continue
        cw, ch, _ = digit_metrics(design, w)
        digits = [digit_image(str(d), design, w, cw, ch) for d in range(10)]
        out.append((w, cw, ch, digits, w.sample))
    return out


def render_mock(design: Design) -> Image.Image:
    bg = render_background(design)
    hour = render_hand(design.hand_style, design.hand_color, HOUR_W, HOUR_H, HOUR_PY)
    minute = render_hand(design.hand_style, design.hand_color, MIN_W, MIN_H, MIN_PY)
    base = bg.copy()
    paste_hand(base, hour, (HOUR_PX, HOUR_PY), (10 + 10 / 60.0) * 30.0)
    paste_hand(base, minute, (MIN_PX, MIN_PY), (10 + 30 / 60.0) * 6.0)
    if design.show_seconds:
        second = render_hand(design.hand_style, design.hand_color, SEC_W, SEC_H, SEC_PY, second=True)
        paste_hand(base, second, (SEC_PX, SEC_PY), 180.0)
        base.alpha_composite(render_cover(design.hand_color), (218, 218))
    for w, cw, ch, digits, sample in widget_sample_images(design):
        for i, chx in enumerate(sample):
            if chx.isdigit():
                base.alpha_composite(digits[int(chx)], (int(w.x + i * (cw + w.spacing)), int(w.y)))
    return base


# ---------------------------------------------------------------------- Assembly
@dataclass
class Face:
    data: bytes
    crc32: int
    crc16: int
    preview: Image.Image
    mock: Image.Image
    image_count: int

    @property
    def summary(self) -> str:
        return f"{self.image_count} images · {len(self.data) / 1024:.0f} KB · UIHH v2"


def _hand_node(hand_id: int, img: int, px: int, py: int, cover: int = 0, cx: int = 0, cy: int = 0) -> bytes:
    kids = [I(1, 0), I(2, 0),
            C(4, C(1, I(1, px), I(2, py)), I(2, img))]
    if cover:
        kids.append(C(5, C(1, I(1, cx), I(2, cy)), I(2, cover)))
    kids += [F(6, 0.0), F(7, 360.0)]
    return C(hand_id, *kids)


def _text_node(w: Widget, first: int, nodata: int) -> bytes:
    return C(3,
             C(1, I(1, w.x), I(2, w.y), I(3, nodata),
               C(4, I(1, 2), C(2, I(1, first), I(2, 10)))),
             I(3, max(0, min(2, w.align))),
             I(4, max(0, w.spacing)),
             I(5, 1 if w.padding else 0),
             I(6, 0))


def build_face(design: Design) -> Face:
    bg = render_background(design)
    hour = render_hand(design.hand_style, design.hand_color, HOUR_W, HOUR_H, HOUR_PY)
    minute = render_hand(design.hand_style, design.hand_color, MIN_W, MIN_H, MIN_PY)
    second = None
    if design.show_seconds:
        second = render_hand(design.hand_style, design.hand_color, SEC_W, SEC_H, SEC_PY, second=True)
    cover = render_cover(design.hand_color) if design.show_seconds else None

    widgets = []
    for w in design.widgets:
        if not w.enabled or w.type not in WIDGET_TYPES:
            continue
        cw, ch, _ = digit_metrics(design, w)
        digits = [digit_image(str(d), design, w, cw, ch) for d in range(10)]
        widgets.append((w, cw, ch, digits))

    mock = render_mock(design)
    preview = mock.convert("RGB").resize((PREVIEW_SIZE, PREVIEW_SIZE), Image.LANCZOS)

    nodata = Image.new("RGBA", (2, 2), (0, 0, 0, 0))
    images: List[Image.Image] = [nodata, bg.convert("RGBA"), preview.convert("RGBA"), hour, minute]
    idx_second = idx_cover = 0
    if design.show_seconds:
        images.append(second)
        idx_second = len(images)
        images.append(cover)
        idx_cover = len(images)

    firsts = {}
    for w, cw, ch, digits in widgets:
        firsts[id(w)] = len(images) + 1
        images.extend(digits)

    # Parameter 3: background + thumbnail
    p3 = C(1, I(1, 2), C(2, I(1, 3), I(2, 1))) + I(2, 2)
    # Parameter 4: analog dial
    an = _hand_node(1, 4, HOUR_PX, HOUR_PY) + _hand_node(2, 5, MIN_PX, MIN_PY)
    if idx_second:
        an += _hand_node(3, idx_second, SEC_PX, SEC_PY, idx_cover, 218, 218)
    p4 = C(2, an)
    # Parameter 5: date + activities
    sys_kids = b""
    dates = [x for x in widgets if WIDGET_TYPES[x[0].type][1] == "date"]
    acts = [x for x in widgets if WIDGET_TYPES[x[0].type][1] == "activity"]
    if dates:
        dd = b"".join(C(1, I(1, WIDGET_TYPES[w.type][2]), I(2, 1),
                        _text_node(w, firsts[id(w)], 1)) for w, cw, ch, digits in dates)
        sys_kids += C(2, dd)
    for w, cw, ch, digits in acts:
        sys_kids += C(3, I(1, WIDGET_TYPES[w.type][2]),
                      C(5, I(2, 1), _text_node(w, firsts[id(w)], 1)))
    params = [(3, p3), (4, p4)]
    if sys_kids:
        params.append((5, sys_kids))
    # Parameter 10: idle screen
    idle_an = _hand_node(1, 4, HOUR_PX, HOUR_PY)
    idle_an += _hand_node(2, 5, MIN_PX, MIN_PY, idx_cover, 218, 218)
    params.append((10, C(1, C(2, idle_an))))

    data = pack_uiHH(images, params, "zeppface", int(design.device_id))
    return Face(data=data, crc32=zlib.crc32(data) & 0xFFFFFFFF, crc16=crc16_ccitt(data),
                preview=preview, mock=mock, image_count=len(images))


def load_design(path: str) -> Design:
    """Settings of the first versions of ZeppFace; a default design if there are none."""
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return Design.from_dict(json.load(f))
        except Exception:
            pass
    return default_design()
