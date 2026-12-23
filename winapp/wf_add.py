"""
wf_add.py — "Add Element" dialog: categories, elements, settings and preview.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import colorchooser

from PIL import Image, ImageTk

import wf_builder as wb
import wf_crop
import wf_format as wf
import wf_glyphs as wg
import wf_layers as wl
import wf_parts as wp
import zf_ui as ui

UNSURE = "Data provided by the format, not checked on a GTR 2e yet."
TEXT = ["size", "font", "weight", "color"]
DATA = ["unit", "icon", *TEXT]
ON_STATE = "Only visible depending on the state of the watch."
FROM_PHONE = "The weather comes from the phone."
# category -> [(name, key, settings shown, note)]
CATALOG = [
    ("Time", [
        ("Digital time", "time", ["sep", "seconds", *TEXT], ""),
        ("Hour and minute hands", "hands:main", ["color"], ""),
        ("Second hand", "hands:seconds", ["color"], "")]),
    ("Date", [
        ("Weekday, day and month", "date:week,Day,month", ["form", "lang", *TEXT], ""),
        ("Day and month", "date:Day,month", ["form", "lang", *TEXT], ""),
        ("Day, month and year", "date:Day,month,Year", ["form", "lang", *TEXT], ""),
        ("Weekday", "date:week", ["form", "lang", *TEXT], ""),
        ("Day (digits)", "date:Day", TEXT, ""),
        ("Month (word)", "date:month", ["form", "lang", *TEXT], ""),
        ("Month (digits)", "date:Month", TEXT, ""),
        ("Year", "date:Year", TEXT, "")]),
    ("Activity and health", [
        ("Steps", "data:Steps", DATA, ""),
        ("Distance", "data:Distance", DATA, ""),
        ("Calories", "data:Calories", DATA, ""),
        ("Heart rate", "data:HeartRate", DATA, ""),
        ("Stress", "data:Stress", DATA, ""),
        ("PAI", "data:PAI", DATA, ""),
        ("Standing hours", "data:StandUp", DATA, "")]),
    ("Weather and environment", [
        ("Icon and temperature", "data:Weather", ["unit", *TEXT], FROM_PHONE),
        ("Temperature", "data:Weather+", ["unit", *TEXT], FROM_PHONE),
        ("Weather icon", "weather", ["size", "mono", "color"], FROM_PHONE),
        ("Lowest temperature", "data:Weather/Min", ["unit", *TEXT], UNSURE),
        ("Highest temperature", "data:Weather/Max", ["unit", *TEXT], UNSURE),
        ("Sunrise", "data:Sunrise/Min", DATA, ""),
        ("Sunset", "data:Sunrise/Max", DATA, ""),
        ("Humidity", "data:Humidity", DATA, ""),
        ("UV index", "data:UVindex", DATA, ""),
        ("Wind", "data:WindForce", DATA, ""),
        ("Air quality", "data:AirQuality", DATA, UNSURE),
        ("Altitude", "data:Altitude", DATA, UNSURE),
        ("Pressure", "data:AirPressure", DATA, "")]),
    ("Gauges", [(n, "gauge", ["data", "shape", "size", "thick", "color"], "") for n in wp.SHAPES]),
    ("Watch status", [
        ("Battery", "data:Battery", DATA, ""),
        ("Bluetooth", "status:Bluetooth", ["size", "color"], ON_STATE),
        ("Alarm", "status:Alarm", ["size", "color"], ON_STATE),
        ("Do not disturb", "status:DoNotDisturb", ["size", "color"], ON_STATE),
        ("Lock", "status:Lock", ["size", "color"], ON_STATE)]),
    ("Decoration", [
        ("Frame", "frame", ["color"], ""),
        ("GPX track", "track", ["file", "thick", "color"], "Fixed image: it does not change with your next outings.")]),
]
GAUGES = [("Battery", "Battery"), ("Steps", "Steps"), ("Calories", "Calories"), ("Heart rate", "HeartRate"),
          ("Standing hours", "StandUp"), ("PAI", "PAI"), ("Stress", "Stress")]
SIZES = {"time": 60, "weather": 70, "gauge": 160, "status": 30}
RANGES = {"gauge": (30, 454), "weather": (16, 200), "status": (8, 200)}
SHOW = 250                      # preview, in pixels


class AddDialog:
    def __init__(self, editor):
        self.ed, self.app = editor, editor.app
        a, last = self.app, self.app.style
        self.win, body = a.dialog("Add Element", editor.add_btn)
        self.colors = {"text": tuple(last.digit_color), "frame": tuple(wl.FRAME["color"]),
                       "gauge": tuple(wp.GAUGE["color"]), "track": tuple(wl.TRACK["color"])}
        self.track, self.job, self.items = None, None, []
        self.sizes = dict(SIZES)                # last size typed for each group
        self.categories = self._list(body, 24, [t for t, _ in CATALOG], self._category_changed)
        self.names = self._list(body, 26, [], self._item_changed)

        mid = tk.Frame(body, bg=ui.CARD, width=290, height=330)
        mid.pack(side="left", fill="y", padx=(16, 16))
        mid.grid_propagate(False)
        mid.columnconfigure(1, weight=1)
        self.rows, self.mid = {}, mid
        soon = self._soon
        self.file = self._line("file", "File", lambda p: a.button(p, "Choose…", self._pick_file))
        self.data = self._line("data", "Data", lambda p: a.combo(p, [n for n, _ in GAUGES], 20, soon))
        self.shape = self._line("shape", "Shape", lambda p: a.combo(p, wp.SHAPES, 12, soon))
        self.sep = self._line("sep", "Separator", lambda p: a.combo(p, wl.SEPARATORS, 10, soon, editable=True))
        self.seconds = tk.BooleanVar(value=True)
        self._line("seconds", "Seconds", lambda p: a.check(p, "Show seconds", self.seconds, soon))
        self.form = self._line("form", "Style", lambda p: a.combo(p, wp.FORMS, 12, soon))
        self.lang = self._line("lang", "Language", lambda p: a.combo(p, wp.LANGUAGES, 12, soon))
        self.unit = self._line("unit", "Unit", lambda p: a.combo(p, wp.UNITS, 10, soon, editable=True))
        self.icon = self._line("icon", "Icon", lambda p: a.combo(p, ["none"] + [n for n, _ in wg.ICONS], 18, soon))
        self.size = self._line("size", "Size", lambda p: a.spin(p, 12, 150, 30, soon))
        self.thick = self._line("thick", "Thickness", lambda p: a.spin(p, 1, 60, 12, soon))
        self.font = self._line("font", "Font", lambda p: a.combo(p, wb.FONT_DESIGNS, 12, soon))
        self.weight = self._line("weight", "Weight", lambda p: a.combo(p, wb.FONT_WEIGHTS, 12, soon))
        self.mono = tk.BooleanVar(value=False)
        self._line("mono", "Tint", lambda p: a.check(p, "Single color", self.mono, soon))
        self.swatch = self._line("color", "Color", lambda p: a.swatch(p, self.colors["text"], self._pick_color))
        for w in (self.unit, self.sep, self.size, self.thick):
            w.bind("<KeyRelease>", lambda e: soon())
        self.data.current(0)
        self.sep.set(":")
        self.form.current(0)
        self.lang.set(last.language)
        self.font.current(last.font_design)
        self.weight.current(last.font_weight)

        right = tk.Frame(body, bg=ui.CARD)
        right.pack(side="left", fill="y")
        self.view = tk.Canvas(right, width=SHOW, height=SHOW, bg=ui.CARD, highlightthickness=0)
        self.view.pack()
        self.note = a.label(right, "", fg=ui.DIM, justify="left", anchor="nw", wraplength=SHOW, height=4)
        self.note.pack(fill="x", pady=(10, 0))
        row = tk.Frame(right, bg=ui.CARD)
        row.pack(side="bottom", fill="x")
        self.ok = a.button(row, "Add", self._add, "Primary")
        self.ok.pack(side="right")
        a.button(row, "Cancel", self.win.destroy).pack(side="right", padx=ui.GAP)
        self.win.bind("<Return>", lambda e: self._add())
        self.win.bind("<Destroy>", self._closed)
        self.categories.selection_set(0)
        self._category_changed()
        a.open_dialog(self.win, self.categories)

    # ------------------------------------------------------------ interface
    def _list(self, parent, width, values, cmd):
        box = tk.Listbox(parent, width=width, height=14, bg=ui.FIELD, fg=ui.TEXT, selectbackground=ui.SELECT,
                         selectforeground="#ffffff", bd=0, highlightthickness=1, highlightbackground=ui.FIELD,
                         highlightcolor=ui.FOCUS, font=("Segoe UI", 10), activestyle="none", exportselection=False)
        box.pack(side="left", fill="y", padx=(0, ui.GAP))
        for v in values:
            box.insert("end", " " + v)
        box.bind("<<ListboxSelect>>", lambda e: cmd())
        return box

    def _line(self, key, text, make):
        lbl, box = self.app.label(self.mid, text), tk.Frame(self.mid, bg=ui.CARD)
        w = make(box)
        w.pack(anchor="w")
        self.rows[key] = (lbl, box)
        return w

    def choose(self, category, name):
        """Chooses an element by name."""
        for box, values, wanted in ((self.categories, [t for t, _ in CATALOG], category),
                                    (self.names, [i[0] for i in dict(CATALOG)[category]], name)):
            box.selection_clear(0, "end")
            box.selection_set(values.index(wanted))
            box.event_generate("<<ListboxSelect>>")
            (self._category_changed if box is self.categories else self._item_changed)()

    def _category_changed(self):
        sel = self.categories.curselection()
        if not sel:
            return
        self.items = CATALOG[sel[0]][1]
        self.names.delete(0, "end")
        for i in self.items:
            self.names.insert("end", " " + i[0])
        self.names.selection_set(0)
        self._item_changed()

    @property
    def item(self):
        return self.items[(self.names.curselection() or (0,))[0]]

    @property
    def group(self):
        return self.item[1].partition(":")[0]

    def _palette(self):
        return self.group if self.group in self.colors else "text"

    def _item_changed(self):
        if not self.names.curselection():
            return
        name, key, fields, _ = self.item
        if key.startswith("data:"):
            unit, icon, _n = wp.DEFAULTS[self._what()]
            if key == "data:Sunrise/Max":
                icon = "sunset"
            self.unit.set(unit or "none")
            self.icon.set(wg.ICON_NAME.get(icon, "none"))
        self.size.configure(from_=self._range()[0], to=self._range()[1])
        self.ed._put(self.size, self.sizes.get(self.group, 30))
        self.ed._put(self.thick, wl.TRACK["thick"] if key == "track" else wp.GAUGE["thick"])
        if self.group == "gauge":
            self.shape.set(name)
            idle, taken = self.ed.idle.get(), self.data.current()
            free = [i for i, (_, k) in enumerate(GAUGES) if not wp.gauge_of(
                self.ed.meta, wp.activity(self.ed.face, idle, k, create=False))]
            if free and taken not in free:
                self.data.current(free[0])
        self.swatch.set_color(self.colors[self._palette()])
        for i, (k, pair) in enumerate(self.rows.items()):
            for col, w in enumerate(pair):
                if k in fields:
                    w.grid(row=i, column=col, sticky="w", padx=(0, 14) if col == 0 else 0, pady=4)
                else:
                    w.grid_remove()
        self._refresh()

    def _what(self):
        return self.item[1].partition(":")[2].partition("/")[0].rstrip("+")

    def _range(self):
        return RANGES.get(self.group, (12, 150))

    def _pick_color(self):
        c = colorchooser.askcolor(self.swatch.color, parent=self.win)[0]
        if c:
            self.colors[self._palette()] = tuple(int(v) for v in c)
            self.swatch.set_color(self.colors[self._palette()])
            self._soon()

    def _pick_file(self):
        try:
            track = self.ed.read_track(self.win)
        except ValueError as exc:
            self._say(str(exc), bad=True)
            return
        if track:
            self.track = track
            self._refresh()

    # -------------------------------------------------------------- settings
    def _number(self, spin, lo, hi, what):
        """Number typed; flags the field if it is not valid."""
        spin.state(["!invalid"])
        try:
            v = int(spin.get())
            if lo <= v <= hi:
                return v
        except ValueError:
            pass
        spin.state(["invalid"])
        raise ValueError(f"{what} must be a number from {lo} to {hi}.")

    def _options(self):
        """(key, settings) of the chosen element. Raises ValueError if an input is invalid."""
        _, key, fields, _ = self.item
        self.size.state(["!invalid"])
        self.thick.state(["!invalid"])
        o = {"color": list(self.colors[self._palette()]),
             "design": self.font.current(), "weight": self.weight.current()}
        if "size" in fields:
            o["size"] = self.sizes[self.group] = self._number(self.size, *self._range(), "The size")
        if "thick" in fields:
            o["thick"] = self._number(self.thick, *((2, 60) if self.group == "gauge" else (1, 30)),
                                      "The thickness")
        o.update(sep=wl.clean_separator(self.sep.get()), seconds=self.seconds.get(),
                 form=self.form.get(), lang=self.lang.get(),
                 mono=self.mono.get(), shape=self.shape.get(), data=GAUGES[self.data.current()][1])
        if "unit" in fields:
            o["unit"] = wp.clean_unit(self.unit.get())
        if "icon" in fields:
            o["icon"] = dict(wg.ICONS).get(self.icon.get(), "")
        o["weather"] = key == "data:Weather"
        if key == "track":
            if not self.track:
                raise LookupError("Choose a .gpx file, exported for example from Zepp or Strava.")
            o.update(self.track)
        return key.rstrip("+"), o

    # --------------------------------------------------------------- preview
    def _soon(self):
        if self.job:
            self.win.after_cancel(self.job)
        self.job = self.win.after(120, self._refresh)

    def _closed(self, ev):
        if ev.widget is self.win and self.job:
            self.win.after_cancel(self.job)
            self.job = None

    def _say(self, text, bad=False):
        self.note.configure(text=f"⚠ {text}" if bad else text, fg=ui.BAD if bad else ui.DIM)

    def _refresh(self):
        self.job = None
        ed, idle = self.ed, self.ed.idle.get()
        face, images, frames, note, ready = ed.face, ed.images, ed.meta["frames"], self.item[3], True
        bad, meta, is_new, boxes = False, None, None, {}
        try:
            key, o = self._options()
            face, images, meta, is_new = ed.made(key, o)
            frames = meta["frames"]
            if key == "track":
                note = f"{o['name'][:40]} · {o['km']:.1f} km\n{note}"
            elif key.startswith("date:") and "," in key and wp.date_parts(ed.face, idle):
                note = "Replaces the date already on screen."
        except LookupError as exc:              # a choice is missing: not an error
            note, ready = str(exc.args[0]), False
        except ValueError as exc:
            note, ready, bad = str(exc), False, True
        self._say(note, bad)
        self.ok.configure(state="normal" if ready else "disabled")
        # `boxes`: the preview also shows the status icons
        im = wf.render(face, wl.flatten(images, frames), idle, boxes).convert("RGB").resize((SHOW, SHOW), Image.LANCZOS)
        back = Image.new("RGB", im.size, ui.CARD)
        self.photo = ImageTk.PhotoImage(Image.composite(im, back, wf_crop.circle(SHOW, SHOW / 2)), master=self.win)
        self.view.delete("all")
        self.view.create_image(0, 0, anchor="nw", image=self.photo)
        self.view.create_oval(1, 1, SHOW - 2, SHOW - 2, outline="#39445a")
        where = ed.where(face, meta, boxes, is_new) if is_new else None
        if where:                               # marks the new element
            self.view.create_rectangle(*(v * SHOW / 454 for v in where), outline=ui.FOCUS, dash=(3, 3))

    def _add(self):
        try:
            key, o = self._options()
            self.ed.add_element(key, o)
        except (LookupError, ValueError) as exc:
            self._say(str(exc.args[0]), bad=True)
            return
        last = self.app.style
        last.font_design, last.font_weight = self.font.current(), self.weight.current()
        last.digit_color, last.language = self.colors["text"], self.lang.get()
        self.win.destroy()
