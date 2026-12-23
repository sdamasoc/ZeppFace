"""
wf_crop.py — frames a photo inside the round screen of the watch.

A view is (x, y, zoom, angle): the photo point placed at the center of the
screen, the magnification (1 = the photo just covers the screen) and the
rotation in degrees. The circle always stays fully covered.
"""
from __future__ import annotations

import math
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageChops, ImageDraw, ImageOps, ImageTk

import zf_ui as ui

SIZE = 454
MARGIN = 38
MAX_ZOOM = 8.0
VIEW = SIZE + 2 * MARGIN


def open_photo(path) -> Image.Image:
    with Image.open(path) as f:
        im = ImageOps.exif_transpose(f).convert("RGBA")
    flat = Image.new("RGBA", im.size, (0, 0, 0, 255))
    flat.alpha_composite(im)
    im = flat.convert("RGB")
    im.thumbnail((4096, 4096), Image.LANCZOS)
    return im


def default_view(photo):
    return photo.width / 2, photo.height / 2, 1.0, 0.0


def clamp(photo, view):
    """Brings the view back inside the photo: no empty edge in the circle."""
    x, y, zoom, angle = view
    zoom = max(1.0, min(MAX_ZOOM, zoom))
    r = min(photo.size) / 2 / zoom          # screen radius, in photo pixels
    return (max(r, min(photo.width - r, x)), max(r, min(photo.height - r, y)),
            zoom, (angle + 180) % 360 - 180)


def scale_of(photo, zoom):
    """Screen pixels per photo pixel."""
    return SIZE * zoom / min(photo.size)


def to_photo(dx, dy, scale, angle):
    """Offset on screen -> offset in the photo."""
    a = math.radians(angle)
    return ((math.cos(a) * dx + math.sin(a) * dy) / scale,
            (-math.sin(a) * dx + math.cos(a) * dy) / scale)


def project(photo, view, size, scale, reduced=None, sample=Image.BICUBIC):
    """Square image of side `size` centered on the view."""
    x, y, _zoom, angle = view
    k, small = reduced or reduce_for(photo, scale)
    a, half = math.radians(angle), size / 2
    co, si = math.cos(a) / scale / k, math.sin(a) / scale / k
    return small.transform(
        (size, size), Image.AFFINE,
        (co, si, x / k - co * half - si * half, -si, co, y / k + si * half - co * half), sample)


def reduce_for(photo, scale):
    k = max(1, int(1 / scale))
    return k, photo.reduce(k) if k > 1 else photo


def crop(photo, view) -> Image.Image:
    """454 × 454 background matching the view."""
    view = clamp(photo, view)
    big = project(photo, view, 2 * SIZE, 2 * scale_of(photo, view[2]))
    return big.resize((SIZE, SIZE), Image.LANCZOS).convert("RGBA")


def circle(size, radius) -> Image.Image:
    """Smooth mask of a centered disc."""
    m = Image.new("L", (size * 3, size * 3), 0)
    c = size * 1.5
    ImageDraw.Draw(m).ellipse((c - radius * 3, c - radius * 3, c + radius * 3, c + radius * 3), fill=255)
    return m.resize((size, size), Image.LANCZOS)


