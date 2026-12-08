# k631 — Linux lighting for the Redragon Castor K631 PRO

Native RGB control for the **Redragon Castor K631 PRO** (65 %, 68 keys,
3-mode: USB-C / 2.4 GHz / Bluetooth) on Linux.

No Wine, no vendor software, no Windows VM. The keyboard is a SinoWealth board
that reports as `258a:0049`; its LED protocol was reverse-engineered from the
official driver and is documented in [`docs/PROTOCOL.md`](docs/PROTOCOL.md).

![Lighting Studio](docs/screenshot.png)

## What you get

- **Lighting Studio** (`index.html` in the repository root) — a 68-key replica of the board with
  shine-through legends, per-key painting, zones, effect presets, brightness
  and speed. Every change is stored on the keyboard itself, the way the
  vendor app does it, and switches the board live.
- **CLI** (`bin/k631`) — scriptable colours, per-key painting and streamed
  effects.
- **Same page, same features in every browser** — Chrome/Edge talk to the
  keyboard through **WebHID**; Firefox/Zen go through `k631d`, a tiny bridge
  that only forwards HID reports. All protocol logic is one file
  (`ui/k631.js`) used by both.
- **OpenRGB integration** — a native OpenRGB plugin (`openrgb-plugin/`) with
  per-key Direct mode plus the board's 20 built-in effects (speed, brightness,
  colour), or the older E1.31 bridge (Direct mode only).

## Requirements

- Linux with `/dev/hidraw` (any recent distro).
- Python **3.9+** (standard library only — nothing to pip install).
- The keyboard connected with the **USB-C cable**. The 2.4 GHz dongle does not
  expose the vendor interface; configure wired, then unplug — the last frame
  stays on the board.
- Chrome/Edge: nothing else. Firefox/Zen: the `k631d` user service
  (installed by `install.sh`).
- Optional: OpenRGB for the integration.

## Install

```bash
git clone https://github.com/<you>/k631.git
cd k631
./install.sh            # menu: k631d bridge / OpenRGB bridge / both
```

Non-interactive flags: `--ui`, `--openrgb`, `--all`, `-y`, `--asus`.

`install.sh` does the whole setup:

1. **udev** — gives `plugdev` access to the vendor interface, and to the ASUS
   laptop backlight when that hardware is present (so OpenRGB does not crash on
   it);
2. **user services** — `k631d` (the HID bridge for Firefox/Zen on
   `127.0.0.1:8731`) and `k631-e131` (the OpenRGB bridge), enabled now and at
   every login;
3. **OpenRGB** — adds the `K631 PRO` E1.31 device to `OpenRGB.json` and enables
   the E1.31 detector, without touching your other devices;
4. **desktop launcher** — "K631 PRO Lighting Studio";
5. builds `index.html` if it is missing.

If the keyboard was already plugged in, replug it once so udev applies the rule.
`./uninstall.sh` reverses everything: services, rules, the OpenRGB device entry
and the launcher.

## Quick start

```bash
./bin/k631 current                    # what the board runs
./bin/k631 save breathing red speed=3  # switch + store, live
```

Then open **`index.html`** at the root of the repository. In Chrome/Edge
click the badge once to grant WebHID access; in Firefox/Zen it connects to
`k631d` by itself.

## The Studio UI

- Full-width layout: the keyboard scales with the window, controls live in the
  right sidebar.
- **Colour wheel** (hue ring + saturation/value square), hex field and presets.
- **Click a key** to paint it (choose *Per-Key Paint* first). **WASD / Arrows**
  paint only those keys and keep the rest as they are.
- **Effects**: all 21 modes from the board's own `LedOpt` table (Static, Breathing,
  Rainbow, Raindrops, Rainbow Wheel, Waves, Stars, Shadow, Snake, Neon Flow,
  Reactive, Sine Wave, Sweep, Windmill, Waterfall, Flowers, Storm, Collision,
  Perfect, Blink, Spectrum) plus Per-Key Paint and LED Off.
- The mode names and order come from the driver itself (`tc_led_mode1..22`).
- **State lives on the keyboard.** On connect the page reads the board's
  settings page and shows what it runs; Fn lighting combos on the keyboard
  update the page. Nothing is streamed: close the tab and the board keeps
  running its own effect.
- **Brightness / Effect Speed** sliders store the new value on release.
- **Device** card: interface, firmware (from USB `bcdDevice`), mapped LEDs.
  Battery is not reported over USB — see `docs/PROTOCOL.md`.
- **Apply**: like the vendor app, the page reads the settings page, changes
  this effect's bytes, writes the settings page back and reads it again. The
  board switches live and keeps the effect on any computer. The keymap is
  never touched. Colours snap to the board's 7-colour palette (or
  multicolour).
- **Macros**: G1–G6 are read from and written to the board (letters, digits,
  space, optional Enter).
- In Chrome/Edge, click the badge to open the WebHID chooser and pick
  `Gaming Keyboard`.

