<p align="center">
  <img src="io.github.netlusche.TuxPilot.svg" width="112" alt="TuxPilot-Symbol">
</p>

<h1 align="center">TuxPilot</h1>

<p align="center">
  <b>Die Systemzentrale für Linux-Laptops mit Intel-Prozessor.</b><br>
  Akku-Gesundheit und Ladelimit, Temperaturen, Prozessor und Grafik, Lüfter, Speicher, Netzwerk, Helligkeit,<br>
  Tastaturbeleuchtung, Energieprofile, Prozesse und Systempflege, als native GNOME-App. Keine Web-App, kein AUR, Deutsch und Englisch.
</p>

<p align="center">
  <a href="README.md">🇬🇧 English version</a>
</p>

<p align="center">
  <img alt="Version 1.0.0" src="https://img.shields.io/badge/Version-1.0.0-2ec27e">
  <img alt="Lizenz MIT" src="https://img.shields.io/badge/Lizenz-MIT-3584e4">
  <img alt="Intel-Laptops" src="https://img.shields.io/badge/Hardware-Intel--Laptops-555?logo=intel&logoColor=white">
  <img alt="Linux" src="https://img.shields.io/badge/Plattform-Linux-555?logo=linux&logoColor=white">
  <img alt="GTK 4" src="https://img.shields.io/badge/GTK-4-4a86cf?logo=gtk&logoColor=white">
  <img alt="libadwaita 1.4+" src="https://img.shields.io/badge/libadwaita-1.4%2B-9141ac">
  <img alt="Sprachen Deutsch und Englisch" src="https://img.shields.io/badge/Sprachen-DE%20%7C%20EN-6b7280">
</p>

<p align="center">
  <img src="docs/screenshots/de/overview-light.png" width="860" alt="TuxPilot-Übersicht">
</p>

---

## Inhalt

