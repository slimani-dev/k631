# Settings page (`0xC600`): how the saved lighting mode works

Recovered on 2026-12-07 from the vendor driver (`KeyboardDrv.exe` v1.6.9,
2022-07-30) and the board's own firmware (flash dump read with `05 84`).
Verified on hardware: `save static red speed=2 brightness=1` then a replug
boots into static red.

## Summary

| page offset | meaning |
|---|---|
| `0x00` | active profile (0 or 1); values ≥ 2 are reset to 0 at boot |
| `0x06` | `5A A5` marker (if missing, the firmware falls back to `0xC400`) |
| `0x08` | start of profile 1, `0x7B` bytes (profile 2 starts at `0x83`) |
| `0x0C` | mode selector: 0 → mode from `0x0D`, non-zero → mode from `0x0E` |
| `0x0D` | **mode** = `LedOpt` index from `Cfg.ini`: 1…20 (driver order), 21 self-define |
| `0x0E` | alternate mode (factory `0x20`, a per-key frame mode) |
| `0x1C` `0x1D` | slot 0, unused: the vendor writes `FF FF` |
| `0x1C + 2N` | colour index for mode N (N is 1-based, static = `0x1E`) |
| `0x1D + 2N` | speed (high nibble, 0 slowest … 4 fastest) / brightness (low nibble, 0 off … 4) |
| `0x46` | `5A A5` marker written by the driver at profile `+0x3E` |
| `0x81` | `5A A5` marker checked by the firmware at boot |

Factory/vendor values: `0x0C = 00`, `0x0D = 0B` (Neon Flow, which looks like
a rainbow), `0x0E = 20`.

**A settings write switches the running effect live** (verified 2026-12-07:
read C6, patch, write C6 only, see `docs/VENDOR.md`). An earlier note here
said the mode is only read at power-up; that came from writes made with stale
reads (no echo check) and the full five-page replay.

## What was wrong before

- `onboard.save()` wrote the mode to `0x0F` (from an earlier guess in
  `PROTOCOL.md`), then to `0x08`. The firmware reads neither as the mode, so
  every save kept showing the factory Neon Flow.
- The colour pair was written at `0x1C + 2(N-1)`, one slot too low (and
  `0x1C`/`0x1D` was overwritten as a supposed "live pair").

Fixed in `k631/onboard.py`: `save()` sets `0x0C = 0`, `0x0D = mode`, and
`0x1C + 2·mode` / `0x1D + 2·mode`; nothing else changes from the template.
`read_state()` reads the mode the same way the firmware does.

## Evidence: vendor driver (`KeyboardDrv.exe`, x86)

- HID I/O goes through `Lowerdev.dll` (`OpenHidDevice`, `SetFeature`,
  `GetFeature`), loaded with `GetProcAddress` at `0x4468e0`.
- The settings write (`06 03 C6 00`) is built at `0x446cf0`.
- `0x40e0a0` fills one profile block (`ebx` = page + `0x08`):
  - `[ebx + off]     = 1` if this is the selected profile, else `0`
  - `[ebx + off + 1] = mode code`, a byte from the table at `0x5e25d0`
    (60-byte entries, one per `LedOptN` line, first field = 1…21)
  - `[ebx + off + 2] = per-profile value + SameGp`
  - `[ebx + 0x14..0x15] = FF FF`
  - `[ebx + 0x16 + 2i]` colour / brightness-speed pairs for modes 1…20
  - `[ebx + 0x3E..0x3F] = 5A A5`

  `off` is `LedModeSelectOffset` from `Cfg.ini` [OPT], default **4** (not set
  in the shipped file), so the selector lands on `0x0C` and the mode on `0x0D`.
- `0x447290` writes the same two bytes per profile at `0x7B · profile`, which
  matches the firmware's profile stride.
