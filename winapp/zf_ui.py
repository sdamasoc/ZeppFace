"""
zf_ui.py — look of ZeppFace: colors, buttons, fields and dialogs.

Rules followed everywhere:
- a single accent-colored action per screen, the others stay neutral;
- keyboard focus always visible, feedback on hover and press;
- errors shown under the field they are about;
- blocks are separated by space, without lines.
"""
from __future__ import annotations

import sys
import tkinter as tk
from tkinter import messagebox, ttk

from PIL import Image, ImageDraw, ImageFont, ImageTk

BG = "#111318"
CARD = "#1a1e27"
FIELD = "#0d0f14"
RAISED = "#272d3a"              # neutral buttons
HOVER = "#323a4a"
PRESSED = "#202531"
BORDER = "#465068"
TEXT = "#eceef4"
DIM = "#a3abbd"                 # secondary text: contrast > 4.5 on every background
OFF = "#6b7489"                 # unavailable commands
ACCENT = "#2f6df6"
ACCENT_HOVER = "#2660e0"
ACCENT_PRESSED = "#1f52c4"
FOCUS = "#8fb3ff"
SELECT = "#2a3c66"              # chosen row: softened accent
WARN = "#ffb454"
BAD = "#ff9d94"
GOOD = "#7ee2a8"

APP_NAME = "ZeppFace"
ICON_FONT = "segmdl2.ttf"       # Segoe MDL2 Assets, part of Windows 10 and 11
ICONS = {"new": "\ue7c3", "open": "\ued25", "save": "\ue74e", "undo": "\ue7a7", "redo": "\ue7a6"}

FONT = ("Segoe UI", 9)
BOLD = ("Segoe UI Semibold", 9)
TITLE = ("Segoe UI Semibold", 11)
GAP = 8                         # between commands of the same group
SURFACES = {BG: "Base", CARD: "Card", FIELD: "Field"}


