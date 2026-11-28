#!/usr/bin/env bash
# Install TuxPilot for the current user (no root, no AUR, nothing system-wide)
# TuxPilot für den aktuellen Benutzer installieren (ohne root, ohne AUR)
#   ./install.sh              install or update / installieren oder aktualisieren
#   ./install.sh --uninstall  remove / entfernen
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

refresh_caches() {
    command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -f -t "$DATA/icons/hicolor" 2>/dev/null || true
    command -v update-desktop-database >/dev/null && update-desktop-database -q "$DATA/applications" 2>/dev/null || true
}

if [[ "${1:-}" == "--uninstall" ]]; then
    rm -rf "$TARGET" "$BIN/tuxpilot" "$DESKTOP" "$ICON"
    refresh_caches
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
if ! grep -qs "applesmc" /proc/modules && [[ ! -d /sys/devices/platform/applesmc.768 ]]; then
    msg "  Hinweis: Das Kernelmodul applesmc ist nicht geladen. Auf einem MacBook: sudo modprobe applesmc" \
        "  Note: The applesmc kernel module is not loaded. On a MacBook: sudo modprobe applesmc"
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
Comment=Battery, temperatures, fans, brightness and system maintenance for your Intel MacBook
Comment[de]=Akku, Temperaturen, Lüfter, Helligkeit und Systempflege für dein Intel-MacBook
Exec=$TARGET/tuxpilot.py
Icon=$APP_ID
Terminal=false
Categories=System;Monitor;GTK;
Keywords=Battery;Temperature;Fan;Brightness;Processes;Cache;MacBook;
Keywords[de]=Akku;Battery;Temperatur;Lüfter;Fan;Helligkeit;Prozesse;Cache;MacBook;
StartupNotify=true
StartupWMClass=$APP_ID
DESK

refresh_caches

echo
msg "✓ Fertig. Starte TuxPilot über das App-Menü (Super-Taste, »TuxPilot« tippen)\n  oder im Terminal mit: $TARGET/tuxpilot.py" \
    "✓ Done. Start TuxPilot from the app menu (press Super, type “TuxPilot”)\n  or in a terminal: $TARGET/tuxpilot.py"
