#!/usr/bin/env python3
"""Add or remove the K631 PRO E1.31 device in OpenRGB's settings.

usage: openrgb_device.py add|remove [--config PATH]

OpenRGB keeps manually added devices in ``E131Devices.devices``.  This tool
merges our entry in (or takes it out) without touching anything else.

``keepalive_time`` is deliberately omitted: a non-zero value makes the E1.31
controller's background thread crash OpenRGB (0.9/1.x).
"""

from __future__ import annotations

import argparse
import json
import os
import sys

NAME = "K631 PRO"
DEVICE = {
    "name": NAME,
    "ip": "127.0.0.1",
    "start_universe": 1,
    "start_channel": 1,
    "num_leds": 68,
    "universe_size": 512,
}


def candidates() -> list[str]:
    home = os.path.expanduser("~")
    return [
        os.path.join(home, ".config", "OpenRGB", "OpenRGB.json"),
        os.path.join(home, ".var", "app", "org.openrgb.OpenRGB", "config", "OpenRGB", "OpenRGB.json"),
    ]


def openrgb_present() -> bool:
    home = os.path.expanduser("~")
    return (
        any(os.path.exists(p) for p in candidates())
        or os.path.exists("/usr/bin/openrgb")
        or os.path.exists(os.path.join(home, "Applications", "OpenRGB.AppImage"))
    )


def load(path: str) -> dict:
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def save(path: str, cfg: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=4)


def entries(cfg: dict) -> list[dict]:
    return list(cfg.get("E131Devices", {}).get("devices", []))


def add(path: str) -> None:
    cfg = load(path)
    devices = [d for d in entries(cfg) if d.get("name") != NAME]
    devices.append(DEVICE)
    cfg["E131Devices"] = {"devices": devices}
    cfg.setdefault("Detectors", {}).setdefault("detectors", {})["E1.31"] = True
    save(path, cfg)
    print(f"    {path}: '{NAME}' E1.31 device configured")


def remove(path: str) -> None:
    if not os.path.exists(path):
        return
    cfg = load(path)
    if "E131Devices" not in cfg:
        return
    devices = [d for d in entries(cfg) if d.get("name") != NAME]
    cfg["E131Devices"] = {"devices": devices}
    save(path, cfg)
    print(f"    {path}: '{NAME}' device removed")


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("add", "remove"))
    p.add_argument("--config", help="explicit OpenRGB.json path")
    args = p.parse_args(argv)

    paths = [args.config] if args.config else [p for p in candidates() if os.path.exists(p)]

    if args.action == "add":
        if not paths:
            if not openrgb_present():
                print("    OpenRGB not installed — skipped (see docs/OPENRGB.md)")
                return 0
            paths = [candidates()[0]]
        for path in paths:
            add(path)
        return 0

    if not paths:
        paths = [p for p in candidates() if os.path.exists(p)]
    for path in paths:
        remove(path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
