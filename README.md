<p align="center">
  <img src="io.github.netlusche.TuxPilot.svg" width="112" alt="TuxPilot icon">
</p>

<h1 align="center">TuxPilot</h1>

<p align="center">
  <b>The control center for Linux laptops with Intel processors.</b><br>
  Battery health and charge limit, temperatures, processor and graphics, fans, storage, network, brightness,<br>
  keyboard light, power profiles, processes and system maintenance, in a native GNOME app. No web app, no AUR, English and German.
</p>

<p align="center">
  <a href="README.de.md">🇩🇪 Deutsche Version</a>
</p>

<p align="center">
  <img alt="Version 1.0.0" src="https://img.shields.io/badge/Version-1.0.0-2ec27e">
  <img alt="License MIT" src="https://img.shields.io/badge/License-MIT-3584e4">
  <img alt="Intel laptops" src="https://img.shields.io/badge/Hardware-Intel%20laptops-555?logo=intel&logoColor=white">
  <img alt="Linux" src="https://img.shields.io/badge/Platform-Linux-555?logo=linux&logoColor=white">
  <img alt="GTK 4" src="https://img.shields.io/badge/GTK-4-4a86cf?logo=gtk&logoColor=white">
  <img alt="libadwaita 1.4+" src="https://img.shields.io/badge/libadwaita-1.4%2B-9141ac">
  <img alt="Languages English and German" src="https://img.shields.io/badge/Languages-EN%20%7C%20DE-6b7280">
</p>

<p align="center">
  <img src="docs/screenshots/en/overview-light.png" width="860" alt="TuxPilot overview">
</p>

---

## Contents

