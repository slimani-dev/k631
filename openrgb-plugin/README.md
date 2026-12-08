# OpenRGB plugin for the K631 PRO

Registers the keyboard in OpenRGB as a real device, instead of the E1.31
bridge (which only gives a Direct mode):

- **Direct**: live per-key colours through report `0x08`. No flash writes.
- **The board's 20 built-in effects**, with the same names as the studio's
  effect list (Fixed on, Respire, Rainbow … Perfect). Speed (0–4),
  brightness (0–4) and colour map to the settings page `0xC600`, written the
  way the vendor app does it (read, patch, write the first 0x88 bytes, read
  back). The board switches live. Writes are debounced (400 ms after the last
  slider move), because each one is a flash write.
- The colour snaps to the firmware's 7-colour palette (red, blue, green,
  yellow, magenta, cyan, white). "Random" selects the board's multicolour.
  Rainbow, Rotating windmill, Colorful waterfall and Blossoming are always
  multicolour.
- On start it reads the board's stored effect and shows it as the active mode.

## Build

It must be built against the OpenRGB source of the version you run (plugin
API and `RGBController` layout must match). For Debian/Ubuntu's
`openrgb 0.9+git20251009+ds-1` that is the `.orig.tar.xz` from
snapshot.debian.org; you also need `qtbase5-dev` (Qt 5, like the packaged
OpenRGB).

    make OPENRGB_SRC=/path/to/openrgb-0.9+git20251009
    make OPENRGB_SRC=/path/to/openrgb-0.9+git20251009 install   # ~/.config/OpenRGB/plugins

Without root, extract `qtbase5-dev` and `qtbase5-dev-tools` with
`apt-get download` + `dpkg-deb -x` and pass `QT_PREFIX=<that dir>`.

Then remove the E1.31 device so the board isn't listed twice:
`python3 tools/openrgb_device.py remove`, and restart OpenRGB.
`k631_layout.h` is generated from `k631/data/keys.json` by `gen_layout.py`.
