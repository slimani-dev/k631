# Effects and animation logic

Two different things are called "the animation":

1. the **on-board** effect the keyboard plays by itself once a mode is stored, and
2. the **preview** the Windows driver draws, which is what the Studio UI mirrors.

They are not the same code.  This note records what was recovered from each,
so the UI preview and the stored mode stay honest about it.

## Vendor preview: `Cartoon/*_unit.txt`

The driver install (`KeyboardDrv.exe`, v1.6.9) ships a `Cartoon/` folder with
one text file per animated effect:

```
Cartoon/breath2_unit.txt
Cartoon/wheel_unit.txt
Cartoon/stream_unit.txt
Cartoon/rotate_unit.txt
Cartoon/windmill_unit.txt
Cartoon/flower_unit.txt
Cartoon/perfect_unit.txt
ET/stream_h.txt
ET/audiobar.txt
ET/happy.txt
ET/flower.txt
```

Format: plain ANSI text, `;` starts a comment, **every non-empty line is one
animation unit**, and the lines are in the order the animation walks them.
Keys inside a unit are separated by commas.  Example (`stream_unit.txt`):

```
esc,tab,caps,shift,ctrl,win,k45
1,Q,A,Z,alt
f1,2,W,S,X
...
```

That is a column-by-column path: the first line is the left edge of the board,
the next line the next column, and so on.  `wheel_unit.txt` is a ring,
`windmill_unit.txt` is a set of arms, `flower_unit.txt` is concentric rings,
`rotate_unit.txt` is a spiral and `perfect_unit.txt` is another column sweep.

The files describe a full-size keyboard (F-row, numpad, PrintScreen…), so keys
the K631 PRO does not have are dropped.  `tools/parse_cartoon.py` does the
mapping to the board's key names and writes `k631/data/cartoon.json`:

```sh
python3 tools/parse_cartoon.py /path/to/driver/install k631/data/cartoon.json
```

The daemon (`k631/effects.py`) and the UI (`ui/studio.html`, filled in by
`ui/build.py`) both read that JSON.  Each key gets a position along the path
(`u`, 0..1) and a position inside its unit (`p`, 0..1); the effects use those
instead of raw screen coordinates.  This is why the wave now walks the real
key columns, the wheel follows the vendor's ring, and the windmill follows its
arms.

Mode → path mapping used for the preview:

| mode | vendor path |
|---|---|
| breathing | `breath2_unit` (uniform) |
| rainbow | `stream_unit` |
| rainbowWheel | `wheel_unit` |
| waves | `stream_unit` |
| neonFlow | `stream_unit` |
| sineWave | `stream_unit` |
| sweep | `rotate_unit` |
| windmill | `windmill_unit` |
| waterfall | `stream_unit` (`p` = down a column) |
| flowers | `flower_unit` |
| perfect | `perfect_unit` |

`raindrops` uses the same columns for its fall direction.  `stars`, `snake`,
`reactive`, `storm` and `collision` have no unit file; they stay procedural.

`shadow` (mode 9) has no path and no animation: it is a static map with one
colour per key.  In multicolour every key gets a colour from the board's
7-entry palette.  Camera frames at a fixed speed are essentially identical
over time (0.996 correlation over 0.5 s), so there is no twinkle or fade.

Changing the speed re-rolls only part of the map.  Measured on the board with
same-session photos (noise floor 0.02 chromaticity / 0 % changed), each speed
step changes about 10–25 % of the keys: 3→4 was 23 %, 4→5 was 12 %; two frames
at the same speed were identical.  The preview builds the maps the same way —
`shadowMap(speed)` / `_shadow_palette()` start from speed 1 and re-colour
~18 % of the keys per step, with the same hash on both sides.

## On-board engine (firmware)

The decrypted update image (`tools/decrypt_fw.py`) is Keil C51 code.  The
parts that matter for lighting:

| address | meaning |
|---|---|
| `0xC800` | colour table: a 7-colour cycle repeated through the page |
| `0xCC00`, `0xD000` | per-key frame pages |
| `0xD800` | key assignment table (4-byte records) |
| `0xDC00` | macros, 128-byte slots |
| `0x01B1` (XRAM) | live LED frame: **6 rows × 18 columns**, one palette index per cell, row stride `0x12` |
| `0x2600` | scan interrupt: walks the 18 columns, reads five row tables (`0x01E7`, `0x01F9`, `0x020B`, `0x021D`, `0x022F`) and writes the hardware PWM registers at `0xFFD0`–`0xFFED` |
| `0x0C00` (XRAM) | settings mirror; `0x0C0F` = mode, `0x0C1C + 2N` = colour + brightness/speed |
| `0x3121` | 22-entry `LJMP` table for **keymap function codes** (`0x0AF4`), not LED effects |

The on-board animation itself is largely a hardware LED engine: the firmware
writes palette indices into the 6×18 buffer and programs the controller, and
the controller generates the PWM/scan.  The exact timing curves are not
present as data in the image; the colour palette and the frame layout are.

The 7-colour cycle at `0xC800` is:

```
#FF0000  red
#FFFF00  yellow
#00FF00  green
#00FFFF  cyan
#0000FF  blue
#FF00FF  magenta
#FFFFFF  white
```

This matches the palette the Studio UI already uses.

## What the UI does now

* The preview animates locally, with **no USB traffic** (the daemon is idle by
  default).
* Changing an effect/colour/brightness/speed schedules an apply to the board
  (settings page write, live); nothing is streamed continuously.
* The preview's motion follows the vendor unit paths above, so it matches the
  driver's preview direction and grouping, not just an x/y gradient.

The board's own engine remains authoritative.  If a mode looks different on
the hardware, the way to settle it is to compare against the vendor preview or
capture the board; the firmware does not expose its current LED frame for
read-back.