In Firefox/Zen the badge reads `USB · k631d bridge`. If `k631d` is not
running, the page shows the install steps and reconnects by itself once it is.
`k631d` refuses every command the vendor app does not send and accepts only
`file://` pages and its own origin.

## CLI

```
./bin/k631 list                     device node + key count
./bin/k631 list-keys                key -> LED slot table
./bin/k631 probe 1                  light one slot red (calibration)
./bin/k631 all red                  whole board
./bin/k631 key Esc=red Space=#00ff88
./bin/k631 effect rainbow-wave [color=... color2=... speed=1.5]
./bin/k631 off
./bin/k631 current                  effect stored on the board
./bin/k631 save <effect> [colour|multi] [speed=0..4] [brightness=0..4]
./bin/k631 restore-keymap           recovery: known-good keymap
./bin/k631d                         HID bridge for Firefox/Zen
./bin/k631 e131 [--test]            OpenRGB bridge
./bin/k631 version
```

Colours accept `red`, `#ff2d55`, `ff2d55`, `f00` or `rgb(255,0,80)`.

## OpenRGB

```bash
./bin/k631 e131        # after install.sh it runs as a user service
```

In OpenRGB add a manual device: **E1.31**, `127.0.0.1`, universe 1, start
channel 1, **68 LEDs**, universe size **512**, keepalive **empty**.

Full walkthrough, the two upstream quirks you must work around (a `keepalive`
segfault and the ASUS sysfs permissions) and how to get the Effects plugin are
in [`docs/OPENRGB.md`](docs/OPENRGB.md).

## How it works

The vendor interface (IF1, usage page `0xFF00`) exposes three HID feature
reports. This project only ever sends **report `0x08`**:

```
byte 0     0x08        report id
bytes 1-3  0A 7A 01    command header
bytes 4..  126 × RGB   one interleaved triplet per LED slot
```

It is a pure LED frame — no flash, no bootloader, no risk of bricking. The
68 keys use slots 1…89; the mapping comes from the `[KEY]` section of the
official `Cfg.ini` and was verified key-by-key on hardware.

Report `0x06` (1031 bytes) carries the flash pages. It is used only to read
and write the settings page (`0xC600`), the way the vendor app does
(`k631 save`, `k631 current`); a wrong address there can erase the firmware.

Details: [`docs/PROTOCOL.md`](docs/PROTOCOL.md), [`docs/SETTINGS.md`](docs/SETTINGS.md),
[`docs/VENDOR.md`](docs/VENDOR.md).

## Project layout

```
bin/k631                 launcher (python3 -m k631)
bin/k631d                bridge daemon launcher
k631/
  device.py              hidraw + report 0x08
  onboard.py             stored lighting (settings page 0xC600)
  effects.py             host-side effects
  engine.py              streaming engine
  bridge.py              local bridge daemon for the UI
  e131.py                E1.31 bridge for OpenRGB
  cli.py                 command line
  colors.py, layout.py   helpers, key map
  data/keys.json         key -> slot map (from Cfg.ini)
  data/onboard/d800.bin  known-good keymap (recovery)
ui/
index.html               built Studio UI (self-contained, served at /)
  studio.html            design source
  tailwind.js            vendored Tailwind Play CDN (inlined at build)
  build.py               builds index.html
  k631.js, transport.js  board protocol + transport for the UI
tools/                   keys.json generator, firmware decryptor, capture helpers
udev/                    keyboard + ASUS rules
systemd/                 bridge unit (installed by install.sh)
docs/                    protocol, settings, vendor app, macros, effects, OpenRGB, troubleshooting
```

## Building the UI

`index.html` (repository root) is generated and committed so `file://` works
out of the box, with or without a server.
After editing the design:

```bash
python3 ui/build.py
```

It inlines Tailwind, injects the key → slot map and the WebHID layer, and
keeps the page offline-capable.

## Safety

Only the LED feature report is used. The project never touches the ISP
bootloader, the flash settings page (`0xB600`), keymaps or macros. Effects are
rendered on the host and streamed as ordinary frames.

## Troubleshooting

See [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md). The usual suspects:

- `No permission on /dev/hidrawN` → replug after `./install.sh`.
- Device not found → you are on the 2.4 GHz dongle; use the USB-C cable.
- No WebHID (Firefox/Zen) → `systemctl --user status k631d`; the page connects by itself once it runs.

## Credits

Protocol details cross-checked against public reverse engineering of sibling
boards that share `258a:0049`:

- [Saka-CS/redragon_k622_rgb_cli](https://github.com/Saka-CS/redragon_k622_rgb_cli)
- [kn4oqw-clint/redragon-ks82b-rgb](https://github.com/kn4oqw-clint/redragon-ks82b-rgb)
- [yourpwnguy/redragon-k617](https://github.com/yourpwnguy/redragon-k617)
- [MRaphaelpy/eyooso-z686](https://github.com/MRaphaelpy/eyooso-z686)
- [OpenRGB](https://openrgb.org) (K631 captures: issue #4037)

## License

MIT — see [LICENSE](LICENSE).
