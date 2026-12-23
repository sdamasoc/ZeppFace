"""
wf_elements.py — the elements of a face: list, position, creation, colors.

No user interface here: these functions read and change the structure and images of a face,
plus what the editor knows about it (`meta`, see `new_meta`).
"""
from __future__ import annotations

import copy
import os

from PIL import Image

import wf_builder as wb
import wf_crop
import wf_format as wf
import wf_layers as wl
import wf_parts as wp

ACTIVITY_NAMES = {
    "Battery": "Battery", "Steps": "Steps", "Calories": "Calories", "HeartRate": "Heart rate",
    "PAI": "PAI", "Distance": "Distance", "StandUp": "Standing hours", "Weather": "Weather",
    "UVindex": "UV index", "AirQuality": "Air quality", "Humidity": "Humidity",
    "Sunrise": "Sunrise/sunset", "WindForce": "Wind", "Altitude": "Altitude",
    "AirPressure": "Pressure", "Stress": "Stress", "ActivityGoal": "Activity goal",
    "FatBurning": "Fat burning", "Date": "Date"}
SHOWN_DATA = {name: kind for kind, name in ACTIVITY_NAMES.items() if kind != "Date"}
NAMES = {
    "Hour": "Hours", "Minute": "Minutes", "Second": "Seconds", "Hours": "Hours",
    "Minutes": "Minutes", "Seconds": "Seconds", "Year": "Year", "Month": "Month", "Day": "Day",
    "Bluetooth": "Bluetooth icon", "DoNotDisturb": "Do not disturb icon", "Lock": "Lock icon",
    "Alarm": "Alarm icon", "MonthClockHand": "Month hand", "DayClockHand": "Day hand",
    "WeekDayClockHand": "Weekday hand", "MonthProgressBar": "Month bar",
    "DayProgressBar": "Day bar", "WeekDayProgressBar": "Weekday bar",
    "State": "Tap zone: activity", "Pulse": "Tap zone: heart rate", "Weather": "Tap zone: weather"}
ALIGN = ["Left", "Center", "Right"]
HAND_SIZES = {"Hours": (wb.HOUR_W, wb.HOUR_H, wb.HOUR_PX, wb.HOUR_PY),
              "Minutes": (wb.MIN_W, wb.MIN_H, wb.MIN_PX, wb.MIN_PY),
              "Seconds": (wb.SEC_W, wb.SEC_H, wb.SEC_PX, wb.SEC_PY)}
SCREEN = 454
BACKGROUND = "Background"
WHOLE_TIME = "Digital time"
WHOLE_DATE = "Full date"
FRAME = "Frame"                 # start of the path of a frame or track
LINES = (WHOLE_TIME, WHOLE_DATE)      # blocks whose parts can still be chosen in the list
digit_sets = wp.digit_sets


class Element:
    """Editable element. `points`: [(dictionary, X key, Y key)]."""

    def __init__(self, label, path, node, points, text=None, hand=False, own=None):
        self.label, self.path, self.node = label, path, node
        self.points, self.text, self.hand = points, text, hand
        self.own = own if own is not None else node     # part that holds its images

    @property
    def xy(self):
        if not self.points:
            return None
        d, kx, ky = self.points[0]
        x, y = d.get(kx, 0), d.get(ky, 0)
        return (x or 227, y or 227) if self.hand else (x, y)

    def move(self, x, y):
        ox, oy = self.xy
        for d, kx, ky in self.points:
            if self.hand:                       # 0 would mean "center"
                d[kx], d[ky] = max(1, x), max(1, y)
            else:
                d[kx], d[ky] = max(0, d.get(kx, 0) + x - ox), max(0, d.get(ky, 0) + y - oy)

    def images(self):
        """Numbers of the images used, in order."""
        out = []

        def walk(o):
            if isinstance(o, list):
                for v in o:
                    walk(v)
            elif isinstance(o, dict):
                for k, v in o.items():
                    if "ImageIndex" in k and isinstance(v, int):
                        n = o.get("ImagesCount", 1) if k == "ImageIndex" else 1
                        out.extend(i for i in range(v, v + n) if i > 0 and i not in out)
                    else:
                        walk(v)
        walk(self.own)
        return out


