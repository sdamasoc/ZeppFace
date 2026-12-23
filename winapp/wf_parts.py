"""
wf_parts.py — complete elements: data with unit and icon, words, weather, gauges.

The images drawn here are recorded in the editor settings (`meta`), by image
number, so that they can be drawn again in another size or color:
    marks  : unit, decimal point, "--", minus sign, icons
    words  : days, months and weather icons
    gauges : gauges (level images or needle)
"""
from __future__ import annotations

import math

from PIL import Image, ImageDraw

import wf_builder as wb
import wf_glyphs as wg

CENTER = 227
UNITS = ["none", "%", "bpm", "km", "kcal", "steps", "°", "°C", "m", "hPa", "h", "UV"]
UNIT_MAX = 6
KNOWN = "original"             # image of an official face, whose text ZeppFace does not know
# unit, icon and number of digits suggested for each kind of data
DEFAULTS = {"Battery": ("%", "battery", 3), "Steps": ("", "steps", 5), "Calories": ("kcal", "flame", 4),
            "HeartRate": ("bpm", "heart", 3), "Distance": ("km", "pin", 3), "PAI": ("", "target", 3),
            "StandUp": ("h", "person", 2), "Stress": ("", "pulse", 3), "Weather": ("°", "", 2),
            "Humidity": ("%", "drop", 3), "UVindex": ("UV", "sun", 2), "WindForce": ("", "wind", 2),
            "AirQuality": ("", "leaf", 3), "Altitude": ("m", "mountain", 4), "AirPressure": ("hPa", "meter", 4),
            "Sunrise": ("", "sunrise", 4), "FatBurning": ("min", "flame", 3), "ActivityGoal": ("%", "target", 3)}
NODATA = {"HeartRate", "Stress", "PAI", "Weather", "Humidity", "UVindex", "WindForce", "AirQuality", "Altitude",
          "AirPressure", "Sunrise", "FatBurning"}
WORD_PARTS = ("week", "month")          # parts of the date written with words
LANGUAGES = {
    "English": {
        "week": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
        "month": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                  "November", "December"]},
    "French": {
        "week": ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"],
        "month": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
                  "novembre", "décembre"]}}
SHORT = {
    "English": {part: [name[:3] for name in names] for part, names in LANGUAGES["English"].items()},
    "French": {"week": ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."],
               "month": ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.",
                         "déc."]}}
FORMS = ["Short", "Full", "Capitals"]
SHAPES = ["Bar", "Segments", "Arc", "Ring", "Needle"]
# values written by the French versions of ZeppFace, whose words were always French
OLD_VALUES = {"Court": "Short", "Entier": "Full", "Majuscules": "Capitals",
              "Barre": "Bar", "Anneau": "Ring", "Aiguille": "Needle"}
OLD_LANGUAGE = "French"
FONT_KEYS = ("design", "weight", "size", "color")
FLAT_SHAPES = ("Bar", "Segments")
GAUGE = {"shape": "Bar", "size": 160, "thick": 12, "color": [47, 200, 120], "track": [70, 78, 96]}
SLOTS = {"nodata": "NoDataImageIndex", "decimal": "DecimalPointImageIndex", "minus": "DelimiterImageIndex"}


# ------------------------------------------------------- image references
def image_uses(face):
    """All image references: [(node, key, first number, count)]."""
    out = []

    def walk(o):
        if isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, dict):
            for k, v in o.items():
                if "ImageIndex" in k and isinstance(v, int):
                    out.append((o, k, v, o.get("ImagesCount", 1) if k == "ImageIndex" else 1))
                else:
                    walk(v)
    walk({k: v for k, v in face.items() if k != "Info"})
    return out


def exclusive(face, start, count, owners):
    """True if no other part of the face uses these images."""
    ids = {id(o) for o in owners}
    return not any(id(o) not in ids and a < start + count and start < a + n
                   for o, _k, a, n in image_uses(face))


def swap(face, images, holders, new, key="ImageIndex") -> int:
    """Gives new images to these nodes, in place of the old ones if nothing else
    uses them. Returns the first number."""
    start = holders[0].get(key, 0)
    count = holders[0].get("ImagesCount", 1) if key == "ImageIndex" else 1
    if start and count == len(new) and exclusive(face, start, count, holders):
        images[start - 1:start - 1 + count] = new
        return start
    for h in holders:
        h[key] = 0                              # the old place becomes free again
    first = _room(face, images, len(new))
    images[first - 1:first - 1 + len(new)] = new
    for h in holders:
        h[key] = first
        if key == "ImageIndex" and (len(new) > 1 or "ImagesCount" in h):
            h["ImagesCount"] = len(new)
    return first


