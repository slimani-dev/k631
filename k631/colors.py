"""Tiny colour helpers shared by the CLI, the effects and the server."""

from __future__ import annotations

NAMED = {
    "red": (255, 0, 0), "orange": (255, 96, 0), "yellow": (255, 220, 0),
    "green": (0, 255, 0), "mint": (0, 255, 128), "cyan": (0, 255, 255),
    "blue": (0, 80, 255), "purple": (140, 0, 255), "pink": (255, 0, 160),
    "white": (255, 255, 255), "warm": (255, 180, 107),
    "off": (0, 0, 0), "black": (0, 0, 0),
}


def clamp(value: float) -> int:
    return 0 if value < 0 else 255 if value > 255 else int(value)


def parse_color(text: str) -> tuple[int, int, int]:
    """Parse ``red``, ``#ff2d55``, ``ff2d55``, ``f00`` or ``rgb(255,0,80)``."""
    t = text.strip().lower()
    if t.startswith("#"):
        t = t[1:]
    if t in NAMED:
        return NAMED[t]
    if t.startswith("rgb(") and t.endswith(")"):
        r, g, b = (int(v) for v in t[4:-1].split(","))
        return (r & 255, g & 255, b & 255)
    if len(t) == 3:
        t = "".join(c * 2 for c in t)
    if len(t) == 6:
        return (int(t[0:2], 16), int(t[2:4], 16), int(t[4:6], 16))
    raise ValueError(f"Bad colour: {text!r}")


def scale(c, factor: float):
    return (clamp(c[0] * factor), clamp(c[1] * factor), clamp(c[2] * factor))


def blend(a, b, t: float):
    return (clamp(a[0] + (b[0] - a[0]) * t),
            clamp(a[1] + (b[1] - a[1]) * t),
            clamp(a[2] + (b[2] - a[2]) * t))
