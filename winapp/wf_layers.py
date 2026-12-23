"""
wf_layers.py — digital time, frames and GPX tracks added by ZeppFace.

The watch format has no free decorative image: frames and tracks are therefore
drawn into the background image when the face is produced. The editor keeps the
background intact and the list of frames, which stay editable that way.
"""
from __future__ import annotations

import base64
import io
import json
import math
import os
import zlib
from functools import lru_cache

from PIL import Image, ImageDraw

import wf_builder as wb
import wf_gpx
import wf_parts as wp

SCREEN = 454
ROLES = ("Hour", "Minute", "Second")
SEPARATORS = [":", ".", "-", "/", "|", "·", "h", "space", "none"]
SEP_MAX = 3                     # characters
FRAME = {"x": 127, "y": 282, "w": 200, "h": 80, "radius": 18, "color": [20, 26, 40], "opacity": 75,
         "border": 0, "border_color": [255, 255, 255]}
TRACK = {"x": 127, "y": 127, "w": 200, "h": 200, "color": [255, 122, 69], "opacity": 100, "thick": 5, "ends": True}
LIMITS = {"thick": (1, 30),
          "x": (0, SCREEN), "y": (0, SCREEN), "w": (10, SCREEN), "h": (10, SCREEN), "radius": (0, 227),
          "opacity": (0, 100), "border": (0, 40)}