def _room(face, images, count) -> int:
    """First number of a run of unused images, otherwise the end of the list."""
    if not _has_unknown(face):
        used, run = _used(face), 0
        for i in range(1, len(images) + 1):
            run = 0 if i in used else run + 1
            if run == count:
                return i - count + 1
    return len(images) + 1


def _used(face):
    return {i for _o, _k, a, n in image_uses(face) for i in range(a, a + n) if i > 0}


def background_first(face, images, meta):
    """Makes the main background image no. 1, as in all official faces (the watch stays black otherwise)."""
    old = face.get("Background", {}).get("BackgroundImageIndex", 0)
    if not 1 < old <= len(images) or _has_unknown(face):
        return
    for node, key, start, _n in image_uses(face):
        if 0 < start <= old:
            node[key] = 1 if start == old else start + 1
    images.insert(0, images.pop(old - 1))
    for k in ("bg", "digits", "marks", "words", "gauges", "frames"):
        meta[k] = {(1 if n == old else n + 1 if n < old else n): v for n, v in meta[k].items()}


def _has_unknown(o):
    if isinstance(o, dict):
        return any(k.startswith("#") or _has_unknown(v) for k, v in o.items())
    return isinstance(o, list) and any(_has_unknown(v) for v in o)


def drop_orphans(face, images, meta):
    """Removes images that became useless: emptied, or deleted at the end of the list.
    The numbering of the others does not change."""
    if _has_unknown(face):                      # unknown field: it may refer to an image
        return
    used = _used(face)
    while images and len(images) not in used:
        images.pop()
    for i, im in enumerate(images, 1):
        if i not in used and im.width * im.height > 64:
            images[i - 1] = Image.new("RGBA", (2, 2), (0, 0, 0, 0))
    for k in ("bg", "digits", "marks", "words", "gauges", "frames"):
        for n in [n for n in meta[k] if n not in used]:
            del meta[k][n]


# ------------------------------------------------------------ texts and signs
def font_only(font) -> dict:
    return {k: font[k] for k in FONT_KEYS}


def design_of(font):
    return (wb.Design(font_design=font["design"], font_weight=font["weight"], digit_color=tuple(font["color"])),
            wb.Widget("Day", True, size=font["size"]))


def digit_sets(text):
    """Sets of 10 digits of a text."""
    return [s for s in _sets(text) if s.get("ImagesCount") == 10 and s.get("ImageIndex")]


def _sets(text):
    return [m.get("ImageSet", {}) for m in ((text or {}).get("Image") or {}).get("MultilangImage", [])]


def word_sets(text, meta):
    """Sets of words drawn by ZeppFace."""
    return [s for s in _sets(text) if s.get("ImageIndex") in meta["words"]]


def digit_images(font):
    design, w = design_of(font)
    cw, ch, _ = wb.digit_metrics(design, w)
    return [wb.digit_image(str(n), design, w, cw, ch) for n in range(10)]


def middle(font) -> float:
    """Height of the middle of the digits in their image."""
    b = wb.load_font(wb.font_path(design_of(font)[0]), font["size"]).getbbox("0", anchor="la")
    return (b[1] + b[3]) / 2


def _text_image(label, font, scale=1.0, pad=0.0, width=0, align="center"):
    """Word on the same baseline as the digits."""
    design, w = design_of(font)
    _, ch, full = wb.digit_metrics(design, w)
    s, asc = 4, full.getmetrics()[0]
    f = wb.load_font(wb.font_path(design), max(6, round(font["size"] * scale)) * s)
    left = round(pad * font["size"])
    need = math.ceil(f.getlength(label) / s) + 1
    width = max(2, width or left + need)
    im = Image.new("RGBA", (width * s, ch * s), (0, 0, 0, 0))
    x = left * s if align == "left" or left else (width * s - f.getlength(label)) / 2
    ImageDraw.Draw(im).text((x, asc * s), label, font=f, fill=(*font["color"], 255), anchor="ls")
    return im.resize((width, ch), Image.LANCZOS)


