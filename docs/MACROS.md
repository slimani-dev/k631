# Onboard macros (K631 PRO): how to read, write and tune them

Everything here was verified on the user's board on 2026-12-06, unless it is
marked **unverified**. Read `AGENTS.md` first. The same flash rules apply: ask
the user before every write, back up first, verify by read-back.

## Using macros on the keyboard (official manual, Castor PRO)

| Action | Keys |
|---|---|
| record | **FN2 + 7** (MR): keys 1–6 light red, 7 white, Caps flashes; press a slot **1–6** (G1–G6); type; **FN2 + 7** again to stop |
| play | **FN2 + 1…6** |
| delete all | **FN2 + Del** (careful: **Fn + Del** resets the keyboard) |

Manual: <https://cdn.shopify.com/s/files/1/0309/3679/3226/files/K631RGB_PRO.pdf>
(from redragon.in → Downloads → Castor K631 Pro). ManualsLib blocks fetches.

FN2 is the key with the menu icon, matrix position 71. Its layer lives in keymap slots
40–47 (`0xD800` entries 220–227): `0e000003 + (n<<8)` = play G(n+1),
`0e000017` = MR, `0e000013` = delete all.

## Where macros live

- Recorded macros are stored at flash **`0xDC00`**, not at `0xE410` (that is
  only the vendor app's `Cfg.ini` layout, and it stays empty).
- Read:  `SET_FEATURE 05 84 DC 00 40 00`, then `GET_FEATURE` report 6, 1032 bytes;
  the data is bytes 8…1031.
- Write: `SET_FEATURE 06 04 DC 00 40 00 00 00` + 1024 bytes.
  A macro write alone is fine (no five-page commit needed); the keymap
  and settings were unchanged after every macro write.
- The board loads the macro at power-up: **the user must unplug and replug**
  after a write before testing.

## Format (G1, verified)

```
00 01                  header: G1 (unverified: 00 0n for slot n?)
FF CC  FF CC  ...      one event per 2 bytes
00 00                  end (rest of the page is zeros)
```

- `FF`: bit 7 = **release** (0 = press), low 7 bits = **delay ticks before
  this event**.
- `CC`: HID usage (keyboard page): `e1` LShift, `04`–`1d` a–z, `1e`–`27`
  1…0, `28` Enter, `2c` Space, `2a` Backspace, `2b` Tab.
- Uppercase letters: wrap them in Shift press/release (`01 e1`, `01 10`, `80 10`,
  `80 e1` = "M").
- **A press with delay `00` is the end marker.** A macro that starts with
  `00 xx` plays nothing. Releases may use delay 0 (`80 xx`).

Example: what is on G1 now, `Mohamed01` + Enter at the fastest timing. It
keeps the user's recorded rollover (h pressed before o released). `build()`
below gives the same events, each key released before the next, which plays
the same:

```
00 01  01 e1 01 10 80 10 80 e1  01 12 01 0b 80 12 80 0b  01 04 80 04
01 10 01 08 80 10 80 08  01 07 80 07  01 27 80 27  01 1e 80 1e  01 28 80 28
```

## Timing (measured with a hidraw capture)

- 1 tick ≈ **75 ms** (the firmware multiplies the delay by 50 internally).
- Fastest possible: presses `01`, releases `80`, so ≈ 75 ms per key press.
  `Mohamed01` (10 presses) ≈ 0.75 s. It cannot go faster on the keyboard:
  `00` ends the macro, and no Fn combo changes the ×50 (Fn+Tab, Fn+G
  tested). For instant text, use a host-side shortcut (xdotool/ydotool/espanso).
- Slower: raise the delay on every event (`02` ≈ 150 ms … `7f` ≈ 9.5 s).
- Re-recording on the keyboard (FN2+7) stores the real typing delays again.

## Safe procedure (Python, using `k631.device.Keyboard`)

```python
import time
from k631.device import Keyboard

def rd(kb, page):
    kb._set_feature(bytes([5, 0x84, page >> 8, page & 0xFF, 0x40, 0]))
    time.sleep(0.1)
    return kb._get_feature(0x06, 1032)[8:]

def build(text, enter=False):
    """Fastest macro for lowercase letters, digits and capitals."""
    codes = {**{c: 0x04 + i for i, c in enumerate("abcdefghijklmnopqrstuvwxyz")},
             **{c: 0x1e + i for i, c in enumerate("1234567890")}, " ": 0x2c}
    ev = bytearray([0x00, 0x01])                       # G1 header
    for ch in text:
        shift = ch.isupper()
        c = codes[ch.lower()]
        if shift: ev += bytes([0x01, 0xE1])
        ev += bytes([0x01, c, 0x80, c])
        if shift: ev += bytes([0x80, 0xE1])
    if enter: ev += bytes([0x01, 0x28, 0x80, 0x28])
    return bytes(ev) + bytes(1024 - len(ev))

with Keyboard() as kb:
    backup = {p: rd(kb, p) for p in (0xD800, 0xDC00)}   # also save these to disk
    page = build("Mohamed01", enter=True)
    kb.write_raw(bytes([0x06, 0x04, 0xDC, 0x00, 0x40, 0, 0, 0]) + page)
    time.sleep(0.3)
    assert rd(kb, 0xDC00) == page          # macro stored
    assert rd(kb, 0xD800) == backup[0xD800]  # keymap untouched
# then: ask the user to replug and press FN2+1
```

## Not known yet (find out before relying on it)

- Where G2–G6 are stored. Probably later in `0xDC00` (or the next pages) with
  header `00 0n`. Have the user record a short macro on G2, then diff a
  `05 84` read of `0xDC00`–`0xE000` against the backup before writing one.
- The maximum macro length.
- Whether the macro survives a switch to 2.4 GHz/Bluetooth (probably, it's in flash).

## Undo

Write the saved `0xDC00` backup back with the same write command, or have the
user delete with **FN2 + Del** and re-record.
