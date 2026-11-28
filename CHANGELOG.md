# Changelog

All notable changes to TuxPilot are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

TuxPilot is a spin-off of [MacPilot](https://github.com/netlusche/MacPilot). Its history up to MacPilot 1.2.0 is part of this repository, the changes before TuxPilot 1.0.0 are listed in [MacPilot’s changelog](https://github.com/netlusche/MacPilot/blob/main/CHANGELOG.md).

## [1.0.0] – 2026-11-28

First release of TuxPilot, the control center for Linux laptops with Intel processors, based on MacPilot 1.2.0.

### Added
- **Charge limit** on the battery page: *Stop charging at* (`charge_control_end_threshold`), *Start charging below* (`charge_control_start_threshold`) and *Charging mode* (`charge_types`), shown only if the kernel offers them. *Apply* writes all values with one `pkexec` call. Read-only if TLP or the TUXEDO Control Center manage the thresholds.
- **Charge limit service** (`./install.sh --charge-service`, after asking): a systemd unit and a small root-owned script restore the limit after boot and after resume. TuxPilot keeps `/etc/tuxpilot/charge-limit.conf` in sync on every change. `--remove-charge-service` and `--uninstall` remove it again.
- **Processor and graphics** on the thermals page (display only): current frequency and range, `intel_pstate` driver and status, governor, energy performance preference (EPP), Turbo Boost and the Intel graphics frequency for `i915` and `xe`.
- **Keyboard colour** for RGB keyboards via `multi_intensity`, one colour for all zones or keys, with one password prompt.
- Overview shows the **Intel graphics frequency** instead of the fan gauge if no fan sensors exist.
- Device name from DMI with sensible fallbacks (Lenovo `product_version`, board name when `product_name` only repeats the vendor, e.g. *TUXEDO N150CU*), processor model from `/proc/cpuinfo` in the overview.
- Sensor names for Intel laptops: platform controller (`pch_*`), NVMe, Wi-Fi, ACPI zone, ThinkPad and Dell embedded controller, memory modules, `x86_pkg_temp` thermal zone as a fallback for `coretemp`. CPU cores are numbered without gaps on hybrid CPUs.
- Hint on the thermals page when there are no fan sensors, with a separate explanation when the TUXEDO drivers only offer `/dev/tuxedo_io`.
- Hint for non-Intel processors in the overview, in `--diagnose` and in the installer. Installer hint for missing TUXEDO drivers (with the package command on Manjaro).
- `--diagnose` lists DMI fields, CPU vendor and threads, cpufreq driver, status, governor and EPP, graphics frequencies and their sysfs path, charge limit attributes and service, all hwmon chips with their drivers, thermal zones, keyboard LEDs with RGB channels and the TUXEDO driver state.
- **Testing without hardware**: test profiles for a TUXEDO N150CU (from the real device), the same with tuxedo-drivers, a ThinkPad X1 Carbon Gen 13 and a Dell Latitude 7450, fake system services on a private D-Bus, `tools/run-profile.sh`, `tools/test.py` (incl. every page under Xvfb), `tools/screenshots.sh` and `tools/check.py`.
- New app icon and palette icon.

### Changed
- Name, app ID `io.github.netlusche.TuxPilot`, gettext domain, config folder `~/.config/tuxpilot`, environment variable `TUXPILOT_SYSFS` and icon prefix `tuxpilot-*`.
- The battery page explains health without Apple’s cycle guideline. A cycle count of 0 is shown as *not reported by the battery*.
- Fan texts no longer mention the SMC, the embedded controller controls the fans.
- Overview card subtitles are limited to 18 characters, so five cards always fit in a row (long battery states like *Not charging (on power adapter)* pushed a card into the next row before).

### Removed
- Everything Apple-specific: MacBook model names, SMC sensor names, `applesmc` hints, Apple’s 1000-cycle guideline and the note for non-Apple devices.