def mark_image(slot, label, font):
    if slot != "unit":
        return _text_image(label, font)
    scale = 1.0 if label.startswith("°") else .8 if label == "%" else .58
    return _text_image(label, font, scale, .04 if label.startswith("°") else .12)


def clean_unit(text: str) -> str:
    word = " ".join(text.split())
    return "" if word.lower() == "none" else "".join(c for c in word if c.isprintable())[:UNIT_MAX]


def _slot(text, slot, create=False):
    """(node, key) that holds this sign, or None."""
    img = text["Image"]
    if slot != "unit":
        return (img, SLOTS[slot]) if create or img.get(SLOTS[slot]) else None
    units = [m["ImageSet"] for m in img.get("MultilangImageUnit", []) if m.get("ImageSet", {}).get("ImageIndex")]
    if not units and create:
        units = [{"ImageIndex": 0, "ImagesCount": 1}]
    if create:                                  # the same sign for all languages
        img["MultilangImageUnit"] = [{"LangCode": "All", "ImageSet": units[0]}]
    return (units[0], "ImageIndex") if units else None


def mark_label(meta, text, slot="unit"):
    """Text of the sign: "" if there is none, None if the image comes from elsewhere."""
    if "Image" not in (text or {}):
        return ""
    at = _slot(text, slot)
    return meta["marks"].get(at[0][at[1]], {}).get("text") if at else ""


def set_mark(face, images, meta, text, slot, label, font):
    if not label:
        text["Image"].pop("MultilangImageUnit" if slot == "unit" else SLOTS[slot], None)
        return
    node, key = _slot(text, slot, create=True)
    n = swap(face, images, [node], [mark_image(slot, label, font)], key)
    meta["marks"][n] = {"text": label}


def word_images(kind, form, lang, font, align="center"):
    names = (LANGUAGES if form == "Full" else SHORT)[lang][kind]
    if form == "Capitals":
        names = [n.rstrip(".").upper() for n in names]
    f = wb.load_font(wb.font_path(design_of(font)[0]), font["size"] * 4)
    width = max(math.ceil(f.getlength(n) / 4) for n in names) + 2
    return [_text_image(n, font, width=width, align=align) for n in names]


def set_words(face, images, meta, text, font, **changes):
    """Draws days or months again; `changes`: form, lang."""
    for s in word_sets(text, meta):
        w = {**meta["words"][s["ImageIndex"]], **changes}
        n = swap(face, images, [s], word_images(w["kind"], w["form"], w["lang"], font, w["align"]))
        meta["words"][n] = w
        meta["digits"][n] = dict(font)


# ------------------------------------------------------------------- icons
def icon_label(meta, node):
    """Name of the icon: "" if there is none, None if it comes from elsewhere."""
    if not node or not node.get("ImageIndex"):
        return ""
    return meta["marks"].get(node["ImageIndex"], {}).get("icon")


def draw_icon(face, images, meta, node, name, size, color):
    size = max(8, min(200, int(size)))
    n = swap(face, images, [node], [wg.icon(name, size, tuple(color))])
    meta["marks"][n] = {"icon": name, "size": size, "color": list(color)}


def redraw_icon(face, images, meta, node, **changes):
    """Changes an icon and keeps its center. `changes`: icon, size, color."""
    old = images[node["ImageIndex"] - 1]
    st = {**meta["marks"][node["ImageIndex"]], **changes}
    draw_icon(face, images, meta, node, st["icon"], st["size"], st["color"])
    _recenter(node.setdefault("Coordinates", {}), old, images[node["ImageIndex"] - 1])


def _recenter(pt, old, new):
    pt["X"] = max(0, round(pt.get("X", 0) + (old.width - new.width) / 2))
    pt["Y"] = max(0, round(pt.get("Y", 0) + (old.height - new.height) / 2))


