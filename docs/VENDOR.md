# What the vendor app sends (KeyboardDrv.exe v1.6.9)

Read from the binary on 2026-12-07 (radare2 + r2ghidra on
`KeyboardDrv.exe`, x86 MFC, no packing) and checked on the board. This is
the reference for `ui/k631.js`, `k631/onboard.py` and `k631/bridge.py`.

## HID layer

`Lowerdev.dll` (exports `OpenHidDevice`, `SetFeature`, `GetFeature`,
`GetInputReport`, …) is loaded at `0x4468c0`. The exe wraps it in a
`CUSBDriver` object; every board command goes through two helpers:

| helper | what it does |
|---|---|
| `0x446a30` SendCommand | `buf[0] = report id`, copy payload, `SetFeature`, 3 tries, 100 ms apart |
| `0x446ac0` GetCommand | `GetFeature`, 3 tries, 100 ms apart |

Feature report sizes (payload, without the id): **report 5 = 5 bytes**,
report 6 = 1031 bytes, report 8 = 381 bytes. On Linux the SET for report 5
must be exactly 6 bytes with the id; 7 bytes is silently ignored and the
next GET returns stale data.

## Commands (all of them)

| exe | command | meaning |
|---|---|---|
| `0x446bd0` | SET 5 `81 00 00 00 00`, GET 5 | identify ("GetPassword"), at connect |
| `0x446d70` | SET 5 `83 C6 00 00 00`, GET 6 | read settings ("GetProfile") |
| `0x446fc0` | SET 5 `84 D8 00 00 00`, GET 6 | read keymap |
| `0x446cd0` | SET 6 `03 C6 00 00 00 00 00` + data | write settings ("SetProfile") |
| `0x4470a0` | SET 6 `08 C8 00 40 00 00 00` + data | write colour table ("SetLedRgbTab") |
| `0x446e60` | SET 6 `09 HH 00 40 00 00 00` + 1024 | write per-key frame, HH = CC / D0 ("SetLedMatrix") |
| `0x446f10` | SET 6 `04 D8 00 40 00 00 00` + 1024 | write keymap ("SetKeyMatrix") |
| `0x447180` | SET 6 `05 HH 00 40 00 00 00` + 1024 | write macro buffer page (`StartMacro` = E4xx) |
| `0x4472f0` | SET 8 `0A 7A 01` + 378 | live LED buffer ("SendMusicData", music/screen modes only) |

Page reads: the reply to GET 6 starts with the command it answers
(`83 C6 …`, `84 D8 00 84 …`) and the page data starts at payload byte 7.
`GetProfile` checks `reply[1] == 0x83` and **re-sends the request when it
does not match**. The board can answer with the reply to the previous
command; code that skips this check reads values one step old (the
"UI is one animation late" bug).

## Apply (`0x40e210`, flags decide what is written)

```
flag 2 (lighting):  read C6 → fill the profile (0x40e0a0)
                    → write C8 colour table   (only when the palette changed)
flag 0x10 / custom: → write CC, then D0       (per-key frames, self-define)
flag 1 (keys):      → write macro pages (05 E4.., E8..) → write D8 keymap
flag 2:             → write C6 settings
```

So a lighting change writes **only the settings page** (plus C8/CC/D0 when
those change). The keymap is written only when key assignments change.
The earlier rule "always write all five pages" came from a Wine capture: under
Wine `GetProfile` fails, and the app fell back to writing everything from
defaults.

The settings write sends the first **0x88 bytes** that `GetProfile` read
(patched), and zeros for the rest of the 1024 bytes. Nothing else is sent to
make the board switch: it switches live (verified: static multicolour →
static red → breathing green → rainbow, no replug, keymap unchanged).

`OnExit` (`0x4360c0`) calls `SetBackLight` (`0x447230`): read C6, set the
default mode (`DefLedIndex`), write C6. Same mechanism.

## Profile block (`0x40e0a0`, base = settings page + 0x08)

| page offset | value |
|---|---|
| `0x0C` | 1 when the selected mode is the "game" mode, else 0 |
| `0x0D` | mode code: `LedOptN` first field, 1 … 20, 21 self-define |
| `0x0E` | per-profile value + `SameGp` |
| `0x1C`, `0x1D` | `FF FF` |
| `0x1C + 2N` | mode N colour: low nibble colour index (7 = multicolour), high nibble direction |
| `0x1D + 2N` | mode N: low nibble brightness (`LightHW`), high nibble speed (`SpeedHW`) |
| `0x46`, `0x47` | `5A A5` |

N runs 1 … 20; mode 21 (self-define) has no pair (its slot is the marker).
Palette (CLedDlg): 0 red, 1 blue, 2 green, 3 yellow, 4 magenta, 5 cyan,
6 white.

`Cfg.ini` `LedOptN = hw, image, speed?, light?, direct, random?, colour?`
says which modes take a colour (rainbow, windmill, waterfall, flowers do
not) and which take speed (static does not).

## Per-key frames ("self-define", `0x40e5xx`) — verified on the board

- Buffer: 0x762 bytes, planar. Byte `(frame*3 + c) * 0x7E + index`, c = R, G, B
  (`RGBIndex=0,1,2`), 0x17A bytes per frame. Bytes 0–1023 go to `CC00`,
  1024–2047 to `D000` (`09 CC 00 40 …`, `09 D0 00 40 …`). Both read back with
  `84 CC` / `84 D0`.
- **index = the key's `table` field** in `k631/data/keys.json` (Cfg.ini
  `[KEY]` last column), not its LED slot: lighting only index 35 lights
  Delete (table 35), not Space (slot 35).
- Selecting it: `0x0C = 1`, `0x0D = 21`, `0x0E = 0x20 + frame`
  (`RGBOFFIndex = 21`, `StartGp = 0x20` in Cfg.ini; the vendor sets 0x0C to 1
  exactly when the mode is `RGBOFFIndex`). The firmware then runs mode
  `page[0x0E]`. Writing the frames and then the settings page switches live.
- Going back to a built-in effect: `0x0C = 0`, `0x0D = mode`.

`ui/k631.js` `Board.setPerKey()` / `readPerKey()` implement this; the UI's
Self-define stores exactly what the preview shows.

## Not used / not needed

- Report 5 op `81` (identify) is not required for any of the above.
- The vendor never reads C8/CC/D0 back; it keeps them in memory.
