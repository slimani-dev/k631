#!/usr/bin/env python3
"""Turn the vendor app's per-effect "unit" files into JSON paths.

The Windows driver ships ``Cartoon/*_unit.txt`` (and a few ``ET/*.txt``)
next to ``KeyboardDrv.exe``.  Each file describes one animation: every line
is a *unit* (a group of keys lit together) and the lines are in the order the
animation walks them.

    ; one unit per line, keys separated by commas
    esc,tab,caps,shift,ctrl,win,k45
    1,Q,A,Z,alt
    ...

Only the keys the K631 PRO actually has are kept; the files cover a full-size
board (F-row, numpad, PrintScreen, ...), so unknown tokens are dropped.

Usage:
    parse_cartoon.py /path/to/vendor/install k631/data/cartoon.json
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from k631.layout import load_keys

#: vendor token -> key name in keys.json (lower-case)
TOKENS = {
    "esc": "esc",
    "tab": "tab",
    "caps": "capslock",
    "shift": "lshift",
    "rshift": "rshift",
    "ctrl": "lctrl",
    "rctrl": None,
    "win": "lwin",
    "alt": "lalt",
    "ralt": "ralt",
    "back": "backspace",
    "del": "delete",
    "ins": None,
    "home": None,
    "end": None,
    "up": "up",
    "down": "down",
    "left": "left",
    "right": "right",
    "pgup": "pgup",
    "pgdn": "pgdn",
    "space": "space",
    "app": "app",
    "fn": "fn",
    "print": None,
    "scroll": None,
    "pause": None,
    "~": "`",
    "|": "\\",
    "<": ",",
    ">": ".",
    "?": "/",
    "k45": None,
    "k56": None,
}

#: files that describe an animation, in mode order where known
FILES = [
    "Cartoon/breath2_unit.txt",
    "Cartoon/wheel_unit.txt",
    "Cartoon/stream_unit.txt",
    "Cartoon/rotate_unit.txt",
    "Cartoon/windmill_unit.txt",
    "Cartoon/flower_unit.txt",
    "Cartoon/perfect_unit.txt",
    "ET/stream_h.txt",
    "ET/audiobar.txt",
    "ET/happy.txt",
    "ET/flower.txt",
]


def tokens(line: str) -> list[str]:
    line = line.strip()
    if not line or line.startswith(";"):
        return []
    return [t.strip().lower() for t in line.split(",") if t.strip()]


def parse_file(path: str, known: set[str]) -> list[list[str]]:
    groups = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            out = []
            for tok in tokens(raw):
                name = TOKENS.get(tok, tok)
                if name is None:
                    continue
                if name in known and name not in out:
                    out.append(name)
            if out:
                groups.append(out)
    return groups


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    root, dest = sys.argv[1], sys.argv[2]
    known = {k["name"].lower() for k in load_keys()}
    result = {}
    for rel in FILES:
        path = os.path.join(root, rel)
        if not os.path.exists(path):
            continue
        groups = parse_file(path, known)
        result[os.path.splitext(os.path.basename(rel))[0]] = groups
        missing = sorted(known - {n for g in groups for n in g})
        print(f"{rel:32s} units={len(groups):2d} keys={sum(len(g) for g in groups):3d} "
              f"unused={len(missing)}")
        if missing:
            print("   not in this file:", ", ".join(missing[:12]))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    print("wrote", dest)


if __name__ == "__main__":
    main()