def set_data_icon(face, images, meta, act, name, font):
    """Adds, changes or removes the icon to the left of the digits."""
    if not name:
        act.pop("Icon", None)
        return
    spec = act["Digits"][0]["Digit"]["Image"]
    size = max(8, round(font["size"] * .95))
    node = act.get("Icon")
    beside = node is None
    if node is not None:
        old = images[node["ImageIndex"] - 1]
        c = node.setdefault("Coordinates", {})
        cx, cy = c.get("X", 0) + old.width / 2, c.get("Y", 0) + old.height / 2
        # next to the digits: it stays there; placed elsewhere: it keeps its center
        beside = c.get("X", 0) + old.width <= spec.get("X", 0) + 2 and abs(cy - spec.get("Y", 0)) < 3 * old.height \
            and spec.get("X", 0) - c.get("X", 0) - old.width < old.width
    else:
        node = act["Icon"] = {"Coordinates": {"X": 0, "Y": 0}, "ImageIndex": 0}
    draw_icon(face, images, meta, node, name, size, font["color"])
    if beside:
        gap = max(2, round(font["size"] * .22))
        if spec.get("X", 0) < size + gap:
            spec["X"] = size + gap
        act["Digits"][0]["Digit"]["Alignment"] = "Left"     # the gap with the icon stays constant
        x, y = spec["X"] - gap - size, spec.get("Y", 0) + middle(font) - size / 2
    else:
        x, y = cx - size / 2, cy - size / 2
    node["Coordinates"] = {"X": max(0, round(x)), "Y": max(0, round(y))}


def restyle(face, images, meta, text, font, act=None):
    """Draws a whole text again: digits or words, signs and icon."""
    font = font_only(font)
    sets = digit_sets(text)
    for start in {s["ImageIndex"] for s in sets}:
        n = swap(face, images, [s for s in sets if s["ImageIndex"] == start], digit_images(font))
        meta["digits"][n] = font
    set_words(face, images, meta, text, font)
    for slot in ("unit", *SLOTS):
        label = mark_label(meta, text, slot)
        if label:
            set_mark(face, images, meta, text, slot, label, font)
    if act and act.get("Digits") and act["Digits"][0].get("Digit") is text:
        name = icon_label(meta, act.get("Icon"))
        if name:
            set_data_icon(face, images, meta, act, name, font)


# -------------------------------------------------------------------- additions
def _screen(face, idle):
    return face.setdefault("ScreenIdle" if idle else "System", {})


def activity(face, idle, kind, create=True):
    items = _screen(face, idle).setdefault("Activity", []) if create else \
        face.get("ScreenIdle" if idle else "System", {}).get("Activity", [])
    act = next((a for a in items if a.get("Type") == kind), None)
    if act is None and create:
        act = {"Type": kind}
        items.append(act)
    return act


def _digit_node(x, y, font, first, count, **more):
    return {"CombingMode": "Single", "Digit": {
        "Image": {"X": max(0, round(x)), "Y": max(0, round(y)), "MultilangImage": [
            {"LangCode": "All", "ImageSet": {"ImageIndex": first, "ImagesCount": count}}]},
        "Alignment": "Left", "Spacing": 1, "PaddingZero": False, "DisplayFormAnalog": False, **more}}


def _append_digits(images, meta, font):
    images.extend(digit_images(font))
    n = len(images) - 9
    meta["digits"][n] = font_only(font)
    return n


def add_data(face, images, meta, idle, kind, sub, font, unit, icon_name, y=300, weather=False):
    """Adds data with its unit and icon, centered. Returns its node."""
    act = activity(face, idle, kind)
    digits = act.setdefault("Digits", [])
    if any((d.get("Type") or "") == sub for d in digits):
        raise ValueError("This data is already shown on this screen.")
    if weather and "ImageProgress" in act:
        raise ValueError("The weather icon is already shown on this screen.")
    first = _append_digits(images, meta, font)
    im = images[first - 1]
    room = DEFAULTS[kind][2]
    node = _digit_node(0, y, font, first, 10, PaddingZero=kind == "Sunrise")
    if sub:
        node = {"Type": sub, **node}
    text = node["Digit"]
    digits.append(node)
    width = room * (im.width + 1)
    if unit:
        set_mark(face, images, meta, text, "unit", unit, font)
        width += images[_slot(text, "unit")[0]["ImageIndex"] - 1].width
    for slot, sign, on in (("decimal", ".", kind == "Distance"), ("decimal", ":", kind == "Sunrise"),
                           ("minus", "-", kind == "Weather"), ("nodata", "--", kind in NODATA)):
        if on:
            set_mark(face, images, meta, text, slot, sign, font)
            if slot == "decimal":
                width += images[text["Image"][SLOTS[slot]] - 1].width
    side = round(font["size"] * (1.5 if weather else .95))
    gap = max(2, round(font["size"] * .22))
    icon_ok = icon_name and "Icon" not in act and digits[0] is node
    total = width + (side + gap if icon_ok or weather else 0)
    left = max(0, CENTER - total / 2)
    text["Image"]["X"] = round(left + total - width)
    if weather:
        add_weather_icon(face, images, meta, idle, side, None, left, y + middle(font) - side / 2)
    elif icon_ok:
        set_data_icon(face, images, meta, act, icon_name, font)
    elif not unit:
        text["Alignment"] = "Center"
    return node