class CropDialog(tk.Toplevel):
    """Framing window. `done(view)` is called when the user accepts."""

    def __init__(self, app, photo, view, done):
        super().__init__(app)
        self.withdraw()
        self.photo, self.done = photo, done
        self.view = clamp(photo, view or default_view(photo))
        self.title("Frame the Photo")
        self.configure(bg=ui.BG, padx=20, pady=18)
        self.transient(app)
        self.resizable(False, False)
        self.trigger = None
        self._job = self._grab = None
        self._reduced = (None, None)
        # outside the circle: photo visible but darkened
        self._shade = ImageChops.lighter(circle(VIEW, SIZE / 2), Image.new("L", (VIEW, VIEW), 70))
        self.canvas = tk.Canvas(self, width=VIEW, height=VIEW, bg="#000000",
                                highlightthickness=0, cursor="fleur")
        self.canvas.pack()
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<MouseWheel>", self._wheel)
        for key, dx, dy in (("Left", -2, 0), ("Right", 2, 0), ("Up", 0, -2), ("Down", 0, 2)):
            self.bind(f"<{key}>", lambda e, x=dx, y=dy: self._arrow(e, x, y))
        app.label(self, "Drag the photo to move it, turn the wheel to zoom.",
                   fg=ui.DIM).pack(anchor="w", pady=(10, 8))
        outer, g = app.card(self)
        outer.pack(fill="x")
        g.columnconfigure(1, weight=1)
        app.label(g, "Zoom").grid(row=0, column=0, sticky="w", pady=4)
        self.zoom = app.scale(g, 0, 100, 0, self._zoom_moved)
        self.zoom.grid(row=0, column=1, sticky="ew", padx=12)
        self.zoom_lbl = app.label(g, "", fg=ui.DIM, width=6, anchor="e")
        self.zoom_lbl.grid(row=0, column=2)
        app.label(g, "Rotation").grid(row=1, column=0, sticky="w", pady=4)
        self.angle = app.scale(g, -180, 180, 0, self._angle_moved)
        self.angle.grid(row=1, column=1, sticky="ew", padx=12)
        self.angle_lbl = app.label(g, "", fg=ui.DIM, width=6, anchor="e")
        self.angle_lbl.grid(row=1, column=2)
        row = tk.Frame(g, bg=ui.CARD)
        row.grid(row=2, column=0, columnspan=3, sticky="w", pady=(8, 0))
        app.button(row, "Center", self.center).pack(side="left")
        app.button(row, "Fill", self.fill).pack(side="left", padx=ui.GAP)
        app.button(row, "Rotate 90°", lambda: self.set_view(angle=self.view[3] + 90)).pack(side="left")
        row = tk.Frame(self, bg=ui.BG)
        row.pack(fill="x", pady=(16, 0))
        app.button(row, "Use This Framing", self.ok, "Primary").pack(side="right")
        app.button(row, "Cancel", self.destroy).pack(side="right", padx=ui.GAP)
        self.bind("<Return>", lambda e: self.ok())
        self.bind("<Escape>", lambda e: self.destroy())
        self.set_view()
        app.open_dialog(self)

    # ---------------------------------------------------------------- view
    def set_view(self, x=None, y=None, zoom=None, angle=None):
        now = self.view
        self.view = clamp(self.photo, tuple(
            n if v is None else v for v, n in zip((x, y, zoom, angle), now)))
        # positions shown: the sliders then send them back by themselves
        self._shown = (round(100 * math.log(self.view[2]) / math.log(MAX_ZOOM)), round(self.view[3]))
        self.zoom.set(self._shown[0])
        self.angle.set(self._shown[1])
        self.zoom_lbl.configure(text=f"× {self.view[2]:.1f}")
        self.angle_lbl.configure(text=f"{self.view[3]:.0f}°")
        if not self._job:
            self._job = self.after(10, self.draw)

    def center(self):
        self.set_view(self.photo.width / 2, self.photo.height / 2)

    def fill(self):
        self.set_view(*default_view(self.photo))

    def _zoom_moved(self, v):
        if round(float(v)) != self._shown[0]:
            self.set_view(zoom=MAX_ZOOM ** (float(v) / 100))

    def _angle_moved(self, v):
        if round(float(v)) != self._shown[1]:
            self.set_view(angle=float(v))

    def _shift(self, dx, dy):
        px, py = to_photo(dx, dy, scale_of(self.photo, self.view[2]), self.view[3])
        self.set_view(self.view[0] - px, self.view[1] - py)

    def _arrow(self, ev, dx, dy):
        if not isinstance(ev.widget, ttk.Scale):    # a focused slider uses the arrows itself
            self._shift(dx, dy)

    def _press(self, ev):
        self._grab = (ev.x, ev.y)

    def _motion(self, ev):
        if self._grab:
            self._shift(ev.x - self._grab[0], ev.y - self._grab[1])
            self._grab = (ev.x, ev.y)

    def _wheel(self, ev):
        """Zooms while keeping the same photo point under the cursor."""
        x, y, zoom, angle = self.view
        new = max(1.0, min(MAX_ZOOM, zoom * 1.1 ** (ev.delta / 120)))
        dx, dy = ev.x - VIEW / 2, ev.y - VIEW / 2
        ax, ay = to_photo(dx, dy, scale_of(self.photo, zoom), angle)
        bx, by = to_photo(dx, dy, scale_of(self.photo, new), angle)
        self.set_view(x + ax - bx, y + ay - by, new)
        return "break"

    def draw(self):
        self._job = None
        scale = scale_of(self.photo, self.view[2])
        k = max(1, int(1 / scale))
        if self._reduced[0] != k:
            self._reduced = reduce_for(self.photo, scale)
        im = project(self.photo, self.view, VIEW, scale, self._reduced, Image.BILINEAR)
        im = Image.composite(im, Image.new("RGB", im.size), self._shade)
        self._image = ImageTk.PhotoImage(im)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self._image)
        self.canvas.create_oval(MARGIN, MARGIN, MARGIN + SIZE, MARGIN + SIZE, outline="#ffffff", width=2)

    def ok(self):
        view = self.view
        self.destroy()
        self.done(view)
