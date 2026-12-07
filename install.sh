#!/usr/bin/env bash
# Install the K631 PRO tooling.
#
# Components (pick in the menu, or pass a flag):
#   ui        k631d bridge for Firefox/Zen (Chrome/Edge use WebHID, no daemon)
#   openrgb   OpenRGB bridge + device entry (E1.31)
#
#   ./install.sh                interactive menu
#   ./install.sh --ui           daemon only
#   ./install.sh --openrgb      OpenRGB only
#   ./install.sh --all          both (also the default with -y)
#   ./install.sh --asus         force the ASUS backlight permission rule
#   ./install.sh -y             no questions, install both
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
say() { printf '    %s\n' "$*"; }

usage() {
    sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'
}

components=""
asus=0
assume_yes=0
add() { case " $components " in *" $1 "*) ;; *) components="${components:+$components }$1" ;; esac; }

while [ $# -gt 0 ]; do
    case "$1" in
        --ui)      add ui ;;
        --openrgb) add openrgb ;;
        --all)     components="ui openrgb" ;;
        --asus)    asus=1 ;;
        -y|--yes)  assume_yes=1 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "unknown option: $1"; usage; exit 2 ;;
    esac
    shift
done

command -v python3 >/dev/null || { echo "python3 is required"; exit 1; }

# ---------------------------------------------------------------- selection
if [ -z "$components" ]; then
    if [ "$assume_yes" = 1 ] || [ ! -t 0 ]; then
        components="ui openrgb"
    elif command -v whiptail >/dev/null 2>&1; then
        sel=$(whiptail --title "K631 PRO — setup" --checklist \
            "What should be installed?  (space toggles, enter confirms)" 16 78 3 \
            "ui"      "k631d bridge for Firefox/Zen (port 8731)" ON \
            "openrgb" "OpenRGB bridge + 'K631 PRO' device entry" ON \
            3>&1 1>&2 2>&3) || { echo "cancelled"; exit 1; }
        components=$(printf '%s' "$sel" | tr -d '"')
    else
        printf 'Install the k631d bridge (needed for Firefox/Zen)? [Y/n] '
        read -r a; case "${a:-y}" in [nN]*) ;; *) add ui ;; esac
        printf 'Install the OpenRGB bridge and device entry? [Y/n] '
        read -r b; case "${b:-y}" in [nN]*) ;; *) add openrgb ;; esac
    fi
fi

case " $components " in *" ui "*) with_ui=1 ;; *) with_ui=0 ;; esac
case " $components " in *" openrgb "*) with_openrgb=1 ;; *) with_openrgb=0 ;; esac
if [ $with_ui = 0 ] && [ $with_openrgb = 0 ]; then
    echo "nothing selected — aborting"
    exit 1
fi

chmod +x "$here/bin/k631" "$here/bin/k631d"
sudo -v   # ask for the password once

if [ $with_ui = 1 ]; then
    echo "==> Studio UI"
    if [ ! -f "$here/index.html" ]; then
        python3 "$here/ui/build.py"
    else
        say "index.html present (rebuild with: python3 ui/build.py)"
    fi
fi

echo "==> udev rules"
sudo install -m644 "$here/udev/99-redragon-k631.rules" /etc/udev/rules.d/
sudo udevadm control --reload-rules
sudo udevadm trigger --action=add --subsystem-match=hidraw || true

# udev does not always re-chown an already-present node; fix the live ones.
grp="plugdev"
getent group plugdev >/dev/null 2>&1 || grp="$(id -gn)"
for h in /sys/class/hidraw/hidraw*; do
    uevent="$h/device/uevent"
    [ -r "$uevent" ] || continue
    if grep -qi '0000258A:00000049' "$uevent"; then
        node="/dev/$(basename "$h")"
        sudo chgrp "$grp" "$node" 2>/dev/null || true
        sudo chmod 0660 "$node"
        say "$node -> group $grp"
    fi
done

