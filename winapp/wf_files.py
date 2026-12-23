"""
wf_files.py — files of the face editor: open, save, export, install, work in progress.
"""
from __future__ import annotations

import copy
import json
import os
import threading
import tkinter as tk
import traceback
from tkinter import filedialog, messagebox

from PIL import Image

import wf_builder as wb
import wf_format as wf
import wf_layers as wl
import wf_library
import wf_parts as wp
import zf_ui as ui
from wf_elements import copy_meta, new_face, new_meta

FACE_TYPES = [("UIHH watch face", "*.bin"), ("All files", "*.*")]


class FaceFiles:
    """File commands of FaceEditor."""

    # ------------------------------------------------------------- files
    def _confirm_loss(self):
        return not self.dirty or ui.confirm("Discard the unsaved changes?", self)

    def commit_input(self):
        """Applies a value typed in a field that still has the focus."""
        try:
            widget = self.nametowidget(str(self.tk.call("focus")))
        except (KeyError, tk.TclError):         # no focus, or the list of a combobox
            return
        if widget.winfo_toplevel() is self.app and widget.winfo_class() in ("TSpinbox", "TCombobox"):
            widget.event_generate("<FocusOut>")
            self.update_idletasks()

    def new(self):
        if not self._confirm_loss():
            return
        design = wb.default_design()
        for w in design.widgets:
            w.enabled = w.type == "Day"
        self.start(design, "New face")

    def start(self, design, name):
        face, images, meta = new_face(design, self.app.library.new_id(self.app.watch.ids))
        self._show_face(face, images, meta, name, ["face created with ZeppFace"])
        self.app.say(f"Face ready: {name}")

    def close(self):
        """Closes the current face; nothing is left to resume at the next start."""
        if not self.face or self.busy or not self._confirm_loss():
            return
        self._reset(None, [], None, "")
        self.name_lbl.configure(text="")
        self.info.configure(text="")
        self._put(self.wf_id, "")
        self.device.set("")
        self._reload()
        if self._save_job:
            self.after_cancel(self._save_job)
            self._save_job = None
        for path in (self.app.files.work, self.app.files.work + ".json"):
            try:
                os.remove(path)
            except FileNotFoundError:
                pass
            except OSError as exc:
                self.app.log(f"The closed face will come back at the next start: {exc}")
        self.app.say("Face closed")

    def open_bin(self):
        if not self._confirm_loss():
            return
        path = filedialog.askopenfilename(parent=self, title="Open a Face", filetypes=FACE_TYPES)
        if path and self._load(path, self._read_bin) and self._known \
                and not self._same_folder(path, self.app.library.folder):
            self.path = path                    # saved here by ZeppFace: Save may write it again

    def open_folder(self):
        if not self._confirm_loss():
            return
        path = filedialog.askdirectory(parent=self, title="Folder containing face.json")
        if path:
            self._load(path, wf.load_folder)

    @staticmethod
    def _same_folder(path, folder):
        return os.path.normcase(os.path.abspath(os.path.dirname(path))) == os.path.normcase(os.path.abspath(folder))

    @staticmethod
    def _read_bin(path):
        with open(path, "rb") as f:
            return wf.parse(f.read())

    def open_installed(self, path, ident):
        """Opens a face that is on the watch, from its copy."""
        if self._confirm_loss() and self._load(path, self._read_bin, self.app.library.names.get(ident)):
            self.origin = ident
            self.app.show_tab("face")

    def replaced(self, old):
        """The old version is no longer on the watch."""
        if self.origin == old:
            self.origin = None
            self._save_later()

    def _load(self, path, reader, name=None):
        try:
            face, images = reader(path)
            info = face["Info"]
            name = name or os.path.splitext(os.path.basename(path.rstrip("/\\")))[0]
            shot = wf.render(face, images)
            meta = known = None
            if reader == self._read_bin:
                with open(path, "rb") as f:
                    known = wl.load_sidecar(self.app.library.folder, f.read(), images)
                if known:
                    meta, images = known
        except Exception as exc:  # any file the user may have chosen
            ui.show_error(f"The face cannot be opened: {exc}", self)
            return False
        notes = []
        if info["DeviceId"] != wf.DEVICES["gtr2e"]:
            info["DeviceId"] = wf.DEVICES["gtr2e"]
            notes.append("made for another watch model, now set to GTR 2e")
        if not wf_library.is_own(info["WatchfaceId"]):  # not to be mistaken for the original face
            self.app.watch.remember_face(info["WatchfaceId"], name, shot, replace=False)
            info["WatchfaceId"] = self.app.library.new_id(self.app.watch.ids)
            notes.append("new number given")
        self._show_face(face, list(images), meta, name, notes)
        self._known = known is not None         # this exact file was produced by ZeppFace
        self.app.say(f"Face opened: {name}")
        return True

    def _show_face(self, face, images, meta, name, notes=()):
        self._reset(face, images, meta, name)
        wp.background_first(self.face, self.images, self.meta)
        self._show_info()
        self._show_name()
        self.info.configure(text=" · ".join([f"{len(images)} images", *notes]))
        self._reload()
        if self.elements:
            self.select(self.elements[0])
        self._save_later()

    def _reset(self, face, images, meta, name):
        """Replaces the current face and forgets everything about the previous one."""
        self.face, self.images, self.name = face, images, name
        self.meta = {**new_meta(), **(meta or {})}
        self.origin = self.path = self.current = self._merge = self._drag = None
        self._known = self.dirty = False
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.revision += 1
        self.session += 1
        self.idle.set(False)

    def _show_name(self):
        self.name_lbl.configure(text=ui.shorten(wf_library.tidy(self.name), 40))

    def _show_info(self):
        info = self.face["Info"]
        self.device.current(0 if info["DeviceId"] == wf.DEVICES["gtr2e"] else 1)
        self._put(self.wf_id, info["WatchfaceId"])

    # ----------------------------------------------- work in progress kept between sessions
    def _save_later(self):
        if self._save_job:
            self.after_cancel(self._save_job)
        self._save_job = self.after(1500, self.save_work)

    def save_work(self):
        """Keeps the current face for the next start."""
        if self._save_job:
            self.after_cancel(self._save_job)
            self._save_job = None
        if not self.face:
            return
        path = self.app.files.work
        # the background is kept without its frames, which stay editable
        state = {"name": self.name, "dirty": self.dirty, "origin": self.origin, "path": self.path,
                 **wl.pack_meta(self.meta)}
        try:
            with open(path + ".tmp", "wb") as f:
                f.write(wf.build(self.face, self.images))
            with open(path + ".json.tmp", "w", encoding="utf-8") as f:
                json.dump(state, f, ensure_ascii=False)
            os.replace(path + ".tmp", path)
            os.replace(path + ".json.tmp", path + ".json")
        except (OSError, ValueError) as exc:
            self.app.log(f"The current work could not be kept: {exc}")

    def restore_work(self) -> bool:
        path = self.app.files.work
        if not os.path.exists(path):
            return False
        try:
            face, images = self._read_bin(path)
            wf.render(face, images)
        except Exception as exc:  # damaged file: start again from a new face
            self.app.log(f"Unreadable work in progress: {exc}")
            return False
        state, meta = {}, None
        try:
            with open(path + ".json", encoding="utf-8") as f:
                state = json.load(f)
            meta = wl.unpack_meta(state)
        except (OSError, ValueError, AttributeError):
            state = {}
        self._show_face(face, images, meta, state.get("name", "Face"), ["resumed from the last session"])
        self.dirty = bool(state.get("dirty"))
        self.origin, self.path = state.get("origin"), state.get("path")
        self._show_state()
        return True

    def _set_info(self):
        if not self.face or self._loading:
            return
        dev = wf.DEVICES["gtr2e" if self.device.current() == 0 else "gtr2"]
        old = self.face["Info"]
        try:
            ident = int(self.wf_id.get())
            if not 0 < ident <= 0xFFFF:         # the watch keeps 16 bits only
                raise ValueError
        except ValueError:
            ident = old["WatchfaceId"]
            self._put(self.wf_id, ident)
        if (old["DeviceId"], old["WatchfaceId"]) != (dev, ident):
            self._remember()
            self.face["Info"].update(DeviceId=dev, WatchfaceId=ident)

    def _build_async(self, done):
        """Builds the face outside the interface thread, then calls done(data)."""
        if not self.face or self.busy:
            return
        self.commit_input()
        self._set_info()
        self.busy = True
        self._show_state()
        self.app.say("Building the face…")
        face, images, result = copy.deepcopy(self.face), self.flat(), []

        def worker():
            try:
                result.append(wf.finalize(face, images))
            except Exception as exc:  # noqa: BLE001
                result.append(exc)

        def poll():
            if not result:
                self.after(80, poll)
                return
            self.busy = False
            self._show_state()
            if isinstance(result[0], Exception):
                self.app.say("The face could not be built")
                self.app.log("".join(traceback.format_exception_only(result[0])).strip())
                ui.show_error(f"The face cannot be built: {result[0]}", self)
            else:
                done(result[0])

        threading.Thread(target=worker, daemon=True).start()
        poll()

    def save(self):
        """Writes the file chosen earlier with Save As again, otherwise asks for one."""
        if self.face and not self.busy:
            if self.path and os.path.isdir(os.path.dirname(self.path)):
                self._write(self.path)
            else:
                self.save_as()

    def save_as(self):
        if not self.face or self.busy:
            return
        path = filedialog.asksaveasfilename(parent=self, title="Save the Face As", defaultextension=".bin",
                                            filetypes=FACE_TYPES[:1], initialfile=self.name + ".bin")
        if path:
            self._write(path)

    def _write(self, path):
        self.commit_input()
        self._set_info()
        session, revision, ident = self.session, self.revision, self.face["Info"]["WatchfaceId"]
        meta, clean, shot = copy_meta(self.meta), list(self.images), self.shot()
        name = os.path.splitext(os.path.basename(path))[0]

        def done(data):
            try:
                with open(path + ".tmp", "wb") as f:
                    f.write(data)
                os.replace(path + ".tmp", path)
            except OSError as exc:
                ui.show_error(f"The file cannot be written: {exc}", self)
                return
            self.app.watch.remember_face(ident, name, shot)
            self._keep_settings(data, meta, clean)
            if self.session == session:         # still the same face
                self.name, self.path = name, path
                self.dirty = self.dirty and self.revision != revision
                self._show_name()
                self._show_state()
                self._save_later()
            self.app.say(f"Face saved: {path} ({len(data) / 1024:.0f} KB)")
        self._build_async(done)

    def _keep_settings(self, data, meta, images):
        """Frames, time, icons… stay editable when this exact file is opened again."""
        try:
            wl.save_sidecar(self.app.library.folder, data, meta, images)
        except OSError as exc:
            self.app.log(f"The face settings could not be kept: {exc}")

    def save_folder(self):
        if not self.face:
            return
        self.commit_input()
        parent = filedialog.askdirectory(parent=self, title="Where should the face folder be created?")
        if not parent:
            return
        base = path = os.path.join(parent, self.name)
        n = 2
        while os.path.exists(path):
            path, n = f"{base}-{n}", n + 1
        try:
            wf.save_folder(self.face, self.flat(), path)
        except (OSError, ValueError) as exc:
            ui.show_error(f"The export failed: {exc}", self)
            return
        self.app.say(f"Folder exported: {path}")
        ui.show_info(f"Images and face.json exported to:\n{path}", self)

    def save_png(self):
        if not self.face:
            return
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".png",
                                            filetypes=[("PNG", "*.png")], initialfile=self.name + ".png")
        if not path:
            return
        im = self.shot(self.idle.get())
        im.putalpha(self._round)
        try:
            im.save(path)
        except (OSError, ValueError) as exc:
            ui.show_error(f"The file cannot be written: {exc}", self)
            return
        self.app.say(f"Preview saved: {path}")

    def install(self):
        if self.face and not self.busy and self.app.watch.can_install():
            self.app.watch.with_list(self._install)

    def _install(self):
        if not self.face or self.busy:          # closed while the list was being read
            return
        self.commit_input()
        self._set_info()
        info, on_watch = self.face["Info"], self.app.watch.ids
        ident = info["WatchfaceId"]
        old = next((i for i in (ident, self.origin) if i in on_watch and i > wf_library.BUILTIN_MAX), None)
        if old is not None:
            answer = messagebox.askyesnocancel(
                ui.APP_NAME, f"“{self.app.library.name(old)}” (no. {old}) is already on the watch. Replace it?\n\n"
                "Yes: the new version is installed and shown, then the old one is deleted from the watch.\n"
                "No: both stay on the watch.", parent=self)
            if answer is None:
                return
        if ident in on_watch:                   # the watch refuses two faces with the same number
            new = self.app.library.new_id(on_watch)
            for face in (self.face, *(state[0] for state in self.undo_stack + self.redo_stack)):
                if face["Info"]["WatchfaceId"] == ident:
                    face["Info"]["WatchfaceId"] = new
            self.origin = old
            self._show_info()
            self._save_later()
        if old is not None and not answer:
            old = None
        shot, meta, clean, name = self.shot(), copy_meta(self.meta), list(self.images), self.name

        def done(data):
            self._keep_settings(data, meta, clean)
            self.app.watch.install_data(data, name, shot, old)
        self._build_async(done)

    def flat(self):
        """Images as the watch will receive them, frames included."""
        out = wl.flatten(self.images, self.meta["frames"])
        for idle in (False, True):              # a partly transparent background can give a black screen
            n = wl.background_holder(self.face, idle).get("BackgroundImageIndex", 0)
            if 0 < n <= len(out) and out[n - 1].convert("RGBA").getchannel("A").getextrema()[0] < 255:
                im = out[n - 1].convert("RGBA")
                out[n - 1] = Image.alpha_composite(Image.new("RGBA", im.size, (0, 0, 0, 255)), im)
        return out

    def shot(self, idle=False):
        return wf.render(self.face, self.flat(), idle)