# ------------------------------------------------------------------- frames
@lru_cache(maxsize=64)
def _shape(w, h, radius, color, opacity, border, border_color):
    s = 4
    size = (w * s, h * s)

    def mask(inset):
        m = Image.new("L", size, 0)
        if w > 2 * inset and h > 2 * inset:
            r = max(0, min(radius, w // 2, h // 2) - inset)
            ImageDraw.Draw(m).rounded_rectangle(
                (inset * s, inset * s, size[0] - 1 - inset * s, size[1] - 1 - inset * s), r * s, fill=255)
        return m.resize((w, h), Image.LANCZOS)

    outer, inner = mask(0), mask(border)
    out = Image.new("RGBA", (w, h), (*border_color, 0))
    out.putalpha(outer)
    if border:
        # inside: the background color replaces the border instead of adding to it
        body = Image.new("RGBA", (w, h), (*color, round(opacity * 2.55)))
        return Image.composite(body, out, inner)
    out = Image.new("RGBA", (w, h), (*color, 255))
    out.putalpha(outer.point(lambda a: round(a * opacity / 100)))
    return out


def is_track(f: dict) -> bool:
    return "points" in f


def frame_image(f: dict) -> Image.Image:
    if is_track(f):
        return wf_gpx.image(f["points"], f["w"], f["h"], tuple(f["color"]), f["thick"], f["opacity"], f["ends"])
    return _shape(f["w"], f["h"], f["radius"], tuple(f["color"]), f["opacity"], f["border"],
                  tuple(f["border_color"]))


def flatten(images, frames: dict) -> list:
    """Images ready for the watch: frames drawn into their backgrounds."""
    out = list(images)
    for n, items in frames.items():
        if items and 0 < n <= len(out):
            im = out[n - 1].convert("RGBA").copy()
            for f in items:
                if f["x"] < im.width and f["y"] < im.height:
                    im.alpha_composite(frame_image(f), (f["x"], f["y"]))
            out[n - 1] = im
    return out


def background_holder(face: dict, idle: bool, create=False) -> dict:
    name = "ScreenIdle" if idle else "Background"
    return face.setdefault(name, {}) if create else face.get(name, {})


def own_background(face: dict, images: list, idle: bool) -> int:
    """Background number of this screen; created if missing, duplicated if the other screen uses it."""
    holder = background_holder(face, idle, create=True)
    n = holder.get("BackgroundImageIndex", 0)
    if not n:
        images.append(Image.new("RGBA", (SCREEN, SCREEN), (0, 0, 0, 255)))
    elif n == background_holder(face, not idle).get("BackgroundImageIndex"):
        images.append(images[n - 1])
        if not idle:                    # the thumbnail follows the main background: the idle one changes
            face["ScreenIdle"]["BackgroundImageIndex"] = len(images)
            return n
    else:
        return n
    holder["BackgroundImageIndex"] = len(images)
    return len(images)


def clean_frame(f: dict) -> dict:
    """Complete frame within the limits (data read back from a file)."""
    out = {}
    if is_track(f):
        out = {"points": tuple(tuple((float(x), float(y)) for x, y in p) for p in f["points"]),
               "name": str(f.get("name", ""))[:80], "km": float(f.get("km", 0)), "ends": bool(f.get("ends", True))}
        if not out["points"] or not all(out["points"]):
            raise ValueError("empty track")
    for k, default in (TRACK if is_track(f) else FRAME).items():
        if k == "ends":
            continue
        v = f.get(k, default)
        if k in LIMITS:
            lo, hi = LIMITS[k]
            out[k] = max(lo, min(hi, int(v)))
        else:
            r, g, b = (max(0, min(255, int(c))) for c in v)
            out[k] = [r, g, b]
    return out


# ---------------------------------------------------------- digital time
def clean_separator(text: str) -> str:
    """Typed text -> separator: "space" and "none" are written in full."""
    word = text.strip().lower()
    if word == "none" or not text:
        return ""
    if word in ("space", ""):
        return " "
    return "".join(c for c in text if c.isprintable())[:SEP_MAX]


def show_separator(sep: str) -> str:
    return {"": "none", " ": "space"}.get(sep, sep)


def separator_image(text: str, font: dict, height: int) -> Image.Image:
    design, _ = wp.design_of(font)
    s, path = 4, wb.font_path(design)
    big = wb.load_font(path, font["size"] * s)
    width = max(2, math.ceil(big.getlength(text) / s))
    y = 0
    if not any(c.isalnum() or c in ".,_" for c in text):    # sign centered on the height of the digits
        a, b = big.getbbox(text, anchor="la"), big.getbbox("0", anchor="la")
        y = (b[1] + b[3] - a[1] - a[3]) / 2
    im = Image.new("RGBA", (width * s, height * s), (0, 0, 0, 0))
    ImageDraw.Draw(im).text(((width * s - big.getlength(text)) / 2, y), text, font=big,
                            fill=(*font["color"], 255), anchor="la")
    return im.resize((width, height), Image.LANCZOS)


def _digital(face, idle, create=False):
    root = face
    if idle:
        root = face.setdefault("ScreenIdle", {}) if create else face.get("ScreenIdle", {})
    if create:
        return root.setdefault("DialFace", {}).setdefault("DigitalDialFace", {})
    return root.get("DialFace", {}).get("DigitalDialFace", {})


def time_digits(face, idle) -> dict:
    """Parts of the digital time: {"Hour": node, …}."""
    return {d.get("TimeType", "Hour"): d for d in _digital(face, idle).get("Digits", [])}


def _put(images, free, new: list) -> int:
    """Stores images in place of old ones that became free, otherwise at the end."""
    for start, count in free:
        if count == len(new):
            free.remove((start, count))
            images[start - 1:start - 1 + count] = new
            return start
    images.extend(new)
    return len(images) - len(new) + 1


def set_time(face, images, idle, font, seconds, center=None, exclusive=None):
    """Creates or rebuilds the digital time on one line: digits and separators.

    `font`: design, weight, size, color, sep. `center`: wanted middle; by default
    the one of the current time. `exclusive(face, start, count, nodes)` tells whether
    images are used by these nodes only and can therefore be replaced."""
    old = time_digits(face, idle)
    if center is None:
        center = time_center(face, images, idle)
    design, widget = wp.design_of(font)
    cw, ch, _ = wb.digit_metrics(design, widget)
    seps = [font["sep"]] * 2
    if font["sep"] == "h":
        seps[1] = "m"                           # 10h09m30
    roles = ROLES if seconds else ROLES[:2]

    # images of the previous version, reusable if nothing else needs them
    sets = [m["ImageSet"] for d in old.values()
            for m in d.get("Digit", {}).get("Image", {}).get("MultilangImage", []) if "ImageSet" in m]
    marks = [d["Separator"] for d in old.values() if d.get("Separator", {}).get("ImageIndex")]
    free = []
    for nodes, first in ((sets, "ImagesCount"), (marks, None)):
        for start, count in {(s.get("ImageIndex", 0), s.get(first, 1) if first else 1) for s in nodes}:
            users = [s for s in nodes if s.get("ImageIndex") == start]
            if start and exclusive and exclusive(face, start, count, users):
                free.append((start, count))

    first = _put(images, free, [wb.digit_image(str(n), design, widget, cw, ch) for n in range(10)])
    marks = {}
    gap = max(1, round(font["size"] * .06))     # air around the separators
    blank = max(4, round(font["size"] * .28))
    widths = []
    for text in seps[:len(roles) - 1]:
        if text.strip():
            if text not in marks:
                im = separator_image(text, font, ch)
                marks[text] = (_put(images, free, [im]), im.width)
            widths.append(marks[text][1] + 2 * gap)
        else:
            widths.append(blank if text else gap)
    total = len(roles) * (2 * cw + 1) + sum(widths)
    x, y = max(0, round(center[0] - total / 2)), max(0, round(center[1] - ch / 2))
    items = []
    for i, role in enumerate(roles):
        node = {"TimeType": role, "CombingMode": "Single", "Digit": {
            "Image": {"X": x, "Y": y, "MultilangImage": [
                {"LangCode": "All", "ImageSet": {"ImageIndex": first, "ImagesCount": 10}}]},
            "Alignment": "Left", "Spacing": 1, "PaddingZero": True, "DisplayFormAnalog": False}}
        x += 2 * cw + 1
        if i < len(widths):
            if seps[i] in marks:
                node["Separator"] = {"Coordinates": {"X": x + gap, "Y": y}, "ImageIndex": marks[seps[i]][0]}
            x += widths[i]
        items.append(node)
    _digital(face, idle, create=True)["Digits"] = items
    return first


def time_center(face, images, idle):
    """Middle of the area covered by the time (digits only)."""
    boxes = []
    for d in time_digits(face, idle).values():
        spec = d.get("Digit", {}).get("Image", {})
        for m in spec.get("MultilangImage", [])[:1]:
            im = images[m["ImageSet"]["ImageIndex"] - 1]
            x, y = spec.get("X", 0), spec.get("Y", 0)
            boxes.append((x, y, x + 2 * im.width + d["Digit"].get("Spacing", 0), y + im.height))
    if not boxes:
        return SCREEN / 2, SCREEN / 2
    return ((min(b[0] for b in boxes) + max(b[2] for b in boxes)) / 2,
            (min(b[1] for b in boxes) + max(b[3] for b in boxes)) / 2)


# ------------------------------------------- settings kept between two sessions
def pack_meta(meta: dict) -> dict:
    """Part of the editor settings that is written as JSON."""
    return {k: meta[k] for k in ("hands", "digits", "frames", "time", "marks", "words", "gauges", "date")}


def _clean_hands(hands):
    return None if hands is None else {
        "style": max(0, min(len(wb.HAND_STYLES) - 1, int(hands["style"]))), "color": wp.clean_color(hands["color"])}


def unpack_meta(state: dict) -> dict:
    """Reverse of pack_meta; raises ValueError if the content cannot be used."""
    try:
        return {"bg": {}, "hands": _clean_hands(state.get("hands")),
                "digits": {int(k): v for k, v in state.get("digits", {}).items()},
                "frames": {int(k): [clean_frame(f) for f in v] for k, v in state.get("frames", {}).items()},
                "time": {k: {**v, "sep": str(v["sep"])} for k, v in state.get("time", {}).items()},
                **wp.clean_meta(state)}
    except (AttributeError, TypeError, KeyError) as exc:
        raise ValueError(f"unreadable settings: {exc}") from exc


def _sidecar(folder, data, prefix="settings"):
    return os.path.join(folder, f"{prefix}-{zlib.crc32(data) & 0xFFFFFFFF:08x}.json")


def save_sidecar(folder, data: bytes, meta: dict, images):
    """Keeps what is needed to edit the frames and time of this exact file again."""
    state, clean = pack_meta(meta), {}
    for n, items in meta["frames"].items():
        if items:
            buf = io.BytesIO()
            images[n - 1].convert("RGBA").save(buf, "PNG", compress_level=3)
            clean[n] = base64.b64encode(buf.getvalue()).decode()
    os.makedirs(folder, exist_ok=True)
    path = _sidecar(folder, data)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump({**state, "backgrounds": clean}, f, ensure_ascii=False)
    os.replace(path + ".tmp", path)


def load_sidecar(folder, data: bytes, images: list):
    """(settings, images with intact backgrounds), or None if this file is unknown."""
    path = _sidecar(folder, data)
    if not os.path.exists(path):                # written by an earlier version
        path = _sidecar(folder, data, "reglages")
    try:
        with open(path, encoding="utf-8") as f:
            state = json.load(f)
        meta, images = unpack_meta(state), list(images)
        clean = {int(k): v for k, v in state.get("backgrounds", {}).items()}
        for n, items in meta["frames"].items():
            if items:
                images[n - 1] = Image.open(io.BytesIO(base64.b64decode(clean[n]))).convert("RGBA")
        return meta, images
    except (OSError, ValueError, KeyError, IndexError, AttributeError):
        return None
