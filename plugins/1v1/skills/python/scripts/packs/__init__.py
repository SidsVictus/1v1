"""Language packs. The core picks one per project; today only the Python pack exists.

A new language is a new module here with the same names as packs/python.py (see packs/README.md), plus its entry in
PACKS. Detection uses the marker files at the project root; ties and unknown projects fall back to Python, as before.
"""
import importlib, pathlib

PACKS = ("python",)


def detect(root):
    root = pathlib.Path(root)
    for name in PACKS:
        mod = importlib.import_module(f"packs.{name}")
        if any((root / m).exists() for m in mod.MARKERS): return mod
    return importlib.import_module("packs.python")