def list_elements(face: dict, idle: bool, meta=None):
    """`meta`: editor settings (frames, icons and gauges of ZeppFace…)."""
    out, meta = [], {**new_meta(), **(meta or {})}

    def coord(label, path, node):
        out.append(Element(label, path, node, [(node.setdefault("Coordinates", {}), "X", "Y")]))

    def hand(label, path, h):
        own = {"Pointer": h.get("Pointer", {})}
        out.append(Element(label, path, h, [(h, "X", "Y")], hand=True, own=own))
        if "Scale" in h:
            coord(label + " — scale", path + ("Scale",), h["Scale"])
        if "Cover" in h:
            coord(label + " — center cap", path + ("Cover",), h["Cover"])

    def bar(label, path, b):
        pts = []
        if "AngleSettings" in b:
            pts.append((b["AngleSettings"], "X", "Y"))
        if "LinearSettings" in b:
            pts += [(b["LinearSettings"], "StartX", "StartY"), (b["LinearSettings"], "EndX", "EndY")]
        out.append(Element(label, path, b, pts))

    def digits(label, path, d):
        text = d.get("Digit", {})
        if "Image" in text:
            out.append(Element(label, path, d, [(text["Image"], "X", "Y")], text=text, own=text))
        elif "SystemFont" in text:
            f = text["SystemFont"]
            pts = [(f[k], "X", "Y") for k in ("Coordinates", "FontRotate") if k in f]
            out.append(Element(label + " (watch font)", path, d, pts, text=text))
        if "Separator" in d:
            coord(label + " — separator", path + ("Separator",), d["Separator"])

    def date(path, dt):
        line = wp.date_line(face, idle, meta)
        if line:                                # the whole date as one block
            out.append(Element(WHOLE_DATE, path, dt, [(d["Digit"]["Image"], "X", "Y") for d in line], own=line))
        for i, d in enumerate(dt.get("DateDigits", [])):
            digits("Date: " + NAMES.get(d.get("DateType", "Year"), "?").lower(),
                   path + ("DateDigits", i), d)
        if "WeeksDigits" in dt:
            digits("Date: weekday", path + ("WeeksDigits",), dt["WeeksDigits"])
        for k, h in dt.get("DateClockHand", {}).items():
            hand(NAMES.get(k, k), path + ("DateClockHand", k), h)
        for k, b in dt.get("DateProgressBar", {}).items():
            bar(NAMES.get(k, k), path + ("DateProgressBar", k), b)

    def activity(path, items):
        for i, a in enumerate(items):
            name = ACTIVITY_NAMES.get(a.get("Type"), str(a.get("Type")))
            p = path + (i,)
            for j, d in enumerate(a.get("Digits", [])):
                suffix = {"Min": " min", "Max": " max"}.get(d.get("Type"), "")
                if a.get("Type") == "Sunrise" and suffix:
                    suffix = ": sunrise" if suffix == " min" else ": sunset"
                digits(name + suffix, p + ("Digits", j), d)
                if j == 0 and out and out[-1].text:     # the ZeppFace icon follows the digits
                    icon = a.get("Icon", {})
                    if icon.get("ImageIndex") in meta["marks"]:
                        out[-1].points.append((icon.setdefault("Coordinates", {}), "X", "Y"))
                    ip = a.get("ImageProgress", {})
                    if ip.get("ImageSet", {}).get("ImageIndex") in meta["words"]:
                        out[-1].points.append((ip["Coordinates"][0], "X", "Y"))
            gauge = wp.gauge_of(meta, a)
            if "Icon" in a:
                coord(name + " — icon", p + ("Icon",), a["Icon"])
            if gauge and gauge[0] == "PointerProgress":
                h = gauge[1]
                out.append(Element(name + " — gauge", p + ("PointerProgress",), h, [
                    (h, "X", "Y"), (h["Scale"]["Coordinates"], "X", "Y")],
                    own=[h["Pointer"], h["Scale"]["ImageSet"]]))
            elif "PointerProgress" in a:
                hand(name + " — needle", p + ("PointerProgress",), a["PointerProgress"])
            if "ProgressBar" in a:
                bar(name + " — bar", p + ("ProgressBar",), a["ProgressBar"])
            if "ImageProgress" in a:
                ip = a["ImageProgress"]
                what = "weather icon" if a.get("Type") == "Weather" else \
                    "gauge" if gauge and gauge[0] == "ImageProgress" else "level images"
                out.append(Element(f"{name} — {what}", p + ("ImageProgress",), ip,
                                   [(c, "X", "Y") for c in ip.get("Coordinates", [])]))
            box = a.get("Shortcut", {}).get("BoxElement")
            if box is not None:
                out.append(Element(name + " — tap zone", p + ("Shortcut",), a["Shortcut"],
                                   [(box, "TopLeftX", "TopLeftY")]))

    root = ("ScreenIdle",) if idle else ("System",)
    system = face.get(root[0], {})
    dial_path = ("ScreenIdle", "DialFace") if idle else ("DialFace",)
    dial = system.get("DialFace", {}) if idle else face.get("DialFace", {})
    holder = system if idle else face.get("Background", {})
    if holder.get("BackgroundImageIndex"):
        n = {"ImageIndex": holder["BackgroundImageIndex"]}
        out.append(Element(BACKGROUND, None, holder, [], own=n))
        for i, f in enumerate(meta["frames"].get(n["ImageIndex"], [])):
            same = [g for g in meta["frames"][n["ImageIndex"]][:i + 1] if wl.is_track(g) == wl.is_track(f)]
            kind = "Track" if wl.is_track(f) else "Frame"
            path = (FRAME, n["ImageIndex"], i)
            out.append(Element(f"{kind} {len(same)}", path, f, [(f, "x", "y")], own={}))
    digital = dial.get("DigitalDialFace", {})
    parts = [(d["Digit"]["Image"], "X", "Y") for d in digital.get("Digits", []) if "Image" in d.get("Digit", {})]
    if len(parts) > 1:                          # the whole time as one block
        parts += [(d["Separator"].setdefault("Coordinates", {}), "X", "Y")
                  for d in digital["Digits"] if "Separator" in d]
        out.append(Element(WHOLE_TIME, dial_path + ("DigitalDialFace", "Digits"), digital, parts,
                           own=digital["Digits"]))
    for i, d in enumerate(digital.get("Digits", [])):
        digits("Time: " + NAMES.get(d.get("TimeType", "Hour"), "?").lower(),
               dial_path + ("DigitalDialFace", "Digits", i), d)
    for k in ("AM", "PM"):
        if k in digital:
            coord("Time: " + k, dial_path + ("DigitalDialFace", k), digital[k])
    for k, h in dial.get("AnalogDialFace", {}).items():
        hand("Hand: " + NAMES.get(k, k).lower(), dial_path + ("AnalogDialFace", k), h)
    for k, b in dial.get("ProgressDialFace", {}).items():
        bar("Bar: " + NAMES.get(k, k).lower(), dial_path + ("ProgressDialFace", k), b)
    date(root + ("Date",), system.get("Date", {}))
    activity(root + ("Activity",), system.get("Activity", []))
    if not idle:
        for k, icon in system.get("Status", {}).items():
            coord(NAMES.get(k, k), root + ("Status", k), icon)
        for k, z in face.get("Shortcuts", {}).items():
            if "Element" in z:
                out.append(Element(NAMES.get(k, "Tap zone"), ("Shortcuts", k), z,
                                   [(z["Element"], "TopLeftX", "TopLeftY")]))
    return out


