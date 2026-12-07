#!/usr/bin/env python3
"""Extract the [KEY] section of the official driver's Cfg.ini into keys.json.

usage: python3 tools/gen_keys.py "Cfg.ini" k631/data/keys.json

Each K line is:  x1,y1,x2,y2, 0x02,0x<vk>,0x00, <slot>, <table>

  slot   index used by the live per-key frame (HID report 0x08)
  table  index used by the on-flash per-key colour tables (0xBC00)
"""
import json
import re
import sys

KEYS_RE = re.compile(r"^K(\d+)=(.*)$")
NAME_RE = re.compile(r"^;(.*)$")


def main(cfg_path, out_path):
    keys = []
    label = None
    for raw in open(cfg_path, encoding="utf-8", errors="replace"):
        line = raw.strip().lstrip("\ufeff")
        if line.startswith(";"):
            label = line[1:].strip()
            continue
        m = KEYS_RE.match(line)
        if not m:
            continue
        parts = [p.strip() for p in m.group(2).split(",")]
        if len(parts) != 9:
            continue
        x1, y1, x2, y2 = (int(v) for v in parts[:4])
        vk = int(parts[5], 0)
        slot = int(parts[7])
        table = int(parts[8])
        keys.append({
            "name": label if label else f"K{m.group(1)}",
            "x1": x1, "y1": y1, "x2": x2, "y2": y2,
            "vk": vk, "slot": slot, "table": table,
        })
    keys.sort(key=lambda k: (k["y1"], k["x1"]))
    json.dump(keys, open(out_path, "w"), indent=1)
    print(f"{len(keys)} keys -> {out_path}")
    slots = sorted(k["slot"] for k in keys)
    print("slot range", slots[0], "..", slots[-1], "unique", len(set(slots)))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
