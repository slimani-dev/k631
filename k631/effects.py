"""Host-side effects.

The names and order mirror the board's own table in the driver
(``tc_led_mode1..22`` / ``Cfg.ini LedOpt1..21``).  The firmware animation lives
in the keyboard; these are close re-implementations rendered on the host so the
UI and the daemon can drive the same look over plain LED frames.

Each effect returns 126 (r, g, b) tuples, already scaled by its own per-key
brightness.  The engine applies the global brightness on top.
"""

from __future__ import annotations

import colorsys
import json
import math
import os
import random

from .colors import blend, clamp, scale
from .device import SLOTS
from .layout import row_order, slot_by_name

MINX, MAXX = 23.0, 664.0
MINY, MAXY = 13.0, 205.0

_state: dict = {}
_rng = random.Random()

# --------------------------------------------------------------------------
# animation paths extracted from the vendor driver's Cartoon/*_unit.txt
# (tools/parse_cartoon.py).  Each path is a list of units; the units are the
# order the animation walks, and every unit lists the keys lit together.
# --------------------------------------------------------------------------

_paths: dict[str, list[list[int]]] = {}
_path_index: dict[str, dict[int, tuple[int, float, int, int]]] = {}


def _load_paths() -> None:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "cartoon.json")
    try:
        raw = json.load(open(path, encoding="utf-8"))
    except OSError:
        return
    names = slot_by_name()
    for name, groups in raw.items():
        units = [[names[key] for key in group if key in names] for group in groups]
        units = [unit for unit in units if unit]
        _paths[name] = units
        index: dict[int, tuple[int, float, int, int]] = {}
        total = len(units)
        for ui, unit in enumerate(units):
            last = max(1, len(unit) - 1)
            for pi, slot in enumerate(unit):
                index[slot] = (ui, pi / last, last + 1, total)
        _path_index[name] = index


_load_paths()


def _path_unit(k, name: str) -> float:
    """Position along the animation path, 0..1."""
    entry = _path_index.get(name, {}).get(k["slot"])
    if not entry or entry[3] < 2:
        return _nx(k)
    return entry[0] / (entry[3] - 1)


def _path_pos(k, name: str) -> float:
    """Position inside a unit (top-to-bottom for column paths), 0..1."""
    entry = _path_index.get(name, {}).get(k["slot"])
    return entry[1] if entry else _ny(k)


def _on_path(k, name: str) -> bool:
    return k["slot"] in _path_index.get(name, {})



def _nx(k):
    return (k["x1"] - MINX) / (MAXX - MINX)


def _ny(k):
    return (k["y1"] - MINY) / (MAXY - MINY)


def _hue01(h):
    r, g, b = colorsys.hsv_to_rgb(((h % 1) + 1) % 1, 1, 1)
    return (clamp(r * 255), clamp(g * 255), clamp(b * 255))


def _hue(hexstr):
    return 0.0


class Effect:
    """Base effect.  ``fn(k, t, params)`` -> ((r, g, b), brightness 0..1)."""

    name = "static"
    fn = None

    def render(self, t, keys, params):
        colors = [(0, 0, 0)] * SLOTS
        for k in keys:
            c, bri = self.fn(k, t, params)
            colors[k["slot"]] = scale(c, max(0.0, min(1.0, bri)))
        return colors


class Solid(Effect):
    name = "solid"

    def render(self, t, keys, params):
        c = params.get("color", (255, 255, 255))
        return [c] * SLOTS


class _Fn(Effect):
    def __init__(self, name, fn):
        self.name = name
        self.fn = fn


def _speed(params):
    return float(params.get("speed", 1.0))


#: the board's 7-entry palette (page 0xC800)
_MULTI_PALETTE = [(255, 0, 0), (0, 0, 255), (0, 255, 0), (255, 255, 0),
                  (255, 0, 255), (0, 255, 255), (255, 255, 255)]


def _slot_hash(slot: int, seed: int = 0) -> int:
    """Stable per-key mix, identical to keyPaletteColor() in the Studio."""
    x = ((slot + 1) ^ ((seed * 2654435761) & 0xFFFFFFFF)) & 0xFFFFFFFF
    x = (x * 2654435761) & 0xFFFFFFFF
    x ^= x >> 13
    x = (x * 1274126177) & 0xFFFFFFFF
    x ^= x >> 16
    return x & 0xFFFFFFFF


def _key_color(k, params):
    if params.get("multicolour"):
        return _MULTI_PALETTE[_slot_hash(k["slot"]) % 7]
    return _color(params)


def _color(params):
    return tuple(params.get("color", (255, 0, 60)))


