"""
zf_help.py — Help menu: user guide, keyboard shortcuts, about.
"""
from __future__ import annotations

import tkinter as tk

import zf_ui as ui

VERSION = "2.1"

GUIDE = [
    ("Create or edit a face", [
        "File › New starts from a simple face. File › Open… loads a .bin file, compressed or not.",
        "Click an element in the preview or in the list, then drag it, use the arrow keys or type its position.",
        "Add… sorts the elements by category and shows the result before adding: time, date, activity, weather, "
        "gauges, status icons, frames and GPX tracks.",
        "Tick Idle screen to edit the always-on screen separately.",
        "The current face is kept automatically and comes back at the next start."]),
    ("Connect the watch", [
        "Turn off Bluetooth on the phone: otherwise the watch stays connected to the Zepp app.",
        "Do not pair the watch with Windows. If it is already paired and the connection fails, remove that pairing "
        "in Settings › Bluetooth.",
        "The first time, get the key of the watch with Tools › Get Key from Zepp Account…, or enter it.",
        "Watch › Find Watch, then choose it. ZeppFace connects only while it works; the status bar shows it."]),
    ("Install and manage faces", [
        "Install on Watch sends the current face. Sending takes about a minute, then the watch checks the face, "
        "which can take 2 minutes or more. Keep the watch close.",
        "If the face is already on the watch, ZeppFace offers to replace it: the new version is installed and shown "
        "first, the old one is deleted last.",
        "Read List shows the faces on the watch. Only the faces you added can be edited or deleted.",
        "The watch never returns the file of a face. ZeppFace keeps a copy of those it installs; for the others it "
        "asks once for the folder of the .bin file."]),
    ("If something goes wrong", [
        "No answer: bring the watch closer, turn off Bluetooth on the phone, remove the Windows pairing, then turn "
        "Bluetooth off and on in Windows.",
        "Key refused: get the key again and choose the line of the right watch.",
        "The watch is full: delete a face in the Watch tab, then install again. Faces with a large gauge around the "
        "screen take the most space.",
        "Black face: open its file in ZeppFace and install it again."]),
]


def _text_dialog(app, title, width, height):
    """(window, read-only text box) with the styles of the help pages."""
    win, body = app.dialog(title)
    text = tk.Text(body, width=width, height=height, bg=ui.CARD, fg=ui.TEXT, bd=0, highlightthickness=0, wrap="word",
                   font=ui.FONT, spacing3=5, cursor="arrow", padx=2)
    app.scroll(body, text).pack(side="right", fill="y")
    text.pack(side="left", fill="both", expand=True)
    text.tag_configure("title", font=ui.TITLE, spacing1=10, spacing3=6)
    text.tag_configure("item", lmargin1=4, lmargin2=16)
    row = tk.Frame(win, bg=ui.CARD)
    row.pack(fill="x", pady=(14, 0))
    close = app.button(row, "Close", win.destroy)
    close.pack(side="right")
    return win, text, close


def show_guide(app):
    win, text, close = _text_dialog(app, "User Guide", 84, 27)
    for title, items in GUIDE:
        text.insert("end", title + "\n", "title")
        for item in items:
            text.insert("end", f"•  {item}\n", "item")
    text.configure(state="disabled")
    app.open_dialog(win, close)


def show_shortcuts(app):
    win, text, close = _text_dialog(app, "Keyboard Shortcuts", 52, 25)
    text.configure(tabs=(230,))
    last = None
    extra = [("Preview", "Move the element", "Arrow keys"), ("Preview", "Open a menu", "Alt+letter")]
    for menu, label, keys in app.menu.shortcuts() + extra:
        if menu != last:
            text.insert("end", menu + "\n", "title")
            last = menu
        text.insert("end", f"{label}\t{keys}\n", "item")
    text.configure(state="disabled")
    app.open_dialog(win, close)


def show_about(app):
    win, body = app.dialog("About ZeppFace")
    app.label(body, f"ZeppFace {VERSION}", size=14, bold=True).pack(anchor="w")
    app.label(body, "Creates, edits and installs watch faces for the Amazfit GTR 2e.\n\n"
                    "Unofficial tool, not affiliated with Amazfit or Zepp Health.\n"
                    "Your key and faces stay on this PC.", fg=ui.DIM, justify="left").pack(anchor="w", pady=(6, 14))
    close = app.button(body, "Close", win.destroy)
    close.pack(anchor="e")
    app.open_dialog(win, close)