asuspath="/sys/devices/platform/asus-nb-wmi/leds/asus::kbd_backlight"
if [ "$asus" = 1 ] || [ -e "$asuspath/kbd_rgb_mode" ]; then
    sudo install -m644 "$here/udev/99-asus-kbd-rgb.rules" /etc/udev/rules.d/
    sudo udevadm control --reload-rules
    for f in kbd_rgb_mode brightness; do
        if [ -e "$asuspath/$f" ]; then
            sudo chgrp "$grp" "$asuspath/$f" 2>/dev/null || true
            sudo chmod 0660 "$asuspath/$f"
            say "asus::kbd_backlight/$f -> group $grp"
        fi
    done
fi

echo "==> user services"
# migrate from the pre-1.0 single-script service, if present
systemctl --user disable --now k631e131.service >/dev/null 2>&1 || true
rm -f "$HOME/.config/systemd/user/k631e131.service"
# the old rendering daemon (k631-ui) is replaced by the k631d bridge
systemctl --user disable --now k631-ui.service >/dev/null 2>&1 || true
rm -f "$HOME/.config/systemd/user/k631-ui.service"

mkdir -p "$HOME/.config/systemd/user"
units=""
if [ $with_ui = 1 ]; then units="k631d"; fi
if [ $with_openrgb = 1 ]; then units="${units:+$units }k631-e131"; fi
for unit in $units; do
    sed -e "s|@EXEC@|$here/bin/k631|g" -e "s|@HERE@|$here|g" "$here/systemd/$unit.service.in" \
        > "$HOME/.config/systemd/user/$unit.service"
done
# remove units for components that are not selected
if [ $with_ui = 0 ]; then
    systemctl --user disable --now k631d.service >/dev/null 2>&1 || true
    rm -f "$HOME/.config/systemd/user/k631d.service"
fi
if [ $with_openrgb = 0 ]; then
    systemctl --user disable --now k631-e131.service >/dev/null 2>&1 || true
    rm -f "$HOME/.config/systemd/user/k631-e131.service"
fi

systemctl --user daemon-reload
for unit in $units; do
    systemctl --user enable --now "$unit.service"
    systemctl --user restart "$unit.service"
done
sleep 1
if [ $with_ui = 1 ]; then
    systemctl --user is-active --quiet k631d.service \
        && say "k631d: running (ws://127.0.0.1:8731/ws)" \
        || say "k631d: NOT running (journalctl --user -u k631d)"
fi
if [ $with_openrgb = 1 ]; then
    systemctl --user is-active --quiet k631-e131.service \
        && say "k631-e131: running (OpenRGB bridge)" \
        || say "k631-e131: NOT running (journalctl --user -u k631-e131)"
fi

if [ $with_openrgb = 1 ]; then
    echo "==> OpenRGB"
    if pgrep -f "[O]penRGB" >/dev/null; then
        say "OpenRGB is running — close it and re-run ./install.sh to add the device"
    else
        python3 "$here/tools/openrgb_device.py" add
    fi
    if ! ls "$HOME/.config/OpenRGB/plugins" 2>/dev/null | grep -qi effects; then
        say "Effects plugin not installed (needed for OpenRGB animations — docs/OPENRGB.md)"
    fi
fi

if [ $with_ui = 1 ]; then
    echo "==> desktop launcher"
    mkdir -p "$HOME/.local/share/applications"
    cat > "$HOME/.local/share/applications/k631-studio.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=K631 PRO Lighting Studio
Comment=Lighting control for the Redragon Castor K631 PRO
Exec=xdg-open file://$here/index.html
Icon=input-keyboard
Terminal=false
Categories=Settings;HardwareSettings;
EOF
    update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
fi

echo
echo "Done."
if [ $with_ui = 1 ]; then
    echo "  Open:    file://$here/index.html   (or http://127.0.0.1:8731/)"
fi
if [ $with_openrgb = 1 ]; then
    echo "  OpenRGB: device 'K631 PRO' configured (see docs/OPENRGB.md)"
fi
echo "  CLI:     $here/bin/k631 --help"
echo "  Undo:    $here/uninstall.sh"
