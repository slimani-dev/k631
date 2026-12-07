# The vendor software, mapped

What `KeyboardDrv.exe` (v1.6.9, 2022-07) and `Update.exe` do, and what we have
recovered from them. Everything below was read from the binaries (RTTI, code,
resources) and confirmed on the board.

## Application

| property | value |
|---|---|
| toolkit | MFC (C++), RTTI intact (`CLedDlg`, `CSettingsStore`, …) |
| config | `Cfg.ini` next to the exe (`GetPrivateProfileIntW/StringW`) |
| HID | `CreateFileA("\\?\hid#…")` + `WriteFile`/`ReadFile`, functions resolved dynamically (`GetFeature`, `GetInputReport`, …) |
| device | `VID 0x258A / PID 0x0049`, vendor interface, usage page `0xFF00` |
| update tool | `Update.exe` (firmware), `Reset.exe` (recovery, not installed by default) |

The LED dialog is `CLedDlg`; the profile/key settings are read from `Cfg.ini`
(`[OPT]`, `[KEY]`, `LedOpt1..21`, `LEDParam`, `GaoshouKey1..5`,
`StartMacro=0xE410`, `MacroBufferNum=12`).

## Colour palette (from CLedDlg code)

The dialog builds a 7-entry COLORREF array before opening:

```
0x0000FF  red
0xFF0000  blue
0x00FF00  green
0x00FFFF  yellow
0xFF00FF  magenta
0xFFFF00  cyan
0xFFFFFF  white
```

So the firmware colour indices for **this** board are
`0 red, 1 blue, 2 green, 3 yellow, 4 magenta, 5 cyan, 6 white`, with `7` being
multicolour. (The Z686 documentation's order differs — it is a different
firmware.)

## Flash map (64 KB)

| range | contents |
|---|---|
| `0x0000–0xBFFF` | 8051 code |
| `0xC400–0xC7FF` | stale copy of the profile block |
| `0xC600–0xC7FF` | **live settings** (3 profiles, `5A A5` markers) |
| `0xC800–0xCBFF` | colour table |
| `0xCC00–0xCFFF` | per-key frame 1 |
| `0xD000–0xD3FF` | per-key frame 2 |
| `0xD800–0xDBFF` | key assignment table |
| `0xE410` | macro buffer (`StartMacro`, 12 slots) |
| `0xF000–0xFFFF` | bootloader |

## Apply

Superseded: see `docs/VENDOR.md`. Apply is flag-driven; a lighting change
reads the settings page and writes only the settings page (plus the colour
table / per-key frames when those change). The keymap is written only when
key assignments change. The "always five pages" sequence below this project's
history came from a Wine capture where reads failed.

## Settings page (0xC600)

| offset | meaning |
|---|---|
| `0x06` | `5A A5` marker, profile 1 |
| `0x00` | active profile (0/1) |
| `0x08` | profile 1 block (0x7B bytes; profile 2 at `0x83`) |
| `0x0C` | 0: boot mode from `0x0D`, else from `0x0E` (firmware `0x10D7`) |
| `0x0D` | mode = `LedOpt` index: 1…20 (driver order), 21 self-define; factory `0x0B` Neon Flow |
| `0x1C + 2N` | colour index for mode N (1-based; `0x1C` itself is unused, `FF`) |
| `0x1D + 2N` | speed (high nibble, 0 slowest … 4 fastest) / brightness (low nibble, 0 off … 4) |

## Per-key frames (0xCC00 / 0xD000)

1024-byte blocks holding the custom per-key colours (two frames, matching the
two "self-define" slots). Written by Apply/Restore; not decoded yet.

## Key assignment (0xD800)

256 big-endian 32-bit entries (`TT 00 HH LL`):

| entries | meaning |
|---|---|
| 0–127 | key matrix, index = `column*6 + row` |
| 132 + n | normal-layer code of slot n |
| 180 + n | **Fn-layer** code of slot n |

Matrix entry types: `00` HID usage (direct, **no Fn function**), `02 00 00 n`
slot reference (normal code at `132+n`, Fn code at `180+n`), `06` modifier,
`04` consumer usage (media: `e9` vol+, `ea` vol−, `e2` mute, `b5`…`cd`),
`0b/0c/0d/0e/12` vendor functions (lighting, BT1-3/2.4G, reset, macro record),
`20` the FN2 key.

The vendor app under Wine cannot read the board (`get_feature_report id 6 …
Broken pipe`), so its Restore writes a broken default: several keys hard-wired
as direct codes, the `;` key pointed at slot 0 (so `1` typed `;`), and the
whole Fn layer zeroed. `k631/data/onboard/d800.bin` is now the factory table
from the decrypted firmware (`tools/decrypt_fw.py`), limited to the keys the
vendor table populates.

## Onboard macros (0xDC00)

Recorded on the board with FN2+7 → G-key (1–6) → keys → FN2+7, played with
FN2+1…6. The board stores them at `0xDC00` (read `05 84 DC 00 40 00`, write
`06 04 DC 00 40 00 00 00` + 1024 bytes; verified by read-back). G1 layout:

    00 01                 header (slot G1)
    FF CC  FF CC …        events: FF = bit7 release / low 7 bits delay ticks, CC = HID code
    00 00                 end

A press with delay `00` is an end marker, so the fastest playback is presses
at `01` and releases at `80` (zero delay); below that the firmware's own
per-event time is the limit.

## Macros (0xE410)

`Cfg.ini` places 12 macro slots at `0xE410`, with `MacroDir=1` and
`MacroBufferNum=12`. The macro editor writes them through the same block
channel.

## Firmware (Update.exe)

An overlay is appended to the PE at file offset `0x1FB800`:

```
5A A5 "SINO" 25 8A 00 49 F0 00 CF 4C 99 02   (16-byte header)
+ 61 440 bytes, 7.6 bits/byte entropy
```

`258A:0049` identifies the board, `F000` matches the bootloader base. The
payload is encoded — plain XOR / nibble-swap / bit-reverse transforms do not
produce 8051 code, so the updater's decoder has to be extracted from
`Update.exe` (next step). The image ends with a repeating 8-byte block, which
suggests a block-oriented transform rather than plain encryption.

## Status

| feature | state |
|---|---|
| LED modes / colour / speed / brightness | protocol known, host-rendered, save implemented |
| per-key colours | host-rendered; on-board frames written by the vendor commit |
| key remapping | table located (`0xD800`), format not decoded |
| macros | address known (`0xE410`), editor protocol not captured |
| profiles 1–3 | markers located, only profile 1 in use on this board |
| firmware update | container extracted, decoder unknown |
| keymap recovery | `./bin/k631 restore-keymap` writes the known-good `d800.bin` if the board differs |
| save mode/colour to board | works live: settings page read-patch-write (`docs/VENDOR.md`) |