def add_weather_icon(face, images, meta, idle, size, color, x=None, y=None):
    if any("ImageProgress" in a for a in _screen(face, idle).get("Activity", []) if a.get("Type") == "Weather"):
        raise ValueError("The weather icon is already shown on this screen.")
    act = activity(face, idle, "Weather")
    node = act["ImageProgress"] = {
        "Coordinates": [{"X": max(0, round(CENTER - size / 2 if x is None else x)), "Y": max(0, round(y or 90))}],
        "ImageSet": {"ImageIndex": 0, "ImagesCount": len(wg.WEATHER)}}
    draw_weather(face, images, meta, node, size, color)
    return node


def draw_weather(face, images, meta, node, size, color):
    size = max(16, min(200, int(size)))
    n = swap(face, images, [node["ImageSet"]], [
        wg.weather_icon(i, size, tuple(color) if color else None) for i in range(len(wg.WEATHER))])
    meta["words"][n] = {"kind": "weather", "size": size, "color": list(color) if color else None}


def redraw_weather(face, images, meta, node, **changes):
    n = node["ImageSet"]["ImageIndex"]
    old, st = images[n - 1], {**meta["words"][n], **changes}
    draw_weather(face, images, meta, node, st["size"], st["color"])
    _recenter(node["Coordinates"][0], old, images[node["ImageSet"]["ImageIndex"] - 1])


def _date(face, idle):
    return _screen(face, idle).setdefault("Date", {})


def _word_node(images, meta, kind, form, lang, font, x, y, align):
    new = word_images(kind, form, lang, font, align)
    images.extend(new)
    n = len(images) - len(new) + 1
    meta["words"][n] = {"kind": kind, "form": form, "lang": lang, "align": align}
    meta["digits"][n] = font_only(font)
    return {"CombingMode": "Single", "Digit": {
        "Image": {"X": max(0, round(x)), "Y": max(0, round(y)), "MultilangImage": [
            {"LangCode": "All", "ImageSet": {"ImageIndex": n, "ImagesCount": len(new)}}]},
        "PaddingZero": False, "DisplayFormAnalog": True}}, new[0].width


def date_parts(face, idle) -> dict:
    """Parts of the date on screen: {"Day": node, "week": node, …}."""
    date = face.get("ScreenIdle" if idle else "System", {}).get("Date", {})
    out = {}
    for d in date.get("DateDigits", []):
        kind = d.get("DateType", "Year")
        words = kind == "Month" and any(s.get("ImagesCount") == 12 for s in _sets(d.get("Digit")))
        out["month" if words else kind] = d
    if "WeeksDigits" in date:
        out["week"] = date["WeeksDigits"]
    return out


def date_line(face, idle, meta):
    """Nodes of the full date added by ZeppFace, or None if it was taken apart."""
    line = meta["date"].get("idle" if idle else "main")
    have = date_parts(face, idle)
    return [have[p] for p in line["parts"]] if line and set(have) == set(line["parts"]) else None


def date_center(face, images, idle):
    boxes = []
    for part, node in date_parts(face, idle).items():
        spec = node["Digit"].get("Image")
        if spec:
            im = images[_sets(node["Digit"])[0]["ImageIndex"] - 1]
            n = 1 if part in WORD_PARTS else 4 if part == "Year" else 2
            boxes.append((spec.get("X", 0), spec.get("Y", 0), n * im.width, im.height))
    if not boxes:
        return CENTER, 320
    return ((min(b[0] for b in boxes) + max(b[0] + b[2] for b in boxes)) / 2,
            (min(b[1] for b in boxes) + max(b[1] + b[3] for b in boxes)) / 2)


def remove_date(face, idle):
    screen = face["ScreenIdle" if idle else "System"]
    for k in ("DateDigits", "WeeksDigits"):
        screen["Date"].pop(k, None)
    if not screen["Date"]:
        del screen["Date"]


