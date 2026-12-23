"""
zf_data.py — files ZeppFace keeps beside the program.
"""
from __future__ import annotations

import contextlib
import os


def adopt(folder: str, new: str, old: str, companions=()) -> str:
    """Path of a data file. Files named by the French versions are renamed, all together or not at all."""
    target, source = os.path.join(folder, new), os.path.join(folder, old)
    if os.path.exists(target) or not os.path.exists(source):
        return target
    moved = []
    try:
        for a, b in ((old, new), *companions):
            a, b = os.path.join(folder, a), os.path.join(folder, b)
            if os.path.exists(a):
                os.rename(a, b)
                moved.append((a, b))
    except OSError:                             # a file is in use: keep the old names for this time
        for a, b in reversed(moved):
            with contextlib.suppress(OSError):
                os.rename(b, a)
        return source
    return target


class DataFiles:
    def __init__(self, folder: str):
        self.key = os.path.join(folder, "zeppface_key.txt")
        self.design = os.path.join(folder, "zeppface_design.json")      # first versions
        self.work = adopt(folder, "zeppface_work.bin", "zeppface_encours.bin",
                          [("zeppface_encours.bin.json", "zeppface_work.bin.json")])
        self.library = adopt(folder, "zeppface_faces.json", "zeppface_cadrans.json",
                             [("zeppface_cadrans", "zeppface_faces")])
