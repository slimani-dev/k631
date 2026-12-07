# OpenRGB

OpenRGB has no controller for this board, but it can drive an **E1.31 (sACN)**
device. `k631 e131` listens for those packets and forwards them to the
keyboard, so OpenRGB sees it as a 68-LED strip and can sync it with everything
else.

## 1. Run the bridge

After `./install.sh` it runs as a user service:

```bash
systemctl --user status k631-e131
journalctl --user -u k631-e131 -f      # "receiving: N packets"
```

Manually: `./bin/k631 e131` (or `./bin/k631 e131 --test` to check the path
without OpenRGB).

## 2. Add the device in OpenRGB

`./install.sh` already does this for you (it merges the entry into
`OpenRGB.json`). To do it by hand: **Settings → Manual Devices → Add Device →
E1.31**

| field | value |
|---|---|
| Name | `K631 PRO` |
| IP (Unicast) | `127.0.0.1` |
| Start Universe | `1` |
| Start Channel | `1` |
| Num LEDs | `68` |
| Universe Size | `512` |
| Keepalive Time | **empty** (see below) |

Save, then the keyboard appears in the device list. Its only mode is
`Direct` — that is expected: OpenRGB can only push raw per-LED colours, the
firmware modes belong to the keyboard, not to OpenRGB.

The same settings can be pre-seeded in `~/.config/OpenRGB/OpenRGB.json` while
OpenRGB is closed:

```json
"E131Devices": {
  "devices": [{
    "name": "K631 PRO",
    "ip": "127.0.0.1",
    "start_universe": 1,
    "start_channel": 1,
    "num_leds": 68,
    "universe_size": 512
  }]
}
```

## 3. Effects

Built-in OpenRGB modes exist only for devices whose firmware implements them
(your laptop keyboard, for example). For the K631, animations come from the
**Effects** plugin: add an effect, select `K631 PRO` as its device, and it
streams frames to the bridge.

The Ubuntu `openrgb` package is a **Qt5** build and does not ship the plugin.
The published plugin binaries are **Qt6** and are built for the official
AppImage. Two working options:

- **AppImage + plugin (recommended):** download the OpenRGB AppImage from
  openrgb.org, put `OpenRGBEffectsPlugin_<ver>_Linux_amd64_*.so` in
  `~/.config/OpenRGB/plugins/`, and launch the AppImage.
- **Build the plugin from source** against your distro's OpenRGB.

A plugin built for another OpenRGB version fails cleanly with
`incompatible API version` in the log — nothing breaks, it just doesn't load.

## Known upstream quirks

### `keepalive_time` crashes OpenRGB

With a non-zero Keepalive Time, the E1.31 controller starts a background thread
that segfaults shortly after start-up on 0.9/1.x. Leave the field **empty**;
OpenRGB then sends only when something changes, which is all the bridge needs.

### ASUS laptop keyboard + OpenRGB crash

OpenRGB's ASUS TUF controller does:

```c
FILE *f = fopen("/sys/.../asus::kbd_backlight/kbd_rgb_mode", "w");
fputs(data, f);          /* f is NULL for a normal user */
```

Those sysfs files are root-only (`0600`), so OpenRGB segfaults. The fix is
permissions, not disabling the device:

```bash
./install.sh --asus
```

This installs `udev/99-asus-kbd-rgb.rules`, which gives `plugdev` write access
to `kbd_rgb_mode` and `brightness`.

## Running both UIs

The Studio UI and OpenRGB can both drive the board. Whoever sends last wins, and
an animated Studio effect will fight OpenRGB's output. Use one at a time.

## Limits

- The E1.31 device is a 1-D strip: OpenRGB does not know the physical key
  layout, so 2-D effects spread along the LED order (row-major, left to right).
- Colour resolution is 8-bit per channel, like the hardware.
- The bridge must be running whenever you want OpenRGB to reach the keyboard.