def set_date(face, images, meta, idle, parts, font, form, lang, center=None):
    """Lays out the date on one line, in place of the one on screen.
    `parts`: week, Day, Month, month, Year."""
    font = font_only(font)
    if date_parts(face, idle):
        center = center or date_center(face, images, idle)
        remove_date(face, idle)
        drop_orphans(face, images, meta)
    cx, cy = center or (CENTER, 320)
    nodes, x, gap, first = [], 0, round(font["size"] * .3), 0
    for p in parts:
        if p in WORD_PARTS:
            node, w = _word_node(images, meta, p, form, lang, font, 0, 0, "left" if len(parts) > 1 else "center")
        else:
            first = first or _append_digits(images, meta, font)
            w = (4 if p == "Year" else 2) * (images[first - 1].width + 1)
            node = _digit_node(0, 0, font, first, 10, PaddingZero=p != "Year")
        nodes.append((p, node, x))
        x += w + gap
    date = _date(face, idle)
    for p, node, dx in nodes:
        node["Digit"]["Image"].update(X=max(0, round(cx - (x - gap) / 2 + dx)),
                                      Y=max(0, round(cy - images[-1].height / 2)))
        if p == "week":
            date["WeeksDigits"] = node
        else:
            date.setdefault("DateDigits", []).append({"DateType": "Month" if p == "month" else p, **node})
    if len(parts) > 1:
        meta["date"]["idle" if idle else "main"] = {"parts": list(parts), "form": form, "lang": lang, **font}


def add_date_part(face, images, meta, idle, part, font, form, lang):
    """Adds a single part of the date. Returns its node."""
    if ({"Month", "month"} if part.lower() == "month" else {part}) & set(date_parts(face, idle)):
        raise ValueError("This part of the date is already shown on this screen.")
    date, y = _date(face, idle), 300
    if part in WORD_PARTS:
        node, w = _word_node(images, meta, part, form, lang, font, 0, y, "center")
    else:
        node = _digit_node(0, y, font, _append_digits(images, meta, font), 10, PaddingZero=part != "Year",
                           Alignment="Center")
        w = (4 if part == "Year" else 2) * (images[-1].width + 1)
    node["Digit"]["Image"]["X"] = max(0, round(CENTER - w / 2))
    if part == "week":
        date["WeeksDigits"] = node
        return node
    date.setdefault("DateDigits", []).append({"DateType": "Month" if part == "month" else part, **node})
    return date["DateDigits"][-1]


def change_kind(face, images, meta, act, new, font_of):
    """Changes the data shown; the unit and icon suggested by ZeppFace follow."""
    old = act.get("Type")
    if "Weather" in (old, new) and "ImageProgress" in act:
        raise ValueError("Not possible here: weather images and gauge images cannot replace each other.")
    was, now = DEFAULTS.get(old, ("", "", 3)), DEFAULTS.get(new, ("", "", 3))
    act["Type"] = new
    for d in act.get("Digits", []):
        text = d.get("Digit", {})
        if not digit_sets(text) or digit_sets(text)[0]["ImageIndex"] not in meta["digits"]:
            continue
        font = font_of(text)
        label = mark_label(meta, text)
        if label is not None and label == was[0] and label != now[0]:
            set_mark(face, images, meta, text, "unit", now[0], font)
        for slot, sign in (("decimal", ":" if new == "Sunrise" else "." if new == "Distance" else ""),
                           ("minus", "-" if new == "Weather" else ""), ("nodata", "--" if new in NODATA else "")):
            if mark_label(meta, text, slot) is not None:
                set_mark(face, images, meta, text, slot, sign, font)
        text["PaddingZero"] = new == "Sunrise"
        if act["Digits"][0] is d and icon_label(meta, act.get("Icon")) == was[1] and was[1]:
            set_data_icon(face, images, meta, act, now[1], font)


STATUS = {"Bluetooth": "bluetooth", "Alarm": "alarm", "DoNotDisturb": "moon", "Lock": "lock"}


def add_status(face, images, meta, idle, kind, size, color):
    if idle:
        raise ValueError("The idle screen does not show status icons.")
    status = _screen(face, idle).setdefault("Status", {})
    if kind in status:
        raise ValueError("This icon is already shown.")
    node = status[kind] = {"Coordinates": {"X": round(CENTER - size / 2), "Y": 60}, "ImageIndex": 0}
    draw_icon(face, images, meta, node, STATUS[kind], size, color)
    return node


