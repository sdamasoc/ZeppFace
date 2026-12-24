"""
zf_bars.py — menu bar and status bar of the main window.
"""
from __future__ import annotations

import tkinter as tk
from dataclasses import dataclass
from tkinter import ttk
from typing import Callable, Optional

import zf_ui as ui


@dataclass
class Command:
    """Menu entry. `keys`: "Ctrl+Shift+S", "F5"… `enabled`: tells whether it makes sense now."""
    label: str
    run: Callable
    keys: str = ""
    enabled: Callable[[], object] = lambda: True
    variable: Optional[tk.Variable] = None      # makes it a check box
    bind: bool = True                           # False: the key only works in some places


def key_events(keys: str) -> list:
    """"Ctrl+Shift+S" -> the Tk events to bind."""
    *modifiers, key = keys.split("+")
    prefix = "".join({"Ctrl": "Control-", "Shift": "Shift-", "Alt": "Alt-"}[m] for m in modifiers)
    if len(key) > 1 or not key.isalpha():
        return [f"<{prefix}Key-{key}>" if len(key) == 1 else f"<{prefix}{key}>"]
    # both cases: Caps Lock must not disable a shortcut
    return [f"<{prefix}{key.upper()}>", f"<{prefix}{key.lower()}>"]


class MenuBar(tk.Frame):
    """Menus in the colors of the application. Alt+letter opens them, like native ones."""

    def __init__(self, app, menus):
        """`menus`: [(title, [Command or None for a separator])]. "&" marks the Alt letter."""
        super().__init__(app, bg=ui.CARD)
        self.menus, self._entries = {}, []
        for title, commands in menus:
            underline = title.index("&")
            title = title.replace("&", "")
            button = tk.Menubutton(self, text=title, underline=underline, bg=ui.CARD, fg=ui.TEXT, font=ui.FONT, bd=0,
                                   activebackground=ui.RAISED, activeforeground=ui.TEXT, padx=10, pady=5,
                                   highlightthickness=0)
            menu = tk.Menu(button, tearoff=0, bg=ui.CARD, fg=ui.TEXT, activebackground=ui.SELECT, bd=0, relief="flat",
                           activeforeground="#ffffff", disabledforeground=ui.OFF, selectcolor=ui.TEXT,
                           activeborderwidth=3, font=ui.FONT)
            button.configure(menu=menu)
            button.pack(side="left")
            self.menus[title] = (menu, commands)
            for c in commands:
                self._add(app, menu, c)
            menu.configure(postcommand=lambda t=title: self.refresh(t))

    def _add(self, app, menu, c):
        if c is None:
            menu.add_separator(background=ui.CARD)
            return
        options = {"label": c.label, "accelerator": c.keys, "command": c.run}
        if c.variable is None:
            menu.add_command(**options)
        else:
            menu.add_checkbutton(variable=c.variable, **options)
        if c.keys and c.bind:
            for event in key_events(c.keys):
                app.bind(event, lambda _e, c=c: self._shortcut(c))

    @staticmethod
    def _shortcut(c):
        if c.enabled():
            if c.variable is not None:
                c.variable.set(not c.variable.get())
            c.run()
        return "break"

    def refresh(self, title):
        """Grays out what cannot be done now."""
        menu, commands = self.menus[title]
        for i, c in enumerate(commands):
            if c is not None:
                menu.entryconfigure(i, state="normal" if c.enabled() else "disabled")

    def shortcuts(self) -> list:
        """[(menu, label, keys)] of the commands that have a shortcut."""
        return [(title, c.label.rstrip("…"), c.keys) for title, (_m, commands) in self.menus.items()
                for c in commands if c is not None and c.keys]


class StatusBar(tk.Frame):
    """Watch state, last message with its progress, and state of the current face."""

    LINKS = {"none": (ui.OFF, "No watch selected"), "ready": (ui.DIM, "{name}: ready"),
             "scanning": (ui.WARN, "Searching…"), "connecting": (ui.WARN, "{name}: connecting…"),
             "connected": (ui.GOOD, "{name}: connected"), "failed": (ui.BAD, "{name}: not reachable")}

    def __init__(self, app):
        super().__init__(app, bg=ui.CARD, padx=14, pady=5)
        self.link = "none"
        self._dot = app.label(self, "●", fg=ui.OFF)
        self._dot.pack(side="left")
        self.watch = app.label(self, "", anchor="w")
        self.watch.pack(side="left", padx=(6, 18))
        self.face = app.label(self, "", fg=ui.DIM, anchor="e")
        self.face.pack(side="right", padx=(18, 0))
        self.update_note = app.label(self, "", fg=ui.FOCUS, cursor="hand2")
        self.percent = app.label(self, "", fg=ui.DIM, width=5, anchor="e")
        self.bar = ttk.Progressbar(self, maximum=100, length=170)
        self.message = app.label(self, "", fg=ui.DIM, anchor="w")
        self.message.pack(side="left", fill="x", expand=True)
        self.show_link("none")

    def show_link(self, link, name="Watch"):
        self.link = link
        color, text = self.LINKS[link]
        self._dot.configure(fg=color)
        self.watch.configure(text=text.format(name=ui.shorten(name, 28)))

    def say(self, text):
        self.message.configure(text=ui.shorten(" ".join(text.split()), 110))

    def show_update(self, version, run):
        """Clickable note that stays until the end: a newer version exists."""
        self.update_note.configure(text=f"Version {version} available")
        self.update_note.bind("<Button-1>", lambda _e: run())
        if not self.update_note.winfo_manager():
            self.update_note.pack(side="right", before=self.face, padx=(18, 0))

    def show_progress(self, percent=None):
        """Percentage of the operation; None: running, for an unknown time."""
        if not self.bar.winfo_manager():
            self.percent.pack(side="right", before=self.message)
            self.bar.pack(side="right", before=self.message, padx=(12, 0))
        running = str(self.bar.cget("mode")) == "indeterminate"
        if percent is None:
            self.percent.configure(text="")
            if not running:
                self.bar.configure(mode="indeterminate", value=0)
                self.bar.start(20)
        else:
            if running:
                self.bar.stop()
                self.bar.configure(mode="determinate")
            self.bar.configure(value=percent)
            self.percent.configure(text=f"{percent}%")

    def hide_progress(self):
        self.bar.stop()
        self.bar.configure(mode="determinate", value=0)
        self.bar.pack_forget()
        self.percent.pack_forget()
