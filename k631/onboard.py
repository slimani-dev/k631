"""The board's stored lighting, the way the vendor app (KeyboardDrv.exe) does it.

Python twin of ui/k631.js, for the command line.  See docs/VENDOR.md.

Reading a page: SET report 5 ``op HH LL 00 00`` (6 bytes with the id), wait,
GET report 6 (1031 bytes).  The reply echoes ``op HH``; a reply that does not
is the stale answer to an earlier command, so read again.

Changing the effect: read the settings page (0xC600), patch the mode and that
mode's colour/speed/brightness bytes, write the settings page back with
``06 03 C6 00 00 00 00 00`` + the first 0x88 bytes (rest zero), read it again
to confirm.  The board switches live; nothing else is written.
"""

from __future__ import annotations

import os
import time

SETTINGS = 0xC600
KEYMAP = 0xD800
FACTORY_KEYMAP = 0xD400
MACROS = 0xDC00
SETTINGS_LEN = 0x88

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "onboard")

#: firmware mode order: Cfg.ini LedOpt1..21 (1-based on the board)
MODES = [
    "static", "breathing", "rainbow", "blink", "raindrops",
    "rainbowWheel", "waves", "stars", "shadow", "snake",
    "neonFlow", "reactive", "sineWave", "sweep", "windmill",
    "waterfall", "flowers", "storm", "collision", "perfect",
    "perkey",
]

#: colour palette built by CLedDlg in KeyboardDrv.exe; index 7 = multicolour
PALETTE = [
    (255, 0, 0), (0, 0, 255), (0, 255, 0), (255, 255, 0),
    (255, 0, 255), (0, 255, 255), (255, 255, 255),
]
MULTI = 7


class BoardError(RuntimeError):
    pass


def read_page(kb, op: int, page: int) -> bytes:
    """Read one 1 KB page, retrying until the reply echoes the command."""
    cmd = bytes((0x05, op, page >> 8, page & 0xFF, 0, 0))
    for attempt in range(5):
        with kb._lock:
            kb._set_feature(cmd)
            time.sleep(0.06 + 0.04 * attempt)
            r = kb._get_feature(0x06, 1032)
        if r[1] == op and r[2] == page >> 8:
            return r[8:8 + 1024]
    raise BoardError(f"page {page:04x}: no matching reply")


def write_page(kb, op: int, page: int, data: bytes) -> None:
    head = bytes((0x06, op, page >> 8, page & 0xFF, 0x40 if op != 0x03 else 0, 0, 0, 0))
    with kb._lock:
        kb._set_feature(head + bytes(data[:1024]).ljust(1024, b"\0"))
        time.sleep(0.05)


def nearest(rgb) -> int:
    return min(range(7), key=lambda i: sum((a - b) ** 2 for a, b in zip(PALETTE[i], rgb)))


def parse(page: bytes) -> dict:
    mode = page[0x0E] if page[0x0C] else page[0x0D]
    name = MODES[mode - 1] if 1 <= mode <= len(MODES) else None
    st = {"mode": name, "mode_index": mode, "valid": page[6:8] == b"\x5a\xa5"}
    if 1 <= mode <= 20:
        c, l = page[0x1C + 2 * mode], page[0x1D + 2 * mode]
        idx = c & 0x0F
        st.update(color_index=idx, multicolour=idx == MULTI,
                  color=PALETTE[idx] if idx < 7 else None,
                  brightness=l & 0x0F, speed=(l >> 4) & 0x07)
    else:
        st.update(color_index=None, multicolour=False, color=None, brightness=None, speed=None)
    return st


def read_state(kb) -> dict:
    return parse(read_page(kb, 0x83, SETTINGS))


def save(kb, effect: str, rgb=None, brightness: int | None = None,
         speed: int | None = None, multicolour: bool = False) -> dict:
    """Switch the board to ``effect`` (live) and store it.  speed/brightness 0..4."""
    if effect not in MODES[:20]:
        raise BoardError(f"not a built-in effect: {effect}")
    n = MODES.index(effect) + 1
    page = read_page(kb, 0x83, SETTINGS)
    if page[6:8] != b"\x5a\xa5":
        raise BoardError("settings page has no 5A A5 marker; not writing")
    out = bytearray(1024)
    out[:SETTINGS_LEN] = page[:SETTINGS_LEN]
    out[0x0C], out[0x0D] = 0, n
    ci, li = 0x1C + 2 * n, 0x1D + 2 * n
    if multicolour:
        out[ci] = (out[ci] & 0xF0) | MULTI
    elif rgb is not None:
        out[ci] = (out[ci] & 0xF0) | nearest(rgb)
    sp = (out[li] >> 4) & 7 if speed is None else max(0, min(4, int(speed)))
    br = out[li] & 0x0F if brightness is None else max(0, min(4, int(brightness)))
    out[li] = (sp << 4) | br
    write_page(kb, 0x03, SETTINGS, out)
    time.sleep(0.03)
    back = read_page(kb, 0x83, SETTINGS)
    if back[:SETTINGS_LEN] != bytes(out[:SETTINGS_LEN]):
        raise BoardError("settings read-back differs")
    return parse(back)


def restore_keymap(kb) -> bool:
    """Write the known-good keymap (k631/data/onboard/d800.bin) if the board's differs.

    Recovery only: the vendor app writes the keymap only when assignments
    change.  Returns True if a write was needed."""
    good = open(os.path.join(DATA_DIR, "d800.bin"), "rb").read()[-1024:]
    if read_page(kb, 0x84, KEYMAP) == good:
        return False
    write_page(kb, 0x04, KEYMAP, good)
    time.sleep(0.03)
    if read_page(kb, 0x84, KEYMAP) != good:
        raise BoardError("keymap read-back differs")
    return True
