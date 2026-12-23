"""
zf_account.py — authentication key of the watch: storage, manual entry, Zepp account.
"""
from __future__ import annotations

import os
import threading
import tkinter as tk
from typing import Optional

import zf_ui as ui
import zf_zepp
from zf_ble import DEFAULT_AUTH_KEY, parse_auth_key


class KeyStore:
    """Key of the watch, kept in a small text file."""

    def __init__(self, path: str):
        self.path = path
        try:
            with open(path, encoding="utf-8") as f:
                self.key: Optional[bytes] = parse_auth_key(f.read())
        except (OSError, ValueError):
            self.key = None

    @property
    def is_personal(self) -> bool:
        return bool(self.key) and self.key != DEFAULT_AUTH_KEY

    def store(self, key: Optional[bytes]):
        """Raises OSError if the file cannot be written; the key is used anyway."""
        self.key = key
        with open(self.path + ".tmp", "w", encoding="utf-8") as f:
            f.write(("0x" + key.hex()) if key else "")
        os.replace(self.path + ".tmp", self.path)


def ask_key(app, trigger=None):
    """(key or None,) typed by the user; None if cancelled."""
    def check(text):
        try:
            return (parse_auth_key(text),)
        except ValueError as exc:
            raise ValueError(f"Invalid key: {exc}") from exc
    return app.ask("Watch Key", "Authentication key",
                   "32 hexadecimal characters, with or without “0x”. Leave empty to erase the key.",
                   check, "Save", show="•", trigger=trigger)


class ZeppDialog:
    """Fetches the key through the Zepp account. `done(key, device)` is called with the one chosen."""

    INTRO = ("The watch only accepts faces after authentication with the key created by the Zepp app during "
             "pairing.\n\nSign in with the Zepp (Amazfit) account used on the phone. The e-mail and password are "
             "only used to query the Zepp API: they are neither saved nor sent elsewhere.")

    def __init__(self, app, address, done, trigger=None):
        self.app, self.done, self.address = app, done, (address or "").lower()
        self.devices: list = []
        self.win, frm = app.dialog("Get Key from Zepp Account", trigger)
        app.label(frm, self.INTRO, fg=ui.DIM, wraplength=400, justify="left").pack(anchor="w")
        self.email = self._field(frm, "E-mail or phone number")
        self.password = self._field(frm, "Password", "•")
        self.login_btn = app.button(frm, "Sign In", self.sign_in, "Primary")
        self.login_btn.pack(anchor="w", pady=(8, 0))
        self.status = app.label(frm, "", fg=ui.DIM, wraplength=400, justify="left", anchor="w")
        self.status.pack(fill="x", pady=(10, 0))
        app.label(frm, "Watch of the account", bold=True).pack(anchor="w", pady=(12, 4))
        row = tk.Frame(frm, bg=ui.CARD)
        row.pack(fill="x")
        self.device_cb = app.combo(row, width=36)
        self.device_cb.configure(state="disabled")
        self.device_cb.pack(side="left", fill="x", expand=True)
        self.use_btn = app.button(row, "Use This Key", self.use)
        self.use_btn.configure(state="disabled")
        self.use_btn.pack(side="left", padx=(ui.GAP, 0))
        app.open_dialog(self.win, self.email[1])

    def _field(self, parent, text, show=""):
        """(variable, field, error label)."""
        self.app.label(parent, text, bold=True).pack(anchor="w", pady=(12, 4))
        var = tk.StringVar()
        entry = self.app.entry(parent, var, show)
        entry.pack(fill="x")
        entry.bind("<Return>", lambda _e: self.sign_in())
        error = self.app.label(parent, "", fg=ui.BAD, anchor="w")
        error.pack(fill="x", pady=(3, 0))
        var.trace_add("write", lambda *_: (entry.state(["!invalid"]), error.configure(text="")))
        return var, entry, error

    def sign_in(self):
        if str(self.login_btn.cget("state")) == "disabled":
            return                              # already signing in
        email, password = self.email[0].get().strip(), self.password[0].get()
        for value, (_var, entry, error), text in ((password, self.password, "⚠ Enter the password."),
                                                  (email, self.email, "⚠ Enter the e-mail or phone number.")):
            if not value:
                entry.state(["invalid"])
                error.configure(text=text)
                entry.focus_set()
        if not email or not password:
            return
        self.login_btn.configure(state="disabled", text="Signing In…")
        self.status.configure(text="Signing in to the Zepp account…", fg=ui.DIM)
        self.device_cb.configure(values=[], state="disabled")
        self.use_btn.configure(state="disabled")

        def worker():
            try:
                devices, error = zf_zepp.get_auth_keys(email, password, log=self.app.log), None
            except Exception as exc:  # noqa: BLE001 - shown in the dialog
                devices, error = [], str(exc)
            self.app.post(self.show_result, devices, error)
        threading.Thread(target=worker, daemon=True).start()

    def show_result(self, devices, error=None):
        if not self.win.winfo_exists():
            return
        self.login_btn.configure(state="normal", text="Sign In")
        if error or not devices:
            error = error or "no device found"
            self.status.configure(text=f"⚠ Failed: {error}", fg=ui.BAD)
            self.app.log(f"Zepp: {error}")
            return
        self.devices = devices
        mine = [d["mac"].lower() == self.address for d in devices]
        self.device_cb.configure(state="readonly", values=[
            f"{'★ ' if own else ''}{d['mac']} · {'active' if d['active'] else 'inactive'} · "
            f"{'key available' if d['key'] else 'no key'}" for d, own in zip(devices, mine)])
        active = next((i for i, d in enumerate(devices) if d["active"]), 0)
        self.device_cb.current(mine.index(True) if True in mine else active)
        self.status.configure(fg=ui.DIM, text=f"{len(devices)} device(s) linked to the account. Choose the GTR 2e "
                                              "(★ = selected watch), then Use This Key.")
        self.use_btn.configure(state="normal")

    def use(self):
        device = self.devices[max(0, self.device_cb.current())]
        try:
            key = parse_auth_key("0x" + device["key"]) if device["key"] else None
        except ValueError:
            key = None
        if not key:
            ui.show_error("There is no key for this device.", self.win)
            return
        self.win.destroy()
        self.done(key, device)