def _tile(fill, outline=None, size=96, radius=7, inset=0.0, ring=None):
    """Stretchable rounded rectangle (corners intact), drawn at 4× and then reduced.

    Tk repeats the center of the image to fill the area: too small an image would
    mean thousands of copies and a slow display, hence these sizes."""
    s = 4
    im = Image.new("RGBA", (size * s, size * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    def box(m, color, r):
        if color:
            d.rounded_rectangle((m * s, m * s, (size - m) * s - 1, (size - m) * s - 1), max(0, r) * s, fill=color)
    if ring:                    # focus ring, separated from the button by a dark edge
        box(0, ring, radius + 1)
        box(2, outline or fill, radius - 1)
        box(3 if outline else 2, fill, radius - 2)
    else:
        box(inset, outline or fill, radius)
        if outline:
            box(inset + 1, fill, radius - 1)
    return im.resize((size, size), Image.LANCZOS)


def _draw(size, fn):
    s = 4
    im = Image.new("RGBA", (size[0] * s, size[1] * s), (0, 0, 0, 0))
    fn(ImageDraw.Draw(im), s)
    return im.resize(size, Image.LANCZOS)


def _chevron(color, up=False, w=9, h=5, pad=(0, 0)):
    def fn(d, s):
        x, y = pad
        a, b = (y + h - 1, y + 1) if up else (y + 1, y + h - 1)
        d.line([((x + 1) * s, a * s), ((x + w / 2) * s, b * s), ((x + w - 1) * s, a * s)],
               fill=color, width=round(1.5 * s), joint="curve")
    return _draw((w + 2 * pad[0], h + 2 * pad[1]), fn)


def _checkbox(fill, outline, mark=None, ring=None):
    def fn(d, s):
        if ring:
            d.rounded_rectangle((0, 0, 20 * s - 1, 20 * s - 1), 6 * s, fill=ring)
        d.rounded_rectangle((2 * s, 2 * s, 18 * s - 1, 18 * s - 1), 4 * s, fill=outline)
        d.rounded_rectangle((3 * s, 3 * s, 17 * s - 1, 17 * s - 1), 3 * s, fill=fill)
        if mark:
            d.line([(6 * s, 10.3 * s), (9 * s, 13.2 * s), (14.2 * s, 7 * s)], fill=mark,
                   width=2 * s, joint="curve")
    return _draw((20, 20), fn)


def _knob(fill, ring=None):
    def fn(d, s):
        if ring:
            d.ellipse((0, 0, 18 * s - 1, 18 * s - 1), fill=ring)
        d.ellipse((2 * s, 2 * s, 16 * s - 1, 16 * s - 1), fill=fill)
    return _draw((18, 18), fn)


def _icon(name, color, size=18):
    """Icon of the Windows symbol font, or None if the font is missing."""
    try:
        font = ImageFont.truetype(ICON_FONT, size * 4)
    except OSError:
        return None
    return _draw((size, size), lambda d, s: d.text((size * s / 2, size * s / 2), ICONS[name], font=font, fill=color,
                                                   anchor="mm"))


class Tooltip:
    """Short text shown when the pointer or the keyboard stays on a widget."""

    DELAY = 500                 # ms

    def __init__(self, widget, text):
        self.widget, self.text, self.window, self._job = widget, text, None, None
        for event in ("<Enter>", "<FocusIn>"):
            widget.bind(event, self._plan, add="+")
        for event in ("<Leave>", "<FocusOut>", "<ButtonPress>", "<Destroy>"):
            widget.bind(event, self.hide, add="+")

    def _plan(self, _event=None):
        self.hide()
        self._job = self.widget.after(self.DELAY, self.show)

    def show(self):
        self.hide()
        w = self.window = tk.Toplevel(self.widget, bg=BORDER)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        tk.Label(w, text=self.text, bg=RAISED, fg=TEXT, font=FONT, padx=8, pady=4).pack(padx=1, pady=1)
        w.geometry(f"+{self.widget.winfo_rootx()}+{self.widget.winfo_rooty() + self.widget.winfo_height() + 6}")

    def hide(self, _event=None):
        if self._job:
            self.widget.after_cancel(self._job)
            self._job = None
        if self.window:
            self.window.destroy()
            self.window = None


def hex_color(color) -> str:
    return "#%02x%02x%02x" % tuple(color)


def shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


class Kit:
    """Widget factories, to be mixed into the main window (tk.Tk)."""

    def setup_style(self):
        self._art = []
        st = self.ttk_style = ttk.Style(self)
        st.theme_use("clam")

        def pic(im):
            ph = ImageTk.PhotoImage(im, master=self)
            self._art.append(ph)
            return ph

        def element(name, default, *states, **kw):
            if isinstance(kw.get("border"), int):       # the image size is not a minimum
                kw.setdefault("width", 2 * kw["border"])
                kw.setdefault("height", 2 * kw["border"])
            kw.setdefault("padding", 0)         # otherwise the border adds to the margins of the style
            st.element_create(name, "image", pic(default), *[(*s[:-1], pic(s[-1])) for s in states], **kw)

        kinds = {"Neutral": (RAISED, HOVER, PRESSED), "Primary": (ACCENT, ACCENT_HOVER, ACCENT_PRESSED)}
        for kind, (base, over, down) in kinds.items():
            element(f"{kind}.face", _tile(base), ("disabled", _tile(CARD, "#2b3140")),
                    ("pressed", _tile(down, inset=.8)), ("focus", "active", _tile(over, ring=FOCUS)),
                    ("focus", _tile(base, ring=FOCUS)), ("active", _tile(over)), border=9, sticky="nsew")
        element("Box.field", _tile(FIELD, BORDER), ("disabled", _tile(CARD, "#2b3140")),
                ("invalid", _tile(FIELD, BAD)), ("focus", _tile(FIELD, FOCUS)),
                ("active", _tile(FIELD, "#63708f")), border=9, sticky="nsew")
        element("Box.downarrow", _chevron(DIM, pad=(8, 6)), ("disabled", _chevron(OFF, pad=(8, 6))), sticky="")
        for name, up in (("Box.uparrow", True), ("Step.downarrow", False)):
            element(name, _chevron(DIM, up, pad=(6, 3)), ("disabled", _chevron(OFF, up, pad=(6, 3))),
                    ("active", _chevron(TEXT, up, pad=(6, 3))), sticky="")
        element("Box.check", _checkbox(FIELD, BORDER),
                ("disabled", "selected", _checkbox(CARD, OFF, OFF)), ("disabled", _checkbox(CARD, "#2b3140")),
                ("selected", "focus", _checkbox(ACCENT, ACCENT, "#ffffff", FOCUS)),
                ("focus", _checkbox(FIELD, BORDER, None, FOCUS)),
                ("selected", _checkbox(ACCENT, ACCENT, "#ffffff")), ("active", _checkbox(FIELD, "#7d8aa8")),
                sticky="")
        element("Round.trough", _draw((160, 18), lambda d, s: d.rounded_rectangle(
            (0, 7 * s, 160 * s - 1, 11 * s - 1), 2 * s, fill=BORDER)), border=(3, 0), width=18, sticky="ew")
        element("Round.slider", _knob("#d5dae6"), ("disabled", _knob(OFF)), ("focus", _knob("#ffffff", FOCUS)),
                ("active", _knob("#ffffff")), sticky="")
        for name, size, pad in (("Bar.thumb", (10, 120), (2, 0)), ("BarH.thumb", (120, 10), (0, 2))):
            def bar(color, size=size, pad=pad):
                return _draw(size, lambda d, s: d.rounded_rectangle(
                    (pad[0] * s, pad[1] * s, (size[0] - pad[0]) * s - 1, (size[1] - pad[1]) * s - 1),
                    3 * s, fill=color))
            element(name, bar(BORDER), ("disabled", Image.new("RGBA", size, (0, 0, 0, 0))),
                    ("active", bar("#6b7896")), border=4, width=10, height=10, sticky="nsew")
        element("Seg.tab", _tile(BG), ("selected", "focus", _tile(RAISED, ring=FOCUS)), ("selected", _tile(RAISED)),
                ("active", _tile(CARD)), border=9, sticky="nsew")

        for color, name in SURFACES.items():
            element(f"{name}.panel", _tile(color, radius=12, size=360), border=14, sticky="nsew")
            for kind in kinds:
                style = f"{name}.{kind}.TButton"
                st.layout(style, [(f"{kind}.face", {"sticky": "nsew", "children": [
                    ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
                st.configure(style, background=color, foreground="#ffffff" if kind == "Primary" else TEXT,
                             font=BOLD if kind == "Primary" else FONT, padding=(13, 7), width=-6, anchor="center",
                             borderwidth=0)
                st.map(style, foreground=[("disabled", OFF)], background=[])
            st.configure(f"{name}.Danger.TButton", background=color, foreground=BAD, font=FONT,
                         padding=(13, 7), width=-6, anchor="center", borderwidth=0)
            st.layout(f"{name}.Danger.TButton", st.layout(f"{name}.Neutral.TButton"))
            st.map(f"{name}.Danger.TButton", foreground=[("disabled", OFF)], background=[])
            st.configure(f"{name}.Swatch.TButton", background=color, padding=(8, 7), borderwidth=0)
            st.layout(f"{name}.Swatch.TButton", st.layout(f"{name}.Neutral.TButton"))
            st.map(f"{name}.Swatch.TButton", background=[])
            st.configure(f"{name}.Icon.TButton", background=color, padding=(9, 7), borderwidth=0)
            st.layout(f"{name}.Icon.TButton", st.layout(f"{name}.Neutral.TButton"))
            st.map(f"{name}.Icon.TButton", background=[])
            st.layout(f"{name}.TCheckbutton", [("Checkbutton.padding", {"sticky": "nsew", "children": [
                ("Box.check", {"side": "left", "sticky": ""}),
                ("Checkbutton.label", {"side": "left", "sticky": "nsew"})]})])
            st.configure(f"{name}.TCheckbutton", background=color, foreground=TEXT, font=FONT, padding=(0, 4))
            st.map(f"{name}.TCheckbutton", foreground=[("disabled", OFF)], background=[])
            for widget, inner in (("TCombobox", [("Box.downarrow", {"side": "right", "sticky": ""})]),
                                  ("TEntry", []),
                                  ("TSpinbox", [("null", {"side": "right", "sticky": "", "children": [
                                      ("Box.uparrow", {"side": "top", "sticky": "e"}),
                                      ("Step.downarrow", {"side": "bottom", "sticky": "e"})]})])):
                base = {"TCombobox": "Combobox", "TEntry": "Entry", "TSpinbox": "Spinbox"}[widget]
                st.layout(f"{name}.{widget}", [("Box.field", {"sticky": "nsew", "children": [
                    *inner, (f"{base}.padding", {"sticky": "nsew", "expand": 1, "children": [
                        (f"{base}.textarea", {"sticky": "nsew"})]})]})])
                st.configure(f"{name}.{widget}", background=color, foreground=TEXT, fieldbackground=FIELD,
                             insertcolor=TEXT, borderwidth=0, selectbackground=SELECT, selectforeground="#ffffff",
                             padding=(10, 7, 4, 7) if widget != "TEntry" else (10, 8))
                st.map(f"{name}.{widget}", foreground=[("disabled", OFF)], background=[],
                       fieldbackground=[("disabled", CARD), ("readonly", FIELD)],
                       selectbackground=[("readonly", FIELD), ("!focus", FIELD)],
                       selectforeground=[("disabled", OFF), ("readonly", TEXT), ("!focus", TEXT)])
            st.layout(f"{name}.Horizontal.TScale", [("Round.trough", {"sticky": "ew"}),
                                                    ("Round.slider", {"side": "left", "sticky": ""})])
            st.configure(f"{name}.Horizontal.TScale", background=color, borderwidth=0)
            for way, thumb, side in (("Vertical", "Bar.thumb", "ns"), ("Horizontal", "BarH.thumb", "ew")):
                st.layout(f"{name}.{way}.TScrollbar", [(f"{way}.Scrollbar.trough", {
                    "sticky": side, "children": [(thumb, {"expand": 1, "sticky": "nsew"})]})])
                st.configure(f"{name}.{way}.TScrollbar", background=color, troughcolor=color, bordercolor=color,
                             lightcolor=color, darkcolor=color, borderwidth=0, relief="flat")

        for name, color in (("Thin.trough", RAISED), ("Thin.pbar", ACCENT)):
            element(name, _draw((240, 6), lambda d, s, c=color: d.rounded_rectangle(
                (0, 0, 240 * s - 1, 6 * s - 1), 3 * s, fill=c)), border=(4, 0), width=8, sticky="ew")
        st.layout("TProgressbar", [("Thin.trough", {"sticky": "ew", "children": [
            ("Thin.pbar", {"side": "left", "sticky": "w"})]})])
        st.configure("TProgressbar", background=CARD)
        st.layout("TNotebook", [("Notebook.client", {"sticky": "nsew"})])
        st.configure("TNotebook", background=BG, borderwidth=0, tabmargins=0, bordercolor=BG,
                     lightcolor=BG, darkcolor=BG, padding=0)
        st.layout("TNotebook.Tab", [("Seg.tab", {"sticky": "nsew", "children": [
            ("Notebook.padding", {"sticky": "nsew", "children": [("Notebook.label", {"sticky": ""})]})]})])
        st.configure("TNotebook.Tab", background=BG, foreground=DIM, borderwidth=0, padding=(20, 8),
                     font=("Segoe UI Semibold", 10))
        st.map("TNotebook.Tab", foreground=[("selected", TEXT), ("active", TEXT)], background=[],
               padding=[], expand=[])
        st.layout("Treeview", [("Treeview.treearea", {"sticky": "nsew"})])
        st.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=TEXT, borderwidth=0, font=FONT)
        st.map("Treeview", background=[("selected", SELECT)], foreground=[("selected", "#ffffff")])
        st.configure("Treeview.Heading", background=CARD, foreground=DIM, borderwidth=0, font=FONT,
                     relief="flat", padding=(4, 4))
        st.map("Treeview.Heading", background=[("active", CARD)])
        for key, value in (("background", CARD), ("foreground", TEXT), ("selectBackground", SELECT),
                           ("selectForeground", "#ffffff"), ("borderWidth", 0), ("font", "{Segoe UI} 9")):
            self.option_add(f"*TCombobox*Listbox.{key}", value)

    # ------------------------------------------------------------- factories
    @staticmethod
    def _surface(parent):
        return SURFACES.get(str(parent.cget("bg")), "Card")

    def card(self, parent, color=CARD, pad=14):
        """(rounded frame to place, inner frame to fill)."""
        outer = ttk.Frame(parent, padding=pad)
        name = f"{SURFACES[color]}.On{self._surface(parent)}.TFrame"
        self.ttk_style.layout(name, [(f"{SURFACES[color]}.panel", {"sticky": "nsew"})])
        self.ttk_style.configure(name, background=parent.cget("bg"), borderwidth=0)
        outer.configure(style=name)
        inner = tk.Frame(outer, bg=color)
        inner.pack(fill="both", expand=True)
        return outer, inner

    def label(self, parent, text, bg=None, fg=TEXT, size=9, bold=False, **kw):
        return tk.Label(parent, text=text, bg=bg or parent.cget("bg"), fg=fg, bd=0, padx=0,
                        font=("Segoe UI Semibold" if bold else "Segoe UI", size), **kw)

    def button(self, parent, text, cmd, kind="Neutral"):
        b = ttk.Button(parent, text=text, command=cmd or "", cursor="hand2",
                       style=f"{self._surface(parent)}.{kind}.TButton")
        b.bind("<Return>", lambda e: (b.invoke(), "break")[1])
        return b

    def icon_button(self, parent, icon, text, keys, cmd):
        """Button showing an icon; its name and shortcut appear in a tooltip."""
        b = self.button(parent, text, cmd)
        normal, disabled = _icon(icon, TEXT), _icon(icon, OFF)
        if normal:                              # otherwise the text stays
            b.pictures = [ImageTk.PhotoImage(im, master=self) for im in (normal, disabled)]
            b.configure(image=(b.pictures[0], "disabled", b.pictures[1]), style=f"{self._surface(parent)}.Icon.TButton")
        b.tooltip = Tooltip(b, f"{text} ({keys})")
        return b

    def swatch(self, parent, color, cmd):
        """Button showing a color; `set_color` changes it."""
        b = ttk.Button(parent, command=cmd, cursor="hand2", style=f"{self._surface(parent)}.Swatch.TButton")

        def set_color(c):
            b.color = c if isinstance(c, str) else hex_color(c)
            # neutral border: a color close to the background stays visible
            b.chip = ImageTk.PhotoImage(_tile(b.color, "#8b93a7", size=18, radius=4).resize((18, 18)), master=self)
            b.configure(image=b.chip)
        b.set_color = set_color
        set_color(color)
        b.bind("<Return>", lambda e: (b.invoke(), "break")[1])
        return b

    def check(self, parent, text, var, cmd):
        return ttk.Checkbutton(parent, text=" " + text, variable=var, command=cmd, cursor="hand2",
                               style=f"{self._surface(parent)}.TCheckbutton")

    def combo(self, parent, values=(), width=10, cmd=None, editable=False):
        c = ttk.Combobox(parent, values=list(values), width=width, state="normal" if editable else "readonly",
                         font=FONT, style=f"{self._surface(parent)}.TCombobox")
        if cmd:
            for ev in ("<<ComboboxSelected>>", *(("<Return>", "<FocusOut>") if editable else ())):
                c.bind(ev, lambda e: cmd())
        return c

    def entry(self, parent, var, show="", width=34):
        return ttk.Entry(parent, textvariable=var, show=show, width=width, font=FONT,
                         style=f"{self._surface(parent)}.TEntry")

    def spin(self, parent, lo, hi, value, cmd, width=4):
        s = ttk.Spinbox(parent, from_=lo, to=hi, increment=1, width=width, command=cmd, font=FONT,
                        style=f"{self._surface(parent)}.TSpinbox")
        s.insert(0, str(value))
        s.bind("<Return>", lambda e: cmd())
        s.bind("<FocusOut>", lambda e: cmd())
        return s

    def scale(self, parent, lo, hi, val, cmd, length=190):
        s = ttk.Scale(parent, from_=lo, to=hi, value=val, orient="horizontal", length=length, takefocus=1,
                      style=f"{self._surface(parent)}.Horizontal.TScale",
                      command=lambda v: cmd(round(float(v))))

        def jump(ev):                           # a click on the trough brings the slider there
            if str(s.cget("state")) != "disabled" and "slider" not in s.identify(ev.x, ev.y):
                s.set(s.get(ev.x, ev.y))
                s.update_idletasks()
        s.bind("<Button-1>", jump)
        return s

    def scroll(self, parent, widget, orient="vertical"):
        name = "Vertical" if orient == "vertical" else "Horizontal"
        bar = ttk.Scrollbar(parent, orient=orient, style=f"{self._surface(parent)}.{name}.TScrollbar",
                            command=widget.yview if orient == "vertical" else widget.xview)
        widget.configure(**{"yscrollcommand" if orient == "vertical" else "xscrollcommand": bar.set})
        return bar

    # ------------------------------------------------------------- dialogs
    def dialog(self, title, trigger=None):
        """(window, content). To be finished with `open_dialog`. Escape closes it."""
        win = tk.Toplevel(self)
        win.withdraw()
        win.title(title)
        win.configure(bg=CARD, padx=20, pady=18)
        win.transient(self)
        win.resizable(False, False)
        win.trigger = trigger
        win.bind("<Escape>", lambda e: win.destroy())
        body = tk.Frame(win, bg=CARD)
        body.pack(fill="both", expand=True)
        return win, body

    def open_dialog(self, win, focus=None):
        """Places the dialog under the command that opens it, inside the window."""
        win.update_idletasks()
        w, h = win.winfo_reqwidth(), win.winfo_reqheight()
        x0, y0, aw, ah = self.winfo_rootx(), self.winfo_rooty(), self.winfo_width(), self.winfo_height()
        t = win.trigger
        if t is not None:
            x, y = t.winfo_rootx(), t.winfo_rooty() + t.winfo_height() + 6
        else:
            x, y = x0 + (aw - w) // 2, y0 + (ah - h) // 3
        x = max(x0, min(x, x0 + aw - w - 16))
        y = max(y0, min(y, y0 + ah - h - 40))
        win.geometry(f"+{x}+{y}")          # "+-300": screen to the left of the main one
        dark_title(win)
        win.deiconify()
        win.grab_set()
        (focus or win).focus_set()

    def ask(self, title, label, hint, check, ok="OK", initial="", show="", trigger=None):
        """One-field question. `check(text)` returns the value or raises ValueError,
        whose message is shown under the field. Returns None if cancelled."""
        win, f = self.dialog(title, trigger)
        self.label(f, label, bold=True).pack(anchor="w")
        var, result = tk.StringVar(value=initial), []
        entry = self.entry(f, var, show, width=44)
        entry.pack(fill="x", pady=(6, 4))
        note = self.label(f, hint, fg=DIM, justify="left", anchor="w", wraplength=330)
        note.pack(fill="x")

        def done(_e=None):
            try:
                result.append(check(var.get()))
            except ValueError as exc:
                note.configure(text=f"⚠ {exc}", fg=BAD)
                entry.state(["invalid"])
                entry.focus_set()
                return
            win.destroy()

        def typing(*_):
            entry.state(["!invalid"])
            note.configure(text=hint, fg=DIM)
        var.trace_add("write", typing)
        row = tk.Frame(f, bg=CARD)
        row.pack(fill="x", pady=(16, 0))
        self.button(row, ok, done, "Primary").pack(side="right")
        self.button(row, "Cancel", win.destroy).pack(side="right", padx=GAP)
        entry.bind("<Return>", done)
        self.open_dialog(win, entry)
        entry.selection_range(0, "end")
        self.wait_window(win)
        return result[0] if result else None


def show_error(text, parent=None):
    messagebox.showerror(APP_NAME, text, parent=parent)


def show_info(text, parent=None):
    messagebox.showinfo(APP_NAME, text, parent=parent)


def confirm(text, parent=None, **options) -> bool:
    return messagebox.askyesno(APP_NAME, text, parent=parent, **options)


def dark_title(win):
    """Dark title bar (Windows 10 20H1 and later)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        on = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(int(win.frame(), 16)), 20, ctypes.byref(on), ctypes.sizeof(on))
    except Exception:  # cosmetic only
        pass