- [Why TuxPilot?](#why-tuxpilot)
- [Where it comes from](#where-it-comes-from)
- [Supported hardware](#supported-hardware)
- [Features](#features)
- [Charge limit](#charge-limit)
- [Screenshots](#screenshots)
- [Requirements](#requirements)
- [Installation](#installation)
- [Updating and uninstalling](#updating-and-uninstalling)
- [Usage](#usage)
- [Language](#language)
- [Permissions and privacy](#permissions-and-privacy)
- [Data sources](#data-sources)
- [Tested devices](#tested-devices)
- [Troubleshooting](#troubleshooting)
- [Development and testing without hardware](#development-and-testing-without-hardware)
- [Project structure](#project-structure)
- [Known limitations](#known-limitations)
- [License](#license)

## Why TuxPilot?

Linux runs great on Intel laptops, but much of what a laptop owner wants to know is scattered across `/sys`: battery wear, the charge limit, what the processor and the graphics are doing, which sensors exist at all. TuxPilot brings all of that into **one tidy interface** in GNOME style, plus the switches you actually need in daily use.

Three rules apply:

1. **Official packages only.** Python, GTK 4 and libadwaita from your distribution’s repositories, no AUR, no pip, no Flatpak.
2. **Root only via polkit.** Brightness, power profiles and Wi-Fi use the regular system services. Only the charge limit, the keyboard colour and clean-up actions ask for your password via `pkexec`.
3. **One file, no build.** The whole app is a single Python script, installed in your home directory.

## Where it comes from

TuxPilot is the sibling of **[MacPilot](https://github.com/netlusche/MacPilot)**, the control center for old Intel MacBooks. It was forked from MacPilot 1.2.0 and keeps its history. The Apple-specific parts (SMC sensors, MacBook model names, Apple’s cycle guideline) are gone, and in their place TuxPilot reads generic Intel laptop hardware and adds the charge limit.

Storage, network, processes, cleanup, power profiles, brightness and “Stay awake” stay as close to MacPilot as possible, so fixes can be taken over from MacPilot with `git cherry-pick` (MacPilot is the `upstream` remote of this repository).

## Supported hardware

TuxPilot is built for **laptops with Intel processors** running Linux. Everything comes from standard kernel interfaces, so it is not tied to one manufacturer.

| | Status |
|---|---|
| **Intel laptops** (Core, Core Ultra) from any manufacturer | ✅ supported, see [Tested devices](#tested-devices) |
| **TUXEDO laptops with Intel CPU** | ✅ first target device. Fan speeds only if the kernel offers them via hwmon, see [Troubleshooting](#troubleshooting) |
| Laptops with AMD processors or AMD graphics | ❌ not a target. TuxPilot starts and shows a hint, AMD-specific values are not shown |
| Apple MacBooks | ➡️ use [MacPilot](https://github.com/netlusche/MacPilot) |

What TuxPilot shows depends on what your laptop’s firmware and kernel drivers expose. Areas without data are hidden or explained, never filled with guesses.

## Features

### 📊 Overview
- Five ring gauges at a glance: **CPU temperature, fans, CPU load, memory, battery**
- **No readable fans?** Then the second gauge shows the **Intel graphics frequency** instead
- Colour scale from green through yellow and orange to red, depending on the state
- **History graphs** for temperature and load over the last 3 minutes
- **“What’s heating up?”**: the three processes with the highest CPU load
- Device name from DMI (e.g. *TUXEDO N150CU*, *Lenovo ThinkPad X1 Carbon Gen 13*), processor, distribution, kernel, uptime, free space and network throughput
- A hint if the processor is not from Intel

### 🔋 Battery
- **Battery health** as the ratio of today’s capacity to design capacity, with an assessment
- **Charge limit** (new), see [below](#charge-limit)
- Charge cycles (if the battery reports them), current **power draw in watts**, estimated **time remaining** or time until full, voltage
- Capacities in Wh: current, full and design, plus manufacturer, model and cell technology

### 🌡️ Thermals
- **Fans** with speed and range from any hwmon driver (e.g. `thinkpad`, `dell_smm`). If there are none, TuxPilot says why
- **Processor and graphics** (display only): current frequency and range, frequency driver (`intel_pstate`) and governor, **energy performance preference (EPP)**, Turbo Boost, and the **Intel graphics frequency** (`i915` or `xe`) if readable without root
- **All temperature sensors** with readable names: CPU package and cores (`coretemp`, numbered without gaps on hybrid CPUs), ACPI zone, platform controller (PCH), NVMe SSD, Wi-Fi, embedded controller. `x86_pkg_temp` is used if `coretemp` is missing
- **Heat warning** as a desktop notification, threshold adjustable (70 to 100 °C), at most every 5 minutes

### 💾 Storage
- **Drive activity** live as a two-line graph, **all file systems** with free space and usage
- **Drive health (SMART)** via udisks2, without root: status, temperature, power-on hours, bad sectors, firmware and serial number

### 🌐 Network
- **Throughput** live, data received and sent since system start
- **Wi-Fi details** (SSID, signal, band, link speed, driver), IPv4 and IPv6, gateway, DNS, MAC address
- **Wi-Fi switch** via NetworkManager, fallback to `ip` and `/proc/net/wireless` without it

### 🎚️ Controls
- **Screen brightness** and **keyboard light** with sliders, via `systemd-logind`, without root
- **Keyboard colour** (new) for RGB keyboards (`multi_intensity`), one colour for all zones or keys, applied with one password prompt
- Switch the **power profile** (*Power Saver*, *Balanced*, *Performance*) via `power-profiles-daemon`, with an explanation if profiles aren’t available
- **“Stay awake”**: prevents screen lock and suspend while the switch is on

### 📋 Processes and 🧹 Cleanup
Unchanged from MacPilot: top 15 processes by CPU or memory, end your own processes; package cache, orphaned packages (only shown), unused Flatpak runtimes, journal and thumbnails for pacman, apt and dnf.

### ✨ And also
- **English and German**, following your system language, switchable in the main menu
- Light and dark mode, **responsive layout**, diagnostic mode `--diagnose` with all hardware data

## Charge limit

Many laptops can stop charging at a set level, e.g. 80 %, which is easier on the battery when the laptop is plugged in most of the time. TuxPilot shows the charge limit on the battery page **only if your kernel offers it** through the standard attributes:

| Attribute | What TuxPilot shows |
|---|---|
| `charge_control_end_threshold` | *Stop charging at* (in percent) |
| `charge_control_start_threshold` | *Start charging below* (if available) |
| `charge_types` | *Charging mode*, e.g. Standard, Long life, Custom thresholds (newer kernels) |

**Apply** writes all values with a single `pkexec` call. If TLP or the TUXEDO Control Center manage the thresholds, TuxPilot shows them read-only so the two don’t fight.

**Keeping the limit after a restart.** Many laptops forget the limit when they boot. TuxPilot can set up a small systemd service for that, but only if you agree, because it is the only part outside your home directory:

```bash
./install.sh --charge-service          # set up (asks for your password via pkexec)
./install.sh --remove-charge-service   # remove again
```

| File | Purpose |
|---|---|
| `/etc/systemd/system/tuxpilot-charge-limit.service` | runs once at boot and after resume from suspend or hibernation |
| `/usr/local/libexec/tuxpilot-charge-limit` | small root-owned shell script that writes the saved values to `/sys/class/power_supply/BAT*/` |
| `/etc/tuxpilot/charge-limit.conf` | the saved values, e.g. `BAT0 charge_control_end_threshold 80` |

With the service installed, every *Apply* in TuxPilot also updates `charge-limit.conf` in the same `pkexec` call. The script waits up to 10 seconds for the battery driver, accepts only the three attributes above and plain values, and runs the values twice so the order of start and stop threshold never blocks one. A udev rule was not used on purpose: some drivers (e.g. `thinkpad_acpi`) may add the threshold files only after the battery device appears, so a rule could fire too early. The service runs a script owned by root, never the copy of TuxPilot in your home directory.

## Screenshots

| Battery with charge limit | Charging mode (`charge_types`) |
|:---:|:---:|
| <img src="docs/screenshots/en/battery-light.png" alt="Battery" width="420"> | <img src="docs/screenshots/en/battery-dark.png" alt="Battery dark" width="420"> |
| **Thermals without readable fans** | **Thermals with fan** |
| <img src="docs/screenshots/en/thermals-dark.png" alt="Thermals" width="420"> | <img src="docs/screenshots/en/thermals-light.png" alt="Thermals light" width="420"> |
| **Controls with RGB keyboard** | **Network** |
| <img src="docs/screenshots/en/controls-dark.png" alt="Controls" width="420"> | <img src="docs/screenshots/en/network-light.png" alt="Network" width="420"> |
| **Overview with fan** | |
| <img src="docs/screenshots/en/overview-dark.png" alt="Overview dark" width="420"> | |

<sub>Screenshots from test runs with the profiles in <code>tests/profiles</code> (TUXEDO N150CU, ThinkPad X1 Carbon Gen 13, Dell Latitude 7450). CPU load, memory and processes come from the test machine.</sub>

## Requirements

| | |
|---|---|
| **Hardware** | A laptop with an Intel processor, see [Supported hardware](#supported-hardware) |
| **System** | A current Linux distribution with systemd and libadwaita 1.4 or newer, for example Arch/Manjaro, Debian 13, Ubuntu 24.04, Linux Mint 22, TUXEDO OS or Fedora 40 and newer. Built for GNOME, should also work on other desktops such as KDE Plasma (not tested yet) |
| **Packages** | Python GObject bindings with Cairo, GTK 4, libadwaita |
| **Optional** | `power-profiles-daemon` for power profiles (`tuned-ppd` on Fedora), `pacman-contrib` for the package cache on Arch/Manjaro, Flatpak, `udisks2` and NetworkManager (both preinstalled on GNOME desktops). On TUXEDO devices `tuxedo-drivers` for the keyboard light |
| **Kernel** | `coretemp` for the CPU temperatures (loaded automatically on Intel), your laptop’s platform driver for fans, charge limit and keyboard light (e.g. `thinkpad_acpi`, `dell-laptop`) |

## Installation

**1. Install the dependencies** for your distribution:

```bash
# Arch Linux / Manjaro / EndeavourOS
sudo pacman -S --needed git python python-gobject python-cairo gtk4 libadwaita pacman-contrib

# Debian 13+ / Ubuntu 24.04+ / Linux Mint 22+ / TUXEDO OS
sudo apt install git python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1

# Fedora 40+
sudo dnf install git python3-gobject python3-cairo gtk4 libadwaita
```

Not sure? Just run `./install.sh` in step 2: it detects your distribution and prints the matching command if anything is missing.

**2. Get the repository and install:**

```bash
git clone https://github.com/netlusche/TuxPilot.git
cd TuxPilot
./install.sh
```

That’s it. **TuxPilot** now appears in your app menu (press Super, type “TuxPilot”).

<details>
<summary><b>What exactly does <code>install.sh</code> do?</b></summary>

The installer detects your distribution and language, checks the Python bindings and the libadwaita version, gives hints for non-Intel processors and missing TUXEDO drivers, and creates files only in your home directory:

| Target | Contents |
|---|---|
| `~/.local/share/tuxpilot/` | Program (`tuxpilot.py`), icons and translations |
| `~/.local/bin/tuxpilot` | Start from a terminal |
| `~/.local/share/applications/io.github.netlusche.TuxPilot.desktop` | App menu entry, in English and German |
| `~/.local/share/icons/hicolor/scalable/apps/` | App icon |

If your battery supports a charge limit, the installer **asks** whether it should set up the [charge limit service](#charge-limit). That is the only part outside `~/.local`, and nothing happens without your “yes” and your password.
</details>

<details>
<summary><b>Try without installing</b></summary>

```bash
python3 tuxpilot.py
```
</details>

## Updating and uninstalling

```bash
# Update
cd TuxPilot
git pull
./install.sh

# Uninstall (asks whether the charge limit service should go too)
./install.sh --uninstall
```

Your settings (language, heat warning, threshold) are stored in `~/.config/tuxpilot/config.json` and are kept when uninstalling.

## Usage

| Action | How |
|---|---|
| Switch pages | Tabs in the header bar (at the bottom in a narrower window) |
| Set the charge limit | *Battery* page → *Charge limit* → *Apply* |
| Change the keyboard colour | *Controls* page → *Keyboard colour* → *Apply* |
| Check processor, EPP and graphics | *Thermals* page → *Processor and graphics* |
| Turn Wi-Fi on or off | *Network* page → *Wi-Fi* switch |
| Set up the heat warning | *Thermals* page → *Heat warning* |
| Change language | Main menu → *Language* |
| Quit | <kbd>Ctrl</kbd> + <kbd>Q</kbd> |
| Diagnostics in the terminal | `tuxpilot --diagnose` |
| Show version | `tuxpilot --version` |

Values are updated every 2 seconds.

## Language

TuxPilot speaks **English and German** and follows your system language. To choose manually, open the main menu → **Language** and pick *System Default*, *Deutsch* or *English*, then restart TuxPilot.

**Want to add a language?** Copy `po/de.po` to e.g. `po/fr.po`, translate it, run `tools/update-translations.sh` (needs the gettext tools) and open a pull request.

## Permissions and privacy

TuxPilot only reads local system information and **sends no data**: no internet connection, no telemetry.

| Function | Needs | Mechanism |
|---|---|---|
| Show sensors, battery, processor, graphics, processes | nothing | reading `/sys` and `/proc` |
| Change screen brightness and keyboard light | nothing | `org.freedesktop.login1.Session.SetBrightness` (active session only) |
| Switch power profile | nothing | D-Bus interface of `power-profiles-daemon` |
| Stay awake | nothing | GTK inhibit through the desktop session |
| End your own process | nothing | `SIGTERM`, own processes only |
| Drive health, network details | nothing | read-only D-Bus interfaces of `udisks2` and NetworkManager |
| Wi-Fi switch | nothing | NetworkManager property `WirelessEnabled` |
| Empty thumbnails | nothing | deletes `~/.cache/thumbnails` |
| Remove unused Flatpak runtimes | depends | `flatpak uninstall --unused`, system installations ask via polkit |
| **Charge limit** | **password** | one `pkexec /bin/sh` call that writes `charge_control_*_threshold` / `charge_types` (and `/etc/tuxpilot/charge-limit.conf` if the service is installed) |
| **Keyboard colour** | **password** | one `pkexec /bin/sh` call that writes `multi_intensity` of all RGB keyboard LEDs |
| **Charge limit service** | **password, once** | `install.sh --charge-service`, see [Charge limit](#charge-limit) |
| Package cache, journal | **password** | `pkexec` with `paccache`, `apt-get`, `dnf`, `journalctl` |

The **energy performance preference (EPP)** is only shown, never set: it belongs to the power profile.

## Data sources

| Area | Data source |
|---|---|
| Device name | `/sys/class/dmi/id/{sys_vendor,product_name,product_version,board_name}` |
| Processor model | `/proc/cpuinfo` |
| Battery, charge limit | `/sys/class/power_supply/BAT*` (incl. `charge_control_*_threshold`, `charge_types`) |
| Temperatures, fans | `/sys/class/hwmon/*` (`coretemp`, `acpitz`, `pch_*`, `nvme`, `iwlwifi`, `thinkpad`, `dell_smm` …), `/sys/class/thermal/thermal_zone*` for `x86_pkg_temp` |
| Frequency, driver, EPP, turbo | `/sys/devices/system/cpu/cpu*/cpufreq/*`, `/sys/devices/system/cpu/intel_pstate/*` |
| Intel graphics | `i915`: `/sys/class/drm/card*/gt_{act,cur,RPn,RP0}_freq_mhz`, `xe`: `/sys/class/drm/card*/device/tile0/gt0/freq0/{act,cur,rpn,rp0}_freq` |
| Keyboard light | `/sys/class/leds/*kbd_backlight*` (`brightness`, `multi_index`, `multi_intensity`) |
| TUXEDO drivers | `/sys/module/tuxedo_*`, `/sys/module/clevo_*`, `/dev/tuxedo_io` (only checked, never used) |
| CPU load, memory, processes | `/proc/stat`, `/proc/meminfo`, `/proc/<pid>/stat` |
| Storage | `/proc/diskstats`, `/proc/mounts`, `udisks2` |
| Network | `/sys/class/net/*`, NetworkManager, fallback `ip -j` and `/proc/net/wireless` |
| Screen brightness | `/sys/class/backlight/*` |
| Distribution | `/etc/os-release` |

## Tested devices

| Device | How | Result |
|---|---|---|
| **TUXEDO laptop, board N150CU** (Intel Core i7-10510U, UHD graphics, Manjaro GNOME, kernel 6.6) | test profile built from the device’s real `/sys` layout | no hwmon fans (graphics gauge instead), no charge limit, no keyboard light without `tuxedo-drivers`. **Run on the device itself is still pending** |
| Same device with `tuxedo-drivers` | hypothetical test profile | RGB keyboard via `multi_intensity`, `/dev/tuxedo_io` detected, still no hwmon fans |
| Lenovo ThinkPad X1 Carbon Gen 13 (Core Ultra 7 258V, `xe` graphics) | simulated test profile | fan via `thinkpad` hwmon, start and stop threshold, `xe` frequencies, hybrid core numbering |
| Dell Latitude 7450 (Core Ultra 7 165U, `i915`) | simulated test profile | no fans, `charge_types` with *Custom* plus thresholds, white keyboard light |

All profiles run under Ubuntu 24.04 with libadwaita 1.5 and GTK 4.14, with simulated power-profiles-daemon, logind, NetworkManager and udisks2 (`tools/test.py --gui`). Reports from real devices are very welcome, ideally with the output of `tuxpilot --diagnose`.

## Troubleshooting

The first step is always the diagnostic mode. It lists device, processor, cpufreq, graphics, battery attributes, all hwmon chips with their drivers, thermal zones, keyboard LEDs and the TUXEDO driver state:

```bash
tuxpilot --diagnose
```

<details>
<summary><b>No fan speeds</b></summary>

TuxPilot reads fans only from the kernel’s hwmon interface (`fan*_input`). Many laptops don’t expose their fans there at all, they keep working normally. On ThinkPads `thinkpad_acpi` provides them, on many Dells `dell-smm-hwmon`. On TUXEDO devices the `tuxedo-drivers` may offer fan speeds only through `/dev/tuxedo_io` (an ioctl interface). TuxPilot deliberately doesn’t use that and says so on the *Thermals* page.
</details>

<details>
<summary><b>No keyboard light on a TUXEDO laptop</b></summary>

The keyboard light needs the `tuxedo-drivers`. On Manjaro they are in the official repositories:

```bash
sudo pacman -S --needed tuxedo-drivers-dkms linux66-headers   # use the headers for your kernel, e.g. linux612-headers
```

TUXEDO OS ships them preinstalled. The installer prints the matching hint.
</details>

<details>
<summary><b>The charge limit is missing</b></summary>

TuxPilot shows it only if `/sys/class/power_supply/BAT*/charge_control_end_threshold` or `charge_types` exists. Check with `tuxpilot --diagnose`. Whether your laptop has these files depends on its platform driver and kernel version. Older TUXEDO models may have neither.
</details>

<details>
<summary><b>The charge limit is greyed out</b></summary>

TLP or the TUXEDO Control Center (`tccd`) manage the thresholds. Change them there, or stop that service if TuxPilot should take over.
</details>

<details>
<summary><b>The charge limit is lost after a restart</b></summary>

Set up the service once with `./install.sh --charge-service`. The hint on the battery page disappears when it is installed.
</details>

<details>
<summary><b>Power profiles are not shown</b></summary>

TuxPilot shows the reason in the *Power profile* row: TLP is active, tuned is active (install `tuned-ppd`), or `power-profiles-daemon` is missing (with the install command).
</details>

<details>
<summary><b>Brightness can’t be changed</b></summary>

`systemd-logind` only allows this from the **active graphical session**, not from SSH or another user account.
</details>

## Development and testing without hardware

TuxPilot can be tested completely without the target hardware:

```bash
tools/run-profile.sh tuxedo-n150cu --diagnose         # diagnostics against a test profile
tools/run-profile.sh thinkpad-x1-carbon-gen13 --gui   # open the window with a simulated ThinkPad
tools/test.py                                         # data checks, charge limit and colour writes, --diagnose (en/de)
tools/test.py --gui                                   # additionally every page of every profile under Xvfb
tools/screenshots.sh                                  # regenerate the README screenshots
tools/check.py && pyflakes tuxpilot.py                # before every commit
```

- **Test profiles** (`tests/profiles/*.json`) describe DMI, CPU, hwmon, thermal zones, battery, LEDs, graphics, network and loaded modules. `tools/mkprofile.py` turns one into a fake root with `sys/`, `proc/cpuinfo`, `dev/` and `etc/`, used through `TUXPILOT_SYSFS`.
- **Fake services** (`tools/fake_dbus.py`) provide power-profiles-daemon, logind (`SetBrightness` writes into the fake `/sys`), NetworkManager and udisks2 on a private D-Bus.
- With a fake `/sys`, the charge limit and the keyboard colour are written **without** `pkexec`, so the whole path is testable.
- `tools/check.py` makes sure `_` is never overwritten and no msgid contains a python-format placeholder.

**Taking fixes from MacPilot:** `git fetch upstream && git cherry-pick <commit>`. The rename was done in its own commit, so git maps `macpilot.py` to `tuxpilot.py`. Expect small conflicts where texts mention MacPilot or icons are named `macpilot-*`.

## Project structure

```
TuxPilot/
├── tuxpilot.py                       # the whole app
├── install.sh                        # installer / uninstaller (~/.local, charge limit service after asking)
├── io.github.netlusche.TuxPilot.svg  # app icon
├── icons/hicolor/scalable/actions/
│   └── tuxpilot-*-symbolic.svg       # custom symbolic icons
├── po/, locale/                      # translations (gettext sources and compiled)
├── tests/profiles/                   # hardware test profiles (JSON)
├── tools/
│   ├── check.py                      # AST check before commits
│   ├── mkprofile.py                  # test profile → fake root
│   ├── fake_dbus.py                  # fake system services
│   ├── run-profile.sh                # diagnose, GUI or screenshot per profile
│   ├── screenshots.sh                # README screenshots
│   ├── test.py                       # automated tests
│   └── update-translations.sh        # refresh po/ and locale/
├── docs/screenshots/                 # images for the READMEs (en, de)
├── CHANGELOG.md
├── LICENSE
├── README.md
└── README.de.md
```

## Known limitations

- **Fans are display only**, and only if the kernel offers them via hwmon. Fan control and `tuxedo_io` (ioctl) are deliberately not used.
- **EPP and frequencies are display only.** Use the power profile to change them.
- **RGB keyboards get one colour.** Per-key colours and lighting effects are not supported.
- The charge limit uses only the standard kernel attributes. Vendor-specific interfaces (e.g. TUXEDO charging profiles of the Control Center) are not used.
- **AMD processors and AMD graphics** are not a target.
- **Heat warnings** only appear while TuxPilot is running.
- Version 1.0.0 is tested with test profiles only, see [Tested devices](#tested-devices). The dnf code has not been tested on Fedora itself.

## License

[MIT](LICENSE). Do whatever you like with it.

<p align="center"><sub>Built with GTK 4, libadwaita and a soft spot for Linux laptops. A spin-off of <a href="https://github.com/netlusche/MacPilot">MacPilot</a>.</sub></p>
