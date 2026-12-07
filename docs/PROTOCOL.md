# Protocol

Everything here was verified on a Redragon Castor K631 PRO (wired USB) unless
marked otherwise.

## Identity

```
$ lsusb
Bus 003 Device 007: ID 258a:0049 BY Tech Gaming Keyboard
```

`258a` is SinoWealth; the board is an 8051 (SH68F90 family). The same VID/PID
is shared by several Redragon/RK/E-YOOSO boards, so **never assume a protocol
from the id alone** — check the report descriptor (see below).

## Interfaces

| IF | class | usage page/usage | purpose |
|---|---|---|---|
| 0 | HID boot keyboard | `0x01` / `0x06` | typing |
| 1 | HID vendor | `0xFF00` / `0x01` | LED control (`/dev/hidrawN`) |

Interface 1 declares (payload sizes, report id excluded):

| report | type | size | used for |
|---|---|---|---|
| `0x05` | feature | 5 B | short mailbox commands |
| `0x06` | feature | 1031 B | settings / flash tables |
| `0x08` | feature | 381 B | **live per-key LED frame** |

Discovery: find the hidraw node whose `report_descriptor` contains
`85 08` and `96 7d 01` (report 8, 381 bytes). This is what
`k631.device.find_hidraw()` does; `/dev/hidrawN` numbers are not stable across
replugs.

## Report `0x08` — the LED frame

Sent with `HIDIOCSFEATURE`, buffer length **382** (payload + report id):

```
byte 0      0x08           report id
bytes 1-3   0A 7A 01       command header
bytes 4..   126 × RGB      interleaved (r, g, b), one slot per LED
```

- The frame lights the board immediately and stays until the next frame; no
  keep-alive is needed.
- Only slots 1…89 are used by this 68-key board. Slots without a key stay dark.
- There is no per-frame timestamp or checksum.

This report is a pure LED buffer. It does not touch flash, so it cannot brick
the keyboard.

## Built-in modes

`Cfg.ini` lists the firmware effects as `LedOpt1..21` (each line is
`index, key, flags…`). The order is: Static, Breathing, Rainbow, Blinking,
Raindrops, Rainbow Wheel, Waves, Stars, Shadow, Snake, Neon Flow, Reactive,
Sine wave, Sweep, Windmill, Waterfall, Flowers, Storm, Collision, Perfect,
Self-define (LED Off).

The driver also carries the English labels for them (`Text/en/text.xml`,
`tc_led_mode1..22`), which is where the UI names come from.

Those live in the keyboard's firmware and are selected through the flash
settings page, which the Studio UI and `k631 save` write the way the vendor
app does (`docs/VENDOR.md`). The UI's preview animates them locally; nothing
is streamed. OpenRGB (E1.31) only sees `Direct`, by design.

## Onboard settings (0xC600)

The board stores its profile in flash page **`0xC600`**. `0xC400` holds a stale
copy and `0xB600` is firmware code. The layout was recovered from the real
`KeyboardDrv.exe`: run it under Wine with a small `LD_PRELOAD` shim around
`ioctl()` and it logs the exact `HIDIOCSFEATURE` buffers.

```
read   05 83 C6 00 00 00          then GET report 0x06 (1024 bytes)
write  06 03 C6 00 00 00 00 00    + 1024 bytes
```

Fields (page offsets):

| offset | meaning |
|---|---|
| `0x06` | `5A A5` marker |
| `0x0C` | 0: boot mode from `0x0D`, else from `0x0E` |
| `0x0D` | current mode, 1…20 (driver order), 21 self-define; a settings write switches it live |
| `0x1C + 2N` | colour index for mode N (1-based): 0 red, 1 yellow, 2 green, 3 cyan, 4 blue, 5 pink, 6 white, 7 multicolour |
| `0x1D + 2N` | speed (high nibble, 0 slowest … 4 fastest) / brightness (low nibble, 0 off … 4) |

The same capture shows the vendor also writes `06 08 C8 00 40` (the 1024-byte
per-key colour table at `0xC800`) and `06 04 D8 00 40` (keymap/profile table at
`0xD800`). This project writes only the settings page, after checking the
`5A A5` marker, and verifies by reading it back (`k631/onboard.py`).

Fn-key changes are **not** persisted to this page on this firmware — only the
software writes it.

## Battery

There is **no battery usage page** on either interface and no battery command in
the official Windows driver (checked the binary for ASCII and UTF-16 strings),
so the board does not report a battery level over USB.

In **Bluetooth** mode it behaves like any BLE HID device and exposes the
standard Battery Service (`0x180F`); BlueZ/UPower then report the percentage at
the OS level. The 2.4 GHz dongle has an undocumented vendor report (`0xB5`,
7 bytes in/out) that might carry it, but that has not been reverse-engineered.

## Report `0x06` — page writes

Report `0x06` writes flash pages. Only the pages the vendor app writes are
allowed (settings C6, colours C8, frames CC/D0, keymap D8, macros DC); the
allowlist is in `k631/bridge.py` and `ui/k631.js`. A bad address
(`06 03 00 …`) overwrites the firmware. The exact commands are in
`docs/VENDOR.md`.

## Key map

`k631/data/keys.json` is generated from the `[KEY]` section of the official
driver's `Cfg.ini` by `tools/gen_keys.py`. Each entry:

```json
{"name":"Esc","x1":24,"y1":13,"x2":52,"y2":42,"vk":27,"slot":1,"table":21}
```

- `x1…y2` — keycap rectangle in the driver's artwork (used by the UI layout).
- `vk` — Windows virtual-key code (informational).
- `slot` — index inside report `0x08` (1…89). **This is what we use.**
- `table` — index inside the on-flash per-key tables (21…119), kept for
  completeness; unused.

The main block follows a column-major 6-row grid (`slot = row + 6·column`):
Esc=1, Tab=2, CapsLock=3, LShift=4, LCtrl=5, `1`=7, Q=8 … J=45, Space=35,
Enter=81 — all verified on hardware. The right-hand nav column is sequential
(`Delete`=85, `` ` ``=86, `PgUp`=87, `PgDn`=88, `Right`=89).

To verify or re-derive the map on a new board:

```bash
./bin/k631 probe 1      # lights slot 1; see which key lights up
```

The UI's key → slot map lives in `ui/build.py`; the CLI reads `keys.json`
directly.

## Interfaces used by the tooling

| tool | transport |
|---|---|
| Studio UI | `ui/k631.js` → WebHID (Chrome/Edge) or the `k631d` WebSocket bridge (Firefox/Zen) |
| CLI | `ioctl(HIDIOCSFEATURE)` on `/dev/hidrawN` |
| OpenRGB | E1.31 sACN on UDP/5568 → same report `0x08` |

## E1.31 packet notes

OpenRGB's bundled libe131 writes a root layer 16 bytes longer than the spec
(the extra bytes are a CID field), so the framing layer is **not** at the
standard offset. `k631/e131.py` locates it by its vector (`00 00 00 02`) and
reads the relative fields:

```
framing = position_of(vector) - 2
universe = u16 at framing + 75
DMP      = framing + 79
first    = u16 at DMP + 2
count    = u16 at DMP + 6
data     = DMP + 9
```

`universe_size` must be **512** (channels, not LEDs), otherwise a single key
gets split across two universes and the colours scramble.
