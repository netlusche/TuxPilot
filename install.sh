#!/usr/bin/env bash
# Install TuxPilot for the current user (no root, no AUR, everything in ~/.local)
# TuxPilot für den aktuellen Benutzer installieren (ohne root, ohne AUR, alles in ~/.local)
#   ./install.sh                         install or update / installieren oder aktualisieren
#   ./install.sh --uninstall             remove / entfernen
#   ./install.sh --charge-service        keep the charge limit after a restart (asks for root via pkexec)
#                                        Ladelimit über Neustarts behalten (fragt per pkexec nach root)
#   ./install.sh --remove-charge-service remove that service again / diesen Dienst wieder entfernen
#
# The charge limit service is the only part outside ~/.local. It is set up only after you agree.
# Der Ladelimit-Dienst ist der einzige Teil außerhalb von ~/.local und wird nur nach Rückfrage eingerichtet.
set -euo pipefail

APP_ID="io.github.netlusche.TuxPilot"
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
BIN="$HOME/.local/bin"
TARGET="$DATA/tuxpilot"
DESKTOP="$DATA/applications/$APP_ID.desktop"
ICON="$DATA/icons/hicolor/scalable/apps/$APP_ID.svg"

# ---------------------------------------------------------------- language / Sprache
UI_LANG=en
for var in "${LANGUAGE:-}" "${LC_ALL:-}" "${LC_MESSAGES:-}" "${LANG:-}"; do
    if [[ -n "$var" && "$var" != "C" && "$var" != "POSIX" ]]; then
        [[ "${var,,}" == de* ]] && UI_LANG=de
        break
    fi
done
msg() { if [[ "$UI_LANG" == de ]]; then echo -e "$1"; else echo -e "$2"; fi; }

# ---------------------------------------------------------------- distribution
DISTRO=unknown
if [[ -r /etc/os-release ]]; then
    # shellcheck disable=SC1091
    IDS="$(. /etc/os-release; echo "${ID:-} ${ID_LIKE:-}" | tr '[:upper:]' '[:lower:]')"
    case " $IDS " in
        *" arch "*|*" manjaro "*|*" endeavouros "*) DISTRO=arch ;;
        *" debian "*|*" ubuntu "*|*" linuxmint "*|*" pop "*) DISTRO=debian ;;
        *" fedora "*|*" rhel "*|*" centos "*) DISTRO=fedora ;;
    esac
fi

deps_command() {
    case "$DISTRO" in
        arch)   echo "sudo pacman -S --needed python python-gobject python-cairo gtk4 libadwaita" ;;
        debian) echo "sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1" ;;
        fedora) echo "sudo dnf install python3-gobject python3-cairo gtk4 libadwaita" ;;
        *)      echo "python3-gobject, python3-cairo, gtk4, libadwaita (>= 1.4)" ;;
    esac
}

# ---------------------------------------------------------------- charge limit service / Ladelimit-Dienst
CHARGE_HELPER=/usr/local/libexec/tuxpilot-charge-limit
CHARGE_UNIT=/etc/systemd/system/tuxpilot-charge-limit.service
CHARGE_CONF=/etc/tuxpilot/charge-limit.conf

charge_battery() {
    local b
    for b in /sys/class/power_supply/BAT*; do
        if [[ -e "$b/charge_control_end_threshold" || -e "$b/charge_types" ]]; then
            basename "$b"; return 0
        fi
    done
    return 1
}

charge_service_installed() { [[ -e "$CHARGE_UNIT" ]]; }