- `LedOptN` lines are parsed at `0x442ce8` (`GetPrivateProfileStringW`).
- An earlier `ioctl` capture of Apply (`hidwrites.log`) shows only the five
  page writes and no extra "apply" command.

## Evidence: firmware (8051, `SH68F90`)

- At boot (`0x81e1`) it reads 256 bytes from flash `0xC600` into XRAM
  `0x06D5`. It checks `5A A5` at page `0x06` and `0x81`, and copies the
  defaults from `0xC400` if either is missing.
- The active profile (`0x7B` bytes from page `0x08 + 0x7B · profile`) is
  copied to XRAM `0x035F`. So page offset `X` ↔ XRAM `0x035F + X - 8`.
- `0x10d7`:

  ```
  mov dptr,#0x0363 ; page 0x0C
  movx a,@dptr ; jz → use 0x0364 (page 0x0D), else 0x0365 (page 0x0E)
  movx a,@dptr ; mov dptr,#0x0191 ; movx @dptr,a   ; current mode
  ```

- Per-mode state is read at XRAM `0x0373 + 2·mode` = page `0x1C + 2·mode`.
- Other code paths store `01` (`0x2849`) or `0x15` (self-define, `0x8f07`)
  into `0x0364` and clear `0x0363` when the mode is changed on the board.
- There is a routine (`0x82d8`) that copies the live profile in XRAM back
  into the flash buffer at `0x06DD + 0x7B · profile` before a flash write. When
  it runs is not known; if the board ever reverts to an older look after
  using Fn lighting keys, this is the place to look.

## Speed and brightness (second byte of each mode's pair)

The firmware reads the second byte when it loads a mode (`0x563`):

- low nibble → XRAM `0x0AFA`, used as an index into `0x1108`
  (`00 03 0B 15 1E`); colours are scaled by `value·255/30`. This is
  **brightness**, 0 = off … 4 = full.
- bits 4–6 → XRAM `0x0B13`, an index into 5-entry per-effect timing tables
  around `0x1878` (e.g. `55 46 37 28 0F`). This is **speed**, 0 = slowest …
  4 = fastest.

Confirmed on the board: changing the speed with the Fn key changed
Raindrops' byte from `43` to `03` (high nibble only). The first version of
`save()` had the nibbles swapped, so `speed=1` and `speed=5` both stored speed
4. `save()` now maps the UI's speed 1…5 to 0…4 and brightness 0…1 to 1…4.

The firmware writes the running effect back into this page when it is changed
on the keyboard, so `python3 -m k631 current` (`read_state()`) shows what the
board is running.

## Colour index and multicolour

`0x1C + 2N` names the colour of mode N. Values `0…6` index the board's fixed
seven-entry palette (red, blue, green, yellow, magenta, cyan, white, read from
`0xC800`); **`7` means multicolour** — the mode walks that palette instead of
using one colour.

The palette itself is not editable through the settings page, so a colour
picked in the UI that is not one of the seven is stored as the nearest entry.
The Studio keeps the user's exact hex plus any custom swatches locally; the
board still resolves them to a palette slot. The UI's **Multicolour** card
writes index `7` and is read back as `color: null`, `multicolour: true`
(`read_state()`).

## Mode codes (`Cfg.ini` `LedOpt1…22`, first field)

1 static, 2 breathing, 3 rainbow, 4 blink, 5 raindrops, 6 rainbow wheel,
7 waves, 8 stars, 9 shadow, 10 snake, 11 neon flow, 12 reactive, 13 sine wave,
14 sweep, 15 windmill, 16 waterfall, 17 flowers, 18 storm, 19 collision,
20 perfect, 21 self-define, (`LedOpt22` = 0, off).

This is the `MODES` order in `k631/onboard.py`.

## Tools used

- `r2 -a 8051` on the flash dump, `r2` on the PE; searching for
  `MOV DPTR,#addr` (`90 hh ll`) gave the XRAM cross-references.
- Reads only. The flash writes were `save` (settings page only).