# --------------------------------------------------------------------------
# mode bodies (same formulas as ui/studio.html)
# --------------------------------------------------------------------------

def _static(k, t, p):
    colors = p.get("perkey") or {}
    c = colors.get(str(k["slot"])) or colors.get(k["slot"])
    return (tuple(c) if c else _key_color(k, p)), 1.0


def _breathing(k, t, p):
    return _key_color(k, p), 0.15 + 0.85 * (0.5 + 0.5 * math.sin(t * 2.2 * _speed(p)))


def _rainbow_solid(k, t, p):
    return _hue01(_path_unit(k, "stream_unit") * 0.85), 1.0


def _rainbow_wave(k, t, p):
    return _hue01(_path_unit(k, "stream_unit") - t * 0.25 * _speed(p)), 1.0


def _spectrum(k, t, p):
    return _hue01(t * 0.12 * _speed(p)), 1.0


def _blink(k, t, p):
    on = int(t * 2 * _speed(p)) % 2
    return _color(p), 1.0 if on else 0.03


def _raindrops(k, t, p):
    u = _path_unit(k, "stream_unit")
    ph = (math.sin(u * 127.1) * 43758.5453) % 1 * 1.4
    y = ((t * 0.4 * _speed(p) + ph) % 1.4) - 0.2
    f = max(0.0, 1 - abs(_path_pos(k, "stream_unit") - y) * 9)
    return _key_color(k, p), 0.03 + 0.97 * f * f


def _rainbow_wheel(k, t, p):
    u = _path_unit(k, "wheel_unit")
    return _hue01(u + t * 0.08 * _speed(p)), 1.0


def _waves(k, t, p):
    u = _path_unit(k, "stream_unit")
    w = math.sin(u * math.tau * 2 - t * 1.6 * _speed(p)) * 0.5 + 0.5
    return _hue01(w * 0.85), 1.0


def _stars(k, t, p):
    key = k["slot"]
    d = _state.get(key, 0.0) * 0.93
    if _rng.random() < 0.008 * _speed(p):
        d = 1.0
    _state[key] = d
    return _key_color(k, p), 0.03 + 0.97 * d


#: slot -> palette colour for one mode-9 speed (same table as the Studio)
_SHADOW_MAPS: dict[int, dict[int, tuple]] = {}


def _shadow_palette(speed: int, slot: int):
    """Mode 9's static per-key colour for this speed.

    The map is built step by step: each speed keeps most of the previous
    arrangement and re-colours about a fifth of the keys, matching the change
    seen on the board when the speed steps up.
    """
    cache = _SHADOW_MAPS.setdefault(speed, {})
    colour = cache.get(slot)
    if colour is None:
        idx = _slot_hash(slot, 1) % 7
        for s in range(2, speed + 1):
            h = _slot_hash(slot, s * 31 + 7)
            if h % 100 < 18:
                idx = (idx + 1 + ((h >> 8) % 6)) % 7
        colour = _MULTI_PALETTE[idx]
        cache[slot] = colour
    return colour


def _shadow(k, t, p):
    """The firmware's mode 9: static, one random colour per key.

    Nothing animates.  A speed change re-colours part of the arrangement
    (roughly a fifth of the keys per step), not all of it.
    """
    speed = max(1, min(5, int(round(_speed(p)))))
    if p.get("multicolour"):
        return _shadow_palette(speed, k["slot"]), 1.0
    return _color(p), 1.0


def _snake(k, t, p):
    order = _state.get("order") or {}
    idx = order.get(k["slot"], 0)
    head = int(t * 8 * _speed(p)) % 68
    d = (head - idx + 68) % 68
    if d == 0:
        return (255, 255, 255), 1.0
    if d < 6:
        return _key_color(k, p), 1 - d / 7
    return _key_color(k, p), 0.03


def _neon_flow(k, t, p):
    u = _path_unit(k, "stream_unit")
    f = 0.5 + 0.5 * math.sin(u * math.tau * 1.5 - t * 2 * _speed(p))
    base = colorsys.rgb_to_hsv(*[v / 255 for v in _color(p)])[0]
    return _hue01(base + 0.42 + f * 0.16), 1.0


def _reactive(k, t, p):
    key = "r" + str(k["slot"])
    d = _state.get(key, 0.0) * 0.9
    if _rng.random() < 0.004 * _speed(p):
        d = 1.0
    _state[key] = d
    return _key_color(k, p), 0.05 + 0.95 * d


