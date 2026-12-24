"""
zf_update.py — looks for a newer version of ZeppFace on GitHub.

Only the number of the latest release is read; nothing is downloaded or installed, and
nothing about the user or the watch is sent. The user downloads the new version from
the release page.
"""
from __future__ import annotations

import json
import re
import threading
import urllib.request
import webbrowser

import zf_ui as ui
from zf_help import VERSION

LATEST_API = "https://api.github.com/repos/sdamasoc/ZeppFace/releases/latest"
DOWNLOAD_PAGE = "https://github.com/sdamasoc/ZeppFace/releases/latest"
TIMEOUT = 10                    # seconds
MAX_ANSWER = 1_000_000          # bytes


def parse_version(text: str) -> tuple:
    """"v2.1" -> (2, 1). Trailing zeros do not count: 2.1.0 is 2.1."""
    match = re.fullmatch(r"v?(\d+(?:\.\d+)*)", str(text).strip())
    if not match:
        raise ValueError(f"unknown version number: {text!r}")
    numbers = [int(n) for n in match[1].split(".")]
    while len(numbers) > 1 and not numbers[-1]:
        numbers.pop()
    return tuple(numbers)


def is_newer(version: str, current: str = VERSION) -> bool:
    return parse_version(version) > parse_version(current)


def latest_version() -> str:
    """Number of the latest published version, for example "2.1"."""
    request = urllib.request.Request(LATEST_API, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "ZeppFace"})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
        tag = json.loads(answer.read(MAX_ANSWER))["tag_name"]
    parse_version(tag)                          # refuses anything that is not a number
    return tag.strip().lstrip("v")


def _in_background(app, done):
    """Calls done(version, error) in the interface thread."""
    def worker():
        try:
            app.post(done, latest_version(), None)
        except Exception as exc:  # noqa: BLE001 - no network, GitHub limit, unexpected answer
            app.post(done, None, exc)
    threading.Thread(target=worker, daemon=True).start()


def check_quietly(app):
    """At startup: a note in the status bar if there is a newer version, otherwise nothing."""
    def done(version, _error):
        if version and is_newer(version):
            app.log(f"ZeppFace {version} is available (this is {VERSION})")
            app.status.show_update(version, lambda: offer(version, app))
    _in_background(app, done)


def check_now(app):
    """Help menu: always answers."""
    def done(version, error):
        if error:
            app.say("The latest version could not be read")
            app.log(f"Update check: {error}")
            ui.show_error("ZeppFace could not check for a new version.\n\n"
                          "Check the Internet connection and try again later.", app)
        elif is_newer(version):
            app.say(f"ZeppFace {version} is available")
            app.status.show_update(version, lambda: offer(version, app))
            offer(version, app)
        else:
            app.say("ZeppFace is up to date")
            ui.show_info(f"ZeppFace {VERSION} is the latest version.", app)
    app.say("Checking for a new version…")
    _in_background(app, done)


def offer(version, app):
    if ui.confirm(f"ZeppFace {version} is available. You have version {VERSION}.\n\n"
                  "Open the download page? To update, close ZeppFace and replace ZeppFace.exe in its folder: "
                  "your faces and settings are kept.", app):
        webbrowser.open(DOWNLOAD_PAGE)
