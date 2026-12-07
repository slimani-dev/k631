# Troubleshooting

## `No permission on /dev/hidrawN`

The udev rule is missing or was added after the keyboard was plugged in.

```bash
./install.sh
# then unplug and replug the keyboard once
```

Check it:

```bash
ls -l /dev/hidraw*          # the keyboard node should be root:plugdev, 0660
id                          # your user must be in "plugdev"
```

## `Keyboard not found`

- The **2.4 GHz dongle does not expose the vendor interface**. Use the USB-C
  cable. You can configure while wired, then unplug — the last frame stays on
  the board.
- Check that the board is really there:

  ```bash
  lsusb | grep 258a
  ./bin/k631 list
  ```

- Bluetooth mode has no LED control at all.

## The Studio UI says "No WebHID" / "bridge not running"

Firefox, Zen and Safari do not implement WebHID. The same page then talks
to the keyboard through `k631d`, a bridge that only forwards HID reports
over `ws://127.0.0.1:8731/ws`:

```bash
systemctl --user status k631d       # installed and started by ./install.sh
systemctl --user restart k631d
journalctl --user -u k631d -n 20     # "connected: vendor /dev/hidrawN ..."
```

The page reconnects by itself once `k631d` runs (badge: `USB · k631d bridge`).
To test the bridge path in Chrome, open `index.html?transport=bridge`.

## The Studio UI is unstyled / broken

`index.html` (repository root) is generated. Rebuild it:

```bash
python3 ui/build.py
```

## The device chooser lists nothing

- Only the wired keyboard exposes the vendor interface.
- The page filters on `258a:0049` + usage page `0xff00`; if another tool has
  the interface open exclusively, close it and retry.
- OpenRGB and the Studio UI can coexist, but only one should be actively
  writing when you test.

## OpenRGB: device missing

- Is the bridge running? `systemctl --user status k631-e131` and
  `journalctl --user -u k631-e131 -f` should show `receiving:` lines when you
  change a colour.
- The E1.31 device must be added manually (Settings → Manual Devices); there is
  no auto-detection.
- Check the numbers: universe **1**, start channel **1**, **68 LEDs**,
  universe size **512**, IP `127.0.0.1`.

## OpenRGB: no modes for K631 PRO

Expected. E1.31 devices only have `Direct`; firmware modes (Static, Breathing…)
are device features, and this board's firmware is not OpenRGB-aware. Use the
Effects plugin for animations — see [OPENRGB.md](OPENRGB.md).

## OpenRGB crashes on start

Two known upstream bugs:

- a non-zero **Keepalive Time** on the E1.31 device (leave it empty);
- the ASUS laptop controller writing to root-only sysfs (`./install.sh --asus`).

Details in [OPENRGB.md](OPENRGB.md).

## Colours look wrong / scrambled in OpenRGB

`universe_size` is treated as **channels**. Keep it at 512; a smaller value
(e.g. 170) splits a key across two universes.

## Several keyboards

Discovery is by VID/PID **plus** the report-descriptor signature (report `0x08`
= 381 bytes), never by `/dev/hidrawN`, so a second SinoWealth board is not
touched by accident.

## Reset / undo

```bash
./uninstall.sh   # services, udev rules, OpenRGB device entry and launcher
./install.sh     # put everything back
```