install_charge_service() {
    local bat tmp attr
    if ! bat="$(charge_battery)"; then
        msg "Dein Akku bietet kein Ladelimit (charge_control_end_threshold oder charge_types), der Dienst wird nicht gebraucht." \
            "Your battery offers no charge limit (charge_control_end_threshold or charge_types), the service isn’t needed."
        return 1
    fi
    if ! command -v systemctl >/dev/null || ! command -v pkexec >/dev/null; then
        msg "Für den Dienst werden systemd und pkexec (polkit) gebraucht." "The service needs systemd and pkexec (polkit)."
        return 1
    fi
    tmp="$(mktemp -d)"
    cat > "$tmp/helper" <<'HELPER'
#!/bin/sh
# TuxPilot: restore the battery charge limit from /etc/tuxpilot/charge-limit.conf
# Installed by TuxPilot's install.sh, removed with ./install.sh --remove-charge-service
conf=/etc/tuxpilot/charge-limit.conf
[ -r "$conf" ] || exit 0
apply() {
    while read -r bat attr value; do
        case "$bat" in ''|*[!A-Za-z0-9_]*) continue ;; esac
        case "$attr" in charge_control_start_threshold|charge_control_end_threshold|charge_types) ;; *) continue ;; esac
        case "$value" in ''|*[!A-Za-z0-9_]*) continue ;; esac
        f="/sys/class/power_supply/$bat/$attr"
        if [ "$1" = wait ]; then
            i=0
            while [ ! -w "$f" ] && [ "$i" -lt 10 ]; do sleep 1; i=$((i + 1)); done
        fi
        printf '%s' "$value" > "$f" 2>/dev/null || true
    done < "$conf"
}
# twice, so the order of start and stop threshold never blocks a value
apply wait
apply
exit 0
HELPER
    cat > "$tmp/unit" <<'UNIT'
[Unit]
Description=TuxPilot: restore the battery charge limit
After=suspend.target hibernate.target hybrid-sleep.target suspend-then-hibernate.target
ConditionPathExists=/etc/tuxpilot/charge-limit.conf

[Service]
Type=oneshot
ExecStart=/usr/local/libexec/tuxpilot-charge-limit

[Install]
WantedBy=multi-user.target suspend.target hibernate.target hybrid-sleep.target suspend-then-hibernate.target
UNIT
    : > "$tmp/conf"
    for attr in charge_types charge_control_start_threshold charge_control_end_threshold; do
        local f="/sys/class/power_supply/$bat/$attr" value
        [[ -r "$f" ]] || continue
        if [[ "$attr" == charge_types ]]; then
            value="$(tr ' ' '\n' < "$f" | sed -n 's/^\[\(.*\)\]$/\1/p')"
        else
            value="$(cat "$f")"
        fi
        [[ -n "$value" ]] && echo "$bat $attr $value" >> "$tmp/conf"
    done
    msg "→ Richte den Ladelimit-Dienst ein (polkit fragt nach deinem Passwort) …" \
        "→ Setting up the charge limit service (polkit asks for your password) …"
    if pkexec /bin/sh -c 'set -e
        install -D -m755 "$1" /usr/local/libexec/tuxpilot-charge-limit
        install -D -m644 "$2" /etc/systemd/system/tuxpilot-charge-limit.service
        [ -e /etc/tuxpilot/charge-limit.conf ] || install -D -m644 "$3" /etc/tuxpilot/charge-limit.conf
        systemctl daemon-reload
        systemctl enable tuxpilot-charge-limit.service' sh "$tmp/helper" "$tmp/unit" "$tmp/conf"; then
        msg "✓ Ladelimit-Dienst eingerichtet. TuxPilot speichert jede Änderung jetzt auch für den Neustart." \
            "✓ Charge limit service set up. TuxPilot now also saves every change for the next restart."
    else
        msg "Abgebrochen, der Dienst wurde nicht eingerichtet." "Cancelled, the service was not set up."
    fi
    rm -rf "$tmp"
}

remove_charge_service() {
    charge_service_installed || { msg "Der Ladelimit-Dienst ist nicht eingerichtet." "The charge limit service isn’t set up."; return 0; }
    msg "→ Entferne den Ladelimit-Dienst (polkit fragt nach deinem Passwort) …" \
        "→ Removing the charge limit service (polkit asks for your password) …"
    pkexec /bin/sh -c 'systemctl disable tuxpilot-charge-limit.service 2>/dev/null || true
        rm -f /etc/systemd/system/tuxpilot-charge-limit.service /usr/local/libexec/tuxpilot-charge-limit
        rm -rf /etc/tuxpilot
        systemctl daemon-reload' \
        && msg "✓ Ladelimit-Dienst entfernt. Das aktuell gesetzte Limit bleibt bis zum Neustart." \
               "✓ Charge limit service removed. The limit that is set now stays until the next restart."
}