def delete_path(face: dict, path):
    """Deletes the element, then the containers it leaves empty."""
    while path:
        parent = face
        for k in path[:-1]:
            parent = parent[k]
        del parent[path[-1]]
        if isinstance(parent, dict) and set(parent) == {"Type"}:    # activity without content
            parent.clear()
        if parent:
            return
        path = path[:-1]


# ------------------------------------------------------- creation and styles
def analog(face, idle, create=False):
    root = face
    if idle:
        root = face.setdefault("ScreenIdle", {}) if create else face.get("ScreenIdle", {})
    if create:
        return root.setdefault("DialFace", {}).setdefault("AnalogDialFace", {})
    return root.get("DialFace", {}).get("AnalogDialFace", {})


def style_hands(face, images, style, color):
    """Draws all the clock hands again, on both screens."""
    dials = [analog(face, idle) for idle in (False, True)]
    for role, (w, h, px, py) in HAND_SIZES.items():
        pointers = [d[role]["Pointer"] for d in dials if d.get(role, {}).get("Pointer", {}).get("ImageIndex")]
        if not pointers:
            continue
        new = wb.render_hand(style, color, w, h, py, second=role == "Seconds")
        for n in {p["ImageIndex"] for p in pointers}:
            users = [p for p in pointers if p["ImageIndex"] == n]
            if wp.exclusive(face, n, 1, users):
                images[n - 1] = new
            else:
                images.append(new)
                for p in users:
                    p["ImageIndex"] = len(images)
        for p in pointers:
            p["Coordinates"] = {"X": px, "Y": py}
    # center caps made by ZeppFace (19 × 19): same color as the hands
    covers = [h["Cover"] for d in dials for h in d.values() if h.get("Cover", {}).get("ImageIndex")]
    for n in {c["ImageIndex"] for c in covers}:
        if n <= len(images) and images[n - 1].size == (19, 19) and wp.exclusive(face, n, 1, covers):
            images[n - 1] = wb.render_cover(color)


