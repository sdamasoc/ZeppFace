"""
wf_layout.py — widgets of the face editor: preview, element list and settings.
"""
from __future__ import annotations

import tkinter as tk

import wf_builder as wb
import wf_glyphs as wg
import wf_layers as wl
import wf_parts as wp
import zf_ui as ui
from wf_elements import SCREEN, SHOWN_DATA


class EditorLayout:
    """Builds the widgets; the methods they call are in FaceEditor and FaceFiles."""

    # ------------------------------------------------------------ interface
    def _build(self):
        a, bg = self.app, ui.BG
        row = tk.Frame(self, bg=bg)
        row.pack(fill="x")
        a.icon_button(row, "new", "New", "Ctrl+N", self.new).pack(side="left")
        a.icon_button(row, "open", "Open", "Ctrl+O", self.open_bin).pack(side="left", padx=ui.GAP)
        self.save_btn = a.icon_button(row, "save", "Save", "Ctrl+S", self.save)
        self.save_btn.pack(side="left")
        self.redo_btn = a.icon_button(row, "redo", "Redo", "Ctrl+Y", self.redo)
        self.redo_btn.pack(side="right", padx=(ui.GAP, 0))
        self.undo_btn = a.icon_button(row, "undo", "Undo", "Ctrl+Z", self.undo)
        self.undo_btn.pack(side="right")
        self.canvas = tk.Canvas(self, width=SCREEN, height=SCREEN, bg=bg,
                                highlightthickness=0, cursor="hand2", takefocus=1)
        self.canvas.pack(pady=(12, 8))
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        for ev in ("<FocusIn>", "<FocusOut>"):
            self.canvas.bind(ev, lambda e: self._draw_soon())
        row = tk.Frame(self, bg=bg)
        row.pack(fill="x")
        self.name_lbl = a.label(row, "", size=11, bold=True, anchor="w")
        self.name_lbl.pack(side="left")
        a.check(row, "Idle screen", self.idle, self.switch_screen).pack(side="right")
        self.info = a.label(self, "", fg=ui.DIM, justify="left", anchor="w", wraplength=SCREEN)
        self.info.pack(fill="x", pady=(2, 0))

        # bottom of the column: the only accent-colored action of the window
        self.install_btn = a.button(self, "Install on Watch", self.install, "Primary")
        self.install_btn.pack(side="bottom", fill="x", ipady=3)
        opts = tk.Frame(self, bg=bg)
        opts.pack(side="bottom", fill="x", pady=(0, 12))
        a.label(opts, "Model").pack(side="left")
        self.device = a.combo(opts, ["GTR 2e", "GTR 2"], 8, self._set_info)
        self.device.pack(side="left", padx=(6, 18))
        a.label(opts, "Face number").pack(side="left")
        self.wf_id = a.spin(opts, 1, 0xFFFF, "", self._set_info, width=6)
        self.wf_id.pack(side="left", padx=6)

        right = self.panel
        head = tk.Frame(right, bg=bg)
        head.pack(fill="x")
        a.label(head, "Elements", size=11, bold=True).pack(side="left")
        self.add_btn = a.button(head, "Add…", self.add)
        self.add_btn.pack(side="right", padx=ui.GAP)

        # settings first (fixed height): the list takes the space left
        outer, p = a.card(right)
        outer.pack(side="bottom", fill="x")
        row = tk.Frame(p, bg=ui.CARD)
        row.pack(fill="x")
        self.sel_lbl = a.label(row, "", size=11, bold=True)
        self.sel_lbl.pack(side="left")
        self.del_btn = a.button(row, "Delete", self.delete, "Danger")
        self.del_btn.pack(side="right")
        row = tk.Frame(p, bg=ui.CARD)
        row.pack(fill="x", pady=(8, 0))
        a.label(row, "X").pack(side="left")
        self.x = a.spin(row, 0, 454, 0, self._apply_xy)
        self.x.pack(side="left", padx=(6, 14))
        a.label(row, "Y").pack(side="left")
        self.y = a.spin(row, 0, 454, 0, self._apply_xy)
        self.y.pack(side="left", padx=(6, 14))
        self.warn_lbl = a.label(row, "", fg=ui.WARN)
        self.warn_lbl.pack(side="left")

        # settings of the element; the space is reserved so that nothing jumps
        zone = tk.Frame(p, bg=ui.CARD, height=152)
        zone.pack(fill="x", pady=(10, 0))
        zone.pack_propagate(False)
        self.styles = {k: tk.Frame(zone, bg=ui.CARD) for k in (
            "bg", "hand", "digit", "word", "time", "frame", "track", "icon", "weather", "gauge")}
        f = self.styles["bg"]
        row = tk.Frame(f, bg=ui.CARD)
        row.pack(fill="x")
        a.label(row, "Gradient").pack(side="left")
        self.preset = a.combo(row, [x[0] for x in wb.PRESETS], 11, lambda: self.set_preset(self.preset.current()))
        self.preset.pack(side="left", padx=(6, 14))
        a.button(row, "Photo…", self.photo).pack(side="left")
        self.crop_btn = a.button(row, "Reframe…", self.recrop)
        self.crop_btn.pack(side="left", padx=ui.GAP)
        row = tk.Frame(f, bg=ui.CARD)
        row.pack(fill="x", pady=(10, 0))
        a.label(row, "Darkening").pack(side="left")
        self.dim = a.scale(row, 0, 80, 0, self._dim_moved, length=220)
        self.dim.pack(side="left", padx=10)
        self.dim_lbl = a.label(row, "", fg=ui.DIM, width=5, anchor="w")
        self.dim_lbl.pack(side="left")
        f = self.styles["hand"]
        a.label(f, "Hand style").pack(side="left", anchor="n", pady=8)
        self.hand_style = a.combo(f, wb.HAND_STYLES, 11, lambda: self.set_hands(style=self.hand_style.current()))
        self.hand_style.pack(side="left", padx=(6, 14), anchor="n")
        a.button(f, "Color…", self.pick_hands).pack(side="left", anchor="n")
        self.font, self.weight, self.size = self._font_row(self.styles["digit"], 8, self._apply_font)
        self._build_time(self.styles["time"])
        self._build_word(self.styles["word"])
        self._build_frame(self.styles["frame"])
        self._build_track(self.styles["track"])
        self._build_icon(self.styles["icon"])
        self._build_weather(self.styles["weather"])
        self._build_gauge(self.styles["gauge"])
        self.sign_row = row = tk.Frame(zone, bg=ui.CARD)
        a.label(row, "Unit").pack(side="left")
        self.unit = a.combo(row, wp.UNITS, 8, self._apply_signs, editable=True)
        self.unit.pack(side="left", padx=(6, 14))
        self.icon_box = tk.Frame(row, bg=ui.CARD)
        self.icon_box.pack(side="left")
        a.label(self.icon_box, "Icon").pack(side="left")
        self.sign_icon = a.combo(self.icon_box, ["none"] + [n for n, _ in wg.ICONS], 16, self._apply_signs)
        self.sign_icon.pack(side="left", padx=6)

        self.text_row = row = tk.Frame(zone, bg=ui.CARD)
        a.label(row, "Spacing").pack(side="left")
        self.spacing = a.spin(row, -100, 100, 0, self._apply_text)
        self.spacing.pack(side="left", padx=(6, 14))
        a.label(row, "Alignment").pack(side="left")
        self.align = a.combo(row, wb.ALIGNMENTS, 7, self._apply_text)
        self.align.pack(side="left", padx=(6, 14))
        self.pad = tk.BooleanVar(value=False)
        self.pad_btn = a.check(row, "Leading zeros", self.pad, self._apply_text)
        self.pad_btn.pack(side="left")
        self.kind_row = row = tk.Frame(zone, bg=ui.CARD)
        a.label(row, "Data shown").pack(side="left")
        self.kind = a.combo(row, SHOWN_DATA, 24, self._apply_kind)
        self.kind.pack(side="left", padx=6)

        row = tk.Frame(p, bg=ui.CARD)
        row.pack(fill="x", pady=(10, 6))
        self.img_btns = [a.button(row, "Recolor…", self.recolor),
                         a.button(row, "Hue…", self.hue_one)]
        for b in self.img_btns:
            b.pack(side="left", padx=(0, ui.GAP))
        self.img_lbl = a.label(row, "", fg=ui.DIM, justify="left", wraplength=270, anchor="w")
        self.img_lbl.pack(side="left", padx=(6, 0), fill="x", expand=True)
        self.strip = tk.Canvas(p, height=62, bg=ui.FIELD, highlightthickness=0)
        self.strip.pack(fill="x")
        a.scroll(p, self.strip, "horizontal").pack(fill="x")

        outer, lf = a.card(right, pad=8)
        outer.pack(fill="both", expand=True, pady=(10, 12))
        self.listbox = tk.Listbox(lf, bg=ui.CARD, fg=ui.TEXT, selectbackground=ui.SELECT, selectforeground="#ffffff",
                                  bd=0, highlightthickness=1, highlightbackground=ui.CARD, highlightcolor=ui.FOCUS,
                                  font=("Segoe UI", 10), activestyle="none", exportselection=False, height=5)
        a.scroll(lf, self.listbox).pack(side="right", fill="y")
        self.listbox.pack(side="left", fill="both", expand=True)
        self.listbox.bind("<<ListboxSelect>>", lambda e: self._select_from_list())
        for widget in (self.listbox, self.canvas):
            widget.bind("<Delete>", lambda e: self.delete())
        self._show_properties()

    def _font_row(self, parent, smallest, cmd):
        """Font, weight and size row."""
        a = self.app
        row = tk.Frame(parent, bg=ui.CARD)
        row.pack(fill="x")
        a.label(row, "Font").pack(side="left")
        font = a.combo(row, wb.FONT_DESIGNS, 8, cmd)
        font.pack(side="left", padx=(6, ui.GAP))
        weight = a.combo(row, wb.FONT_WEIGHTS, 8, cmd)
        weight.pack(side="left", padx=(0, 14))
        a.label(row, "Size").pack(side="left")
        size = a.spin(row, smallest, 150, 30, cmd)
        size.pack(side="left", padx=6)
        return font, weight, size

    def _build_time(self, f):
        a = self.app
        row = tk.Frame(f, bg=ui.CARD)
        row.pack(fill="x", pady=(0, 8))
        a.label(row, "Separator").pack(side="left")
        self.sep = a.combo(row, wl.SEPARATORS, 8, self._apply_time, editable=True)
        self.sep.pack(side="left", padx=(6, 14))
        self.seconds = tk.BooleanVar(value=False)
        a.check(row, "Seconds", self.seconds, self._apply_time).pack(side="left")
        self.t_font, self.t_weight, self.t_size = self._font_row(f, 12, self._apply_time)

    def _build_word(self, f):
        a = self.app
        self.w_font, self.w_weight, self.w_size = self._font_row(f, 8, self._apply_words)
        row = tk.Frame(f, bg=ui.CARD)
        row.pack(fill="x", pady=(8, 0))
        a.label(row, "Style").pack(side="left")
        self.form = a.combo(row, wp.FORMS, 11, self._apply_words)
        self.form.pack(side="left", padx=(6, 14))
        a.label(row, "Language").pack(side="left")
        self.lang = a.combo(row, wp.LANGUAGES, 8, self._apply_words)
        self.lang.pack(side="left", padx=6)

    def _build_icon(self, f):
        a = self.app
        a.label(f, "Icon").pack(side="left")
        self.icon_name = a.combo(f, [n for n, _ in wg.ICONS], 16, self._apply_icon)
        self.icon_name.pack(side="left", padx=(6, 14))
        a.label(f, "Size").pack(side="left")
        self.icon_size = a.spin(f, 8, 200, 30, self._apply_icon)
        self.icon_size.pack(side="left", padx=(6, 14))
        self.icon_color = a.swatch(f, "#ffffff", self.recolor)
        self.icon_color.pack(side="left")

    def _build_weather(self, f):
        a = self.app
        a.label(f, "Size").pack(side="left")
        self.wx_size = a.spin(f, 16, 200, 60, self._apply_weather)
        self.wx_size.pack(side="left", padx=(6, 14))
        self.wx_mono = tk.BooleanVar(value=False)
        a.check(f, "Single color", self.wx_mono, self._apply_weather).pack(side="left", padx=(0, 10))
        self.wx_color = a.swatch(f, "#ffffff", self.recolor)
        self.wx_color.pack(side="left")

    def _build_gauge(self, f):
        a = self.app
        row = tk.Frame(f, bg=ui.CARD)
        row.pack(fill="x")
        a.label(row, "Shape").pack(side="left")
        self.g_shape = a.combo(row, wp.SHAPES, 9, self._apply_gauge)
        self.g_shape.pack(side="left", padx=(6, 14))
        a.label(row, "Size").pack(side="left")
        self.g_size = a.spin(row, 30, 454, 160, self._apply_gauge)
        self.g_size.pack(side="left", padx=(6, 14))
        a.label(row, "Thickness").pack(side="left")
        self.g_thick = a.spin(row, 2, 60, 12, self._apply_gauge)
        self.g_thick.pack(side="left", padx=6)
        row = tk.Frame(f, bg=ui.CARD)
        row.pack(fill="x", pady=(8, 0))
        self.g_colors = {}
        for key, text in (("color", "Fill"), ("track", "Track")):
            a.label(row, text).pack(side="left")
            self.g_colors[key] = a.swatch(row, "#ffffff", lambda k=key, t=text: self.pick_gauge(k, t))
            self.g_colors[key].pack(side="left", padx=(6, 14))

    def _build_track(self, f):
        a = self.app
        self.track_spins = {}
        row = tk.Frame(f, bg=ui.CARD)
        row.pack(fill="x")
        for key, text in (("w", "Width"), ("h", "Height"), ("thick", "Line")):
            a.label(row, text).pack(side="left")
            self.track_spins[key] = a.spin(row, *wl.LIMITS[key], 0, self._apply_frame)
            self.track_spins[key].pack(side="left", padx=(6, 14))
        row = tk.Frame(f, bg=ui.CARD)
        row.pack(fill="x", pady=(8, 0))
        a.label(row, "Color").pack(side="left")
        self.track_color = a.swatch(row, "#ffffff", lambda: self.pick_frame("color", "Track color"))
        self.track_color.pack(side="left", padx=(6, 14))
        a.label(row, "Opacity").pack(side="left")
        self.track_dim = a.scale(row, 0, 100, 0, self._opacity_moved, length=110)
        self.track_dim.pack(side="left", padx=(6, 14))
        self.track_ends = tk.BooleanVar(value=True)
        a.check(row, "Start and finish", self.track_ends, self._apply_frame).pack(side="left")
        row = tk.Frame(f, bg=ui.CARD)
        row.pack(fill="x", pady=(8, 0))
        a.button(row, "Other GPX File…", self.change_track).pack(side="left")
        self.track_lbl = a.label(row, "", fg=ui.DIM)
        self.track_lbl.pack(side="left", padx=10)

    def _build_frame(self, f):
        a = self.app
        self.frame_spins, self.frame_colors = {}, {}
        row = tk.Frame(f, bg=ui.CARD)
        row.pack(fill="x")

        def spin(parent, text, key):
            a.label(parent, text).pack(side="left")
            s = a.spin(parent, *wl.LIMITS[key], 0, self._apply_frame)
            s.pack(side="left", padx=(6, 14))
            self.frame_spins[key] = s

        def swatch(parent, key, title):
            b = a.swatch(parent, "#000000", lambda: self.pick_frame(key, title))
            b.pack(side="left", padx=(6, 14))
            self.frame_colors[key] = b
        spin(row, "Width", "w")
        spin(row, "Height", "h")
        spin(row, "Radius", "radius")
        row = tk.Frame(f, bg=ui.CARD)
        row.pack(fill="x", pady=(8, 0))
        a.label(row, "Fill").pack(side="left")
        swatch(row, "color", "Frame fill color")
        a.label(row, "Opacity").pack(side="left")
        self.frame_dim = a.scale(row, 0, 100, 0, self._opacity_moved, length=110)
        self.frame_dim.pack(side="left", padx=(6, 14))
        spin(row, "Border", "border")
        swatch(row, "border_color", "Border color")
        self.carry = tk.BooleanVar(value=True)
        a.check(f, "Also move the elements lying on it", self.carry,
                 lambda: None).pack(anchor="w", pady=(6, 0))