ask_yes() {
    local answer
    [[ -t 0 ]] || return 1
    read -r -p "$1 " answer || return 1
    [[ "${answer,,}" =~ ^(j|ja|y|yes)$ ]]
}

refresh_caches() {
    command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -f -t "$DATA/icons/hicolor" 2>/dev/null || true
    command -v update-desktop-database >/dev/null && update-desktop-database -q "$DATA/applications" 2>/dev/null || true
}

if [[ "${1:-}" == "--charge-service" ]]; then
    install_charge_service
    exit $?
fi
if [[ "${1:-}" == "--remove-charge-service" ]]; then
    remove_charge_service
    exit $?
fi

if [[ "${1:-}" == "--uninstall" ]]; then
    rm -rf "$TARGET" "$BIN/tuxpilot" "$DESKTOP" "$ICON"
    refresh_caches
    if charge_service_installed; then
        if ask_yes "$( [[ "$UI_LANG" == de ]] && echo "Auch den Ladelimit-Dienst entfernen? [j/N]" || echo "Also remove the charge limit service? [y/N]")"; then
            remove_charge_service
        else
            msg "Der Ladelimit-Dienst bleibt. Entfernen später mit: ./install.sh --remove-charge-service" \
                "The charge limit service stays. Remove it later with: ./install.sh --remove-charge-service"
        fi
    fi
    msg "TuxPilot wurde entfernt. Einstellungen liegen noch in ~/.config/tuxpilot (darfst du löschen)." \
        "TuxPilot has been removed. Your settings are still in ~/.config/tuxpilot (feel free to delete them)."
    exit 0
fi

msg "→ Prüfe Abhängigkeiten …" "→ Checking dependencies …"
set +e
python3 - <<'PY' 2>/dev/null
import sys
try:
    import gi
    gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
    from gi.repository import Gtk, Adw  # noqa: F401
    import cairo  # noqa: F401
except (ImportError, ValueError):
    sys.exit(1)
sys.exit(0 if (Adw.get_major_version(), Adw.get_minor_version()) >= (1, 4) else 2)
PY
CHECK=$?
set -e
if [[ $CHECK -eq 2 ]]; then
    msg "\nDeine libadwaita ist zu alt, TuxPilot braucht Version 1.4 oder neuer.\nDas haben z. B. Ubuntu 24.04, Linux Mint 22, Debian 13, Fedora 40 und aktuelles Arch/Manjaro." \
        "\nYour libadwaita is too old, TuxPilot needs version 1.4 or newer.\nFor example Ubuntu 24.04, Linux Mint 22, Debian 13, Fedora 40 and current Arch/Manjaro have it."
    exit 1
elif [[ $CHECK -ne 0 ]]; then
    msg "\nEs fehlen Pakete (alle aus den offiziellen Repos). Bitte einmal ausführen:\n" \
        "\nSome packages are missing (all from the official repositories). Please run:\n"
    echo "    $(deps_command)"
    msg "\nund danach ./install.sh erneut starten." "\nand then run ./install.sh again."
    exit 1
fi

if [[ "$DISTRO" == arch ]] && ! command -v paccache >/dev/null; then
    msg "  Tipp: Für das Aufräumen des Paket-Caches: sudo pacman -S --needed pacman-contrib" \
        "  Tip: To clean the package cache: sudo pacman -S --needed pacman-contrib"
fi
if ! grep -qs "GenuineIntel" /proc/cpuinfo; then
    msg "  Hinweis: Das ist kein Intel-Prozessor. TuxPilot ist für Intel-Laptops gebaut, manche Bereiche bleiben leer." \
        "  Note: This is not an Intel processor. TuxPilot is built for Intel laptops, some areas stay empty."