- [Warum TuxPilot?](#warum-tuxpilot)
- [Herkunft](#herkunft)
- [Unterstützte Hardware](#unterstützte-hardware)
- [Funktionen](#funktionen)
- [Ladelimit](#ladelimit)
- [Screenshots](#screenshots)
- [Voraussetzungen](#voraussetzungen)
- [Installation](#installation)
- [Aktualisieren und Deinstallieren](#aktualisieren-und-deinstallieren)
- [Bedienung](#bedienung)
- [Sprache](#sprache)
- [Berechtigungen und Datenschutz](#berechtigungen-und-datenschutz)
- [Datenquellen](#datenquellen)
- [Getestete Geräte](#getestete-geräte)
- [Fehlerbehebung](#fehlerbehebung)
- [Entwicklung und Tests ohne Hardware](#entwicklung-und-tests-ohne-hardware)
- [Projektstruktur](#projektstruktur)
- [Bekannte Einschränkungen](#bekannte-einschränkungen)
- [Lizenz](#lizenz)

## Warum TuxPilot?

Linux läuft wunderbar auf Intel-Laptops, aber vieles, was man als Laptop-Besitzer wissen will, liegt verstreut in `/sys`: der Akkuverschleiß, das Ladelimit, was Prozessor und Grafik gerade tun, welche Sensoren es überhaupt gibt. TuxPilot bündelt das in **einer aufgeräumten Oberfläche** im GNOME-Stil, dazu die Schalter, die man im Alltag wirklich braucht.

Drei Regeln gelten:

1. **Nur offizielle Pakete.** Python, GTK 4 und libadwaita aus den Repos deiner Distribution, kein AUR, kein pip, kein Flatpak.
2. **Root nur über polkit.** Helligkeit, Energieprofile und WLAN laufen über die normalen Systemdienste. Nur Ladelimit, Tastaturfarbe und Aufräum-Aktionen fragen per `pkexec` nach deinem Passwort.
3. **Eine Datei, kein Build.** Die ganze App ist ein einziges Python-Skript, installiert in deinem Home-Verzeichnis.

## Herkunft

TuxPilot ist das Geschwister von **[MacPilot](https://github.com/netlusche/MacPilot)**, der Systemzentrale für alte Intel-MacBooks. Es ist aus MacPilot 1.2.0 hervorgegangen und behält dessen Historie. Die Apple-Teile (SMC-Sensoren, MacBook-Modellnamen, Apples Zyklen-Richtwert) sind weg, an ihrer Stelle liest TuxPilot allgemeine Intel-Laptop-Hardware aus und bringt das Ladelimit mit.

Speicher, Netzwerk, Prozesse, Wartung, Energieprofile, Helligkeit und „Wach bleiben“ bleiben so nah wie möglich an MacPilot, damit Fixes per `git cherry-pick` übernommen werden können (MacPilot ist in diesem Repository als Remote `upstream` eingetragen).

## Unterstützte Hardware

TuxPilot ist für **Laptops mit Intel-Prozessor** unter Linux gebaut. Alles kommt aus Standard-Schnittstellen des Kernels, es hängt also nicht an einem Hersteller.

| | Status |
|---|---|
| **Intel-Laptops** (Core, Core Ultra) beliebiger Hersteller | ✅ unterstützt, siehe [Getestete Geräte](#getestete-geräte) |
| **TUXEDO-Laptops mit Intel-CPU** | ✅ erstes Zielgerät. Lüfterdrehzahlen nur, wenn der Kernel sie per hwmon liefert, siehe [Fehlerbehebung](#fehlerbehebung) |
| Laptops mit AMD-Prozessor oder AMD-Grafik | ❌ kein Ziel. TuxPilot startet und zeigt einen Hinweis, AMD-spezifische Werte werden nicht angezeigt |
| Apple MacBooks | ➡️ dafür gibt es [MacPilot](https://github.com/netlusche/MacPilot) |

Was TuxPilot zeigt, hängt davon ab, was Firmware und Kerneltreiber deines Laptops hergeben. Bereiche ohne Daten werden ausgeblendet oder erklärt, nie mit Schätzungen gefüllt.

## Funktionen

### 📊 Übersicht
- Fünf Ringanzeigen auf einen Blick: **CPU-Temperatur, Lüfter, CPU-Last, Arbeitsspeicher, Akku**
- **Keine lesbaren Lüfter?** Dann zeigt die zweite Anzeige stattdessen die **Frequenz der Intel-Grafik**
- Farbskala von Grün über Gelb und Orange bis Rot, je nach Zustand
- **Verlaufsgraphen** für Temperatur und Last über die letzten 3 Minuten
- **„Wer heizt gerade?“**: die drei Prozesse mit der höchsten CPU-Last
- Gerätename aus DMI (z. B. *TUXEDO N150CU*, *Lenovo ThinkPad X1 Carbon Gen 13*), Prozessor, Distribution, Kernel, Laufzeit, freier Speicher und Netzwerkdurchsatz
- Ein Hinweis, falls der Prozessor nicht von Intel ist

### 🔋 Akku
- **Akku-Gesundheit** als Verhältnis von heutiger Kapazität zur Nennkapazität, mit Einschätzung
- **Ladelimit** (neu), siehe [unten](#ladelimit)
- Ladezyklen (wenn der Akku sie meldet), aktuelle **Leistungsaufnahme in Watt**, geschätzte **Restlaufzeit** oder Zeit bis voll, Spannung
- Kapazitäten in Wh: aktuell, voll und Nennwert, dazu Hersteller, Modell und Zelltechnik

### 🌡️ Thermik
- **Lüfter** mit Drehzahl und Bereich von jedem hwmon-Treiber (z. B. `thinkpad`, `dell_smm`). Gibt es keine, sagt TuxPilot, warum
- **Prozessor und Grafik** (nur Anzeige): aktuelle Frequenz und Bereich, Frequenztreiber (`intel_pstate`) und Governor, **Energie-Leistungs-Präferenz (EPP)**, Turbo Boost und die **Frequenz der Intel-Grafik** (`i915` oder `xe`), sofern ohne root lesbar
- **Alle Temperatursensoren** mit lesbaren Namen: CPU-Paket und Kerne (`coretemp`, bei Hybrid-CPUs lückenlos nummeriert), ACPI-Zone, Plattform-Controller (PCH), NVMe-SSD, WLAN, Embedded Controller. Fehlt `coretemp`, nutzt TuxPilot `x86_pkg_temp`
- **Hitzewarnung** als Desktop-Benachrichtigung, Schwelle einstellbar (70 bis 100 °C), höchstens alle 5 Minuten

### 💾 Speicher
- **Laufwerksaktivität** live als zweilinigen Graph, **alle Dateisysteme** mit freiem Platz und Belegung
- **Laufwerksgesundheit (SMART)** über udisks2, ohne root: Status, Temperatur, Betriebsstunden, defekte Sektoren, Firmware und Seriennummer

### 🌐 Netzwerk
- **Durchsatz** live, empfangene und gesendete Daten seit Systemstart
- **WLAN-Details** (SSID, Signal, Band, Verbindungsgeschwindigkeit, Treiber), IPv4 und IPv6, Gateway, DNS, MAC-Adresse
- **WLAN-Schalter** über NetworkManager, ohne ihn Rückfall auf `ip` und `/proc/net/wireless`

### 🎚️ Steuerung
- **Bildschirmhelligkeit** und **Tastaturbeleuchtung** per Schieberegler, über `systemd-logind`, ohne root
- **Tastaturfarbe** (neu) für RGB-Tastaturen (`multi_intensity`), eine Farbe für alle Zonen oder Tasten, mit einer einzigen Passwortabfrage
- **Energieprofil** wechseln (*Sparen*, *Ausgewogen*, *Leistung*) über `power-profiles-daemon`, mit Erklärung, falls die Profile fehlen
- **„Wach bleiben“**: verhindert Bildschirmsperre und Ruhezustand, solange der Schalter an ist

### 📋 Prozesse und 🧹 Wartung
Unverändert aus MacPilot: die 15 größten Prozesse nach CPU oder Speicher, eigene Prozesse beenden; Paket-Cache, verwaiste Pakete (nur angezeigt), ungenutzte Flatpak-Laufzeiten, Journal und Vorschaubilder für pacman, apt und dnf.

### ✨ Außerdem
- **Deutsch und Englisch**, folgt deiner Systemsprache, im Hauptmenü umschaltbar
- Heller und dunkler Modus, **mitwachsendes Layout**, Diagnosemodus `--diagnose` mit allen Hardwaredaten

## Ladelimit

Viele Laptops können das Laden bei einem festen Stand beenden, z. B. bei 80 %. Das schont den Akku, wenn der Laptop meist am Netzteil hängt. TuxPilot zeigt das Ladelimit auf der Akku-Seite **nur, wenn dein Kernel es** über die Standard-Attribute **anbietet**:

| Attribut | Was TuxPilot zeigt |
|---|---|
| `charge_control_end_threshold` | *Laden beenden bei* (in Prozent) |
| `charge_control_start_threshold` | *Laden beginnen unter* (falls vorhanden) |
| `charge_types` | *Lademodus*, z. B. Standard, Lange Lebensdauer, Eigene Schwellen (neuere Kernel) |

**Übernehmen** schreibt alle Werte mit einem einzigen `pkexec`-Aufruf. Verwalten TLP oder das TUXEDO Control Center die Schwellen, zeigt TuxPilot sie nur an, damit sich beide nicht in die Quere kommen.

**Das Limit über einen Neustart retten.** Viele Laptops vergessen das Limit beim Booten. TuxPilot kann dafür einen kleinen systemd-Dienst einrichten, aber nur mit deiner Zustimmung, denn das ist der einzige Teil außerhalb deines Home-Verzeichnisses:

```bash
./install.sh --charge-service          # einrichten (fragt per pkexec nach deinem Passwort)
./install.sh --remove-charge-service   # wieder entfernen
```

| Datei | Zweck |
|---|---|
| `/etc/systemd/system/tuxpilot-charge-limit.service` | läuft einmal beim Booten und nach dem Aufwachen aus Bereitschaft oder Ruhezustand |
| `/usr/local/libexec/tuxpilot-charge-limit` | kleines Shell-Skript im Besitz von root, das die gespeicherten Werte nach `/sys/class/power_supply/BAT*/` schreibt |
| `/etc/tuxpilot/charge-limit.conf` | die gespeicherten Werte, z. B. `BAT0 charge_control_end_threshold 80` |

Ist der Dienst eingerichtet, aktualisiert jedes *Übernehmen* in TuxPilot im selben `pkexec`-Aufruf auch `charge-limit.conf`. Das Skript wartet bis zu 10 Sekunden auf den Akkutreiber, akzeptiert nur die drei Attribute oben und einfache Werte und schreibt alles zweimal, damit die Reihenfolge von Start- und Stoppwert nie einen Wert blockiert. Eine udev-Regel wurde bewusst nicht genommen: Manche Treiber (z. B. `thinkpad_acpi`) legen die Schwellen-Dateien womöglich erst an, nachdem der Akku erschienen ist, eine Regel könnte also zu früh feuern. Der Dienst startet ein Skript im Besitz von root, nie die TuxPilot-Kopie in deinem Home-Verzeichnis.

## Screenshots

| Akku mit Ladelimit | Lademodus (`charge_types`) |
|:---:|:---:|
| <img src="docs/screenshots/de/battery-light.png" alt="Akku" width="420"> | <img src="docs/screenshots/de/battery-dark.png" alt="Akku dunkel" width="420"> |
| **Thermik ohne lesbare Lüfter** | **Thermik mit Lüfter** |
| <img src="docs/screenshots/de/thermals-dark.png" alt="Thermik" width="420"> | <img src="docs/screenshots/de/thermals-light.png" alt="Thermik hell" width="420"> |
| **Steuerung mit RGB-Tastatur** | **Netzwerk** |
| <img src="docs/screenshots/de/controls-dark.png" alt="Steuerung" width="420"> | <img src="docs/screenshots/de/network-light.png" alt="Netzwerk" width="420"> |
| **Übersicht mit Lüfter** | |
| <img src="docs/screenshots/de/overview-dark.png" alt="Übersicht dunkel" width="420"> | |

<sub>Screenshots aus Testläufen mit den Profilen in <code>tests/profiles</code> (TUXEDO N150CU, ThinkPad X1 Carbon Gen 13, Dell Latitude 7450). CPU-Last, Arbeitsspeicher und Prozesse stammen vom Testrechner.</sub>

## Voraussetzungen

| | |
|---|---|
| **Hardware** | Ein Laptop mit Intel-Prozessor, siehe [Unterstützte Hardware](#unterstützte-hardware) |
| **System** | Eine aktuelle Linux-Distribution mit systemd und libadwaita 1.4 oder neuer, z. B. Arch/Manjaro, Debian 13, Ubuntu 24.04, Linux Mint 22, TUXEDO OS oder Fedora 40 und neuer. Gebaut für GNOME, sollte auch auf anderen Desktops wie KDE Plasma laufen (noch nicht getestet) |
| **Pakete** | Python-GObject-Bindings mit Cairo, GTK 4, libadwaita |
| **Optional** | `power-profiles-daemon` für Energieprofile (`tuned-ppd` unter Fedora), `pacman-contrib` für den Paket-Cache unter Arch/Manjaro, Flatpak, `udisks2` und NetworkManager (beide bei GNOME vorinstalliert). Auf TUXEDO-Geräten `tuxedo-drivers` für die Tastaturbeleuchtung |
| **Kernel** | `coretemp` für die CPU-Temperaturen (auf Intel automatisch geladen), der Plattformtreiber deines Laptops für Lüfter, Ladelimit und Tastaturlicht (z. B. `thinkpad_acpi`, `dell-laptop`) |

## Installation

**1. Abhängigkeiten installieren** für deine Distribution:

```bash
# Arch Linux / Manjaro / EndeavourOS
sudo pacman -S --needed git python python-gobject python-cairo gtk4 libadwaita pacman-contrib

# Debian 13+ / Ubuntu 24.04+ / Linux Mint 22+ / TUXEDO OS
sudo apt install git python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1

# Fedora 40+
sudo dnf install git python3-gobject python3-cairo gtk4 libadwaita
```

Unsicher? Starte in Schritt 2 einfach `./install.sh`: Es erkennt deine Distribution und zeigt den passenden Befehl, falls etwas fehlt.

**2. Repository holen und installieren:**

```bash
git clone https://github.com/netlusche/TuxPilot.git
cd TuxPilot
./install.sh
```

Fertig. **TuxPilot** erscheint jetzt im App-Menü (Super-Taste, „TuxPilot“ tippen).

<details>
<summary><b>Was macht <code>install.sh</code> genau?</b></summary>

Der Installer erkennt Distribution und Sprache, prüft die Python-Bindings und die libadwaita-Version, gibt Hinweise bei Nicht-Intel-Prozessoren und fehlenden TUXEDO-Treibern und legt Dateien nur in deinem Home-Verzeichnis an:

| Ziel | Inhalt |
|---|---|
| `~/.local/share/tuxpilot/` | Programm (`tuxpilot.py`), Symbole und Übersetzungen |
| `~/.local/bin/tuxpilot` | Start aus dem Terminal |
| `~/.local/share/applications/io.github.netlusche.TuxPilot.desktop` | Eintrag im App-Menü, auf Deutsch und Englisch |
| `~/.local/share/icons/hicolor/scalable/apps/` | App-Symbol |

Unterstützt dein Akku ein Ladelimit, **fragt** der Installer, ob er den [Ladelimit-Dienst](#ladelimit) einrichten soll. Das ist der einzige Teil außerhalb von `~/.local`, und ohne dein „ja“ und dein Passwort passiert nichts.
</details>

<details>
<summary><b>Ohne Installation ausprobieren</b></summary>

```bash
python3 tuxpilot.py
```
</details>

## Aktualisieren und Deinstallieren

```bash
# Aktualisieren
cd TuxPilot
git pull
./install.sh

# Deinstallieren (fragt, ob der Ladelimit-Dienst mitgehen soll)
./install.sh --uninstall
```

Deine Einstellungen (Sprache, Hitzewarnung, Schwelle) liegen in `~/.config/tuxpilot/config.json` und bleiben beim Deinstallieren erhalten.

## Bedienung

| Aktion | So geht’s |
|---|---|
| Seite wechseln | Reiter in der Kopfleiste (im schmalen Fenster unten) |
| Ladelimit setzen | Seite *Akku* → *Ladelimit* → *Übernehmen* |
| Tastaturfarbe ändern | Seite *Steuerung* → *Tastaturfarbe* → *Übernehmen* |
| Prozessor, EPP und Grafik ansehen | Seite *Thermik* → *Prozessor und Grafik* |
| WLAN ein- oder ausschalten | Seite *Netzwerk* → Schalter *WLAN* |
| Hitzewarnung einstellen | Seite *Thermik* → *Hitzewarnung* |
| Sprache wechseln | Hauptmenü → *Sprache* |
| Beenden | <kbd>Strg</kbd> + <kbd>Q</kbd> |
| Diagnose im Terminal | `tuxpilot --diagnose` |
| Version anzeigen | `tuxpilot --version` |

Die Werte werden alle 2 Sekunden aktualisiert.

## Sprache

TuxPilot spricht **Deutsch und Englisch** und folgt deiner Systemsprache. Zum manuellen Wechsel öffnest du das Hauptmenü → **Sprache** und wählst *Systemsprache*, *Deutsch* oder *English*, danach TuxPilot neu starten.

**Eine Sprache beisteuern?** Kopiere `po/de.po` z. B. nach `po/fr.po`, übersetze, starte `tools/update-translations.sh` (braucht die gettext-Werkzeuge) und öffne einen Pull Request.

## Berechtigungen und Datenschutz

TuxPilot liest nur lokale Systeminformationen und **sendet keine Daten**: keine Internetverbindung, keine Telemetrie.

| Funktion | Braucht | Mechanismus |
|---|---|---|
| Sensoren, Akku, Prozessor, Grafik, Prozesse anzeigen | nichts | Lesen von `/sys` und `/proc` |
| Bildschirmhelligkeit und Tastaturlicht ändern | nichts | `org.freedesktop.login1.Session.SetBrightness` (nur aktive Sitzung) |
| Energieprofil wechseln | nichts | D-Bus-Schnittstelle von `power-profiles-daemon` |
| Wach bleiben | nichts | GTK-Inhibit über die Desktop-Sitzung |
| Eigenen Prozess beenden | nichts | `SIGTERM`, nur eigene Prozesse |
| Laufwerksgesundheit, Netzwerkdetails | nichts | lesende D-Bus-Schnittstellen von `udisks2` und NetworkManager |
| WLAN-Schalter | nichts | NetworkManager-Eigenschaft `WirelessEnabled` |
| Vorschaubilder leeren | nichts | löscht `~/.cache/thumbnails` |
| Ungenutzte Flatpak-Laufzeiten entfernen | je nach Fall | `flatpak uninstall --unused`, Systeminstallationen fragen über polkit |
| **Ladelimit** | **Passwort** | ein `pkexec /bin/sh`-Aufruf, der `charge_control_*_threshold` / `charge_types` schreibt (und `/etc/tuxpilot/charge-limit.conf`, falls der Dienst eingerichtet ist) |
| **Tastaturfarbe** | **Passwort** | ein `pkexec /bin/sh`-Aufruf, der `multi_intensity` aller RGB-Tastatur-LEDs schreibt |
| **Ladelimit-Dienst** | **Passwort, einmalig** | `install.sh --charge-service`, siehe [Ladelimit](#ladelimit) |
| Paket-Cache, Journal | **Passwort** | `pkexec` mit `paccache`, `apt-get`, `dnf`, `journalctl` |

Die **Energie-Leistungs-Präferenz (EPP)** wird nur angezeigt, nie gesetzt: Sie gehört zum Energieprofil.

## Datenquellen

| Bereich | Datenquelle |
|---|---|
| Gerätename | `/sys/class/dmi/id/{sys_vendor,product_name,product_version,board_name}` |
| Prozessormodell | `/proc/cpuinfo` |
| Akku, Ladelimit | `/sys/class/power_supply/BAT*` (inkl. `charge_control_*_threshold`, `charge_types`) |
| Temperaturen, Lüfter | `/sys/class/hwmon/*` (`coretemp`, `acpitz`, `pch_*`, `nvme`, `iwlwifi`, `thinkpad`, `dell_smm` …), `/sys/class/thermal/thermal_zone*` für `x86_pkg_temp` |
| Frequenz, Treiber, EPP, Turbo | `/sys/devices/system/cpu/cpu*/cpufreq/*`, `/sys/devices/system/cpu/intel_pstate/*` |
| Intel-Grafik | `i915`: `/sys/class/drm/card*/gt_{act,cur,RPn,RP0}_freq_mhz`, `xe`: `/sys/class/drm/card*/device/tile0/gt0/freq0/{act,cur,rpn,rp0}_freq` |
| Tastaturbeleuchtung | `/sys/class/leds/*kbd_backlight*` (`brightness`, `multi_index`, `multi_intensity`) |
| TUXEDO-Treiber | `/sys/module/tuxedo_*`, `/sys/module/clevo_*`, `/dev/tuxedo_io` (nur geprüft, nie benutzt) |
| CPU-Last, Speicher, Prozesse | `/proc/stat`, `/proc/meminfo`, `/proc/<pid>/stat` |
| Speicher | `/proc/diskstats`, `/proc/mounts`, `udisks2` |
| Netzwerk | `/sys/class/net/*`, NetworkManager, Rückfall `ip -j` und `/proc/net/wireless` |
| Bildschirmhelligkeit | `/sys/class/backlight/*` |
| Distribution | `/etc/os-release` |

## Getestete Geräte

| Gerät | Wie | Ergebnis |
|---|---|---|
| **TUXEDO-Laptop, Board N150CU** (Intel Core i7-10510U, UHD-Grafik, Manjaro GNOME, Kernel 6.6) | Testprofil, gebaut aus dem echten `/sys`-Aufbau des Geräts | keine hwmon-Lüfter (stattdessen Grafik-Anzeige), kein Ladelimit, ohne `tuxedo-drivers` keine Tastaturbeleuchtung. **Lauf auf dem Gerät selbst steht noch aus** |
| Dasselbe Gerät mit `tuxedo-drivers` | hypothetisches Testprofil | RGB-Tastatur über `multi_intensity`, `/dev/tuxedo_io` erkannt, weiterhin keine hwmon-Lüfter |
| Lenovo ThinkPad X1 Carbon Gen 13 (Core Ultra 7 258V, `xe`-Grafik) | simuliertes Testprofil | Lüfter über `thinkpad`-hwmon, Start- und Stoppschwelle, `xe`-Frequenzen, Kernnummerierung bei Hybrid-CPU |
| Dell Latitude 7450 (Core Ultra 7 165U, `i915`) | simuliertes Testprofil | keine Lüfter, `charge_types` mit *Custom* plus Schwellen, weiße Tastaturbeleuchtung |

Alle Profile laufen unter Ubuntu 24.04 mit libadwaita 1.5 und GTK 4.14, mit simuliertem power-profiles-daemon, logind, NetworkManager und udisks2 (`tools/test.py --gui`). Berichte von echten Geräten sind sehr willkommen, am besten mit der Ausgabe von `tuxpilot --diagnose`.

## Fehlerbehebung

Der erste Schritt ist immer der Diagnosemodus. Er listet Gerät, Prozessor, cpufreq, Grafik, Akku-Attribute, alle hwmon-Chips mit ihren Treibern, Thermal Zones, Tastatur-LEDs und den Zustand der TUXEDO-Treiber:

```bash
tuxpilot --diagnose
```

<details>
<summary><b>Keine Lüfterdrehzahlen</b></summary>

TuxPilot liest Lüfter nur über die hwmon-Schnittstelle des Kernels (`fan*_input`). Viele Laptops melden ihre Lüfter dort gar nicht, sie arbeiten trotzdem ganz normal. Bei ThinkPads liefert sie `thinkpad_acpi`, bei vielen Dells `dell-smm-hwmon`. Auf TUXEDO-Geräten bieten die `tuxedo-drivers` Lüfterdrehzahlen womöglich nur über `/dev/tuxedo_io` (eine ioctl-Schnittstelle) an. Das nutzt TuxPilot bewusst nicht und sagt es auf der Seite *Thermik*.
</details>

<details>
<summary><b>Keine Tastaturbeleuchtung auf einem TUXEDO-Laptop</b></summary>

Die Tastaturbeleuchtung braucht die `tuxedo-drivers`. Unter Manjaro liegen sie in den offiziellen Repos:

```bash
sudo pacman -S --needed tuxedo-drivers-dkms linux66-headers   # Header passend zu deinem Kernel, z. B. linux612-headers
```

TUXEDO OS bringt sie vorinstalliert mit. Der Installer zeigt den passenden Hinweis.
</details>

<details>
<summary><b>Das Ladelimit fehlt</b></summary>

TuxPilot zeigt es nur, wenn `/sys/class/power_supply/BAT*/charge_control_end_threshold` oder `charge_types` existiert. Prüfen mit `tuxpilot --diagnose`. Ob dein Laptop diese Dateien hat, hängt von seinem Plattformtreiber und der Kernelversion ab. Ältere TUXEDO-Modelle haben womöglich keine von beiden.
</details>

<details>
<summary><b>Das Ladelimit ist ausgegraut</b></summary>

TLP oder das TUXEDO Control Center (`tccd`) verwalten die Schwellen. Ändere sie dort oder beende diesen Dienst, wenn TuxPilot übernehmen soll.
</details>

<details>
<summary><b>Das Ladelimit ist nach dem Neustart weg</b></summary>

Richte einmal den Dienst ein: `./install.sh --charge-service`. Der Hinweis auf der Akku-Seite verschwindet, sobald er eingerichtet ist.
</details>

<details>
<summary><b>Energieprofile werden nicht angezeigt</b></summary>

TuxPilot nennt den Grund direkt in der Zeile *Energieprofil*: TLP ist aktiv, tuned ist aktiv (`tuned-ppd` installieren), oder `power-profiles-daemon` fehlt (mit Installationsbefehl).
</details>

<details>
<summary><b>Die Helligkeit lässt sich nicht ändern</b></summary>

`systemd-logind` erlaubt das nur aus der **aktiven grafischen Sitzung**, nicht per SSH oder aus einem anderen Benutzerkonto.
</details>

## Entwicklung und Tests ohne Hardware

TuxPilot lässt sich komplett ohne die Zielhardware testen:

```bash
tools/run-profile.sh tuxedo-n150cu --diagnose         # Diagnose gegen ein Testprofil
tools/run-profile.sh thinkpad-x1-carbon-gen13 --gui   # Fenster mit simuliertem ThinkPad öffnen
tools/test.py                                         # Datenprüfungen, Ladelimit und Farbe schreiben, --diagnose (en/de)
tools/test.py --gui                                   # zusätzlich jede Seite jedes Profils unter Xvfb
tools/screenshots.sh                                  # README-Screenshots neu erzeugen
tools/check.py && pyflakes tuxpilot.py                # vor jedem Commit
```

- **Testprofile** (`tests/profiles/*.json`) beschreiben DMI, CPU, hwmon, Thermal Zones, Akku, LEDs, Grafik, Netzwerk und geladene Module. `tools/mkprofile.py` macht daraus ein nachgebautes Wurzelverzeichnis mit `sys/`, `proc/cpuinfo`, `dev/` und `etc/`, eingebunden über `TUXPILOT_SYSFS`.
- **Fake-Dienste** (`tools/fake_dbus.py`) stellen power-profiles-daemon, logind (`SetBrightness` schreibt ins nachgebaute `/sys`), NetworkManager und udisks2 auf einem privaten D-Bus bereit.
- Mit nachgebautem `/sys` werden Ladelimit und Tastaturfarbe **ohne** `pkexec` geschrieben, so ist der ganze Weg testbar.
- `tools/check.py` stellt sicher, dass `_` nie überschrieben wird und keine msgid einen python-format-Platzhalter enthält.

**Fixes aus MacPilot übernehmen:** `git fetch upstream && git cherry-pick <commit>`. Die Umbenennung steckt in einem eigenen Commit, damit git `macpilot.py` auf `tuxpilot.py` abbildet. Kleine Konflikte gibt es, wo Texte MacPilot nennen oder Symbole `macpilot-*` heißen.

## Projektstruktur

```
TuxPilot/
├── tuxpilot.py                       # die ganze App
├── install.sh                        # Installer / Deinstaller (~/.local, Ladelimit-Dienst nach Rückfrage)
├── io.github.netlusche.TuxPilot.svg  # App-Symbol
├── icons/hicolor/scalable/actions/
│   └── tuxpilot-*-symbolic.svg       # eigene symbolische Symbole
├── po/, locale/                      # Übersetzungen (gettext-Quellen und kompiliert)
├── tests/profiles/                   # Hardware-Testprofile (JSON)
├── tools/
│   ├── check.py                      # AST-Prüfung vor Commits
│   ├── mkprofile.py                  # Testprofil → nachgebautes Wurzelverzeichnis
│   ├── fake_dbus.py                  # Fake-Systemdienste
│   ├── run-profile.sh                # Diagnose, GUI oder Screenshot je Profil
│   ├── screenshots.sh                # README-Screenshots
│   ├── test.py                       # automatische Tests
│   └── update-translations.sh        # po/ und locale/ aktualisieren
├── docs/screenshots/                 # Bilder für die READMEs (en, de)
├── CHANGELOG.md
├── LICENSE
├── README.md
└── README.de.md
```

## Bekannte Einschränkungen

- **Lüfter sind nur Anzeige**, und nur, wenn der Kernel sie per hwmon liefert. Lüftersteuerung und `tuxedo_io` (ioctl) werden bewusst nicht genutzt.
- **EPP und Frequenzen sind nur Anzeige.** Geändert werden sie über das Energieprofil.
- **RGB-Tastaturen bekommen eine Farbe.** Farben pro Taste und Lichteffekte werden nicht unterstützt.
- Das Ladelimit nutzt nur die Standard-Attribute des Kernels. Herstellereigene Schnittstellen (z. B. die TUXEDO-Ladeprofile des Control Centers) werden nicht genutzt.
- **AMD-Prozessoren und AMD-Grafik** sind kein Ziel.
- **Hitzewarnungen** erscheinen nur, solange TuxPilot läuft.
- Version 1.0.0 ist nur mit Testprofilen getestet, siehe [Getestete Geräte](#getestete-geräte). Der dnf-Code ist noch nicht auf Fedora selbst getestet.

## Lizenz

[MIT](LICENSE). Mach damit, was du willst.

<p align="center"><sub>Gebaut mit GTK 4, libadwaita und einem Faible für Linux-Laptops. Ein Ableger von <a href="https://github.com/netlusche/MacPilot">MacPilot</a>.</sub></p>
