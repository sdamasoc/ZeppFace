"""
wf_library.py — memory of known faces: name and thumbnail by number.

The watch only returns numbers (16 bits). ZeppFace therefore remembers the
faces it opens or installs, and can recognize others from their .bin files.
"""
from __future__ import annotations

import json
import os
import random
import re
import struct

from PIL import Image

import wf_format as wf

THUMB = 48
BUILTIN_MAX = 999               # small numbers: faces built into the watch
OWN_FIRST, OWN_LAST = 60000, 65400      # numbers given by ZeppFace


def short_id(ident: int) -> int:
    """Number as the watch keeps it."""
    return ident & 0xFFFF


def is_own(ident: int) -> bool:
    return OWN_FIRST <= ident <= OWN_LAST


def tidy(name: str) -> str:
    """Readable name: without the date, numbers and hash of downloaded files."""
    short = re.sub(r"^\d{8}-|-\d+-[0-9a-f]{10}|_packed|\(\d+\)", "", name)
    return " ".join(re.sub(r"[_-]+", " ", short).split()) or name


class FaceLibrary:
    def __init__(self, path: str):
        self.path = path
        self.folder = os.path.splitext(path)[0]
        self.names: dict = {}
        try:
            with open(path, encoding="utf-8") as f:
                self.names = {int(k): str(v) for k, v in json.load(f).items()}
        except (OSError, ValueError, AttributeError):
            pass

    def name(self, ident: int) -> str:
        if ident in self.names:
            return tidy(self.names[ident])
        return "Built-in watch face" if ident <= BUILTIN_MAX else "Unknown face"

    def thumb(self, ident: int):
        try:
            with Image.open(os.path.join(self.folder, f"{ident}.png")) as im:
                return im.convert("RGB")
        except OSError:
            return None

    def file(self, ident: int):
        """Copy of the face installed under this number, or None."""
        path = os.path.join(self.folder, f"{short_id(ident)}.bin")
        return path if os.path.exists(path) else None

    def keep(self, ident: int, data: bytes):
        """Keeps a copy: the watch never returns the file of a face."""
        os.makedirs(self.folder, exist_ok=True)
        path = os.path.join(self.folder, f"{short_id(ident)}.bin")
        with open(path + ".tmp", "wb") as f:
            f.write(data)
        os.replace(path + ".tmp", path)

    def record(self, ident: int, name: str, picture=None):
        ident = short_id(ident)
        os.makedirs(self.folder, exist_ok=True)
        file = os.path.join(self.folder, f"{ident}.png")
        if picture is not None:
            picture.convert("RGB").resize((THUMB * 2, THUMB * 2), Image.LANCZOS).save(file)
        elif os.path.exists(file):          # do not keep the picture of another face
            os.remove(file)
        self.names[ident] = name
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.names, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def new_id(self, on_watch=()) -> int:
        taken = set(self.names) | set(on_watch)
        free = [i for i in range(OWN_FIRST, OWN_LAST + 1) if i not in taken]
        return random.choice(free or range(OWN_FIRST, OWN_LAST + 1))


def find_faces(folder: str, wanted, names=None):
    """Searches a folder for .bin files with a wanted number: [(number, name, picture, data)].

    If several files have the same number, the one with the known name wins.
    """
    names = names or {}
    found = {}
    for root, _dirs, files in os.walk(folder):
        for n in sorted(files):
            if not n.lower().endswith(".bin"):
                continue
            path = os.path.join(root, n)
            try:
                with open(path, "rb") as f:
                    head = f.read(22)
                    if len(head) < 22 or head[:4] != b"UIHH":
                        continue
                    ident = short_id(struct.unpack_from("<I", head, 18)[0])
                    name = os.path.splitext(n)[0]
                    if ident not in wanted or (ident in found and (
                            found[ident][0] == names.get(ident) or name != names.get(ident))):
                        continue
                    data = head + f.read()
                face, images = wf.parse(data)
                found[ident] = (name, wf.render(face, images), data)
            except Exception:  # unreadable file: move on to the next one
                continue
    return [(i, *v) for i, v in found.items()]