fi
if [[ "$(cat /sys/class/dmi/id/sys_vendor 2>/dev/null)" == TUXEDO* ]] && [[ ! -d /sys/module/tuxedo_keyboard ]]; then
    if grep -qs '^ID=manjaro' /etc/os-release; then
        KVER="$(uname -r | sed -n 's/^\([0-9]*\)\.\([0-9]*\).*/linux\1\2/p')"
        msg "  Tipp: Für Tastaturbeleuchtung auf TUXEDO-Geräten (offizielles Manjaro-Repo):\n        sudo pacman -S --needed tuxedo-drivers-dkms ${KVER}-headers" \
            "  Tip: For the keyboard light on TUXEDO devices (official Manjaro repository):\n       sudo pacman -S --needed tuxedo-drivers-dkms ${KVER}-headers"
    else
        msg "  Hinweis: Die TUXEDO-Treiber (tuxedo-drivers) sind nicht geladen, ohne sie fehlt meist die Tastaturbeleuchtung." \
            "  Note: The TUXEDO drivers (tuxedo-drivers) are not loaded, without them the keyboard light is usually missing."
    fi
fi

msg "→ Kopiere Programmdateien nach $TARGET" "→ Copying program files to $TARGET"
mkdir -p "$TARGET" "$BIN" "$(dirname "$DESKTOP")" "$(dirname "$ICON")"
install -m755 "$SRC/tuxpilot.py" "$TARGET/tuxpilot.py"
for dir in icons locale; do
    rm -rf "${TARGET:?}/$dir"
    cp -r "$SRC/$dir" "$TARGET/$dir"
done
install -m644 "$SRC/$APP_ID.svg" "$ICON"
ln -sf "$TARGET/tuxpilot.py" "$BIN/tuxpilot"

msg "→ Lege Starter im App-Menü an" "→ Adding launcher to the app menu"
cat > "$DESKTOP" <<DESK
[Desktop Entry]
Type=Application
Name=TuxPilot
GenericName=System Control Center
GenericName[de]=Systemzentrale
Comment=Battery, charge limit, temperatures, brightness and system maintenance for your Intel laptop
Comment[de]=Akku, Ladelimit, Temperaturen, Helligkeit und Systempflege für deinen Intel-Laptop
Exec=$TARGET/tuxpilot.py
Icon=$APP_ID
Terminal=false
Categories=System;Monitor;GTK;
Keywords=Battery;Charge limit;Temperature;Fan;Brightness;Keyboard;Processes;Cache;Laptop;Intel;TUXEDO;
Keywords[de]=Akku;Battery;Ladelimit;Temperatur;Lüfter;Fan;Helligkeit;Tastatur;Prozesse;Cache;Laptop;Intel;TUXEDO;
StartupNotify=true
StartupWMClass=$APP_ID
DESK

refresh_caches

if charge_battery >/dev/null && ! charge_service_installed; then
    echo
    msg "Dein Akku unterstützt ein Ladelimit. Viele Laptops vergessen es beim Neustart.\nEin kleiner systemd-Dienst kann es wiederherstellen. Das ist der einzige Teil außerhalb von ~/.local:\n  $CHARGE_UNIT, $CHARGE_HELPER, $CHARGE_CONF" \
        "Your battery supports a charge limit. Many laptops forget it on restart.\nA small systemd service can restore it. It is the only part outside ~/.local:\n  $CHARGE_UNIT, $CHARGE_HELPER, $CHARGE_CONF"
    if ask_yes "$( [[ "$UI_LANG" == de ]] && echo "Jetzt einrichten? (fragt per pkexec nach root) [j/N]" || echo "Set it up now? (asks for root via pkexec) [y/N]")"; then
        install_charge_service || true
    else
        msg "Kein Problem. Später geht es mit: ./install.sh --charge-service" "No problem. You can do it later with: ./install.sh --charge-service"
    fi
fi

echo
msg "✓ Fertig. Starte TuxPilot über das App-Menü (Super-Taste, »TuxPilot« tippen)\n  oder im Terminal mit: $TARGET/tuxpilot.py" \
    "✓ Done. Start TuxPilot from the app menu (press Super, type “TuxPilot”)\n  or in a terminal: $TARGET/tuxpilot.py"
