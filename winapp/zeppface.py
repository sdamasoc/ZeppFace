"""
ZeppFace (Windows) — creates, edits and installs watch faces for the Amazfit GTR 2e.

One window: menu bar, editor on the left (wf_editor.py), tabs on the right (settings of
the face, watch), status bar. Start it with:  python zeppface.py
"""
from __future__ import annotations

import contextlib
import os
import queue
import sys
import tkinter as tk
import traceback
from tkinter import ttk

import wf_builder as wb
import wf_library
import zf_help
import zf_ui as ui
import zf_update
from wf_editor import FaceEditor
from zf_account import KeyStore
from zf_bars import Command, MenuBar, StatusBar
from zf_data import DataFiles
from zf_watch import WatchPanel

HERE = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
POLL = 100                      # ms
UPDATE_DELAY = 3000             # ms after the start


class App(ui.Kit, tk.Tk):
    def __init__(self, folder: str = HERE):
        super().__init__()
        self.withdraw()                     # shown once it is built
        self.geometry("1040x860")
        self.minsize(1010, 800)
        self.configure(bg=ui.BG)

        self.files = DataFiles(folder)
        self.keys = KeyStore(self.files.key)
        self.library = wf_library.FaceLibrary(self.files.library)
        self.style = wb.Design()            # last choices of font, color and language
        self._posted: queue.Queue = queue.Queue()

        self.setup_style()
        self._build()
        if not self.editor.restore_work():
            self._first_face()
        self.update_idletasks()
        ui.dark_title(self)
        self.deiconify()
        self.after(50, lambda: ui.dark_title(self))
        self.after(POLL, self._run_posted)
        self.protocol("WM_DELETE_WINDOW", self.quit_app)

    def _first_face(self):
        """First start: takes over the face of the old creation screen, if any."""
        if os.path.exists(self.files.design):
            try:
                design = wb.load_design(self.files.design)
                self.style.font_design, self.style.font_weight = design.font_design, design.font_weight
                self.style.digit_color = design.digit_color
                self.editor.start(design, "My face")
                return
            except Exception as exc:  # noqa: BLE001 - damaged settings: new face
                self.log(f"Unreadable old face: {exc}")
        self.editor.new()

    def quit_app(self):
        if self.watch.busy and not ui.confirm("An operation with the watch is running. Quit anyway?"):
            return
        self.editor.commit_input()
        self.editor.save_work()
        self.destroy()

    # --------------------------------------------------------------------- build
    def _build(self):
        self.status = StatusBar(self)
        self.status.pack(side="bottom", fill="x")
        root = tk.Frame(self, bg=ui.BG)
        self.tabs = ttk.Notebook(root)
        self.face_tab = tk.Frame(self.tabs, bg=ui.BG, pady=12)
        self.watch = WatchPanel(self.tabs, self)
        self.editor = FaceEditor(root, self, self.face_tab)
        self.editor.pack(side="left", fill="y", padx=(0, 20))
        self.tabs.pack(side="left", fill="both", expand=True)
        self.tabs.add(self.face_tab, text="Face")
        self.tabs.add(self.watch, text="Watch")
        self.menu = MenuBar(self, self._menus())
        self.menu.pack(side="top", fill="x")
        root.pack(fill="both", expand=True, padx=16, pady=(12, 10))

    def _menus(self):
        e, w = self.editor, self.watch

        def has_face():
            return e.face and not e.busy

        def has_images():
            return bool(e.current_images())

        def can_scan():
            return w.is_idle() and w.device is not None
        return [
            ("&File", [
                Command("New", e.new, "Ctrl+N"),
                Command("Open…", e.open_bin, "Ctrl+O"),
                Command("Open Exported Folder…", e.open_folder),
                None,
                Command("Save", e.save, "Ctrl+S", has_face),
                Command("Save As…", e.save_as, "Ctrl+Shift+S", has_face),
                None,
                Command("Export Images and Structure…", e.save_folder, enabled=has_face),
                Command("Save Preview as PNG…", e.save_png, enabled=has_face),
                None,
                Command("Close Face", e.close, "Ctrl+W", has_face),
                Command("Exit", self.quit_app, "Alt+F4", bind=False)]),
            ("&Edit", [
                Command("Undo", e.undo, "Ctrl+Z", lambda: e.undo_stack),
                Command("Redo", e.redo, "Ctrl+Y", lambda: e.redo_stack),
                None,
                Command("Add Element…", e.add, "Ctrl+E", has_face),
                Command("Delete Element", e.delete, "Del", lambda: e.current and e.current.path, bind=False),
                None,
                Command("Recolor Element…", e.recolor, enabled=has_images),
                Command("Shift Element Hue…", e.hue_one, enabled=has_images),
                Command("Shift Hue of the Whole Face…", e.hue_all, enabled=has_face)]),
            ("&View", [
                Command("Face", lambda: self.show_tab("face"), "Ctrl+1"),
                Command("Watch", lambda: self.show_tab("watch"), "Ctrl+2"),
                None,
                Command("Idle Screen", e.switch_screen, "Ctrl+I", has_face, e.idle)]),
            ("&Watch", [
                Command("Find Watch", self._in_watch_tab(w.scan), "F5", w.is_idle),
                Command("Read List of Faces", self._in_watch_tab(w.refresh_faces), "F6", can_scan),
                None,
                Command("Install Current Face", e.install, "F9", lambda: has_face() and w.is_idle()),
                Command("Install .bin File As Is…", w.install_file, enabled=w.is_idle),
                None,
                Command("Edit Selected Face…", w.edit_face, enabled=w.can_edit),
                Command("Show Selected Face on Watch", w.activate_face, enabled=w.can_show),
                Command("Delete Selected Face from Watch…", w.delete_face, enabled=w.can_delete)]),
            ("&Tools", [
                Command("Recognize Faces from My Files…", self._in_watch_tab(w.identify_faces),
                        enabled=lambda: w.ids and w.is_idle()),
                None,
                Command("Get Key from Zepp Account…", w.fetch_key, enabled=w.is_idle),
                Command("Enter Key…", w.enter_key, enabled=w.is_idle),
                None,
                Command("Clear Log", w.clear_log)]),
            ("&Help", [
                Command("User Guide", lambda: zf_help.show_guide(self), "F1"),
                Command("Keyboard Shortcuts", lambda: zf_help.show_shortcuts(self)),
                None,
                Command("Check for Updates…", lambda: zf_update.check_now(self)),
                Command("About ZeppFace", lambda: zf_help.show_about(self))])]

    def _in_watch_tab(self, run):
        def command():
            self.show_tab("watch")
            run()
        return command

    def show_tab(self, name):
        self.tabs.select(self.watch if name == "watch" else self.face_tab)

    # -------------------------------------------------------------------- status
    def say(self, text: str):
        """Shows a message in the status bar and keeps it in the log."""
        self.status.say(text)
        self.log(text)

    def log(self, text: str):
        """Can be called from any thread."""
        self.post(self.watch.append_log, text)

    def show_face_state(self):
        e = self.editor
        name = wf_library.tidy(e.name) if e.face else ""
        self.title(f"{name}{' *' if e.dirty else ''} — ZeppFace" if e.face else "ZeppFace")
        self.status.face.configure(text=f"{'Modified · ' if e.dirty else ''}{len(e.images)} images" if e.face else "")

    # --------------------------------------------------------------- other threads
    def post(self, function, *args):
        """Runs `function` in the interface thread, soon. Can be called from any thread."""
        self._posted.put((function, args))

    def _run_posted(self):
        try:
            while True:
                function, args = self._posted.get_nowait()
                try:
                    function(*args)
                except Exception:  # noqa: BLE001 - one failure must not block the messages that follow
                    self.report_callback_exception(*sys.exc_info())
        except queue.Empty:
            pass
        with contextlib.suppress(tk.TclError):      # window closed meanwhile
            self.after(POLL, self._run_posted)

    def report_callback_exception(self, exc, value, trace):
        """An unexpected error is written to the log instead of being lost."""
        text = "".join(traceback.format_exception(exc, value, trace)).strip()
        with contextlib.suppress(tk.TclError):
            self.status.say(f"Unexpected error: {value}")
            self.watch.append_log(text)


def main():
    if sys.platform == "win32":
        with contextlib.suppress(Exception):    # sharp text on high-density screens
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
    app = App()
    app.after(UPDATE_DELAY, lambda: zf_update.check_quietly(app))
    app.mainloop()


if __name__ == "__main__":
    main()
