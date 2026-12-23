"""
wf_gpx.py — GPX track drawn into the background of the face.

The track is reduced to coordinates from 0 to 1, proportions kept. Neither the
real position nor the time is kept.
"""
from __future__ import annotations

import math
import os
import xml.etree.ElementTree as ET
from functools import lru_cache

from PIL import Image, ImageDraw

MAX_BYTES = 60_000_000
MAX_POINTS = 700
START, END = (126, 226, 168), (255, 107, 97)


def _distance(a, b) -> float:
    """Meters between two points (latitude, longitude)."""
    la, lb = math.radians(a[0]), math.radians(b[0])
    h = (math.sin((lb - la) / 2) ** 2
         + math.cos(la) * math.cos(lb) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2)
    return 2 * 6_371_000 * math.asin(min(1, math.sqrt(h)))


def _simplify(pts, tolerance):
    """Douglas-Peucker without recursion."""
    if len(pts) < 3:
        return pts
    keep, todo = {0, len(pts) - 1}, [(0, len(pts) - 1)]
    while todo:
        a, b = todo.pop()
        (x1, y1), (x2, y2) = pts[a], pts[b]
        dx, dy = x2 - x1, y2 - y1
        n = dx * dx + dy * dy
        far, where = 0, 0
        for i in range(a + 1, b):
            x, y = pts[i]
            t = max(0, min(1, ((x - x1) * dx + (y - y1) * dy) / n)) if n else 0
            d = math.hypot(x - x1 - t * dx, y - y1 - t * dy)
            if d > far:
                far, where = d, i
        if far > tolerance:
            keep.add(where)
            todo += [(a, where), (where, b)]
    return [pts[i] for i in sorted(keep)]


def read(path: str):
    """GPX file -> (name, kilometers, normalized segments). Raises ValueError."""
    if os.path.getsize(path) > MAX_BYTES:
        raise ValueError("This GPX file is too big (over 60 MB).")
    with open(path, "rb") as f:
        data = f.read()
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:     # never useful in a GPX
        raise ValueError("This file contains XML declarations that are refused for safety.")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ValueError("This file is not a readable GPX.") from exc

    def tag(e):
        return e.tag.rsplit("}", 1)[-1] if isinstance(e.tag, str) else ""

    def points(parent, kind):
        out = []
        for e in parent:
            if tag(e) == kind:
                try:
                    lat, lon = float(e.get("lat")), float(e.get("lon"))
                except (TypeError, ValueError):
                    continue
                if abs(lat) <= 90 and abs(lon) <= 180:
                    out.append((lat, lon))
        return out
    parts = [points(e, "trkpt") for e in root.iter() if tag(e) == "trkseg"]
    if not any(len(p) > 1 for p in parts):      # planned route rather than recorded track
        parts = [points(e, "rtept") for e in root.iter() if tag(e) == "rte"]
    parts = [p for p in parts if len(p) > 1]
    if not parts:
        raise ValueError("There is no track in this GPX file.")
    name = next((e.text.strip() for e in root.iter() if tag(e) == "name" and e.text and e.text.strip()), "")
    km = sum(_distance(a, b) for p in parts for a, b in zip(p, p[1:])) / 1000

    # flat projection: longitude narrows with latitude
    lon0 = parts[0][0][1]
    lats = [q[0] for p in parts for q in p]
    k = math.cos(math.radians((min(lats) + max(lats)) / 2))
    flat = [[(((lon - lon0 + 180) % 360 - 180) * k, -lat) for lat, lon in p] for p in parts]
    xs, ys = [x for p in flat for x, _ in p], [y for p in flat for _, y in p]
    size = max(max(xs) - min(xs), max(ys) - min(ys))
    if size < 1e-6:
        raise ValueError("This track has no extent: all its points are in the same place.")
    mx, my = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    flat = [[((x - mx) / size + .5, (y - my) / size + .5) for x, y in p] for p in flat]
    tolerance = .001
    while True:
        small = [_simplify(p, tolerance) for p in flat]
        if sum(map(len, small)) <= MAX_POINTS or tolerance > .02:
            break
        tolerance *= 1.6
    small = small[:MAX_POINTS // 2]
    return name, km, tuple(tuple((round(x, 4), round(y, 4)) for x, y in p) for p in small)


@lru_cache(maxsize=32)
def image(points, w, h, color, thick, opacity, ends) -> Image.Image:
    s = 3
    im = Image.new("RGBA", (w * s, h * s), (*color, 0))
    mask = Image.new("L", im.size, 0)
    d = ImageDraw.Draw(mask)
    margin = thick * (1.3 if ends else .6) + 1
    xs, ys = [x for p in points for x, _ in p], [y for p in points for _, y in p]
    scale = min(max(1, w - 2 * margin) / max(1e-4, max(xs) - min(xs)),
                max(1, h - 2 * margin) / max(1e-4, max(ys) - min(ys)))
    ox, oy = w / 2 - scale * (min(xs) + max(xs)) / 2, h / 2 - scale * (min(ys) + max(ys)) / 2

    def at(q):
        return (ox + q[0] * scale) * s, (oy + q[1] * scale) * s

    def dot(draw, q, r, fill):
        x, y = at(q)
        draw.ellipse((x - r * s, y - r * s, x + r * s, y + r * s), fill=fill)
    for p in points:
        d.line([at(q) for q in p], fill=255, width=max(1, round(thick * s)), joint="curve")
        for q in (p[0], p[-1]):
            dot(d, q, thick / 2, 255)
    im.putalpha(mask)
    if ends:
        d = ImageDraw.Draw(im)
        for q, c in ((points[0][0], START), (points[-1][-1], END)):
            dot(d, q, thick * 1.2, (20, 22, 28, 255))
            dot(d, q, thick * .85, (*c, 255))
    im = im.resize((w, h), Image.LANCZOS)
    if opacity < 100:
        im.putalpha(im.getchannel("A").point(lambda a: round(a * opacity / 100)))
    return im
