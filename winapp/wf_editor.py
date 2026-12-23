"""
wf_editor.py — the face editor of ZeppFace.

The same screen creates a face or edits an existing .bin file (compressed or
not) or an exported folder: background, hands, digits, position, colors, adding
and deleting elements. Widgets: wf_layout.py; files and installation: wf_files.py.
"""
from __future__ import annotations

import copy
import math
import os
import tkinter as tk
from tkinter import colorchooser, filedialog

from PIL import Image, ImageOps, ImageTk

import wf_add
import wf_builder as wb
import wf_crop
import wf_format as wf
import wf_glyphs as wg
import wf_gpx
import wf_layers as wl
import wf_parts as wp
import zf_ui as ui
from wf_elements import (ACTIVITY_NAMES, ALIGN, BACKGROUND, FRAME, LINES, SCREEN, SHOWN_DATA, WHOLE_DATE,
                         WHOLE_TIME, Element, add_hands, analog, copy_meta, delete_path, digit_sets, guess_font, list_elements, new_meta, shift_color,
                         shift_hue, style_hands, tint)
from wf_files import FaceFiles
from wf_layout import EditorLayout


MAX_UNDO = 60
EDGE = "#39445a"                # outline of the round screen


class FaceEditor(EditorLayout, FaceFiles, tk.Frame):
    """Left column (file, preview); `panel` receives the list and the settings."""

    def __init__(self, master, app, panel):
        super().__init__(master, bg=ui.BG)
        self.app = app
        self.panel = panel
        self.face = None
        self.images: list = []
        self.meta: dict = new_meta()
        self.elements: list = []
        self.current = None
        self.idle = tk.BooleanVar(value=False)
        self.undo_stack: list = []
        self.redo_stack: list = []
        self.dirty = False
        self.revision = 0           # goes up with every change
        self.origin = None          # number, on the watch, of the face edited here
        self.session = 0            # goes up with every face opened
        self._known = False
        self.path = None            # file that Save writes again
        self.busy = False
        self.name = ""
        self._boxes: dict = {}
        self._drag = None
        self._inside = None         # elements lying on the current frame
        self._thumbs: list = []
        self._rows: list = []       # settings shown
        self._loading = False
        self._job = self._save_job = self._merge = None
        # outside the round screen: window color
        self._round = wf_crop.circle(SCREEN, SCREEN / 2)
        self._outside = Image.new("RGB", (SCREEN, SCREEN), ui.BG)
        self._build()
        for key, dx, dy in (("Left", -1, 0), ("Right", 1, 0), ("Up", 0, -1), ("Down", 0, 1)):
            self.canvas.bind(f"<{key}>", lambda e, x=dx, y=dy: self._nudge(x, y))

    # ----------------------------------------------------------- history
    def _remember(self, merge=None):
        """Records the state before a change. Consecutive changes with the same
        `merge` key (slider) make a single undo step."""
        self._save_later()
        self.dirty = True
        self.revision += 1
        if merge is None or merge != self._merge:
            self._merge = merge
            self.undo_stack.append((copy.deepcopy(self.face), list(self.images), copy_meta(self.meta)))
            del self.undo_stack[:-MAX_UNDO]
            self.redo_stack.clear()
        self._show_state()

    def _forget(self):
        """Cancels the last `_remember`: nothing changed after all."""
        self.undo_stack.pop()
        self._merge = None
        self._show_state()

    def undo(self):
        self._travel(self.undo_stack, self.redo_stack)

    def redo(self):
        self._travel(self.redo_stack, self.undo_stack)

    def _travel(self, source, target):
        """Goes back to the last state of `source`; the current one joins `target`."""
        if not self.face or not source:
            return
        target.append((self.face, self.images, self.meta))
        self.face, self.images, self.meta = source.pop()
        self.dirty, self._merge, self._drag = True, None, None
        self.revision += 1
        self._show_info()
        self._reload()
        self._save_later()

    # ------------------------------------------------------------ display
    @staticmethod
    def _put(spin, value):
        state = spin.cget("state")
        spin.configure(state="normal")
        spin.delete(0, "end")
        spin.insert(0, str(value))
        spin.configure(state=state)

    def _show_state(self):
        """Buttons, title and status bar: what can be undone, saved…"""
        for button, stack in ((self.undo_btn, self.undo_stack), (self.redo_btn, self.redo_stack)):
            button.configure(state="normal" if stack else "disabled")
        for button in (self.save_btn, self.install_btn):
            button.configure(state="normal" if self.face and not self.busy else "disabled")
        self.add_btn.configure(state="normal" if self.face else "disabled")
        self.app.show_face_state()

    def switch_screen(self):
        self._reload()
        if not self.current and self.elements:
            self.select(self.elements[0])

    def _list(self, idle):
        return list_elements(self.face, idle, self.meta)

    def _reload(self):
        """Reads the list again after a change of structure or screen."""
        keep = self.current.path if self.current else None
        label = self.current.label if self.current else None
        self.elements = self._list(self.idle.get()) if self.face else []
        self._inside = None
        self.current = next((e for e in self.elements if e.path == keep and e.label == label), None)
        self.listbox.delete(0, "end")
        for e in self.elements:
            self.listbox.insert("end", " " + e.label)
        self._mark_list()
        self._show_properties()
        self._show_state()
        self.draw()

    def _mark_list(self):
        self.listbox.selection_clear(0, "end")
        if self.current in self.elements:
            i = self.elements.index(self.current)
            self.listbox.selection_set(i)
            self.listbox.see(i)

    def _bounds(self, e):
        found = [b for d, _, _ in e.points if (b := self._boxes.get(id(d)))]
        if not e.hand and found:
            return (min(b[0] for b in found), min(b[1] for b in found),
                    max(b[2] for b in found), max(b[3] for b in found))
        if e.xy:                    # not drawn in the preview: simple marker
            x, y = e.xy
            return x - 9, y - 9, x + 9, y + 9
        return None

    def draw(self):
        self._job = None
        self.canvas.delete("all")
        if not self.face:
            self.warn_lbl.configure(text="")
            self.canvas.create_oval(1, 1, SCREEN - 2, SCREEN - 2, outline=EDGE)
            self.canvas.create_text(SCREEN / 2, SCREEN / 2, justify="center", fill=ui.DIM, font=("Segoe UI", 10),
                                    text="No face open.\n\nFile › New or File › Open…")
            return
        self._boxes = {}
        try:
            im = wf.render(self.face, self.flat(), self.idle.get(), self._boxes)
        except Exception as exc:  # noqa: BLE001
            self.app.log(f"Preview error: {exc}")
            return
        for e in self.elements:
            if self._is_frame(e):
                f = e.node
                self._boxes[id(f)] = (f["x"], f["y"], f["x"] + f["w"], f["y"] + f["h"])
        self._photo = ImageTk.PhotoImage(Image.composite(im.convert("RGB"), self._outside, self._round))
        self.canvas.create_image(0, 0, anchor="nw", image=self._photo)
        focused = str(self.tk.call("focus")) == str(self.canvas)
        self.canvas.create_oval(1, 1, SCREEN - 2, SCREEN - 2, outline=ui.FOCUS if focused else EDGE)
        b = self._bounds(self.current) if self.current else None
        radius = self.current.node.get("radius") if self._is_frame(self.current) else None
        out = bool(b) and self._overflows(b, radius)
        if b:
            self.canvas.create_rectangle(*b, outline=ui.WARN if out else ui.ACCENT, width=2, dash=(4, 3))
            if self._is_frame(self.current):        # resize handle
                self.canvas.create_rectangle(b[2] - 6, b[3] - 6, b[2] + 6, b[3] + 6, fill=ui.ACCENT, outline="#ffffff")
        self.warn_lbl.configure(text="⚠ Outside the round screen" if out else "")

    @staticmethod
    def _overflows(b, radius=None):
        """True if the area clearly leaves the circle. Image edges are often
        empty: only their central part is considered."""
        w, h, half = b[2] - b[0], b[3] - b[1], SCREEN / 2
        if min(w, h) >= 400:                    # full-screen scale or decoration
            return False
        dx, dy = w * .12, h * .12
        if radius is not None:                  # frame: the edge counts, minus the rounded corners
            dx = dy = min(radius, w / 2, h / 2) * .3
        return any((x - half) ** 2 + (y - half) ** 2 > half ** 2
                   for x in (b[0] + dx, b[2] - dx) for y in (b[1] + dy, b[3] - dy))

    def _draw_soon(self):
        if not self._job:
            self._job = self.after(15, self.draw)

    def _show_properties(self):
        e = self.current
        self._loading = True
        self.sel_lbl.configure(text=e.label if e else "Choose an element")
        self.del_btn.configure(state="normal" if e and e.path else "disabled")
        xy = e.xy if e else None
        for spin, v in ((self.x, xy[0] if xy else ""), (self.y, xy[1] if xy else "")):
            self._put(spin, v)
            spin.configure(state="normal" if xy else "disabled")
        text = e.text if e else None
        self._put(self.spacing, text.get("Spacing", 0) if text else "")
        self.align.set(wb.ALIGNMENTS[ALIGN.index(text.get("Alignment", "Left"))] if text else "")
        self.pad.set(bool(text and text.get("PaddingZero")))
        act = self._activity()
        self.kind.set(ACTIVITY_NAMES.get(act.get("Type"), "") if act else "")
        self._show_style()
        self._loading = False
        self._show_images()

    @staticmethod
    def _is_frame(e):
        return bool(e and e.path and e.path[0] == FRAME)

    def _time_key(self):
        return "idle" if self.idle.get() else "main"

    def _style_kind(self):
        e = self.current
        if not e:
            return None
        if e.label == BACKGROUND:
            return "bg"
        if self._is_frame(e):
            return "track" if wl.is_track(e.node) else "frame"
        if e.label == WHOLE_TIME:
            return "time" if self._time_key() in self.meta["time"] else None
        if e.label == WHOLE_DATE:
            return "date"
        if e.path and "AnalogDialFace" in e.path and e.hand:
            return "hand"
        if digit_sets(e.text):
            return "digit"
        if wp.word_sets(e.text, self.meta):
            return "word"
        act = self._activity()
        if act and (g := wp.gauge_of(self.meta, act)) and g[1] is e.node:
            return "gauge"
        if act and act.get("ImageProgress") is e.node \
                and e.node.get("ImageSet", {}).get("ImageIndex") in self.meta["words"]:
            return "weather"
        return "icon" if wp.icon_label(self.meta, e.node) else None

    def _font_of(self, text):
        first = (digit_sets(text) or wp.word_sets(text, self.meta))[0]["ImageIndex"]
        return self.meta["digits"].get(first) or guess_font(self.images, text)

    def _show_style(self):
        kind = self._style_kind()
        # only the settings this element needs, always in the same order
        act, text = self._activity(), self.current.text if self.current else None
        rows = [(f, k == ("word" if kind == "date" else kind)) for k, f in self.styles.items()]
        rows += [(self.sign_row, bool(act and kind == "digit")), (self.text_row, bool(text) and kind != "word"),
                 (self.kind_row, bool(act))]
        wanted = [f for f, on in rows if on]
        if wanted != self._rows:
            for f, _ in rows:
                f.pack_forget()
            for f in wanted:
                f.pack(fill="x", pady=(0, 8))
            self._rows = wanted
        if kind == "bg":
            st = self.meta["bg"].get(self.current.images()[0], {})
            self.preset.set(wb.PRESETS[st["preset"]][0] if "preset" in st else "")
            self.dim.set(round(st.get("dim", 0) * 100))
            self.dim_lbl.configure(text=f"{round(st.get('dim', 0) * 100)} %")
            self.crop_btn.configure(state="normal" if st.get("photo") else "disabled")
        elif kind == "hand":
            h = self.meta["hands"]
            self.hand_style.set(wb.HAND_STYLES[h["style"]] if h else "")
        elif kind == "digit":
            f = self._font_of(self.current.text)
            self.font.set("" if f.get("guess") else wb.FONT_DESIGNS[f["design"]])
            self.weight.set("" if f.get("guess") else wb.FONT_WEIGHTS[f["weight"]])
            self._put(self.size, f["size"])
            if act:
                unit = wp.mark_label(self.meta, text)
                self.unit.set(wp.KNOWN if unit is None else unit or "none")
                if act["Digits"][0]["Digit"] is text:
                    name = wp.icon_label(self.meta, act.get("Icon"))
                    self.sign_icon.set(wp.KNOWN if name is None else wg.ICON_NAME.get(name, "none"))
                    self.icon_box.pack(side="left")
                else:                           # the icon goes with the first data
                    self.icon_box.pack_forget()
        elif kind in ("word", "date"):
            f = self._words_now()
            self.w_font.current(f["design"])
            self.w_weight.current(f["weight"])
            self._put(self.w_size, f["size"])
            self.form.set(f["form"])
            self.lang.set(f["lang"])
        elif kind == "icon":
            st = self.meta["marks"][self.current.node["ImageIndex"]]
            self.icon_name.set(wg.ICON_NAME.get(st["icon"], ""))
            self._put(self.icon_size, st["size"])
            self.icon_color.set_color(st["color"])
        elif kind == "weather":
            st = self.meta["words"][self.current.node["ImageSet"]["ImageIndex"]]
            self._put(self.wx_size, st["size"])
            self.wx_mono.set(bool(st["color"]))
            self.wx_color.set_color(st["color"] or (255, 255, 255))
        elif kind == "gauge":
            g = wp.gauge_of(self.meta, act)[2]
            self.g_shape.set(g["shape"])
            self._put(self.g_size, g["size"])
            self._put(self.g_thick, g["thick"])
            for k, b in self.g_colors.items():
                b.set_color(g[k])
        elif kind == "track":
            f = self.current.node
            for k, spin in self.track_spins.items():
                self._put(spin, f[k])
            self.track_dim.set(f["opacity"])
            self.track_ends.set(f["ends"])
            self.track_color.set_color(f["color"])
            self.track_lbl.configure(
                text=ui.shorten(f["name"] or "Track", 28) + f" · {f['km']:.1f} km")
        elif kind == "frame":
            f = self.current.node
            for k, spin in self.frame_spins.items():
                self._put(spin, f[k])
            self.frame_dim.set(f["opacity"])
            for k, b in self.frame_colors.items():
                b.set_color(f[k])
        elif kind == "time":
            f = self.meta["time"][self._time_key()]
            self.sep.set(wl.show_separator(f["sep"]))
            self.seconds.set("Second" in wl.time_digits(self.face, self.idle.get()))
            self.t_font.current(f["design"])
            self.t_weight.current(f["weight"])
            self._put(self.t_size, f["size"])

    def _activity(self):
        """Activity the current element belongs to."""
        p = self.current.path if self.current else None
        if p and len(p) > 2 and p[1] == "Activity":
            return self.face[p[0]]["Activity"][p[2]]
        return None

    def _show_images(self):
        e = self.current
        self.strip.delete("all")
        self._thumbs = []
        nums = [n for n in e.images() if n <= len(self.images)] if e else []
        state = "normal" if nums else "disabled"
        for b in self.img_btns:
            b.configure(state=state)
        note = ""
        if nums:
            others = []
            for idle in (False, True):
                for o in self._list(idle):
                    pair = sorted((o.path or (), e.path or ()), key=len)
                    if (o.label in LINES or e.label in LINES) and idle == self.idle.get() \
                            and pair[0] and pair[1][:len(pair[0])] == pair[0]:
                        continue            # the block and its own parts
                    same = o.path == e.path and o.label == e.label and idle == self.idle.get()
                    if not same and set(o.images()) & set(nums):
                        others.append(o.label + (" (idle)" if idle else ""))
            note = "Click an image to replace it."
            if others:
                note = ui.shorten("Images shared with: " + ", ".join(others), 84)
        self.img_lbl.configure(text=note)
        if not nums:
            self.strip.create_text(12, 31, anchor="w", fill=ui.DIM, font=ui.FONT, text=(
                "This element is drawn into the background: no image to change." if self._is_frame(e) else
                "No image for this element." if e else "Click an element in the preview or the list."))
        x = 6
        for n in nums:
            im = self.images[n - 1].convert("RGBA")
            im.thumbnail((80, 50))
            tile = Image.new("RGBA", (max(im.width, 20), 50), EDGE)
            tile.alpha_composite(im, ((tile.width - im.width) // 2, (50 - im.height) // 2))
            ph = ImageTk.PhotoImage(tile)
            self._thumbs.append(ph)
            item = self.strip.create_image(x, 6, anchor="nw", image=ph)
            self.strip.tag_bind(item, "<Button-1>", lambda ev, k=n: self.replace(k))
            x += tile.width + 6
        self.strip.configure(scrollregion=(0, 0, x, 62))
        self.strip.xview_moveto(0)

    def select(self, e):
        self.current = e
        self._merge = self._inside = None
        self._mark_list()
        self._show_properties()
        self.draw()

    def _select_from_list(self):
        sel = self.listbox.curselection()
        if sel:
            self.select(self.elements[sel[0]])

    # --------------------------------------------------------------- mouse
    def _press(self, ev):
        self.canvas.focus_set()
        if not self.face:
            return
        if self._is_frame(self.current) and (b := self._bounds(self.current)) \
                and abs(ev.x - b[2]) <= 9 and abs(ev.y - b[3]) <= 9:
            self._drag = (ev.x - b[2], ev.y - b[3], "size")
            return
        # the smallest element under the cursor is the most precise
        hits = []
        for e in self.elements:
            b = self._bounds(e)
            if b and not e.hand and b[0] - 3 <= ev.x <= b[2] + 3 and b[1] - 3 <= ev.y <= b[3] + 3:
                hits.append(((b[2] - b[0]) * (b[3] - b[1]), len(hits), e))
        if not hits:
            return
        # the chosen element keeps priority, except a frame: what it contains must stay reachable
        keep = any(h[2] is self.current for h in hits) and not self._is_frame(self.current)
        # an icon moves with its digits, unless it was chosen in the list
        ids = {id(h[2]): {id(d) for d, _, _ in h[2].points} for h in hits}
        free = [h for h in hits if not any(ids[id(h[2])] < ids[id(o[2])] and o[2].label not in LINES for o in hits)]
        e = self.current if keep else min(free)[2]
        if e is not self.current:
            self.select(e)
        x, y = e.xy
        self._drag = (ev.x - x, ev.y - y, False)

    def _motion(self, ev):
        if not self._drag or not self.current:
            return
        dx, dy, moved = self._drag
        if moved == "size":
            f = self.current.node
            self.change_frame(merge=("size", id(f)), w=ev.x - dx - f["x"], h=ev.y - dy - f["y"])
            return
        x, y = max(0, min(453, ev.x - dx)), max(0, min(453, ev.y - dy))
        if (x, y) == self.current.xy:
            return
        if not moved:
            self._remember()
            self._drag = (dx, dy, True)
        self._move_current(x, y)
        self._draw_soon()

    def _move_current(self, x, y):
        """Moves the current element; a frame takes along what lies on it."""
        e = self.current
        group = [e]
        if self._is_frame(e) and not wl.is_track(e.node) and self.carry.get():
            if self._inside is None:
                self._inside = self._on_frame(e)
            group += self._inside
        ox, oy = e.xy
        # the group stops at the edge instead of being distorted
        pts = [(d.get(kx, 0), d.get(ky, 0)) for g in group if not g.hand for d, kx, ky in g.points]
        dx = max(x - ox, -min((p[0] for p in pts), default=math.inf))
        dy = max(y - oy, -min((p[1] for p in pts), default=math.inf))
        for g in group:
            gx, gy = g.xy
            g.move(gx + dx, gy + dy)
        self._put(self.x, e.xy[0])
        self._put(self.y, e.xy[1])

    def _on_frame(self, frame):
        """Elements lying entirely on the frame (clock hands excluded)."""
        b, out, seen = self._bounds(frame), [], {id(frame.node)}
        order = self.elements.index(frame)
        for i, e in enumerate(self.elements):
            if not e.xy or "AnalogDialFace" in (e.path or ()) or (self._is_frame(e) and i <= order):
                continue
            c = self._bounds(e)
            ids = {id(d) for d, _, _ in e.points}
            # digit edges are empty: a small margin is tolerated
            mx, my = (c[2] - c[0]) * .12, (c[3] - c[1]) * .2
            if not ids & seen and c[0] + mx >= b[0] and c[1] + my >= b[1] and c[2] - mx <= b[2] \
                    and c[3] - my <= b[3]:
                out.append(e)
                seen |= ids
        return out

    def _release(self, _ev):
        self._drag = None
        self._merge = None

    def _nudge(self, dx, dy):
        if self.current and self.current.xy:
            x, y = self.current.xy
            self._put(self.x, max(0, x + dx))
            self._put(self.y, max(0, y + dy))
            self._apply_xy(merge=("nudge", id(self.current)))     # a run of arrow keys is one step

    # -------------------------------------------------------- changes
    def _apply_xy(self, merge=None):
        if self._loading or not self.current or not self.current.xy:
            return
        try:
            x, y = (max(0, min(454, int(s.get()))) for s in (self.x, self.y))
        except ValueError:
            x, y = self.current.xy
            self._put(self.x, x)
            self._put(self.y, y)
            return
        if (x, y) != self.current.xy:
            self._remember(merge)
            self._move_current(x, y)
            self._draw_soon()

    def _apply_text(self):
        if self._loading or not self.current or self.current.text is None:
            return
        t = self.current.text
        try:
            gap = int(self.spacing.get())
        except ValueError:
            gap = t.get("Spacing", 0)
            self._put(self.spacing, gap)
        old = (t.get("Spacing", 0), t.get("Alignment", "Left"), bool(t.get("PaddingZero")))
        new = (gap, ALIGN[max(0, self.align.current())], self.pad.get())
        if new != old:
            self._remember()
            for k, a, b in zip(("Spacing", "Alignment", "PaddingZero"), old, new):
                if a != b:
                    t[k] = b
            self._draw_soon()

    def _apply_kind(self):
        act, new = self._activity(), SHOWN_DATA.get(self.kind.get())
        if not act or not new or act.get("Type") == new:
            return
        siblings = self.face[self.current.path[0]]["Activity"]
        if any(a is not act and a.get("Type") == new for a in siblings):
            ui.show_info("This data is already shown on this screen.", self)
            self._show_properties()
            return
        self._remember()
        try:
            wp.change_kind(self.face, self.images, self.meta, act, new, self._font_of)
        except ValueError as exc:
            self._forget()
            ui.show_info(str(exc), self)
            self._show_properties()
            return
        path, pos = self.current.path, self.listbox.curselection()
        self._reload()
        if pos and self.elements[pos[0]].path == path:
            self.select(self.elements[pos[0]])

    def delete(self):
        e = self.current
        if not e or e.path is None:             # the background is replaced, never deleted
            return
        self._remember()
        if self._is_frame(e):
            del self.meta["frames"][e.path[1]][e.path[2]]
        elif e.label == WHOLE_DATE:
            wp.remove_date(self.face, self.idle.get())
            self.meta["date"].pop(self._time_key(), None)
        else:
            delete_path(self.face, e.path)
        if e.label == WHOLE_TIME:
            self.meta["time"].pop(self._time_key(), None)
        wp.drop_orphans(self.face, self.images, self.meta)
        self.current = None
        self._reload()

    # --------------------------------------------------------------- additions
    def add(self):
        if self.face:
            wf_add.AddDialog(self)

    def made(self, key, o):
        """Copy of the face with one more element: (structure, images, settings, test
        that recognizes the new element). Raises ValueError if it cannot be added."""
        face, images, meta, idle = copy.deepcopy(self.face), list(self.images), copy_meta(self.meta), self.idle.get()
        kind, _, rest = key.partition(":")
        color = list(o["color"])
        font = {"design": o.get("design", 0), "weight": o.get("weight", 2), "size": o.get("size", 30), "color": color}
        node, label = None, None
        if kind == "time":
            if wl.time_digits(face, idle):
                raise ValueError("The digital time is already shown on this screen.")
            self._put_time(face, images, meta, idle, {**font, "sep": o["sep"]}, o["seconds"], (227, 150))
            label = WHOLE_TIME
        elif kind == "hands":
            roles = ("Hours", "Minutes") if rest == "main" else ("Seconds",)
            now = meta["hands"] or {"style": 0, "color": color}
            add_hands(face, images, roles, idle, now["style"], tuple(color))
            meta["hands"] = now
            dial = analog(face, idle)
            node = dial[roles[0]]
        elif kind == "date":
            parts = rest.split(",")
            if len(parts) > 1:
                again = wp.date_line(face, idle, meta)      # replaces ours in the same place
                wp.set_date(face, images, meta, idle, parts, font, o["form"], o["lang"], None if again else (227, 320))
                label = WHOLE_DATE
            else:
                node = wp.add_date_part(face, images, meta, idle, rest, font, o["form"], o["lang"])
        elif kind == "data":
            what, _, sub = rest.partition("/")
            node = wp.add_data(face, images, meta, idle, what, sub, font, o["unit"], o.get("icon", ""),
                               weather=bool(o.get("weather")))
        elif kind == "weather":
            node = wp.add_weather_icon(face, images, meta, idle, o["size"], color if o["mono"] else None)
        elif kind == "gauge":
            node = wp.add_gauge(face, images, meta, idle, o["data"], {
                "shape": o["shape"], "size": o["size"], "thick": o["thick"], "color": color})
        elif kind == "status":
            node = wp.add_status(face, images, meta, idle, rest, o["size"], color)
        elif kind in ("frame", "track"):
            n = wl.own_background(face, images, idle)
            node = wl.clean_frame({**wl.FRAME, **o} if kind == "frame" else {**wl.TRACK, **o})
            meta["frames"].setdefault(n, []).append(node)
        else:
            raise ValueError("unknown element")
        return face, images, meta, lambda e: e.label == label if label else e.node is node

    def where(self, face, meta, boxes, is_new):
        """Area of the new element in a preview."""
        e = next((e for e in list_elements(face, self.idle.get(), meta) if is_new(e)), None)
        if e is None or e.hand:
            return None
        if self._is_frame(e):
            f = e.node
            return f["x"], f["y"], f["x"] + f["w"], f["y"] + f["h"]
        found = [boxes[id(d)] for d, _, _ in e.points if id(d) in boxes]
        return (min(b[0] for b in found), min(b[1] for b in found),
                max(b[2] for b in found), max(b[3] for b in found)) if found else None

    def add_element(self, key, o):
        """Adds an element of the wf_add catalog and selects it."""
        face, images, meta, is_new = self.made(key, o)
        wp.background_first(face, images, meta)
        self._remember()
        self.face, self.images, self.meta = face, images, meta
        self.current = None
        self._reload()
        self.select(next(e for e in self.elements if is_new(e)))

    # ----------------------------------------------- units, icons, words, gauges
    def _apply_signs(self):
        act = self._activity()
        if self._loading or self._style_kind() != "digit" or not act:
            return
        text = self.current.text
        unit, name = self.unit.get(), self.sign_icon.get()
        unit = None if unit == wp.KNOWN else wp.clean_unit(unit)
        name = None if name == wp.KNOWN else dict(wg.ICONS).get(name, "")
        new_unit = unit is not None and unit != wp.mark_label(self.meta, text)
        new_icon = act["Digits"][0]["Digit"] is text and name is not None \
            and name != wp.icon_label(self.meta, act.get("Icon"))
        if new_unit or new_icon:
            self._remember()
            font = self._font_of(text)
            if new_unit:
                wp.set_mark(self.face, self.images, self.meta, text, "unit", unit, font)
            if new_icon:
                wp.set_data_icon(self.face, self.images, self.meta, act, name, font)
            wp.drop_orphans(self.face, self.images, self.meta)
            self._reload()
        else:
            self._show_style_quietly()

    def _words_now(self):
        """Font, style and language of the words of the current element."""
        if self._style_kind() == "date":
            return self.meta["date"][self._time_key()]
        text = self.current.text
        words = self.meta["words"][wp.word_sets(text, self.meta)[0]["ImageIndex"]]
        return {**self._font_of(text), "form": words["form"], "lang": words["lang"]}

    def _apply_words(self, color=None):
        kind = self._style_kind()
        if self._loading or kind not in ("word", "date"):
            return
        old = self._words_now()
        new = {"design": self.w_font.current(), "weight": self.w_weight.current(),
               "size": self._number(self.w_size, 8, 150, old["size"]), "color": list(color or old["color"])}
        form, lang = self.form.get(), self.lang.get()
        if (form, lang) == (old["form"], old["lang"]) and all(old[k] == v for k, v in new.items()):
            self._show_style_quietly()
            return
        self._remember()
        if kind == "date":
            wp.set_date(self.face, self.images, self.meta, self.idle.get(), old["parts"], new, form, lang)
        else:
            wp.set_words(self.face, self.images, self.meta, self.current.text, new, form=form, lang=lang)
        self._reload()

    @staticmethod
    def _number(spin, lo, hi, old):
        try:
            return max(lo, min(hi, int(spin.get())))
        except ValueError:
            return old

    def _apply_icon(self, color=None):
        if self._loading or self._style_kind() != "icon":
            return
        node = self.current.node
        old = self.meta["marks"][node["ImageIndex"]]
        new = {"icon": dict(wg.ICONS).get(self.icon_name.get(), old["icon"]),
               "size": self._number(self.icon_size, 8, 200, old["size"]), "color": list(color or old["color"])}
        if new != old:
            self._remember()
            wp.redraw_icon(self.face, self.images, self.meta, node, **new)
            self._reload()
        else:
            self._show_style_quietly()

    def _apply_weather(self, color=None):
        if self._loading or self._style_kind() != "weather":
            return
        node = self.current.node
        old = self.meta["words"][node["ImageSet"]["ImageIndex"]]
        mono = list(color) if color else (old["color"] or [255, 255, 255]) if self.wx_mono.get() else None
        size = self._number(self.wx_size, 16, 200, old["size"])
        if (size, mono) != (old["size"], old["color"]):
            self._remember()
            wp.redraw_weather(self.face, self.images, self.meta, node, size=size, color=mono)
            self._reload()
        else:
            self._show_style_quietly()

    def _apply_gauge(self, **colors):
        if self._loading or self._style_kind() != "gauge":
            return
        act = self._activity()
        old = wp.gauge_of(self.meta, act)[2]
        new = wp.clean_gauge({**old, "shape": self.g_shape.get() or old["shape"],
                              "size": self._number(self.g_size, 30, 454, old["size"]),
                              "thick": self._number(self.g_thick, 2, 60, old["thick"]), **colors})
        if new == old:
            self._show_style_quietly()
            return
        self._remember()
        try:
            node = wp.set_gauge(self.face, self.images, self.meta, act, new)
        except ValueError as exc:
            self._forget()
            ui.show_info(str(exc), self)
            self._show_style_quietly()
            return
        self._reload()
        self.select(next(e for e in self.elements if e.node is node))

    def pick_gauge(self, key, title):
        if self._style_kind() == "gauge":
            now = wp.gauge_of(self.meta, self._activity())[2][key]
            c = colorchooser.askcolor(ui.hex_color(now), parent=self, title=title)[0]
            if c:
                self._apply_gauge(**{key: [int(v) for v in c]})

    def read_track(self, parent=None):
        """Asks for a GPX file. Returns its settings, or None if cancelled; may raise ValueError."""
        path = filedialog.askopenfilename(parent=parent or self, title="Choose a GPX Track",
                                          filetypes=[("GPX track", "*.gpx"), ("All files", "*.*")])
        if not path:
            return None
        try:
            name, km, points = wf_gpx.read(path)
        except OSError as exc:
            raise ValueError(f"The file cannot be read: {exc}") from exc
        return {"points": points, "km": km, "name": name or os.path.splitext(os.path.basename(path))[0]}

    def change_track(self):
        try:
            track = self.read_track()
        except ValueError as exc:
            ui.show_error(str(exc), self)
            return
        if track and self._style_kind() == "track":
            self.change_frame(**track)

    # -------------------------------------------------------- digital time
    def _put_time(self, face, images, meta, idle, font, seconds, center=None):
        first = wl.set_time(face, images, idle, font, seconds, center, wp.exclusive)
        meta["time"]["idle" if idle else "main"] = font
        meta["digits"][first] = {k: font[k] for k in ("design", "weight", "size", "color")}

    def set_time(self, font, seconds):
        """Rebuilds the time (the previous state must already be recorded)."""
        self._put_time(self.face, self.images, self.meta, self.idle.get(), font, seconds)
        self._reload()
        self.select(next(e for e in self.elements if e.label == WHOLE_TIME))

    def _apply_time(self, color=None):
        if self._loading or self._style_kind() != "time":
            return
        old = self.meta["time"][self._time_key()]
        try:
            size = max(12, min(150, int(self.t_size.get())))
        except ValueError:
            size = old["size"]
        new = {"design": self.t_font.current(), "weight": self.t_weight.current(), "size": size,
               "color": list(color or old["color"]), "sep": wl.clean_separator(self.sep.get())}
        had = "Second" in wl.time_digits(self.face, self.idle.get())
        if new == old and self.seconds.get() == had:
            self._show_style_quietly()
            return
        self._remember()
        self.set_time(new, self.seconds.get())

    # --------------------------------------------------------------- frames
    def change_frame(self, merge=None, **changes):
        f = self.current.node
        new = wl.clean_frame({**f, **changes})
        if new != f:
            self._remember(merge)
            f.update(new)
            self._inside = None
            self._draw_soon()
        self._show_style_quietly()

    def _apply_frame(self):
        kind = self._style_kind()
        if self._loading or kind not in ("frame", "track"):
            return
        values = {"ends": self.track_ends.get()} if kind == "track" else {}
        for k, spin in (self.track_spins if kind == "track" else self.frame_spins).items():
            try:
                values[k] = int(spin.get())
            except ValueError:
                pass                            # the old value is shown again
        self.change_frame(**values)

    def _opacity_moved(self, v):
        # as for darkening: ignore the callback caused by a simple display
        if self._style_kind() in ("frame", "track") and round(float(v)) != self.current.node["opacity"]:
            self.change_frame(merge=("opacity", id(self.current.node)), opacity=round(float(v)))

    def pick_frame(self, key, title):
        if self._style_kind() not in ("frame", "track"):
            return
        c = colorchooser.askcolor(ui.hex_color(self.current.node[key]), parent=self, title=title)[0]
        if c:
            self.change_frame(**{key: [int(v) for v in c]})

    # --------------------------------------------------------------- styles
    def set_hands(self, style=None, color=None):
        now = self.meta["hands"] or {"style": 0, "color": [255, 255, 255]}
        now = {"style": now["style"] if style is None else style,
               "color": list(now["color"] if color is None else color)}
        self._remember()
        style_hands(self.face, self.images, now["style"], tuple(now["color"]))
        self.meta["hands"] = now
        self._reload()

    def pick_hands(self):
        now = (self.meta["hands"] or {"color": [255, 255, 255]})["color"]
        c = colorchooser.askcolor(ui.hex_color(now), parent=self, title="Hand color")[0]
        if c:
            self.set_hands(color=[int(v) for v in c])

    def _apply_font(self, color=None):
        text = self.current.text if self.current else None
        if self._loading or not digit_sets(text):
            return
        old = self._font_of(text)
        try:
            size = max(8, min(150, int(self.size.get())))
        except ValueError:
            size = old["size"]
        new = {"design": self.font.current() if self.font.get() else old["design"],
               "weight": self.weight.current() if self.weight.get() else old["weight"],
               "size": size, "color": list(color or old["color"])}
        if new == {k: v for k, v in old.items() if k != "guess"}:
            self._put(self.size, size)
            return
        self._remember()
        wp.restyle(self.face, self.images, self.meta, text, new, self._activity())
        self._reload()

    # --------------------------------------------------------------- images
    def _change_images(self, nums, fn):
        self._remember()
        for n in nums:
            self.images[n - 1] = fn(self.images[n - 1])
            if n in self.meta["bg"]:            # new base for darkening
                keep = {k: v for k, v in self.meta["bg"][n].items() if k in ("photo", "view")}
                self.meta["bg"][n] = {"base": self.images[n - 1], "dim": 0, **keep}
        self._show_style_quietly()
        self._show_images()
        self.draw()

    def current_images(self):
        return [n for n in self.current.images() if n <= len(self.images)] if self.current else []

    def _show_style_quietly(self):
        self._loading = True
        self._show_style()
        self._loading = False

    # ----------------------------------------------------------------- background
    def _set_bg(self, merge=None, **changes):
        """Changes the current background; `base` is the image before darkening."""
        n = self.current.images()[0]
        old = self.meta["bg"].get(n) or {"base": self.images[n - 1], "dim": 0}
        st = {**old, **changes}
        if "base" in changes:                   # gradient or photo, not both
            for k in {"preset", "photo", "view"} - set(changes):
                st.pop(k, None)
        self._remember(merge)
        size = self.images[n - 1].size
        im = st["base"].convert("RGBA")
        if st["dim"]:
            im = Image.blend(im, Image.new("RGBA", im.size, (0, 0, 0, 255)), st["dim"])
        self.images[n - 1] = im if im.size == size else im.resize(size, Image.LANCZOS)
        self.meta["bg"][n] = st
        self._show_style_quietly()
        self._show_images()
        self._draw_soon()

    def set_preset(self, index):
        self._set_bg(base=wb.preset_background(index), preset=index)

    def _dim_moved(self, v):
        # the slider also calls this function after a simple display
        if self._style_kind() != "bg":
            return
        nums = self.current_images()
        st = self.meta["bg"].get(nums[0], {}) if nums else {}
        if round(st.get("dim", 0) * 100) != round(float(v)):
            self._set_bg(merge=("dim", self.current.images()[0]), dim=float(v) / 100)

    def photo(self):
        path = filedialog.askopenfilename(
            parent=self, title="Choose a Photo",
            filetypes=[("Images", "*.jpg *.jpeg *.png *.bmp *.webp"), ("All files", "*.*")])
        if path:
            self.frame_photo(path)

    def frame_photo(self, path):
        try:
            photo = wf_crop.open_photo(path)
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            ui.show_error(f"Unreadable image: {exc}", self)
            return None
        return self._crop(photo, None)

    def recrop(self):
        nums = self.current_images()
        st = self.meta["bg"].get(nums[0], {}) if nums else {}
        if st.get("photo"):
            self._crop(st["photo"], st["view"])

    def _crop(self, photo, view):
        return wf_crop.CropDialog(self.app, photo, view, lambda v: self._set_bg(
            base=wf_crop.crop(photo, v), photo=photo, view=v))

    def recolor(self):
        nums, kind = self.current_images(), self._style_kind()
        if not nums:
            return
        now = {"icon": self.icon_color, "weather": self.wx_color, "gauge": self.g_colors["color"]}.get(kind)
        c = colorchooser.askcolor(now.color if now else "#ffffff", parent=self, title="Element color")[0]
        if not c:
            return
        rgb = tuple(int(v) for v in c)
        redraw = {"time": self._apply_time, "word": self._apply_words, "date": self._apply_words,
                  "icon": self._apply_icon, "weather": self._apply_weather,
                  "gauge": lambda v: self._apply_gauge(color=list(v))}.get(kind)
        if redraw:                              # drawn by ZeppFace: made again in this color
            redraw(rgb)
            return
        sets = digit_sets(self.current.text)
        if sets and sets[0]["ImageIndex"] in self.meta["digits"]:
            self._apply_font(rgb)               # ZeppFace digits: drawn again
        else:
            self._change_images(nums, lambda im: tint(im, rgb))

    def _ask_hue(self):
        def check(text):
            try:
                value = int(text)
            except ValueError:
                value = 999
            if not -180 <= value <= 180:
                raise ValueError("Enter a whole number from −180 to 180.")
            return value
        return self.app.ask(
            "Shift Hue", "Color rotation, in degrees",
            "From −180 to 180. Example: orange → blue ≈ 180. White, gray and black do not change.",
            check, "Apply", "60")

    def hue_one(self):
        nums = self.current_images()
        if nums and (deg := self._ask_hue()):
            self._shift(nums, deg)

    def hue_all(self):
        if self.face and (deg := self._ask_hue()):
            self._shift(range(1, len(self.images) + 1), deg)
            for items in self.meta["frames"].values():
                for f in items:
                    f.update({k: shift_color(f[k], deg) for k in ("color", "border_color") if k in f})
            self._reload()

    def _shift(self, nums, deg):
        """Shifts the hue of these images and of the colors kept to draw them again."""
        starts = {k: {n for d in wl.time_digits(self.face, k == "idle").values()
                      for n in [s["ImageIndex"] for s in digit_sets(d.get("Digit"))]} for k in self.meta["time"]}
        pointers = {h["Pointer"].get("ImageIndex") for idle in (False, True)
                    for h in analog(self.face, idle).values() if "Pointer" in h}
        self._change_images(nums, lambda im: shift_hue(im, deg))
        if self.meta["hands"] and pointers and pointers <= set(nums):
            self.meta["hands"] = {**self.meta["hands"], "color": shift_color(self.meta["hands"]["color"], deg)}
        for n, f in self.meta["digits"].items():
            if n in nums:
                self.meta["digits"][n] = {**f, "color": shift_color(f["color"], deg)}
        for group, keys in (("marks", ["color"]), ("words", ["color"]), ("gauges", ["color", "track"])):
            for n, f in self.meta[group].items():
                if n in nums:
                    self.meta[group][n] = {**f, **{k: shift_color(f[k], deg) for k in keys if f.get(k)}}
        for k, f in self.meta["date"].items():
            line = wp.date_line(self.face, k == "idle", self.meta)
            if line and {n for d in line for n in Element("", (), d, []).images()} <= set(nums):
                self.meta["date"][k] = {**f, "color": shift_color(f["color"], deg)}
        for k, f in self.meta["time"].items():
            if starts[k] & set(nums):
                self.meta["time"][k] = {**f, "color": shift_color(f["color"], deg)}

    def replace(self, n):
        if self._style_kind() == "bg":
            self.photo()
            return
        path = filedialog.askopenfilename(
            parent=self, title=f"Replace Image {n}",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp *.webp"), ("All files", "*.*")])
        if path:
            self.replace_with(n, path)

    def replace_with(self, n, path):
        try:
            with Image.open(path) as f:
                new = ImageOps.exif_transpose(f).convert("RGBA")
        except (OSError, ValueError) as exc:
            ui.show_error(f"Unreadable image: {exc}", self)
            return
        size = self.images[n - 1].size
        if new.size != size:
            new = ImageOps.pad(new, size, Image.LANCZOS, color=(0, 0, 0, 0))     # keeps the proportions
        mine = self.current.images() if self.current else []
        self._change_images([n], lambda _im: new)
        # image chosen by the user: ZeppFace will not draw it again
        for m in {n, *mine}:
            self.meta["words"].pop(m, None)
            self.meta["gauges"].pop(m, None)
        self.meta["marks"].pop(n, None)
        if self.current and self.current.path and "Date" in self.current.path:
            self.meta["date"].pop(self._time_key(), None)
        self._reload()