def _sine_wave(k, t, p):
    u = _path_unit(k, "stream_unit")
    return _key_color(k, p), 0.12 + 0.88 * (0.5 + 0.5 * math.sin(u * math.tau * 3 - t * 3 * _speed(p)))


def _sweep(k, t, p):
    pos = (t * 0.35 * _speed(p)) % 1.5 - 0.25
    f = max(0.0, 1 - abs(_path_unit(k, "rotate_unit") - pos) * 5)
    return _key_color(k, p), 0.03 + 0.97 * f


def _windmill(k, t, p):
    if not _on_path(k, "windmill_unit"):
        return _color(p), 0.02
    a = _path_unit(k, "windmill_unit") * math.tau
    beam = 0.5 + 0.5 * math.sin(a * 3 - t * 2.5 * _speed(p))
    return _hue01(a / math.tau + t * 0.05), 0.08 + 0.92 * beam


def _waterfall(k, t, p):
    u = _path_unit(k, "stream_unit")
    ph = (math.sin(round(u * 64) * 2.3) * 43758.5453) % 1 * 1.2
    y = ((t * 0.5 * _speed(p) + ph) % 1.2) - 0.1
    f = max(0.0, 1 - abs(_path_pos(k, "stream_unit") - y) * 4)
    return _hue01(_path_pos(k, "stream_unit") * 0.4 + t * 0.05), 0.06 + 0.94 * f


def _flowers(k, t, p):
    d = _path_unit(k, "flower_unit")
    f = 0.5 + 0.5 * math.sin(d * math.tau * 3 - t * 3 * _speed(p))
    return _hue01(d * 1.2 + t * 0.1), 0.1 + 0.9 * f


def _storm(k, t, p):
    e = max(0.0, math.sin(t * 3.1 * _speed(p) + (math.sin(_nx(k) * 3.3) * 43758.5453) % 1 * 6)) ** 14
    return (207, 228, 255), 0.03 + 0.97 * e


def _collision(k, t, p):
    sp = _speed(p)
    x1 = 0.5 + 0.45 * math.sin(t * 1.1 * sp)
    x2 = 0.5 + 0.45 * math.sin(t * 1.3 * sp + 2.1)
    f = (max(0.0, 1 - math.hypot(_nx(k) - x1, _ny(k) - 0.5) * 6)
         + max(0.0, 1 - math.hypot(_nx(k) - x2, _ny(k) - 0.5) * 6))
    return _key_color(k, p), 0.03 + 0.97 * min(1.0, f)


def _perfect(k, t, p):
    if not _on_path(k, "perfect_unit"):
        return _color(p), 0.0
    pos = (t * 0.35 * _speed(p)) % 1.5 - 0.25
    f = max(0.0, 1 - abs(_path_unit(k, "perfect_unit") - pos) * 5)
    return _hue01(t * 0.08 * _speed(p)), 0.06 + 0.94 * f


def _perkey(k, t, p):
    colors = p.get("perkey") or {}
    c = colors.get(str(k["slot"])) or colors.get(k["slot"])
    return tuple(c) if c else _color(p), 1.0


def _off(k, t, p):
    return (0, 0, 0), 0.0


EFFECTS = {
    "static": _Fn("static", _static),
    "breathing": _Fn("breathing", _breathing),
    "rainbow": _Fn("rainbow", _rainbow_solid),
    "blink": _Fn("blink", _blink),
    "raindrops": _Fn("raindrops", _raindrops),
    "rainbowWheel": _Fn("rainbowWheel", _rainbow_wheel),
    "waves": _Fn("waves", _waves),
    "stars": _Fn("stars", _stars),
    "shadow": _Fn("shadow", _shadow),
    "snake": _Fn("snake", _snake),
    "neonFlow": _Fn("neonFlow", _neon_flow),
    "reactive": _Fn("reactive", _reactive),
    "sineWave": _Fn("sineWave", _sine_wave),
    "sweep": _Fn("sweep", _sweep),
    "windmill": _Fn("windmill", _windmill),
    "waterfall": _Fn("waterfall", _waterfall),
    "flowers": _Fn("flowers", _flowers),
    "storm": _Fn("storm", _storm),
    "collision": _Fn("collision", _collision),
    "perfect": _Fn("perfect", _perfect),
    "perkey": _Fn("perkey", _perkey),
    "off": _Fn("off", _off),
    # older names kept so saved states keep working
    "rainbowWave": _Fn("rainbowWave", _rainbow_wave),
    "spectrum": _Fn("spectrum", _spectrum),
}

ANIMATED = {name for name in EFFECTS if name not in ("static", "off", "solid")}

_state["order"] = {k["slot"]: i for i, k in enumerate(row_order())}
