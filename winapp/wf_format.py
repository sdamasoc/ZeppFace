"""
wf_format.py — reads, extracts and rebuilds UIHH v2 watch faces
(Amazfit GTR 2 / GTR 2e), including the compressed faces from the store.

    python wf_format.py info       face.bin
        python wf_format.py extract  face.bin  folder
        python wf_format.py build    folder    new.bin      [--watch gtr2e] [--id 12345] [--raw]
        python wf_format.py preview  folder    preview.png  [--idle]

The folder holds face.json (structure) and images/0001.png, 0002.png…
The format is described in FACE_FORMAT.md.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import struct
import sys

from PIL import Image

HEADER = 40            # header, never compressed
BLOCK = 4096           # size of a block before compression
DEVICES = {"gtr2": 59, "gtr2e": 64}
FACE_FILE, OLD_FACE_FILE = "face.json", "cadran.json"    # structure of an exported folder


# ------------------------------------------------------- Compression QuickLZ 3
def _qlz_decompress(d: bytes, pos: int):
    """Decompresses one block; returns (data, bytes consumed)."""
    flags = d[pos]
    if flags & 0x0E != 0x0E:
        raise ValueError(f"unknown block 0x{flags:02x} at offset {pos}")
    csize, size = struct.unpack_from("<II", d, pos + 1)
    if csize < 9 or size > BLOCK or pos + csize > len(d):
        raise ValueError(f"invalid block at offset {pos}")
    p = pos + 9
    if not flags & 1:
        return d[p:p + size], csize
    out = bytearray()
    ctrl = 1
    while len(out) < size:
        if ctrl == 1:
            ctrl = int.from_bytes(d[p:p + 4], "little")
            p += 4
        if ctrl & 1:
            f = int.from_bytes(d[p:p + 4], "little")
            if f & 3 == 0:
                off, n, p = (f & 0xFF) >> 2, 3, p + 1
            elif f & 3 == 1:
                off, n, p = (f & 0xFFFF) >> 2, 3, p + 2
            elif f & 3 == 2:
                off, n, p = (f & 0xFFFF) >> 6, ((f >> 2) & 15) + 3, p + 2
            elif f & 127 != 3:
                off, n, p = (f >> 7) & 0x1FFFF, ((f >> 2) & 31) + 2, p + 3
            else:
                off, n, p = f >> 15, ((f >> 7) & 255) + 3, p + 4
            start = len(out) - off
            if off == 0 or start < 0:
                raise ValueError(f"invalid reference in block {pos}")
            if off >= n:
                out += out[start:start + n]
            else:
                out += (bytes(out[start:]) * (n // off + 1))[:n]
        else:
            out.append(d[p])
            p += 1
        ctrl >>= 1
    if len(out) != size or p - pos != csize:
        raise ValueError(f"corrupt block at offset {pos}")
    return bytes(out), csize


def _qlz_compress(b: bytes) -> bytes:
    """Same constraints as the original encoder: distance >= 3, no match
    starting in the last 10 bytes or covering the last 4."""
    size = len(b)
    out = bytearray(9)
    seen: dict = {}
    ctrl_pos, ctrl, nbits = 9, 0, 0
    out += b"\0\0\0\0"
    last_start = size - 11
    i = 0
    while i < size:
        if nbits == 31:
            struct.pack_into("<I", out, ctrl_pos, ctrl | 0x80000000)
            ctrl_pos, ctrl, nbits = len(out), 0, 0
            out += b"\0\0\0\0"
        best = boff = 0
        if i <= last_start:
            limit = min(255, size - 4 - i)
            for j in reversed(seen.get(b[i:i + 3], ())):
                if i - j < 3 or (best and (best >= limit or b[j + best] != b[i + best])):
                    continue
                n = 3
                while n + 16 <= limit and b[j + n:j + n + 16] == b[i + n:i + n + 16]:
                    n += 16
                while n < limit and b[j + n] == b[i + n]:
                    n += 1
                if n > best:
                    best, boff = n, i - j
        if best:
            ctrl |= 1 << nbits
            if best == 3 and boff <= 63:
                out.append(boff << 2)
            elif best == 3:
                out += ((boff << 2) | 1).to_bytes(2, "little")
            elif best <= 18 and boff <= 1023:
                out += (((best - 3) << 2) | (boff << 6) | 2).to_bytes(2, "little")
            elif best <= 33:
                out += (((best - 2) << 2) | (boff << 7) | 3).to_bytes(3, "little")
            else:
                out += (((best - 3) << 7) | (boff << 15) | 3).to_bytes(4, "little")
        else:
            out.append(b[i])
            best = 1
        for k in range(i, min(i + best, size - 2)):
            lst = seen.setdefault(b[k:k + 3], [])
            lst.append(k)
            if len(lst) > 12:
                del lst[0]
        i += best
        nbits += 1
    struct.pack_into("<I", out, ctrl_pos, ctrl | 0x80000000)
    if len(out) >= size + 9:
        return struct.pack("<BII", 0x4E, size + 9, size) + b
    struct.pack_into("<BII", out, 0, 0x4F, len(out), size)
    return bytes(out)


def is_compressed(d: bytes) -> bool:
    return len(d) > HEADER and d[HEADER] != 0xFF


def decompress(d: bytes) -> bytes:
    """.bin face (compressed or not) -> raw face."""
    if d[:6] != b"UIHH\x02\x00":
        raise ValueError("this is not a UIHH v2 watch face")
    want = struct.unpack_from("<I", d, 32)[0]
    if is_compressed(d):
        out = bytearray()
        p = HEADER
        while len(out) < want:
            if len(d) - p == want - len(out):   # final remainder stored raw
                out += d[p:]
                break
            block, used = _qlz_decompress(d, p)
            out += block
            p += used
        d = d[:HEADER] + bytes(out)
    if len(d) - HEADER != want:
        raise ValueError(f"size {len(d) - HEADER} instead of {want}")
    return d


def compress(raw: bytes) -> bytes:
    """Raw face -> compressed face, like those from the store."""
    out = bytearray(raw[:HEADER])
    cache: dict = {}
    end = HEADER + (len(raw) - HEADER) // BLOCK * BLOCK
    for p in range(HEADER, end, BLOCK):
        b = raw[p:p + BLOCK]
        if b not in cache:
            cache[b] = _qlz_compress(b)
        out += cache[b]
    return bytes(out) + raw[end:]


# --------------------------------------------------------- Parameter schema
def _enum(*names, start=0):
    return {i + start: n for i, n in enumerate(names)}


ENUMS = {
    "ActivityType": _enum("Date", "Battery", "Steps", "Calories", "HeartRate", "PAI", "Distance",
                          "StandUp", "Weather", "UVindex", "AirQuality", "Humidity", "Sunrise",
                          "WindForce", "Altitude", "AirPressure", "Stress", "ActivityGoal", "FatBurning"),
    "Combing": _enum("Follow", "Single"),
    "DateType": _enum("Year", "Month", "Day"),
    "TimeType": _enum("Hour", "Minute", "Second"),
    "DigitType": _enum("Min", "Max", start=1),
    "Display": _enum("Single", "Continuous"),
    "Lang": _enum("Zh", "ZhHant", "All"),
    "Align": _enum("Left", "Center", "Right"),
}

# number -> name:type; "*" = repeatable element; no type = signed integer
_SCHEMA_TEXT = """
Face           3 Background:Background | 4 DialFace:DialFace | 5 System:System | 6 Widgets:Widgets | 7 Shortcuts:Shortcuts | 10 ScreenIdle:ScreenIdle
Background     1 Preview:Multilang* | 2 BackgroundImageIndex | 3 Color:color
DialFace       1 DigitalDialFace:DigitalDial | 2 AnalogDialFace:AnalogDial | 3 ProgressDialFace:ProgressDial
DigitalDial    1 Digits:TimeDigit* | 2 AM:MultilangCoord | 3 PM:MultilangCoord
AnalogDial     1 Hours:Hand | 2 Minutes:Hand | 3 Seconds:Hand
ProgressDial   1 Hours:ProgressBar | 2 Minutes:ProgressBar | 3 Seconds:ProgressBar
Hand           1 X | 2 Y | 3 Scale:MultilangCoord | 4 Pointer:ImageCoord | 5 Cover:ImageCoord | 6 StartAngle | 7 EndAngle | 16 Unknown16
System         1 Status:Status | 2 Date:Date | 3 Activity:Activity*
Status         1 Bluetooth:ImageCoord | 2 DoNotDisturb:ImageCoord | 3 Lock:ImageCoord | 4 Alarm:ImageCoord
Date           1 DateDigits:DateDigit* | 2 WeeksDigits:CommonDigit | 3 DateClockHand:DateHand | 4 DateProgressBar:DateBar
DateHand       1 MonthClockHand:Hand | 2 DayClockHand:Hand | 3 WeekDayClockHand:Hand
DateBar        1 MonthProgressBar:ProgressBar | 2 DayProgressBar:ProgressBar | 3 WeekDayProgressBar:ProgressBar
Activity       1 Type:ActivityType | 2 PointerProgress:Hand | 3 ProgressBar:ProgressBar | 4 ImageProgress:ImageProgress | 5 Digits:CommonDigit* | 6 Shortcut:Shortcut | 7 Icon:ImageCoord
TimeDigit      1 TimeType:TimeType | 2 CombingMode:Combing | 3 Digit:Text | 4 Separator:ImageCoord
DateDigit      1 DateType:DateType | 2 CombingMode:Combing | 3 Digit:Text | 4 Separator:ImageCoord
CommonDigit    1 Type:DigitType | 2 CombingMode:Combing | 3 Digit:Text | 4 Separator:ImageCoord
Text           1 Image:Image | 2 SystemFont:SystemFont | 3 Alignment:Align | 4 Spacing | 5 PaddingZero:bool | 6 DisplayFormAnalog:bool
Image          1 X | 2 Y | 3 NoDataImageIndex | 4 MultilangImage:Multilang* | 5 DecimalPointImageIndex | 6 MultilangImageUnit:Multilang* | 7 DelimiterImageIndex | 8 MultilangImageUnitMile:Multilang*
SystemFont     1 FontRotate:FontRotate | 2 Coordinates:Point | 3 Angle | 4 Size | 5 Color:color | 6 ShowUnitCheck
FontRotate     1 X | 2 Y | 3 Radius | 4 RotateDirection
Multilang      1 LangCode:Lang | 2 ImageSet:ImageSet
MultilangCoord 1 Coordinates:Point | 2 ImageSet:Multilang*
ImageSet       1 ImageIndex | 2 ImagesCount
ImageCoord     1 Coordinates:Point | 2 ImageIndex | 3 ImageIndex2 | 4 ImageIndex3
ImageProgress  1 Coordinates:Point* | 2 ImageSet:ImageSet | 3 DisplayType:Display
ProgressBar    1 AngleSettings:Angles | 2 LinearSettings:Linear | 3 ForegroundImageIndex | 4 Color:color | 5 Width | 6 Flatness | 7 PointerImageIndex | 8 BackgroundImageIndex
Angles         1 X | 2 Y | 3 StartAngle | 4 EndAngle | 5 Radius
Linear         1 StartX | 2 StartY | 3 EndX | 4 EndY | 5 Unknown5
Point          1 X | 2 Y
Shortcut       1 BoxElement:Box | 2 ImageIndex
Box            1 TopLeftX | 2 TopLeftY | 3 Width | 4 Height
Shortcuts      1 State:TapZone | 2 Pulse:TapZone | 3 Weather:TapZone | 4 Unknown4:TapZone
TapZone        1 Element:Box
ScreenIdle     1 DialFace:DialFace | 2 Date:Date | 3 Activity:Activity* | 4 BackgroundImageIndex
Widgets        1 Widget:Widget* | 2 TopMaskImageIndex | 3 UnderMaskImageIndex | 4 Unknown4
Widget         1 X | 2 Y | 3 Width | 4 Height | 5 WidgetElement:WidgetElement* | 6 BorderActivImageIndex | 7 BorderInactivImageIndex | 8 DescriptionImageBackground:ImageCoord | 9 DescriptionWidthCheck
WidgetElement  1 Preview:Multilang* | 2 Date:Date | 3 Activity:Activity*
"""
SCHEMA: dict = {}
for _line in _SCHEMA_TEXT.strip().splitlines():
    _name, _rest = _line.split(None, 1)
    SCHEMA[_name] = {}
    for _f in _rest.split("|"):
        _num, _spec = _f.split()
        _fname, _, _ftype = _spec.partition(":")
        SCHEMA[_name][int(_num)] = (_fname, _ftype.rstrip("*"), _ftype.endswith("*"))


def _varint(v: int) -> bytes:
    v &= (1 << 64) - 1
    out = bytearray()
    while v > 127:
        out.append(v & 127 | 128)
        v >>= 7
    out.append(v)
    return bytes(out)


def _read_varint(b: bytes, p: int):
    v = s = 0
    while True:
        c = b[p]
        p += 1
        v |= (c & 127) << s
        s += 7
        if c < 128:
            return v, p


def _fields(b: bytes):
    p = 0
    while p < len(b):
        key, p = _read_varint(b, p)
        wire = key & 7
        if wire == 0:
            v, p = _read_varint(b, p)
        elif wire == 2:
            n, p = _read_varint(b, p)
            v = b[p:p + n]
            p += n
        elif wire == 5:
            v = struct.unpack_from("<f", b, p)[0]
            p += 4
        else:
            raise ValueError(f"unknown field type {wire}")
        yield key >> 3, v


def decode(b: bytes, typ: str) -> dict:
    out: dict = {}
    for num, v in _fields(b):
        name, ftype, many = SCHEMA[typ].get(num, (f"#{num}", "", False))
        if isinstance(v, bytes):
            v = decode(v, ftype) if ftype in SCHEMA else {"hex": v.hex()}
        elif isinstance(v, int):
            if ftype == "color":
                v = f"0x{v:016X}"
            elif ftype == "bool" and v < 2:
                v = bool(v)
            elif ftype in ENUMS:
                v = ENUMS[ftype].get(v, v)
            elif v >> 63:
                v -= 1 << 64
        if many:
            out.setdefault(name, []).append(v)
        elif name in out:
            out[name] = (out[name] if isinstance(out[name], list) else [out[name]]) + [v]
        else:
            out[name] = v
    return out


def encode(obj: dict, typ: str) -> bytes:
    by_name = {n: (num, t) for num, (n, t, _) in SCHEMA[typ].items()}
    parts = []
    for name, value in obj.items():
        out = bytearray()
        if name.startswith("#"):
            num, ftype = int(name[1:]), ""
        elif name in by_name:
            num, ftype = by_name[name]
        else:
            raise ValueError(f"unknown field '{name}' in {typ} "
                             f"(expected: {', '.join(by_name)})")
        for v in value if isinstance(value, list) else [value]:
            if isinstance(v, dict):
                body = bytes.fromhex(v["hex"]) if "hex" in v else encode(v, ftype)
                out += _varint(num << 3 | 2) + _varint(len(body)) + body
            elif isinstance(v, float):
                out += _varint(num << 3 | 5) + struct.pack("<f", v)
            else:
                if isinstance(v, str):
                    if ftype == "color":
                        v = int(v, 16)
                    else:
                        rev = {n: i for i, n in ENUMS.get(ftype, {}).items()}
                        if v not in rev:
                            raise ValueError(f"invalid value '{v}' for {typ}.{name} "
                                             f"(expected: {', '.join(rev)})")
                        v = rev[v]
                out += _varint(num << 3) + _varint(int(v))
        parts.append((num, bytes(out)))
    # always in field number order, even if a field was added later
    return b"".join(b for _, b in sorted(parts, key=lambda x: x[0]))


# ------------------------------------------------------------- Whole file
def parse(data: bytes):
    """.bin face -> (JSON structure, list of RGBA images). Raises ValueError if it is damaged."""
    try:
        return _parse(data)
    except (IndexError, KeyError, struct.error) as exc:
        raise ValueError(f"damaged file ({type(exc).__name__})") from exc


def _parse(data: bytes):
    raw = decompress(data)
    hash12, device, wf_id, version = struct.unpack_from("<IHII", raw, 12)
    table_len = struct.unpack_from("<I", raw, 80)[0]
    p = 88 + table_len
    face = {"Info": {"DeviceId": device, "WatchfaceId": wf_id,
                     "Header12": hash12, "Header22": version}}
    entries = [(n, dict(_fields(v))) for n, v in _fields(raw[88:p])]
    total, count = entries[0][1][1], entries[0][1][2] - 1
    for num, e in entries[1:]:
        name, typ, _ = SCHEMA["Face"].get(num, (None, None, None))
        body = raw[p + e[1]:p + e[1] + e[2]]
        if name:
            face[name] = decode(body, typ)
        else:
            face[f"#{num}"] = {"hex": body.hex()}
    p += total
    offsets = struct.unpack_from(f"<{count}I", raw, p)
    base = p + 4 * count
    images = []
    for off in offsets:
        q = base + off
        magic, w, h, bpp, start, _ = struct.unpack_from("<4s5I", raw, q)
        if magic != b"BM\xff\xff" or bpp != 32 or start != 24:
            raise ValueError(f"image {len(images) + 1}: unsupported format ({bpp} bits)")
        images.append(Image.frombytes("RGBA", (w, h), raw[q + 24:q + 24 + 4 * w * h], "raw", "BGRA"))
    return face, images


def build(face: dict, images) -> bytes:
    """(JSON structure, images) -> raw .bin face."""
    info = face["Info"]
    nums = {n: (num, t) for num, (n, t, _) in SCHEMA["Face"].items()}
    blob, entries, longest = b"", b"", 0

    def number(name):
        return int(name[1:]) if name.startswith("#") else nums.get(name, (99,))[0]

    for name in sorted((n for n in face if n != "Info"), key=number):
        value = face[name]
        if name.startswith("#"):
            num, body = int(name[1:]), bytes.fromhex(value["hex"])
        elif name in nums:
            num, body = nums[name][0], encode(value, nums[name][1])
        else:
            raise ValueError(f"unknown section '{name}'")
        e = _varint(8) + _varint(len(blob)) + _varint(16) + _varint(len(body))
        entries += _varint(num << 3 | 2) + _varint(len(e)) + e
        blob += body
        longest = max(longest, len(body))
    first = _varint(8) + _varint(len(blob)) + _varint(16) + _varint(len(images) + 1)
    entries = b"\x0a" + _varint(len(first)) + first + entries

    head = bytearray(b"\xff" * 88)
    head[0:6] = b"UIHH\x02\x00"
    head[11] = 1
    struct.pack_into("<IHII", head, 12, info.get("Header12", 0), info["DeviceId"],
                     info["WatchfaceId"], info.get("Header22", 0))
    head[75] = 1
    struct.pack_into("<III", head, 76, longest, len(entries), 0x30)
    out = bytes(head) + entries + blob
    pad = 4 - len(out) % 4          # 1 to 4 bytes, never 0
    table, pixels, pos = b"", [], pad
    for im in images:
        im = im.convert("RGBA")
        r = struct.pack("<4s5I", b"BM\xff\xff", im.width, im.height, 32, 24, 1) + im.tobytes("raw", "BGRA")
        table += struct.pack("<I", pos)
        pixels.append(r)
        pos += len(r)
    out = bytearray(out + table + b"\xff" * pad + b"".join(pixels))
    struct.pack_into("<I", out, 32, len(out) - HEADER)
    return bytes(out)


def finalize(face: dict, images, keep_preview: bool = False, raw: bool = False) -> bytes:
    """Checks the face, redraws its thumbnail, builds and compresses it."""
    images = list(images)
    _check_references(face, images)
    if not keep_preview:
        shot = render(face, images)
        for pv in face.get("Background", {}).get("Preview", []):
            n = pv.get("ImageSet", {}).get("ImageIndex", 0)
            if n and n != face["Background"].get("BackgroundImageIndex"):
                images[n - 1] = shot.resize(images[n - 1].size, Image.LANCZOS)
    plain = build(face, images)
    data = plain if raw else compress(plain)
    if decompress(data) != plain:
        raise ValueError("compression self-check failed")
    return data


def _check_references(face: dict, images):
    errors = list(_index_errors({k: v for k, v in face.items() if k != "Info"}, len(images)))
    if errors:
        raise ValueError("invalid image references:\n  " + "\n  ".join(errors))


def _index_errors(obj, count: int, path=""):
    """Out-of-range image references (a classic cause of a broken face)."""
    if isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _index_errors(v, count, f"{path}[{i}]")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if "ImageIndex" in k and isinstance(v, int):
                last = v + max(1, obj.get("ImagesCount", 1)) - 1 if k == "ImageIndex" else v
                if v < 0 or last > count:
                    yield f"{path}.{k}: image {last} does not exist (total {count})"
            else:
                yield from _index_errors(v, count, f"{path}.{k}")


def extract(bin_path: str, folder: str):
    with open(bin_path, "rb") as f:
        face, images = parse(f.read())
    save_folder(face, images, folder)
    return face, images


def save_folder(face: dict, images, folder: str):
    if os.path.isdir(folder) and os.listdir(folder):
        raise ValueError(f"the folder '{folder}' already exists and is not empty")
    os.makedirs(os.path.join(folder, "images"))
    for i, im in enumerate(images, 1):
        im.save(os.path.join(folder, "images", f"{i:04d}.png"))
    with open(os.path.join(folder, FACE_FILE), "w", encoding="utf-8") as f:
        json.dump(face, f, ensure_ascii=False, indent=2)


def load_folder(folder: str):
    path = os.path.join(folder, FACE_FILE)
    if not os.path.exists(path):                # folder exported by an earlier version
        path = os.path.join(folder, OLD_FACE_FILE)
    with open(path, encoding="utf-8") as f:
        face = json.load(f)
    images = []
    while os.path.exists(p := os.path.join(folder, "images", f"{len(images) + 1:04d}.png")):
        with Image.open(p) as im:
            images.append(im.convert("RGBA"))
    found = sum(n.lower().endswith(".png") for n in os.listdir(os.path.join(folder, "images")))
    if found != len(images):
        raise ValueError(f"image numbering stops after {len(images):04d}.png "
                         f"({found} PNG files present)")
    _check_references(face, images)
    return face, images


# --------------------------------------------------------------------- Preview
SAMPLE = {"Hour": 10, "Minute": 9, "Second": 30, "Year": 26, "Month": 12, "Day": 22, "Week": 1,
          "Battery": 80, "Steps": 6500, "Calories": 320, "HeartRate": 72, "PAI": 45, "Distance": 520,
          "StandUp": 8, "Weather": 18, "Stress": 35, "UVindex": 3, "Humidity": 60, "AirQuality": 42,
          "WindForce": 4, "Altitude": 120, "AirPressure": 1013}
WEATHER_SAMPLE = 0              # sun and clouds


def render(face: dict, images, idle: bool = False, boxes=None) -> Image.Image:
    """Approximate preview (10:09:30): images and hands, without system fonts
    or the progress bars drawn by the watch.

    `boxes` (optional dict) receives id(point) -> area covered on screen."""
    base = Image.new("RGBA", (454, 454), (0, 0, 0, 255))

    def img(i):
        return images[i - 1] if i and 0 < i <= len(images) else None

    def put(im, x, y, owner=None):
        if not im:
            return
        x, y = int(x), int(y)
        if boxes is not None and owner is not None:
            b = boxes.get(id(owner), (x, y, x, y))
            boxes[id(owner)] = (min(b[0], x), min(b[1], y),
                                max(b[2], x + im.width), max(b[3], y + im.height))
        sx, sy = max(0, -x), max(0, -y)
        if sx < im.width and sy < im.height and x < 454 and y < 454:
            base.alpha_composite(im, (max(0, x), max(0, y)), (sx, sy))

    def coord(c, key="ImageIndex"):
        pt = (c or {}).get("Coordinates", {})
        put(img((c or {}).get(key)), pt.get("X", 0), pt.get("Y", 0), pt)

    def first_set(lst):
        lst = lst or []
        pick = next((m for m in lst if m.get("LangCode") == "All"), lst[0] if lst else {})
        return pick.get("ImageSet", {})

    def hand(h, ratio):
        if not h:
            return
        scale = h.get("Scale")
        if scale:
            pt = scale.get("Coordinates", {})
            put(img(first_set(scale.get("ImageSet")).get("ImageIndex")), pt.get("X", 0), pt.get("Y", 0), pt)
        ptr = h.get("Pointer", {})
        im = img(ptr.get("ImageIndex"))
        if im:
            a, b = h.get("StartAngle", 0.0), h.get("EndAngle", 360.0)
            cx, cy = h.get("X") or 227, h.get("Y") or 227
            c = ptr.get("Coordinates", {})
            ang = math.radians(a + (b - a) * ratio)
            co, si, px, py = math.cos(ang), math.sin(ang), c.get("X", 0), c.get("Y", 0)
            # for each screen point, the matching position in the image
            base.alpha_composite(im.transform(
                base.size, Image.AFFINE,
                (co, si, px + .5 - co * (cx + .5) - si * (cy + .5),
                 -si, co, py + .5 + si * (cx + .5) - co * (cy + .5)), Image.BICUBIC))
        coord(h.get("Cover"))

    pen = [0, 0]

    def digits(d, value, width=1, one_based=False, zero=False, decimals=0):
        text = d.get("Digit", {})
        spec = text.get("Image")
        if spec:
            st = first_set(spec.get("MultilangImage"))
            start, count = st.get("ImageIndex", 0), st.get("ImagesCount", 0)
            if count == 10:
                s = str(value).zfill(width if zero or text.get("PaddingZero") else 1)
                point = img(spec.get("DecimalPointImageIndex"))
                if point and decimals:              # 5.20 km or 08:42
                    s = s.zfill(decimals + 1)
                    ims = [img(start + int(c)) for c in s]
                    ims.insert(len(ims) - decimals, point)
                else:
                    ims = [img(start + int(c)) for c in s]
            else:
                width, ims = 1, [img(start + min(max(value - one_based, 0), max(count - 1, 0)))]
            unit = img(first_set(spec.get("MultilangImageUnit")).get("ImageIndex"))
            ims = [i for i in ims + [unit] if i]
            gap = text.get("Spacing", 0)
            if ims:
                used = sum(i.width + gap for i in ims) - gap
                # negative spacing does not shrink the reserved width
                room = max(used, (ims[0].width + max(gap, 0)) * width + (unit.width if unit else 0))
                follow = d.get("CombingMode") == "Follow" and "X" not in spec
                x, y = pen if follow else (spec.get("X", 0), spec.get("Y", 0))
                x += {"Center": (room - used) // 2, "Right": room - used}.get(text.get("Alignment"), 0)
                for i in ims:
                    put(i, x, y, spec)
                    x += i.width + gap
                pen[:] = [x, y]
        coord(d.get("Separator"))

    def draw_date(date):
        for d in date.get("DateDigits", []):
            kind = d.get("DateType", "Year")
            if kind == "Year" and not d.get("Digit", {}).get("PaddingZero"):
                digits(d, 2000 + SAMPLE[kind], 4)       # no leading zero: 4 digits
            else:
                digits(d, SAMPLE[kind], 2, one_based=True)
        if "WeeksDigits" in date:
            digits(date["WeeksDigits"], SAMPLE["Week"])
        dh = date.get("DateClockHand", {})
        hand(dh.get("MonthClockHand"), (SAMPLE["Month"] - 1) / 12)
        hand(dh.get("DayClockHand"), (SAMPLE["Day"] - 1) / 31)
        hand(dh.get("WeekDayClockHand"), SAMPLE["Week"] / 7)

    def draw_activity(items):
        room = {"Steps": 5, "Calories": 4, "Distance": 4, "Altitude": 4, "AirPressure": 4, "Sunrise": 4}
        for a in items:
            kind = a.get("Type")
            value = SAMPLE.get(kind, 50)
            ratio = {"Steps": .65, "HeartRate": .4, "Battery": .8}.get(kind, .5)
            coord(a.get("Icon"))
            ip = a.get("ImageProgress")
            if ip:
                st, pts = ip.get("ImageSet", {}), ip.get("Coordinates", [])
                n = st.get("ImagesCount", 1)
                k = WEATHER_SAMPLE if kind == "Weather" else min(n - 1, int(ratio * n))
                for j in range(k + 1) if ip.get("DisplayType") == "Continuous" else [k]:
                    if pts:
                        pt = pts[min(j, len(pts) - 1)]
                        put(img(st.get("ImageIndex", 0) + j), pt.get("X", 0), pt.get("Y", 0), pt)
            for d in a.get("Digits", []):
                if kind == "Sunrise":
                    value = 1642 if d.get("Type") == "Max" else 842
                elif kind == "Weather":
                    value = {"Min": 11, "Max": 21}.get(d.get("Type"), SAMPLE[kind])
                digits(d, value, room.get(kind, 3), decimals=2 if kind in ("Distance", "Sunrise") else 0)
            hand(a.get("PointerProgress"), ratio)

    system = face.get("ScreenIdle", {}) if idle else face.get("System", {})
    dial = system.get("DialFace", {}) if idle else face.get("DialFace", {})
    put(img(system.get("BackgroundImageIndex") if idle
            else face.get("Background", {}).get("BackgroundImageIndex")), 0, 0)
    draw_date(system.get("Date", {}))
    draw_activity(system.get("Activity", []))
    if boxes is not None:           # editor: show the status icons so they can be placed
        for icon in system.get("Status", {}).values():
            coord(icon)
    digital = dial.get("DigitalDialFace", {})
    for d in digital.get("Digits", []):
        kind = d.get("TimeType", "Hour")
        digits(d, SAMPLE[kind], 2, zero=kind != "Hour")
    analog = dial.get("AnalogDialFace", {})
    h, m, s = SAMPLE["Hour"], SAMPLE["Minute"], SAMPLE["Second"]
    hand(analog.get("Hours"), (h % 12 + m / 60) / 12)
    hand(analog.get("Minutes"), (m + s / 60) / 60)
    hand(analog.get("Seconds"), s / 60)
    return base


# ------------------------------------------------------------- Command line
def main() -> int:
    ap = argparse.ArgumentParser(description="Extract and rebuild GTR 2 / GTR 2e watch faces")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("info", help="face summary")
    p.add_argument("bin")
    p = sub.add_parser("extract", help=".bin face -> editable folder")
    p.add_argument("bin")
    p.add_argument("folder")
    p = sub.add_parser("build", help="folder -> .bin face")
    p.add_argument("folder")
    p.add_argument("bin")
    p.add_argument("--watch", choices=DEVICES, help="target watch model")
    p.add_argument("--id", type=int, help="face number")
    p.add_argument("--raw", action="store_true", help="do not compress")
    p.add_argument("--keep-preview", action="store_true",
                   help="do not redraw the selection thumbnail")
    p = sub.add_parser("preview", help="preview image of a folder")
    p.add_argument("folder")
    p.add_argument("png")
    p.add_argument("--idle", action="store_true", help="idle screen")
    a = ap.parse_args()
    try:
        if a.cmd == "info":
            with open(a.bin, "rb") as f:
                data = f.read()
            face, images = parse(data)
            names = {v: k for k, v in DEVICES.items()}
            i = face["Info"]
            print(f"Watch      : {names.get(i['DeviceId'], '?')} ({i['DeviceId']})")
            print(f"Number     : {i['WatchfaceId']}")
            print(f"Compressed : {'yes' if is_compressed(data) else 'no'} "
                  f"({len(data)} bytes, {len(decompress(data))} raw)")
            print(f"Images     : {len(images)}")
            print(f"Sections   : {', '.join(k for k in face if k != 'Info')}")
        elif a.cmd == "extract":
            _, images = extract(a.bin, a.folder)
            print(f"{len(images)} images and {FACE_FILE} extracted to {a.folder}")
        elif a.cmd == "build":
            face, images = load_folder(a.folder)
            if a.watch:
                face["Info"]["DeviceId"] = DEVICES[a.watch]
            if a.id is not None:
                face["Info"]["WatchfaceId"] = a.id
            data = finalize(face, images, a.keep_preview, a.raw)
            with open(a.bin, "wb") as f:
                f.write(data)
            print(f"{a.bin}: {len(data)} bytes ({len(decompress(data))} raw), {len(images)} images")
        else:
            face, images = load_folder(a.folder)
            render(face, images, a.idle).save(a.png)
            print(a.png)
    except (ValueError, OSError, KeyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
