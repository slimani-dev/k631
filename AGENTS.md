# Agent rules: Redragon CASTOR K631 PRO (SinoWealth, USB `258a:0049`)

Read this before touching the keyboard. Breaking these rules has already
wiped the Fn layer and killed half the keys once.

## Talking to the board

Read **`docs/VENDOR.md`** first: it lists every command the vendor app sends,
read from `KeyboardDrv.exe`. The code that talks to the board is
`ui/k631.js` (page, both transports) and `k631/onboard.py` (CLI). Use them;
do not hand-roll packets.

- Live lighting goes through report `0x08` (LED buffer). It never touches flash.
  Nothing streams it unless the user turns a live mode on.
- **Reads:** SET report 5 with exactly 5 payload bytes (`83 C6 00 00 00` for
  settings, `84 HH 00 00 00` for tables), then GET report 6 (1031 bytes). The
  reply echoes the command (`83 C6`, `84 D8`); if it does not, it is the stale
  reply to an earlier command: read again. A 6-byte payload is ignored and
  returns stale data.
- **Changing the effect** = what the vendor app does: read `C600`, patch the
  mode / colour / speed / brightness bytes, write `06 03 C6 00 00 00 00 00` +
  the first 0x88 bytes (rest zero), read back. It switches **live, no replug**
  (verified 2026-12-07 on camera). The keymap is not touched.
- The keymap (`D800`) is written only when key assignments change, with
  `06 04 D8 00 40 00 00 00` + 1024, from a table you read with `84 D8` and
  compared. Never write a keymap read with the settings opcode (`83`): that
  returns a truncated table and once zeroed most of the keymap.
- The "always write all five pages" rule was wrong (it came from a Wine
  capture where reads failed). Do not reintroduce it.
- `0xD400` is the board's untouched factory copy of the keymap (identical to
  the decrypted firmware's `0xD800`).
- Only the pages in the allowlist (`k631/bridge.py`, `ui/k631.js`) may be
  written. `06 03 00 …` overwrites firmware.
- Before any flash write, back up the pages (`~/.local/share/k631/backups/`)
  and verify afterwards by reading back.
- Ask the user before every flash write, unless they have said otherwise in
  the current session.

## Daemon / transports

- Chrome and Edge use WebHID straight from `index.html`. Firefox and Zen
  use `k631d` (`k631/bridge.py`, user service `k631d.service`): a WebSocket
  that only forwards HID reports, refuses anything outside the allowlist,
  accepts only `file://` and its own origin, and **never sends anything on its
  own** (no polling, no streaming).
- Protocol logic lives in `ui/k631.js` only, so both browsers get the same
  features. Do not move logic into the daemon.

## Settings (`0xC600`): see `docs/SETTINGS.md`

- The saved mode is page `0x0D` (with `0x0C = 0`), value = `LedOpt` index
  (1 static … 20 perfect, 21 self-define). Not `0x08`, not `0x0F`.
- Colour index for mode N (1-based) is at `0x1C + 2N`, then one byte with
  speed in the high nibble (0 slow … 4 fast) and brightness in the low nibble
  (0 off … 4). `0x1C`/`0x1D` stay `FF FF`.
- `./bin/k631 current` reads the running effect: the firmware writes
  Fn-key changes back to this page.
- A settings write switches the running effect live. Factory default is
  `0x0B` (Neon Flow), which looks like a rainbow.

## Per-key colours (`0xCC00`/`0xD000`): see `docs/VENDOR.md`

- Planar R/G/B frames indexed by the key's `table` field (not its LED slot);
  selected with `0x0C = 1`, `0x0D = 21`, `0x0E = 0x20`. Verified on camera.

## Keymap (`0xD800`): see `docs/SOFTWARE.md`

- Entries 0–127 are the matrix; a key with Fn functions must be a slot
  reference `02 00 00 n` (normal code at `132+n`, Fn code at `180+n`).
  A direct HID code (`00 00 00 xx`) types fine but has **no Fn function**.
- The known-good table is `k631/data/onboard/d800.bin`: the factory table from
  the decrypted firmware, limited to the keys the board has. Verified on
  2026-12-06: typing, Fn+F-keys, media, Home/End, PrtSc/Insert, lighting on
  arrows/PgUp/PgDn, Fn+Del.
- To change a key, change only its entries in that file. Don't replace the file
  with a vendor capture.

## The vendor app (`KeyboardDrv.exe` under Wine)

- Under Wine it **cannot read** the board, so its `Restore`/`Apply` write a
  broken default keymap (no Fn layer, `1` types `;`). Don't use it to "fix" the
  board. To recover the keymap, run `./bin/k631 restore-keymap`.
- Don't capture new templates from it for the keymap page.
- Wine leaves `winedevice.exe` processes behind that keep the device busy.
  Ask the user to clean them up (`kill -9 $(pgrep -f 'winedevice.exe|KeyboardDrv.exe|wineserver')`)
  before relaunching.

## Firmware

- `tools/decrypt_fw.py Update.exe out.bin` decrypts the image inside the vendor
  updater (TEA, details in the script). Use it as a **source of factory data**
  (e.g. the keymap at `0xD800`).
- **Never reflash.** That image is a different build from what is on the board
  (code pages differ even when read correctly with `05 84`; the keymap format
  and default table are the same), and the bootloader (`0603:1020`) is not
  reachable from Wine. If the updater puts the board in ISP mode, unplug and
  replug: nothing is erased until data is sent.
- The Fn+Esc factory reset doesn't restore a wiped keymap.

## Macros

Onboard macros (FN2+7 record, FN2+1…6 play) are stored at `0xDC00`. Format,
timing limits and a tested write procedure are in **`docs/MACROS.md`**. Read
it before touching macros.

## When one key does nothing

Rule out hardware before touching flash. The board is hot-swap: a bent switch
pin gives a key that sends nothing at all (no HID code, no `03 20 …` layer
event on `hidraw3`, and Fn-style combos fall through to the plain key). Watch
`/dev/hidraw1` and `/dev/hidraw3` while pressing it. If nothing at all arrives,
ask the user to reseat or swap the switch first (FN2 on 2026-12-06 was a bent
pin, after many keymap probes). A probe write (unused codes F13+ in the
empty matrix slots, 0–131) finds a key's position if needed.

## Workflow

- Small, precise changes; one flash write at a time; have the user test typing
  and Fn combos after each.
- Don't commit unless asked. No AI attribution in commit messages.
