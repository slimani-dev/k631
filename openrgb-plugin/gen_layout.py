#!/usr/bin/env python3
"""Generate k631_layout.h (OpenRGB matrix layout) from k631/data/keys.json."""
import json, os

here = os.path.dirname(os.path.abspath(__file__))
keys = json.load(open(os.path.join(here, "..", "k631", "data", "keys.json")))
ROWS = [13, 54, 95, 135, 176]          # keycap top edges in the driver artwork
U = 41.0                               # one key unit in the artwork

rows = {}
for k in keys:
    r = min(range(len(ROWS)), key=lambda i: abs(ROWS[i] - k["y1"]))
    rows.setdefault(r, []).append(k)

out, width = [], 0
for r in sorted(rows):
    col = -1
    for k in sorted(rows[r], key=lambda k: k["x1"]):
        col = max(col + 1, int(round((k["x1"] - 24) / U)))
        out.append((r, col, k))
        width = max(width, col + 1)

lines = ["/* generated from k631/data/keys.json by openrgb-plugin/gen_layout.py */",
         "#pragma once",
         "struct K631Key { const char* name; unsigned char slot; unsigned char row; unsigned char col; };",
         f"static const unsigned int K631_ROWS = {len(ROWS)};",
         f"static const unsigned int K631_COLS = {width};",
         f"static const unsigned int K631_KEY_COUNT = {len(out)};",
         f"static const K631Key K631_KEYS[{len(out)}] = {{"]
for r, c, k in out:
    name = k["name"].replace("\\", "\\\\")
    lines.append(f'    {{ "Key: {name}", {k["slot"]}, {r}, {c} }},')
lines.append("};")
open(os.path.join(here, "k631_layout.h"), "w").write("\n".join(lines) + "\n")
for r in sorted(rows):
    print(r, [n for rr, c, n in sorted((rr, c, k["name"]) for rr, c, k in out if rr == r)])