# -------------------------------------------------------------------- gauges
def clean_gauge(g):
    out = {**GAUGE, **{k: v for k, v in g.items() if k in GAUGE}}
    out["shape"] = OLD_VALUES.get(out["shape"], out["shape"])
    if out["shape"] not in SHAPES:
        raise ValueError("unknown gauge shape")
    out["size"] = max(30, min(454, int(out["size"])))
    out["thick"] = max(2, min(60, out["size"] // 2, int(out["thick"])))
    for k in ("color", "track"):
        out[k] = clean_color(out[k])
    return out


def _arc(d, box, a, e, width, fill):
    d.arc(box, a, e, fill=fill, width=width)
    r = (box[2] - box[0]) / 2 - width / 2
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    for t in (a, e):
        x, y = cx + r * math.cos(math.radians(t)), cy + r * math.sin(math.radians(t))
        d.ellipse((x - width / 2, y - width / 2, x + width / 2, y + width / 2), fill=fill)


def gauge_images(g) -> list:
    """One image per level, from empty to full."""
    w, t = g["size"], g["thick"]
    h = t if g["shape"] in FLAT_SHAPES else w
    s = 4 if w * h < 40_000 else 2
    color, track = (*g["color"], 255), (*g["track"], 130)
    # the watch loads every image: fewer levels when they are large
    n = 10 if g["shape"] == "Segments" else max(10, min(20, 4_000_000 // (w * h * 4)))
    out = []
    for i in range(n + 1):
        im = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
        d, f = ImageDraw.Draw(im), i / n
        if g["shape"] == "Bar":
            r = t * s / 2
            d.rounded_rectangle((0, 0, w * s - 1, h * s - 1), r, fill=track)
            if i:
                d.rounded_rectangle((0, 0, max(h, w * f) * s - 1, h * s - 1), r, fill=color)
        elif g["shape"] == "Segments":
            step, gap = w * s / n, max(2, w // 70) * s
            for j in range(n):
                corner = max(0, min(3 * s, (step - gap) / 2, h * s / 2))
                d.rounded_rectangle((j * step, 0, (j + 1) * step - gap, h * s - 1), corner,
                                    fill=color if j < i else track)
        else:
            a, span = (135, 270) if g["shape"] == "Arc" else (-90, 360)
            box = (0, 0, w * s - 1, h * s - 1)
            if span == 360:
                d.arc(box, 0, 360, fill=track, width=t * s)
            else:
                _arc(d, box, a, a + span, t * s, track)
            if i == n and span == 360:
                d.arc(box, 0, 360, fill=color, width=t * s)
            elif i:
                _arc(d, box, a, a + span * f, t * s, color)
        out.append(im.resize((w, h), Image.LANCZOS))
    return out


def _needle(g):
    """(needle, pivot, scale)."""
    r, t, s = g["size"] / 2, g["thick"], 4
    w, tail = max(7, t | 1), round(r * .18)
    long = round(r * .8)
    im = Image.new("RGBA", (w * s, (long + tail) * s), (0, 0, 0, 0))
    d, c, fill = ImageDraw.Draw(im), w * s / 2, (*g["color"], 255)
    d.polygon([(c - s * .8, 0), (c + s * .8, 0), (c + w * s * .32, long * s), (c, (long + tail) * s),
               (c - w * s * .32, long * s)], fill=fill)
    k = w * s / 2 - 1
    d.ellipse((c - k, long * s - k, c + k, long * s + k), fill=fill)
    size = g["size"]
    dial = Image.new("RGBA", (size * s, size * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(dial)
    for i in range(11):
        a = math.radians(135 + 27 * i)
        r1, r2 = (r - 1) * s, (r - (.2 if i % 5 == 0 else .12) * r) * s
        m = size * s / 2
        d.line([(m + r1 * math.cos(a), m + r1 * math.sin(a)), (m + r2 * math.cos(a), m + r2 * math.sin(a))],
               fill=(*g["track"], 255), width=round((3 if i % 5 == 0 else 2) * s))
    return (im.resize((w, long + tail), Image.LANCZOS), (w // 2, long), dial.resize((size, size), Image.LANCZOS))


def gauge_of(meta, act):
    """(key, node, settings) of the ZeppFace gauge of this data, or None."""
    for key in ("ImageProgress", "PointerProgress"):
        node = (act or {}).get(key)
        if node:
            n = node.get("ImageSet", node.get("Pointer", {})).get("ImageIndex")
            if n in meta["gauges"]:
                return key, node, meta["gauges"][n]
    return None


def _gauge_center(key, node, g):
    if key == "PointerProgress":
        return node.get("X", CENTER), node.get("Y", CENTER)
    c = node["Coordinates"][0]
    return c.get("X", 0) + g["size"] / 2, c.get("Y", 0) + (
        g["thick"] if g["shape"] in FLAT_SHAPES else g["size"]) / 2


def set_gauge(face, images, meta, act, g, center=None):
    """Creates or draws again the gauge of this data. Returns its node."""
    g, old = clean_gauge(g), gauge_of(meta, act)
    if old:
        center = _gauge_center(*old)
    want = "PointerProgress" if g["shape"] == "Needle" else "ImageProgress"
    if want in act and not (old and old[0] == want):
        raise ValueError("This data already has a gauge of this type on this screen.")
    if old and old[0] != want:
        del act[old[0]]
    x, y = center
    if want == "PointerProgress":
        im, pivot, dial = _needle(g)
        node = act.setdefault(want, {
            "X": 0, "Y": 0, "Scale": {"Coordinates": {}, "ImageSet": [
                {"LangCode": "All", "ImageSet": {"ImageIndex": 0, "ImagesCount": 1}}]},
            "Pointer": {"Coordinates": {}, "ImageIndex": 0}, "StartAngle": -135.0, "EndAngle": 135.0})
        n = swap(face, images, [node["Pointer"]], [im])
        swap(face, images, [node["Scale"]["ImageSet"][0]["ImageSet"]], [dial])
        node["Pointer"]["Coordinates"] = {"X": pivot[0], "Y": pivot[1]}
        node["X"], node["Y"] = max(1, round(x)), max(1, round(y))
        node["Scale"]["Coordinates"] = {"X": max(0, round(x - g["size"] / 2)), "Y": max(0, round(y - g["size"] / 2))}
    else:
        new = gauge_images(g)
        node = act.setdefault(want, {"Coordinates": [{}], "ImageSet": {"ImageIndex": 0, "ImagesCount": len(new)}})
        n = swap(face, images, [node["ImageSet"]], new)
        node["Coordinates"][0] = {"X": max(0, round(x - new[0].width / 2)), "Y": max(0, round(y - new[0].height / 2))}
    meta["gauges"][n] = g
    drop_orphans(face, images, meta)
    return node


def add_gauge(face, images, meta, idle, kind, g):
    act = activity(face, idle, kind)
    if gauge_of(meta, act):
        raise ValueError("This data already has a gauge on this screen.")
    big = g["shape"] in ("Arc", "Ring") and g["size"] > 300
    return set_gauge(face, images, meta, act, g, (CENTER, CENTER if big else 330))


# ------------------------------------------------------ settings read back from a file
def _clean_style(v) -> dict:
    """Style and language of words."""
    form, lang = OLD_VALUES.get(v["form"], v["form"]), v.get("lang", OLD_LANGUAGE)
    if form not in FORMS or lang not in LANGUAGES:
        raise ValueError("unknown word style")
    return {"form": form, "lang": lang}


def clean_color(c):
    r, g, b = (max(0, min(255, int(v))) for v in c)
    return [r, g, b]


def clean_meta(state) -> dict:
    """Settings of this module; raises an exception if their content cannot be used."""
    marks, words, date = {}, {}, {}
    for k, v in state.get("marks", {}).items():
        marks[int(k)] = {"text": str(v["text"])} if "text" in v else \
            {"icon": str(v["icon"]), "size": int(v["size"]), "color": clean_color(v["color"])}
    for k, v in state.get("words", {}).items():
        if v["kind"] == "weather":
            words[int(k)] = {"kind": "weather", "size": int(v["size"]),
                             "color": clean_color(v["color"]) if v["color"] else None}
        elif v["kind"] in WORD_PARTS:
            words[int(k)] = {"kind": v["kind"], **_clean_style(v), "align": str(v["align"])}
    for k, v in state.get("date", {}).items():
        date[k] = {"parts": [str(p) for p in v["parts"]], **_clean_style(v), "design": int(v["design"]),
                   "weight": int(v["weight"]), "size": int(v["size"]), "color": clean_color(v["color"])}
    return {"marks": marks, "words": words, "date": date,
            "gauges": {int(k): clean_gauge(v) for k, v in state.get("gauges", {}).items()}}
