#!/usr/bin/env bash
# Reverse install.sh: stop and remove the services, the udev rules, the
# OpenRGB device entry and the desktop launcher.
#
# The repository, its files and your UI settings are left alone.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
say() { printf '    %s\n' "$*"; }

sudo -v

echo "==> services"
systemctl --user disable --now k631d.service k631-ui.service k631-e131.service >/dev/null 2>&1 || true
systemctl --user disable --now k631e131.service >/dev/null 2>&1 || true
rm -f "$HOME/.config/systemd/user/k631d.service" "$HOME/.config/systemd/user/k631-ui.service" \
      "$HOME/.config/systemd/user/k631-e131.service" \
      "$HOME/.config/systemd/user/k631e131.service"
systemctl --user daemon-reload
say "k631d, k631-e131 removed"

echo "==> udev rules"
sudo rm -f /etc/udev/rules.d/99-redragon-k631.rules \
           /etc/udev/rules.d/99-asus-kbd-rgb.rules
sudo udevadm control --reload-rules
sudo udevadm trigger --action=change --subsystem-match=hidraw || true
say "rules removed"

# restore the ASUS backlight attributes to their stock permissions
asus="/sys/devices/platform/asus-nb-wmi/leds/asus::kbd_backlight"
if [ -d "$asus" ]; then
    [ -e "$asus/kbd_rgb_mode" ] && sudo chown root:root "$asus/kbd_rgb_mode" && sudo chmod 0600 "$asus/kbd_rgb_mode"
    [ -e "$asus/brightness" ] && sudo chown root:root "$asus/brightness" && sudo chmod 0644 "$asus/brightness"
    say "asus::kbd_backlight permissions restored"
fi

echo "==> OpenRGB device"
if pgrep -f "[O]penRGB" >/dev/null; then
    say "OpenRGB is running — close it, then run: python3 tools/openrgb_device.py remove"
else
    python3 "$here/tools/openrgb_device.py" remove
fi

echo "==> desktop launcher"
rm -f "$HOME/.local/share/applications/k631-studio.desktop"
update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true

echo
echo "Done. Nothing starts at login any more; the keyboard keeps its last frame."