def add_hands(face, images, roles, idle, style, color):
    dial = analog(face, idle, create=True)
    if all(role in dial for role in roles):
        raise ValueError("These hands already exist on this screen.")
    for role in roles:
        if role in dial:
            continue
        w, h, px, py = HAND_SIZES[role]
        images.append(wb.render_hand(style, color, w, h, py, second=role == "Seconds"))
        dial[role] = {"X": 0, "Y": 0, "Pointer": {"Coordinates": {"X": px, "Y": py}, "ImageIndex": len(images)},
                      "StartAngle": 0.0, "EndAngle": 360.0}
        if role == "Seconds":
            images.append(wb.render_cover(color))
            dial[role]["Cover"] = {"Coordinates": {"X": 218, "Y": 218}, "ImageIndex": len(images)}


def guess_font(images, text) -> dict:
    """Approximate size and color of digits drawn by someone else."""
    start = digit_sets(text)[0]["ImageIndex"]
    im = images[start + 7].convert("RGBA")          # the 8, the fullest digit
    seen = [(n, c[:3]) for n, c in im.getcolors(im.width * im.height) if c[3] > 200]
    return {"design": 1, "weight": 2, "size": max(8, min(150, round(im.height / 1.33))),
            "color": list(max(seen)[1]) if seen else [255, 255, 255], "guess": True}


def new_face(design: wb.Design, ident: int):
    """New face: (structure, images, style settings)."""
    face, images = wf.parse(wb.build_face(design).data)
    face["Info"]["WatchfaceId"] = ident
    meta = {**new_meta(), "hands": {"style": design.hand_style, "color": list(design.hand_color)}}
    system = face.get("System", {})
    texts = [(d.get("DateType", "Year"), d["Digit"]) for d in system.get("Date", {}).get("DateDigits", [])]
    texts += [(a["Type"], d["Digit"]) for a in system.get("Activity", []) for d in a.get("Digits", [])]
    for kind, text in texts:
        for s in digit_sets(text):
            meta["digits"][s["ImageIndex"]] = {
                "design": design.font_design, "weight": design.font_weight,
                "size": design.widget(kind).size, "color": list(design.digit_color)}
    plain = copy.copy(design)
    plain.bg_dim = 0.0
    bg = {"base": wb.render_background(plain), "dim": design.bg_dim, "preset": design.preset}
    if design.bg_source == "photo" and os.path.exists(design.photo_path):
        try:
            photo = wf_crop.open_photo(design.photo_path)
            bg = {"base": bg["base"], "dim": design.bg_dim, "photo": photo,
                  "view": wf_crop.default_view(photo)}
        except (OSError, ValueError):
            pass
    meta["bg"][face["Background"]["BackgroundImageIndex"]] = bg
    return face, images, meta


def tint(im: Image.Image, color) -> Image.Image:
    """Colors an image, keeping its transparency and shades."""
    im = im.convert("RGBA")
    alpha = im.getchannel("A")
    gray = im.convert("L")
    # invisible pixels do not count when looking for the brightest point
    top = Image.composite(gray, Image.new("L", im.size), alpha.point(lambda a: 255 if a else 0)).getextrema()[1]
    if top < 40:                                # black drawing: plain color
        out = Image.new("RGB", im.size, tuple(color))
    else:
        scaled = gray.point(lambda v: min(255, v * 255 // top))
        out = Image.merge("RGB", [scaled.point(lambda v, c=c: v * c // 255) for c in color])
    out.putalpha(alpha)
    return out


def shift_hue(im: Image.Image, degrees: int) -> Image.Image:
    im = im.convert("RGBA")
    h, s, v = im.convert("RGB").convert("HSV").split()
    delta = round(degrees * 256 / 360)
    out = Image.merge("HSV", (h.point(lambda x: (x + delta) % 256), s, v)).convert("RGB")
    out.putalpha(im.getchannel("A"))
    return out


def new_meta() -> dict:
    """What the editor knows besides the face: original backgrounds, fonts, frames…"""
    return {"bg": {}, "digits": {}, "hands": None, "frames": {}, "time": {}, "marks": {}, "words": {}, "gauges": {},
            "date": {}}


def copy_meta(meta) -> dict:
    """Independent copy; only frames are changed in place."""
    return {k: copy.deepcopy(v) if k == "frames" else dict(v) if v is not None else None for k, v in meta.items()}


def shift_color(color, degrees: int) -> list:
    return list(shift_hue(Image.new("RGB", (1, 1), tuple(color)), degrees).getpixel((0, 0))[:3])
