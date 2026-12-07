"""Command line interface."""

from __future__ import annotations

import sys
import time

from . import __version__
from .colors import parse_color
from .device import SLOTS, DeviceError, Keyboard, find_hidraw
from .effects import EFFECTS
from .layout import by_name, load_keys

HELP = """\
k631 - lighting control for the Redragon Castor K631 PRO

usage: k631 <command> [args]

  list                     show the device node and key count
  list-keys                key -> LED slot table
  probe <slot>             light one slot red (calibration)
  all <colour>             paint every key
  key Esc=red Space=#00ff88
  effect <name> [color=.. color2=.. speed=..]
                           stream an effect until Ctrl+C
  save <effect> [colour|multi] [speed=0..4] [brightness=0..4]
                           switch the board's effect (live) and store it
  current                  show the effect stored on the board (what it runs)
  off                      turn the LEDs off
  restore-keymap           write the known-good keymap if the board's differs
  ui                       run the k631d bridge (Firefox/Zen; same as bin/k631d)
  e131 [--test ...]        E1.31 bridge for OpenRGB
  version                  print the version

colours: red, #ff2d55, ff2d55, f00, rgb(255,0,80)
effects: """ + ", ".join(EFFECTS) + "\n"


def cmd_list() -> None:
    path = find_hidraw()
    print(f"vendor interface: {path or 'not found'}")
    print(f"{len(load_keys())} keys mapped")


def cmd_probe(args: list[str]) -> None:
    slot = int(args[0]) if args else 1
    colors = [(0, 0, 0)] * SLOTS
    colors[slot] = (255, 0, 0)
    with Keyboard() as kb:
        kb.send_frame(colors)
    print(f"slot {slot} -> red")


def cmd_key(args: list[str]) -> None:
    colors = [(0, 0, 0)] * SLOTS
    names = by_name()
    for item in args:
        name, _, value = item.partition("=")
        key = names.get(name.lower())
        if not key:
            raise SystemExit(f"unknown key {name!r} (try: k631 list-keys)")
        colors[key["slot"]] = parse_color(value)
    with Keyboard() as kb:
        kb.send_frame(colors)
    print("ok")


def cmd_all(args: list[str]) -> None:
    color = parse_color(args[0] if args else "red")
    colors = [(0, 0, 0)] * SLOTS
    for key in load_keys():
        colors[key["slot"]] = color
    with Keyboard() as kb:
        kb.send_frame(colors)
    print("ok")


def cmd_effect(args: list[str]) -> None:
    from .engine import Engine

    name = args[0] if args else "rainbow-wave"
    if name not in EFFECTS:
        raise SystemExit(f"effects: {', '.join(EFFECTS)}")
    params: dict = {}
    for extra in args[1:]:
        if extra.startswith("color="):
            params["color"] = parse_color(extra[6:])
        elif extra.startswith("color2="):
            params["color2"] = parse_color(extra[7:])
        elif extra.startswith("speed="):
            params["speed"] = float(extra[6:])
    engine = Engine()
    engine.apply_state({"effect": name, "params": params})
    engine.start()
    print(f"{name} running - Ctrl+C to stop")
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        engine.stop()


def cmd_save(args: list[str]) -> None:
    """save <effect> [colour|multi] [speed=0..4] [brightness=0..4]"""
    from . import onboard

    name = args[0] if args else "static"
    if name not in onboard.MODES[:20]:
        raise SystemExit(f"effects: {', '.join(onboard.MODES[:20])}")
    colour, multi, speed, brightness = None, False, None, None
    for extra in args[1:]:
        if extra.startswith("speed="):
            speed = int(extra[6:])
        elif extra.startswith("brightness="):
            brightness = int(extra[11:])
        elif extra in ("multi", "multicolour"):
            multi = True
        else:
            colour = parse_color(extra)
    with Keyboard() as kb:
        st = onboard.save(kb, name, colour, brightness, speed, multi)
    print(f"{st['mode']} running and stored (colour {'multicolour' if st['multicolour'] else st['color']}, "
          f"speed {st['speed']}/4, brightness {st['brightness']}/4)")


def cmd_current(_args: list[str]) -> None:
    from . import onboard

    with Keyboard() as kb:
        s = onboard.read_state(kb)
    colour = "multicolour" if s["multicolour"] else s["color"]
    print(f"{s['mode']} (mode {s['mode_index']}), colour {colour}, "
          f"speed {s['speed']}/4, brightness {s['brightness']}/4")


def cmd_restore_keymap(_args: list[str]) -> None:
    from . import onboard

    with Keyboard() as kb:
        wrote = onboard.restore_keymap(kb)
    print("keymap restored from k631/data/onboard/d800.bin" if wrote else "keymap already matches the known-good table")


def cmd_off(_args: list[str]) -> None:
    with Keyboard() as kb:
        kb.send_frame([(0, 0, 0)] * SLOTS)
    print("off")


def cmd_ui(args: list[str]) -> int:
    """Run the k631d bridge (for Firefox/Zen; Chrome/Edge need nothing)."""
    from . import bridge

    bridge.main(args)
    return 0


def cmd_e131(args: list[str]) -> int:
    from . import e131

    return e131.main(args)


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(HELP)
        return 0
    cmd, args = argv[0], argv[1:]
    try:
        if cmd == "list":
            cmd_list()
        elif cmd == "list-keys":
            for key in load_keys():
                print(f'{key["name"]:>10}  slot {key["slot"]:>3}  table {key["table"]:>3}')
        elif cmd == "probe":
            cmd_probe(args)
        elif cmd == "key":
            cmd_key(args)
        elif cmd == "all":
            cmd_all(args)
        elif cmd == "save":
            cmd_save(args)
        elif cmd == "current":
            cmd_current(args)
        elif cmd == "restore-keymap":
            cmd_restore_keymap(args)
        elif cmd == "effect":
            cmd_effect(args)
        elif cmd == "off":
            cmd_off(args)
        elif cmd == "ui":
            return cmd_ui(args)
        elif cmd == "e131":
            return cmd_e131(args)
        elif cmd in ("version", "--version", "-V"):
            print(f"k631 {__version__}")
        else:
            print(f"unknown command: {cmd}\n", file=sys.stderr)
            print(HELP, file=sys.stderr)
            return 2
    except (DeviceError, ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0
