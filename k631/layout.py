"""The key map.

``data/keys.json`` is extracted from the ``[KEY]`` section of the official
driver's ``Cfg.ini`` by ``tools/gen_keys.py``.  Each entry has the keycap
rectangle used by the UI, the Windows VK code, and two LED indices:

    slot    index inside the live report 0x08 frame (1..89)
    table   index inside the on-flash per-key tables (21..119)
"""

from __future__ import annotations

import json
import os

DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "keys.json")

_cache: list[dict] | None = None


def load_keys() -> list[dict]:
    global _cache
    if _cache is None:
        with open(DATA_FILE, encoding="utf-8") as fh:
            _cache = json.load(fh)
    return _cache


def by_name() -> dict[str, dict]:
    return {k["name"].lower(): k for k in load_keys()}


def slot_by_name() -> dict[str, int]:
    """Lower-case key name -> report 0x08 slot."""
    return {k["name"].lower(): k["slot"] for k in load_keys()}


def row_order(keys: list[dict] | None = None) -> list[dict]:
    """Keys sorted left-to-right, top-to-bottom (used by the E1.31 bridge)."""
    return sorted(keys if keys is not None else load_keys(),
                  key=lambda k: (k["y1"] // 10, k["x1"]))
