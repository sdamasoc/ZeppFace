"""
zf_watch.py — the Watch tab: search, key, faces on the watch, installation, log.

Bluetooth work runs in other threads (zf_ble.py), which report through `app.post`.
"""
from __future__ import annotations

import os
import threading
import time
import tkinter as tk
import zlib
from tkinter import filedialog, messagebox, ttk
from typing import Optional

from PIL import Image, ImageTk

import wf_builder as wb
import wf_crop
import wf_format as wf
import wf_library
import zf_ui as ui
from wf_library import BUILTIN_MAX, THUMB
from zf_account import ZeppDialog, ask_key
from zf_ble import FaceManager, FaceUploader, scan_devices
from zf_ui import BG, CARD, DIM, GAP

SCAN_SECONDS = 6.0
REPLACE_PAUSE = 4000            # ms between the end of a transfer and the next command
READING = "Reading the faces on the watch…"


class WatchPanel(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=BG, pady=12)
        self.app, self.keys, self.library = app, app.keys, app.library
        self.ids: list = []                 # faces on the watch
        self.active: Optional[int] = None
        self.busy = False                   # a Bluetooth operation is running
        self.device = None
        self._devices: list = []
        self._pending = None                # ((number, name, picture), data, number to replace)
        self._then = None                   # what follows the current operation
        self._fail = ""                     # explanation to add if it fails
        self._thumbs: list = []
        self._build()

    # --------------------------------------------------------------------- build
    def _build(self):
        app = self.app
        outer, c = app.card(self)
        outer.pack(fill="x")
        row = tk.Frame(c, bg=CARD)
        row.pack(fill="x")
        app.label(row, "Watch").pack(side="left")
        self.find_btn = app.button(row, "Find Watch", self.scan)
        self.find_btn.pack(side="right")
        self.device_cb = app.combo(row, width=24, cmd=self._pick_device)
        self.device_cb.pack(side="left", padx=GAP, fill="x", expand=True)
        row = tk.Frame(c, bg=CARD)
        row.pack(fill="x", pady=(12, 0))
        self.key_lbl = app.label(row, "", fg=DIM)
        self.key_lbl.pack(side="left")
        self.key_btn = app.button(row, "Enter Key…", self.enter_key)
        self.key_btn.pack(side="right")
        self.zepp_btn = app.button(row, "Get from Zepp…", self.fetch_key)
        self.zepp_btn.pack(side="right", padx=GAP)
        self._show_key()

        row = tk.Frame(self, bg=BG)
        row.pack(fill="x", pady=(16, 8))
        app.label(row, "Faces on the watch", size=11, bold=True).pack(side="left", pady=6)
        self.list_btn = app.button(row, "Read List", self.refresh_faces)

        # bottom first: the list takes the space left
        outer, box = app.card(self, ui.FIELD, 8)
        outer.pack(side="bottom", fill="x")
        self.log_text = tk.Text(box, height=8, bg=ui.FIELD, fg=DIM, insertbackground=DIM, bd=0, highlightthickness=0,
                                font=("Consolas", 9), wrap="word", padx=4, pady=2, state="disabled")
        app.scroll(box, self.log_text).pack(side="right", fill="y")
        self.log_text.pack(side="left", fill="both", expand=True)
        app.label(self, "Log", size=11, bold=True).pack(side="bottom", anchor="w", pady=(14, 6))
        row = tk.Frame(self, bg=BG)
        row.pack(side="bottom", fill="x", pady=(10, 0))
        self.edit_btn = app.button(row, "Edit Face…", self.edit_face)
        self.edit_btn.pack(side="left")
        self.show_btn = app.button(row, "Show on Watch", self.activate_face)
        self.show_btn.pack(side="left", padx=(GAP, 0))
        self.del_btn = app.button(row, "Delete from Watch…", self.delete_face, "Danger")
        self.del_btn.pack(side="left", padx=GAP)

        outer, box = app.card(self, pad=8)
        outer.pack(fill="both", expand=True)
        app.ttk_style.configure("Treeview", rowheight=THUMB + 8)
        self.faces = ttk.Treeview(box, columns=("id", "state"), selectmode="browse", height=3)
        self.faces.heading("#0", text="Face", anchor="w")
        self.faces.heading("id", text="Number", anchor="e")
        self.faces.heading("state", text="  State", anchor="w")
        self.faces.column("#0", width=250, stretch=True)
        self.faces.column("id", width=70, stretch=False, anchor="e")    # digits aligned
        self.faces.column("state", width=100, stretch=False)
        app.scroll(box, self.faces).pack(side="right", fill="y")
        self.faces.pack(side="left", fill="both", expand=True)
        self.faces.bind("<<TreeviewSelect>>", lambda e: self._show_buttons())
        self.faces.bind("<Double-1>", lambda e: self.faces.identify_row(e.y) and self.edit_btn.invoke())
        self.faces.bind("<Return>", lambda e: self.edit_btn.invoke())
        self.faces.bind("<Delete>", lambda e: self.del_btn.invoke())

        # empty list: one explanation and a single action
        self.empty = tk.Frame(box, bg=CARD)
        middle = tk.Frame(self.empty, bg=CARD)
        middle.place(relx=.5, rely=.45, anchor="center")
        self.empty_lbl = app.label(middle, "", fg=DIM)
        self.empty_lbl.pack(pady=(0, 12))
        self.empty_btn = app.button(middle, "", None)
        self.empty_btn.pack()
        self._show_empty()
        self._show_buttons()

    def _show_empty(self):
        if self.ids:
            self.empty.place_forget()
            self.list_btn.pack(side="right")
            return
        self.list_btn.pack_forget()             # the action is in the middle of the empty list
        if self.device is None:
            text, label, cmd = "No watch selected.", "Find Watch", self.scan
        else:
            text, label, cmd = "The list has not been read yet.", "Read List", self.refresh_faces
        self.empty_lbl.configure(text=text)
        self.empty_btn.configure(text=label, command=cmd)
        self.empty.place(x=0, y=0, relwidth=1, relheight=1)

    # ----------------------------------------------------------------------- key
    def _show_key(self):
        personal = self.keys.is_personal
        text = "Authentication key saved ✔" if personal else (
            "Authentication key: factory key" if self.keys.key else "Authentication key: missing")
        self.key_lbl.configure(text=text, fg=ui.GOOD if personal else DIM)

    def _store_key(self, key):
        try:
            self.keys.store(key)
        except OSError as exc:
            self.app.log(f"The key could not be saved: {exc}")
        self._show_key()

    def enter_key(self):
        if self.busy:
            return
        got = ask_key(self.app, self._visible(self.key_btn))
        if got is not None:
            self._store_key(got[0])
            self.app.say("Authentication key saved" if got[0] else "Authentication key erased")

    def fetch_key(self):
        if self.busy:
            return

        def done(key, _device):
            self._store_key(key)
            self.app.say("Authentication key received from the Zepp account")
        self.zepp = ZeppDialog(self.app, getattr(self.device, "address", ""), done, self._visible(self.zepp_btn))

    @staticmethod
    def _visible(widget):
        return widget if widget.winfo_ismapped() else None

    # ------------------------------------------------------------- search, device
    def scan(self):
        if self.busy:
            return
        self._set_busy(True)
        self.app.status.show_link("scanning")
        self.app.status.show_progress()
        self.app.say(f"Searching for Bluetooth devices ({SCAN_SECONDS:.0f} s)…")

        def worker():
            try:
                devices, heard, error = *scan_devices(SCAN_SECONDS), None
            except Exception as exc:  # noqa: BLE001 - Bluetooth off, no adapter…
                devices, heard, error = [], 0, str(exc)
            self.app.post(self._on_devices, devices, heard, error)
        threading.Thread(target=worker, daemon=True).start()

    def _on_devices(self, devices, heard, error):
        self._set_busy(False)
        self._show_link()
        if error:
            self.app.say("The search failed: is Bluetooth on?")
            self.app.log(f"Search error: {error}")
            return
        if heard == 0:
            self.app.log("Windows received no Bluetooth signal. If the connection fails, turn Bluetooth off and on "
                         "again in Windows.")
        if not devices:
            self.app.say("No device found")
            self.app.log("No named device found. Bring the watch closer, turn off Bluetooth on the phone, then search "
                         "again.")
            return
        if any(d.rssi is None and "amazfit" in d.name.lower() for d in devices):
            self.app.log("The watch is paired with Windows and does not advertise. If the connection fails, remove "
                         "that pairing in Settings › Bluetooth.")
        self._devices = devices
        self.device_cb.configure(values=[
            f"{d.name}  ({'paired' if d.rssi is None else f'{d.rssi} dBm'})  {d.device.address}" for d in devices])
        now = getattr(self.device, "address", None)
        self.device_cb.current(next((i for i, d in enumerate(devices) if d.device.address == now), 0))
        self._pick_device()
        self.app.say(f"{len(devices)} device(s) found")
        self.app.log("Devices: " + ", ".join(d.name for d in devices))

    def _pick_device(self):
        i = self.device_cb.current()
        if not 0 <= i < len(self._devices):
            return
        found = self._devices[i]
        if getattr(self.device, "address", None) != found.device.address:
            self.ids, self.active = [], None    # the list was the one of another watch
        self.device, self._name = found.device, found.name
        self._show_link()
        self._show_faces()

    _name = "Watch"

    def _show_link(self, link=None):
        self.app.status.show_link(link or ("ready" if self.device is not None else "none"), self._name)

    def _on_link(self, state):
        """Connection state reported by the Bluetooth thread."""
        self._show_link("ready" if state == "closed" else state)

    # ---------------------------------------------------------- faces on the watch
    def remember_face(self, ident, name, picture, replace=True):
        """Keeps the name and thumbnail; without `replace`, what is already known stays."""
        ident = wf_library.short_id(ident)
        if not replace and ident in self.library.names:
            return
        try:
            self.library.record(ident, name, picture)
        except (OSError, ValueError) as exc:
            self.app.log(f"The thumbnail could not be saved: {exc}")
        if ident in self.ids:
            self._show_faces()

    def _keep_copy(self, ident, data):
        try:
            self.library.keep(ident, data)
        except OSError as exc:
            self.app.log(f"The copy of the face could not be saved: {exc}")

    def _show_faces(self):
        keep = self.selected()
        self.faces.delete(*self.faces.get_children())
        self._thumbs = []
        mask = wf_crop.circle(THUMB, THUMB / 2)
        # first the faces that were added, then the built-in ones
        for ident in sorted(self.ids, key=lambda i: (i <= BUILTIN_MAX, i)):
            tile = Image.new("RGBA", (THUMB + 8, THUMB), (0, 0, 0, 0))
            picture = self.library.thumb(ident) or Image.new("RGB", (8, 8), "#2a3140")
            tile.paste(picture.resize((THUMB, THUMB), Image.LANCZOS), (0, 0), mask)
            self._thumbs.append(ImageTk.PhotoImage(tile))
            state = "● On display" if ident == self.active else "Built-in" if ident <= BUILTIN_MAX else ""
            self.faces.insert("", "end", iid=str(ident), text=" " + ui.shorten(self.library.name(ident), 40),
                              image=self._thumbs[-1], values=(ident, state and "   " + state))
        if keep in self.ids:
            self.faces.selection_set(str(keep))
        self._show_empty()
        self._show_buttons()

    def selected(self) -> Optional[int]:
        sel = self.faces.selection()
        return int(sel[0]) if sel else None

    # What makes sense for the selected face: also used by the menus.
    def can_edit(self) -> bool:
        ident = self.selected()
        return not self.busy and ident is not None and ident > BUILTIN_MAX

    def can_show(self) -> bool:
        ident = self.selected()
        return not self.busy and ident is not None and ident != self.active

    def can_delete(self) -> bool:
        return self.can_show() and self.can_edit()

    def is_idle(self) -> bool:
        return not self.busy

    def _show_buttons(self):
        for button, on in ((self.edit_btn, self.can_edit()), (self.show_btn, self.can_show()),
                           (self.del_btn, self.can_delete())):
            button.configure(state="normal" if on else "disabled")

    def _set_busy(self, busy: bool):
        self.busy = busy
        for button in (self.find_btn, self.list_btn, self.empty_btn, self.key_btn, self.zepp_btn):
            button.configure(state="disabled" if busy else "normal")
        self.device_cb.configure(state="disabled" if busy else "readonly")
        if not busy:
            self.app.status.hide_progress()
        self._show_buttons()

    def refresh_faces(self, quiet=False):
        if self.can_install():
            self._manage("list", 0, READING, quiet)

    def with_list(self, then):
        """Calls `then` once the faces on the watch are known."""
        if self.ids:
            then()
        else:
            self._manage("list", 0, READING, then=then)

    def edit_face(self):
        """Opens the selected face in the editor, from its copy on the PC."""
        if not self.can_edit():
            return
        ident = self.selected()
        path = self.library.file(ident)
        if path:
            self.app.editor.open_installed(path, ident)
            return
        if not messagebox.askokcancel(
                ui.APP_NAME, "The watch does not return the files of its faces, and ZeppFace has no copy of "
                f"“{self.library.name(ident)}” (no. {ident}) yet.\n\n"
                "Choose the folder of its .bin file: ZeppFace will find it by its number."):
            return
        folder = filedialog.askdirectory(title="Folder containing the .bin file of the face")
        if folder:
            self._search(folder, {ident}, ident)

    def activate_face(self):
        if self.can_show() and self.can_install():
            ident = self.selected()
            self._manage("activate", ident, f"Showing “{self.library.name(ident)}”…")

    def delete_face(self):
        if not self.can_delete() or not self.can_install():
            return
        ident = self.selected()
        warning = "" if self.library.file(ident) else "ZeppFace has no copy of this face: you may not have its file.\n\n"
        if ui.confirm(f"Delete “{self.library.name(ident)}” (no. {ident}) from the watch?\n\n{warning}"
                      "This cannot be undone: to get the face back, it has to be installed again. "
                      "The files on the PC are not touched.", icon="warning", default="no"):
            self._manage("delete", ident, f"Deleting “{self.library.name(ident)}”…")

    def _manage(self, action, ident, text, quiet=False, then=None, fail=""):
        """Starts an operation. `then()` follows a success, `fail` explains a failure."""
        self._then, self._fail = then, fail
        self._set_busy(True)
        self.app.status.show_progress()
        self.app.say(text)
        post = self.app.post
        FaceManager(
            action, ident, result=lambda ids, active: post(self._on_faces, ids, active),
            log=(lambda _m: None) if quiet else self.app.log,
            finished=lambda error: post(self._on_managed, action, error, quiet),
            link=lambda state: post(self._on_link, state), auth_key=self.keys.key).start(self.device)

    def _on_faces(self, ids, active):
        self.ids, self.active = ids, active
        self._show_faces()

    def _on_managed(self, action, error, quiet):
        self._set_busy(False)
        then, self._then, fail, self._fail = self._then, None, self._fail, ""
        if error:
            self._show_link("failed")
            self.app.say("The face list was not read again" if quiet else "The operation failed")
            self.app.log(f"FAILED: {error}")
            if not quiet:
                ui.show_error("\n\n".join(filter(None, (fail, error))))
            return
        self.app.say({"list": f"{len(self.ids)} faces on the watch", "delete": "Face deleted ✔",
                      "activate": "Face on display ✔"}[action])
        if then:
            then()

    # ------------------------------------------------------------ files of the PC
    def _search(self, folder, wanted, edit=None):
        """Looks for .bin files by number. `edit`: number of the face to open afterwards."""
        self.app.say("Searching your files…")
        names = dict(self.library.names)
        threading.Thread(target=lambda: self.app.post(
            self._on_found, wf_library.find_faces(folder, wanted, names), edit), daemon=True).start()

    def identify_faces(self):
        wanted = {i for i in self.ids if i not in self.library.names
                  or (i > BUILTIN_MAX and not self.library.file(i))}
        if not wanted:
            self.app.say("All the faces are already recognized" if self.ids else "Read the face list first")
            return
        folder = filedialog.askdirectory(title="Folder containing your .bin faces")
        if folder:
            self._search(folder, wanted)

    def _on_found(self, found, edit=None):
        for ident, name, picture, data in found:
            self.remember_face(ident, name, picture, replace=False)
            self._keep_copy(ident, data)
        self.app.say(f"{len(found)} face(s) recognized")
        if edit is None:
            return
        path = self.library.file(edit)
        if path:
            self.app.editor.open_installed(path, edit)
        else:
            ui.show_info(f"No .bin file in this folder has the number {edit}.")

    # --------------------------------------------------------------- installation
    def can_install(self) -> bool:
        """Checks that the watch can be used now; otherwise says why."""
        if self.busy:
            ui.show_info("An operation with the watch is already running.")
            return False
        if self.device is None:
            self.app.show_tab("watch")
            ui.show_info("Choose the watch first: Watch tab, Find Watch button.")
            return False
        if not self.keys.is_personal:
            self.app.show_tab("watch")
            return ui.confirm("No Zepp authentication key is saved.\n\n"
                              "A watch linked to Zepp refuses the factory key (error 0x07).\n\nTry anyway?")
        return True

    def install_file(self):
        """Installs a .bin file without changing it."""
        if not self.can_install():
            return
        path = filedialog.askopenfilename(title="Choose a .bin Face",
                                          filetypes=[("UIHH watch face", "*.bin"), ("All files", "*.*")])
        if not path:
            return
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError as exc:
            ui.show_error(f"The file cannot be read: {exc}")
            return
        try:
            face, images = wf.parse(data)
            picture = wf.render(face, images)
        except Exception:  # noqa: BLE001 - neither a known face nor a readable one
            picture = None
            if not ui.confirm("ZeppFace cannot read this file as a watch face.\nSend it anyway?",
                              icon="warning", default="no"):
                return
        self.install_data(data, os.path.splitext(os.path.basename(path))[0], picture)

    def install_data(self, data: bytes, name: str, picture=None, old=None):
        """Sends a face; the caller has already checked can_install().

        `old`: number of the face to remove from the watch once this one is installed.
        """
        if self.busy:
            self.app.say("Not installed: another operation is running")
            return
        crc32, crc16 = zlib.crc32(data) & 0xFFFFFFFF, wb.crc16_ccitt(data)
        self.app.log(f"— Installing {name} —")
        self.app.log(f"Size={len(data)} bytes  CRC32={crc32:08X}  CRC16={crc16:04X}")
        self._pending = ((int.from_bytes(data[18:22], "little"), name, picture), data, old)
        self.app.show_tab("watch")              # log visible
        self._set_busy(True)
        self.app.status.show_progress()
        self.log_text.tag_delete("progress")    # new line for this transfer
        self.app.say("Connecting to the watch…")
        post = self.app.post
        FaceUploader(
            data, crc32, crc16, progress=lambda percent, text: post(self._on_progress, percent, text),
            log=self.app.log, finished=lambda error: post(self._on_installed, error),
            link=lambda state: post(self._on_link, state), auth_key=self.keys.key).start(self.device)

    def _on_progress(self, percent, text):
        self.app.status.show_progress(percent)
        self.app.status.say(text)
        if percent is None:
            self.app.log(text)
        else:
            self._log_progress(text)

    def _on_installed(self, error):
        self._set_busy(False)
        known, data, old = self._pending
        self._pending = None
        if error:
            self._show_link("failed")
            self.app.say("The installation failed")
            self.app.log(f"FAILED: {error}")
            ui.show_error(error)
            return
        self.app.say("Face installed ✔")
        self.remember_face(*known)
        self._keep_copy(known[0], data)
        if old is not None:
            self._set_busy(True)                # lets the watch finish before going on
            self.app.status.show_progress()
            self.after(REPLACE_PAUSE, lambda: self._replace(wf_library.short_id(known[0]), old))
            return
        ui.show_info("Face installed!\n\nOn the watch: long press on the current face › choose the new one.")
        if not self.busy:                       # shows the updated list
            self._manage("list", 0, READING, quiet=True)

    def _replace(self, new, old):
        """The new face is installed: shows it, then removes the old one."""
        fail = "The new face is installed, but the old one is still on the watch."

        def finish():
            self.app.editor.replaced(old)
            self.app.say("Face replaced ✔")
            ui.show_info("Face replaced!\n\nThe new version is on display on the watch.")

        def remove():
            if old in self.ids:
                self._manage("delete", old, "Deleting the old version…", then=finish, fail=fail)
            else:
                finish()
        self._manage("activate", new, "Showing the new version…", then=remove, fail=fail)

    # ----------------------------------------------------------------------- log
    def append_log(self, text: str):
        self._write_log("end-1c", text)
        self.log_text.see("end")

    def _log_progress(self, text: str):
        """A single progress line, updated in place."""
        t = self.log_text
        at_end = t.yview()[1] >= 0.999
        where, position = t.tag_ranges("progress"), "end-1c"
        if where:
            position = t.index(where[0])
            t.configure(state="normal")
            t.delete(where[0], where[1])
        self._write_log(position, text, "progress")
        if at_end:
            t.see("end")

    def _write_log(self, position, text, *tags):
        self.log_text.configure(state="normal")
        self.log_text.insert(position, time.strftime("[%H:%M:%S] ") + text + "\n", *tags)
        self.log_text.configure(state="disabled")

    def clear_log(self):
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")
