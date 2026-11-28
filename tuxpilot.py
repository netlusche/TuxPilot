#!/usr/bin/env python3
# TuxPilot – control center for Linux laptops with Intel processors
# Spin-off of MacPilot (https://github.com/netlusche/MacPilot)
#
# Native GTK4/libadwaita app, only packages from the official distribution repos.
# Dependencies per distribution: see README.md or run ./install.sh
#
# Usage:  tuxpilot              start the app
#         tuxpilot --diagnose   print detected sensors and devices in the terminal

import gettext
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import deque

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

import cairo  # noqa: E402

APP_ID = "io.github.netlusche.TuxPilot"
APP_NAME = "TuxPilot"
VERSION = "1.0.0"

SYS = os.environ.get("TUXPILOT_SYSFS", "/sys")
# Mit einem nachgebauten /sys (Testprofil) liegen proc/, dev/ und etc/ daneben, sonst die echten Pfade.
FAKE_ROOT = os.path.dirname(os.path.abspath(SYS)) if os.path.abspath(SYS) != "/sys" else None
PROC_CPUINFO = os.path.join(FAKE_ROOT, "proc/cpuinfo") if FAKE_ROOT else "/proc/cpuinfo"
DEV = os.path.join(FAKE_ROOT, "dev") if FAKE_ROOT else "/dev"
ETC = os.path.join(FAKE_ROOT, "etc") if FAKE_ROOT else "/etc"
CHARGE_CONF = os.path.join(ETC, "tuxpilot/charge-limit.conf")
CHARGE_UNIT = os.path.join(ETC, "systemd/system/tuxpilot-charge-limit.service")
TICK_SECONDS = 2
HISTORY_LEN = 90  # 90 × 2 s = 3 Minuten Verlauf
HERE = os.path.dirname(os.path.realpath(__file__))
CONFIG_PATH = os.path.join(GLib.get_user_config_dir(), "tuxpilot", "config.json")


# --------------------------------------------------------------------------- Sprache (gettext)

_TRANSLATION = gettext.NullTranslations()
LANG = "en"
LOCALE_DIRS = [os.path.join(HERE, "locale"), os.path.join(GLib.get_user_data_dir(), "tuxpilot", "locale")]
SUPPORTED_LANGS = ("en", "de")


def _(text):
    return _TRANSLATION.gettext(text)


def ngettext(singular, plural, n):
    return _TRANSLATION.ngettext(singular, plural, n)


def N_(text):
    """Markiert Text zum Übersetzen, ohne ihn sofort zu übersetzen."""
    return text


def system_language():
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(var, "")
        if value and value not in ("C", "POSIX"):
            return "de" if value.split(":")[0].lower().startswith("de") else "en"
    return "en"


def translation_for(lang):
    for d in LOCALE_DIRS:
        if os.path.isfile(os.path.join(d, lang, "LC_MESSAGES", "tuxpilot.mo")):
            return gettext.translation("tuxpilot", localedir=d, languages=[lang])
    return gettext.NullTranslations()


def setup_language(preference):
    """preference: 'system', 'de' oder 'en'."""
    global _TRANSLATION, LANG
    LANG = preference if preference in SUPPORTED_LANGS else system_language()
    _TRANSLATION = translation_for(LANG) if LANG != "en" else gettext.NullTranslations()


def rpm_unit():
    return _("RPM")

STATUS_NAMES = {
    "Charging": N_("Charging"),
    "Discharging": N_("Discharging"),
    "Full": N_("Fully charged"),
    "Not charging": N_("Not charging (on power adapter)"),
    "Unknown": N_("Unknown"),
}

PROFILE_NAMES = {"power-saver": N_("Power Saver"), "balanced": N_("Balanced"), "performance": N_("Performance")}


# --------------------------------------------------------------------------- Helfer

def read(path, default=None):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return default


def read_int(path, default=None):
    try:
        return int(read(path))
    except (TypeError, ValueError):
        return default


def num(x, digits=1):
    """Zahl im Format der Oberflächensprache (1.234,5 bzw. 1,234.5)."""
    text = f"{x:,.{digits}f}"
    if LANG == "de":
        text = text.replace(",", "\u202f").replace(".", ",").replace("\u202f", ".")
    return text


def human_bytes(n):
    for unit, size in (("TB", 1 << 40), ("GB", 1 << 30), ("MB", 1 << 20), ("KB", 1 << 10)):
        if n >= size:
            return f"{num(n / size, 1)} {unit}"
    return f"{int(n)} B"


def human_duration(seconds):
    seconds = int(seconds)
    d, rest = divmod(seconds, 86400)
    h, rest = divmod(rest, 3600)
    m = rest // 60
    if d:
        return ngettext("{d} day, {h} h", "{d} days, {h} h", d).format(d=d, h=h)
    if h:
        return _("{h} h {m} min").format(h=h, m=f"{m:02d}")
    return _("{m} min").format(m=m)


def dir_size(path):
    total = 0
    for root, _dirs, files in os.walk(path, onerror=lambda e: None):
        for name in files:
            try:
                total += os.lstat(os.path.join(root, name)).st_size
            except OSError:
                pass
    return total


def run_in_thread(func, callback):
    """func() im Hintergrund, callback(result) im GTK-Hauptthread."""
    def worker():
        try:
            result = func()
        except Exception as exc:  # noqa: BLE001
            result = exc
        GLib.idle_add(callback, result)
    threading.Thread(target=worker, daemon=True).start()


def load_config():
    defaults = {"heat_warning": True, "heat_threshold": 90, "language": "system"}
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            defaults.update(json.load(f))
    except (OSError, ValueError):
        pass
    return defaults


def save_config(cfg):
    try:
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except OSError:
        pass


# --------------------------------------------------------------------------- Sensoren

class Battery:
    def __init__(self):
        self.path = None
        self.ac_paths = []
        base = os.path.join(SYS, "class/power_supply")
        try:
            entries = sorted(os.listdir(base))
        except OSError:
            entries = []
        for name in entries:
            p = os.path.join(base, name)
            kind = read(os.path.join(p, "type"))
            if kind == "Battery" and read(os.path.join(p, "scope")) != "Device" and not self.path:
                self.path = p
            elif kind == "Mains":
                self.ac_paths.append(p)

    def _val(self, name):
        return read_int(os.path.join(self.path, name))

    def snapshot(self):
        s = {"present": bool(self.path)}
        s["ac_online"] = any(read_int(os.path.join(p, "online"), 0) == 1 for p in self.ac_paths)
        if not self.path:
            return s
        s["status_raw"] = read(os.path.join(self.path, "status"), "Unknown")
        raw = s["status_raw"]
        s["status"] = _(STATUS_NAMES[raw]) if raw in STATUS_NAMES else raw
        s["capacity"] = self._val("capacity")
        s["cycles"] = self._val("cycle_count") or None  # viele Akkus melden 0 statt eines echten Werts
        s["manufacturer"] = read(os.path.join(self.path, "manufacturer"), "")
        s["model"] = read(os.path.join(self.path, "model_name"), "")
        s["technology"] = read(os.path.join(self.path, "technology"), "")
        volt = self._val("voltage_now")
        vmin = self._val("voltage_min_design") or volt
        s["voltage"] = volt / 1e6 if volt else None

        if self._val("energy_full") is not None:  # µWh
            now, full, design = (self._val(k) for k in ("energy_now", "energy_full", "energy_full_design"))
            to_wh = lambda v: v / 1e6 if v is not None else None  # noqa: E731
        else:  # µAh
            now, full, design = (self._val(k) for k in ("charge_now", "charge_full", "charge_full_design"))
            to_wh = lambda v: v * vmin / 1e12 if (v is not None and vmin) else None  # noqa: E731
        s["now_wh"], s["full_wh"], s["design_wh"] = to_wh(now), to_wh(full), to_wh(design)
        s["health"] = (full / design * 100) if (full and design) else None
        if s["capacity"] is None and now and full:
            s["capacity"] = round(now / full * 100)

        power = self._val("power_now")
        if power is not None:
            s["power_w"] = abs(power) / 1e6
        else:
            cur = self._val("current_now")
            s["power_w"] = abs(cur) * volt / 1e12 if (cur is not None and volt) else None

        s["time_left"] = None
        pw = s["power_w"]
        if pw and pw > 0.3 and s["now_wh"] is not None:
            if s["status_raw"] == "Discharging":
                s["time_left"] = s["now_wh"] / pw * 3600
            elif s["status_raw"] == "Charging" and s["full_wh"]:
                s["time_left"] = max(0.0, s["full_wh"] - s["now_wh"]) / pw * 3600
        return s


class Hwmon:
    # Namen bekannter hwmon-Chips auf Intel-Laptops
    CHIP_NAMES = {
        "nvme": N_("NVMe SSD"), "acpitz": N_("ACPI zone"), "x86_pkg_temp": N_("CPU package (thermal zone)"),
        "i915": N_("Intel graphics"), "xe": N_("Intel graphics"), "thinkpad": N_("ThinkPad embedded controller"),
        "dell_smm": N_("Dell embedded controller"), "uniwill": N_("Embedded controller"),
        "spd5118": N_("Memory module"), "jc42": N_("Memory module"), "iwlwifi": N_("Wi-Fi"),
        "BAT0": N_("Battery"), "BAT1": N_("Battery 2"),
    }

    @staticmethod
    def _driver(root):
        link = os.path.join(root, "device/driver")
        return os.path.basename(os.path.realpath(link)) if os.path.exists(link) else ""

    @classmethod
    def scan(cls):
        temps, fans = [], []
        base = os.path.join(SYS, "class/hwmon")
        try:
            entries = sorted(os.listdir(base), key=lambda n: int(re.sub(r"\D", "", n) or 0))
        except OSError:
            entries = []
        for h in entries:
            root = os.path.join(base, h)
            chip = read(os.path.join(root, "name"), h)
            dirs = [root] + ([os.path.join(root, "device")] if os.path.isdir(os.path.join(root, "device")) else [])
            seen = set()
            for d in dirs:
                try:
                    files = os.listdir(d)
                except OSError:
                    continue
                for f in sorted(files):
                    m = re.fullmatch(r"(temp|fan)(\d+)_input", f)
                    if not m or f in seen:
                        continue
                    seen.add(f)
                    kind, idx = m.groups()
                    raw = read_int(os.path.join(d, f))
                    if raw is None:
                        continue
                    label = read(os.path.join(d, f"{kind}{idx}_label"), "") or ""
                    key = f"{h}/{kind}{idx}"
                    if kind == "temp":
                        c = raw / 1000
                        if c <= 1 or c > 127:  # nicht bestückte oder ungültige Sensoren
                            continue
                        temps.append({"key": key, "chip": chip, "label": label.strip(), "c": c, "idx": int(idx)})
                    else:
                        fans.append({
                            "key": key, "chip": chip, "label": label.strip(), "rpm": raw,
                            "min": read_int(os.path.join(d, f"fan{idx}_min")),
                            "max": read_int(os.path.join(d, f"fan{idx}_max")),
                        })
        if not any(t["chip"] == "coretemp" for t in temps):
            temps += cls.thermal_zones(("x86_pkg_temp",))
        # Kern-IDs haben bei Hybrid-CPUs Lücken (Core 0, 8, 16 …), deshalb fortlaufend nummerieren
        cores = [t for t in temps if t["chip"] == "coretemp" and re.match(r"Core \d+", t["label"])]
        for n, t in enumerate(sorted(cores, key=lambda t: (t["key"].split("/")[0], int(t["label"].split()[1]))), 1):
            t["core"] = n
        # Mehrere Sensoren ohne Label am selben Chip (z. B. thinkpad) durchnummerieren
        for t in temps:
            t["multi"] = not t["label"] and sum(1 for o in temps if o["chip"] == t["chip"] and not o["label"]
                                                and o["key"].split("/")[0] == t["key"].split("/")[0]) > 1
        return temps, fans

    @staticmethod
    def thermal_zones(types=None):
        """Thermal Zones aus /sys/class/thermal (z. B. x86_pkg_temp, das kein hwmon anlegt)."""
        out = []
        base = os.path.join(SYS, "class/thermal")
        try:
            names = sorted(n for n in os.listdir(base) if n.startswith("thermal_zone"))
        except OSError:
            return out
        for n in names:
            kind = read(os.path.join(base, n, "type"), "") or ""
            raw = read_int(os.path.join(base, n, "temp"))
            if raw is None or (types and kind not in types):
                continue
            c = raw / 1000
            if 1 < c <= 127:
                out.append({"key": f"thermal/{n}", "chip": kind, "label": "", "c": c})
        return out

    @classmethod
    def hwmon_chips(cls):
        """[(hwmonN, Chipname, Treiber)] für --diagnose."""
        base = os.path.join(SYS, "class/hwmon")
        try:
            entries = sorted(os.listdir(base), key=lambda n: int(re.sub(r"\D", "", n) or 0))
        except OSError:
            return []
        return [(h, read(os.path.join(base, h, "name"), h), cls._driver(os.path.join(base, h))) for h in entries]

    @classmethod
    def pretty_temp(cls, t):
        chip, label = t["chip"], t["label"]
        if chip == "coretemp":
            if label.startswith("Package"):
                return _("CPU package"), "coretemp"
            if t.get("core"):
                return _("CPU core {n}").format(n=t["core"]), "coretemp"
            return label or "CPU", "coretemp"
        base = re.sub(r"_\d+$", "", chip)  # iwlwifi_1 → iwlwifi
        if chip.startswith("pch_"):
            name = _("Platform controller (PCH)")
        elif chip in cls.CHIP_NAMES or base in cls.CHIP_NAMES:
            name = _(cls.CHIP_NAMES.get(chip) or cls.CHIP_NAMES[base])
        else:
            name = chip
        if not label and t.get("multi"):
            name += f" {t['idx']}"
        return (f"{name}{' · ' + label if label else ''}"), chip

    @staticmethod
    def pretty_fan(f, index, count):
        label = f["label"].lower()
        if "left" in label:
            return _("Left fan")
        if "right" in label:
            return _("Right fan")
        if "gpu" in label:
            return _("Graphics fan")
        if "cpu" in label or "processor" in label:
            return _("Processor fan")
        return _("Fan") if count == 1 else _("Fan {n}").format(n=index + 1)

    @staticmethod
    def cpu_temp(temps):
        core = [t for t in temps if t["chip"] == "coretemp"]
        for t in core:
            if t["label"].startswith("Package"):
                return t["c"]
        if core:
            return max(t["c"] for t in core)
        for chip in ("x86_pkg_temp", "thinkpad", "acpitz"):
            vals = [t["c"] for t in temps if t["chip"] == chip]
            if vals:
                return max(vals)
        return max((t["c"] for t in temps), default=None)


class CpuSampler:
    def __init__(self):
        self.prev = None
        self.ncpu = os.cpu_count() or 1

    def sample(self):
        lines = (read("/proc/stat", "") or "").splitlines()
        rows = []
        for ln in lines:
            if ln.startswith("cpu"):
                parts = ln.split()
                vals = list(map(int, parts[1:]))
                idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
                rows.append((sum(vals), idle))
        usage = []
        if self.prev and len(self.prev) == len(rows):
            for (t, i), (pt, pi) in zip(rows, self.prev):
                dt = t - pt
                usage.append(0.0 if dt <= 0 else max(0.0, min(100.0, (1 - (i - pi) / dt) * 100)))
        self.prev = rows
        total = usage[0] if usage else 0.0
        freqs = []
        cpu_base = os.path.join(SYS, "devices/system/cpu")
        for n in range(self.ncpu):
            f = read_int(os.path.join(cpu_base, f"cpu{n}/cpufreq/scaling_cur_freq"))
            if f:
                freqs.append(f)
        ghz = (sum(freqs) / len(freqs) / 1e6) if freqs else None
        return {"total": total, "cores": usage[1:], "ghz": ghz}


def memory_info():
    info = {}
    for ln in (read("/proc/meminfo", "") or "").splitlines():
        k, _sep, v = ln.partition(":")
        try:
            info[k] = int(v.split()[0]) * 1024
        except (IndexError, ValueError):
            pass
    total = info.get("MemTotal", 0)
    avail = info.get("MemAvailable", 0)
    used = total - avail
    swap_total = info.get("SwapTotal", 0)
    swap_used = swap_total - info.get("SwapFree", 0)
    return {"total": total, "used": used, "pct": used / total * 100 if total else 0,
            "swap_total": swap_total, "swap_used": swap_used}


class ProcSampler:
    def __init__(self):
        self.prev = {}
        self.prev_time = None
        self.hz = os.sysconf("SC_CLK_TCK")
        self.page = os.sysconf("SC_PAGE_SIZE")
        self.ncpu = os.cpu_count() or 1
        self.uid = os.getuid()

    def sample(self):
        now = time.monotonic()
        cur, procs = {}, []
        elapsed = (now - self.prev_time) if self.prev_time else None
        for entry in os.scandir("/proc"):
            if not entry.name.isdigit():
                continue
            pid = int(entry.name)
            stat = read(f"/proc/{pid}/stat")
            if not stat:
                continue
            try:
                lp, rp = stat.index("("), stat.rindex(")")
                name = stat[lp + 1:rp]
                rest = stat[rp + 2:].split()
                ticks = int(rest[11]) + int(rest[12])
                rss = int(rest[21]) * self.page
                uid = entry.stat().st_uid
            except (ValueError, IndexError, OSError):
                continue
            cur[pid] = ticks
            if rss == 0:  # Kernel-Threads ausblenden
                continue
            cpu = 0.0
            if elapsed and pid in self.prev:
                cpu = (ticks - self.prev[pid]) / self.hz / elapsed / self.ncpu * 100
            procs.append({"pid": pid, "name": name, "cpu": max(0.0, cpu), "rss": rss, "own": uid == self.uid})
        self.prev, self.prev_time = cur, now
        return procs


class DiskSampler:
    """Lese- und Schreibrate aller physischen Laufwerke aus /proc/diskstats."""

    def __init__(self):
        self.prev = None
        self.prev_time = None

    @staticmethod
    def disks():
        try:
            names = os.listdir(os.path.join(SYS, "block"))
        except OSError:
            return set()
        skip = ("loop", "ram", "zram", "dm-", "sr", "fd", "md")
        return {n for n in names if not n.startswith(skip)}

    def sample(self):
        disks = self.disks()
        rd = wr = 0
        for ln in (read("/proc/diskstats", "") or "").splitlines():
            f = ln.split()
            if len(f) > 9 and f[2] in disks:
                rd += int(f[5]) * 512
                wr += int(f[9]) * 512
        now = time.monotonic()
        out = {"read": None, "write": None}
        if self.prev and now > self.prev_time:
            dt = now - self.prev_time
            out = {"read": max(0, rd - self.prev[0]) / dt, "write": max(0, wr - self.prev[1]) / dt}
        self.prev, self.prev_time = (rd, wr), now
        return out


class NetSampler:
    """Durchsatz und Zähler der Netzwerkschnittstellen aus /sys/class/net."""
    VIRTUAL = ("lo", "docker", "veth", "br-", "virbr", "vnet", "tap")

    def __init__(self):
        self.prev = {}
        self.prev_time = None

    @classmethod
    def interfaces(cls):
        base = os.path.join(SYS, "class/net")
        try:
            names = sorted(os.listdir(base))
        except OSError:
            return []
        out = []
        for n in names:
            if n.startswith(cls.VIRTUAL):
                continue
            p = os.path.join(base, n)
            if os.path.isdir(os.path.join(p, "wireless")) or os.path.exists(os.path.join(p, "phy80211")):
                kind = "wifi"
            elif os.path.exists(os.path.join(p, "device")):
                kind = "ethernet"
            elif n.startswith(("wg", "tun", "tailscale", "ppp")):
                kind = "vpn"
            else:
                continue
            out.append((n, kind))
        order = {"wifi": 0, "ethernet": 1, "vpn": 2}
        return sorted(out, key=lambda x: (order[x[1]], x[0]))

    def sample(self):
        base = os.path.join(SYS, "class/net")
        now = time.monotonic()
        res, cur = {}, {}
        for name, kind in self.interfaces():
            p = os.path.join(base, name)
            rx = read_int(os.path.join(p, "statistics/rx_bytes"), 0) or 0
            tx = read_int(os.path.join(p, "statistics/tx_bytes"), 0) or 0
            cur[name] = (rx, tx)
            rate_rx = rate_tx = None
            if name in self.prev and self.prev_time and now > self.prev_time:
                dt = now - self.prev_time
                rate_rx = max(0, rx - self.prev[name][0]) / dt
                rate_tx = max(0, tx - self.prev[name][1]) / dt
            res[name] = {
                "kind": kind, "rx": rx, "tx": tx, "rate_rx": rate_rx, "rate_tx": rate_tx,
                "state": read(os.path.join(p, "operstate"), "unknown"),
                "mac": read(os.path.join(p, "address"), ""),
                "speed": read_int(os.path.join(p, "speed")),
                "driver": os.path.basename(os.path.realpath(os.path.join(p, "device/driver")))
                          if os.path.exists(os.path.join(p, "device/driver")) else "",
            }
        self.prev, self.prev_time = cur, now
        up = [r for r in res.values() if r["state"] not in ("down", "notpresent", "lowerlayerdown")]
        total_rx = sum(r["rate_rx"] or 0 for r in up)
        total_tx = sum(r["rate_tx"] or 0 for r in up)
        have = any(r["rate_rx"] is not None for r in res.values())
        return {"ifaces": res, "rx": total_rx if have else None, "tx": total_tx if have else None}


def human_rate(bps):
    if bps is None:
        return "–"
    return human_bytes(bps) + "/s"


class Backlight:
    """Bildschirm (subsystem 'backlight') oder Tastatur (subsystem 'leds')."""

    def __init__(self, subsystem, path):
        self.subsystem = subsystem
        self.path = path
        self.name = os.path.basename(path)
        self.max = read_int(os.path.join(path, "max_brightness"), 0) or 0
        self._bus = None

    @classmethod
    def find_display(cls):
        base = os.path.join(SYS, "class/backlight")
        try:
            names = os.listdir(base)
        except OSError:
            return None
        prio = {"firmware": 0, "platform": 1, "raw": 2}
        cands = []
        for n in names:
            p = os.path.join(base, n)
            cands.append((prio.get(read(os.path.join(p, "type"), "raw"), 3),
                          -(read_int(os.path.join(p, "max_brightness"), 0) or 0), p))
        return cls("backlight", sorted(cands)[0][2]) if cands else None

    @classmethod
    def find_keyboard(cls):
        base = os.path.join(SYS, "class/leds")
        try:
            names = sorted(os.listdir(base))
        except OSError:
            return None
        for n in names:
            if "kbd_backlight" in n:
                return cls("leds", os.path.join(base, n))
        return None

    def get(self):
        return read_int(os.path.join(self.path, "brightness"), 0)

    def fraction(self):
        return self.get() / self.max if self.max else 0

    def set(self, value, on_error=None):
        value = int(max(0, min(self.max, value)))
        try:
            self._bus = self._bus or Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        except GLib.Error:
            self._bus = None
        if self._bus is None:
            self._write_direct(value, on_error)
            return

        def done(bus, res):
            try:
                bus.call_finish(res)
            except GLib.Error:
                self._write_direct(value, on_error)

        # systemd-logind darf die Helligkeit für die aktive Sitzung ohne root setzen
        self._bus.call("org.freedesktop.login1", "/org/freedesktop/login1/session/auto",
                       "org.freedesktop.login1.Session", "SetBrightness",
                       GLib.Variant("(ssu)", (self.subsystem, self.name, value)),
                       None, Gio.DBusCallFlags.NONE, 2000, None, done)

    def _write_direct(self, value, on_error):
        try:
            with open(os.path.join(self.path, "brightness"), "w") as f:
                f.write(str(value))
        except OSError as exc:
            if on_error:
                on_error(exc)


class PowerProfiles:
    CANDIDATES = (("org.freedesktop.UPower.PowerProfiles", "/org/freedesktop/UPower/PowerProfiles"),
                  ("net.hadess.PowerProfiles", "/net/hadess/PowerProfiles"))

    def __init__(self):
        self.proxy = None
        for name, path in self.CANDIDATES:
            try:
                p = Gio.DBusProxy.new_for_bus_sync(Gio.BusType.SYSTEM, Gio.DBusProxyFlags.NONE, None,
                                                   name, path, name, None)
            except GLib.Error:
                continue
            if p.get_name_owner() or p.get_cached_property("ActiveProfile") is not None:
                self.proxy, self.name, self.path = p, name, path
                break

    @property
    def available(self):
        return self.proxy is not None

    def profiles(self):
        v = self.proxy.get_cached_property("Profiles") if self.proxy else None
        return [p.get("Profile") for p in v.unpack()] if v else []

    def active(self):
        v = self.proxy.get_cached_property("ActiveProfile") if self.proxy else None
        return v.unpack() if v else None

    def set_active(self, profile, on_error=None):
        def done(proxy, res):
            try:
                proxy.call_finish(res)
            except GLib.Error as exc:
                if on_error:
                    on_error(exc)
        self.proxy.call("org.freedesktop.DBus.Properties.Set",
                        GLib.Variant("(ssv)", (self.name, "ActiveProfile", GLib.Variant("s", profile))),
                        Gio.DBusCallFlags.NONE, 3000, None, done)


def system_info():
    osr = {}
    for ln in (read("/etc/os-release", "") or "").splitlines():
        k, _sep, v = ln.partition("=")
        osr[k] = v.strip('"')
    up = read("/proc/uptime", "0").split()[0]
    dev = device_info()
    return {
        "distro": osr.get("PRETTY_NAME", "Linux"),
        "kernel": os.uname().release,
        "model": dev["name"],
        "vendor": dev["vendor"],
        "uptime": float(up),
    }


# --------------------------------------------------------------------------- Intel-Laptop-Hardware

DMI_JUNK = {"", "not applicable", "to be filled by o.e.m.", "system product name", "system version",
            "default string", "none", "not specified", "o.e.m.", "oem", "invalid", "0", "123456789"}
VENDOR_NAMES = {"LENOVO": "Lenovo", "Dell Inc.": "Dell", "HP": "HP", "Hewlett-Packard": "HP",
                "ASUSTeK COMPUTER INC.": "ASUS", "Micro-Star International Co., Ltd.": "MSI",
                "FUJITSU": "Fujitsu", "FUJITSU CLIENT COMPUTING LIMITED": "Fujitsu", "SAMSUNG ELECTRONICS CO., LTD.": "Samsung",
                "Acer": "Acer", "TUXEDO": "TUXEDO", "Notebook": "Clevo", "SchenkerTechnologiesGmbH": "Schenker",
                "Framework": "Framework", "System76": "System76", "Purism": "Purism"}


def dmi(field):
    value = (read(os.path.join(SYS, "class/dmi/id", field), "") or "").strip()
    return "" if value.lower() in DMI_JUNK else value


def device_info():
    """Hersteller und lesbarer Gerätename aus /sys/class/dmi/id."""
    raw = {k: dmi(k) for k in ("sys_vendor", "product_name", "product_version", "board_vendor", "board_name")}
    vendor_raw = raw["sys_vendor"] or raw["board_vendor"]
    vendor = VENDOR_NAMES.get(vendor_raw, re.sub(r",?\s+(Inc\.?|Corporation|Co\., Ltd\.|GmbH|Ltd\.?)$", "",
                                                vendor_raw))
    product = raw["product_name"]
    if vendor == "Lenovo" and raw["product_version"]:
        product = raw["product_version"]  # bei Lenovo steht in product_name nur die Maschinentyp-Nummer
    if not product or product.lower() == vendor_raw.lower() or product.lower() == vendor.lower():
        product = raw["board_name"]  # z. B. TUXEDO-Geräte mit Clevo-Board: product_name = „TUXEDO“
    if product and vendor and not product.lower().startswith(vendor.lower()):
        name = f"{vendor} {product}"
    else:
        name = product or vendor
    return {"name": name or _("Unknown device"), "vendor": vendor, "raw": raw}


def cpu_info():
    """CPU-Modell und Hersteller aus /proc/cpuinfo."""
    vendor = model = None
    threads = 0
    for ln in (read(PROC_CPUINFO, "") or "").splitlines():
        k, _sep, v = ln.partition(":")
        k, v = k.strip(), v.strip()
        if k == "processor":
            threads += 1
        elif k == "vendor_id" and vendor is None:
            vendor = v
        elif k == "model name" and model is None:
            model = v
    pretty = model
    if pretty:
        pretty = re.sub(r"\((R|TM|tm|r)\)", "", pretty)
        pretty = re.sub(r"\s+(CPU\s+)?@\s+[\d.]+\s*GHz$", "", pretty)
        pretty = re.sub(r"\s+(CPU|Processor)$", "", pretty)
        pretty = re.sub(r"\s{2,}", " ", pretty).replace("11th Gen ", "").strip()
    return {"vendor": vendor, "model": model, "pretty": pretty or model, "threads": threads or (os.cpu_count() or 0),
            "intel": vendor == "GenuineIntel"}


EPP_NAMES = {"default": N_("Firmware default"), "performance": N_("Performance"),
             "balance_performance": N_("Balanced, leaning to performance"),
             "balance_power": N_("Balanced, leaning to power saving"), "power": N_("Power saving")}


def cpufreq_info():
    """Treiber, Governor, EPP und Frequenzbereich aus cpufreq (nur lesen)."""
    base = os.path.join(SYS, "devices/system/cpu")
    pol = os.path.join(base, "cpu0/cpufreq")
    lo, hi = read_int(os.path.join(pol, "cpuinfo_min_freq")), read_int(os.path.join(pol, "cpuinfo_max_freq"))
    no_turbo = read_int(os.path.join(base, "intel_pstate/no_turbo"))
    return {
        "driver": read(os.path.join(pol, "scaling_driver")),
        "governor": read(os.path.join(pol, "scaling_governor")),
        "epp": read(os.path.join(pol, "energy_performance_preference")),
        "epp_choices": (read(os.path.join(pol, "energy_performance_available_preferences"), "") or "").split(),
        "pstate": read(os.path.join(base, "intel_pstate/status")),
        "turbo": None if no_turbo is None else no_turbo == 0,
        "min_ghz": lo / 1e6 if lo else None, "max_ghz": hi / 1e6 if hi else None,
    }


class IntelGpu:
    """Integrierte Intel-Grafik (i915 oder xe): Frequenzen, sofern ohne root lesbar."""
    # (Ist, angefordert, min, max) relativ zu /sys/class/drm/cardN bzw. …/device/tile0/gt0/freq0
    I915 = ("gt_act_freq_mhz", "gt_cur_freq_mhz", "gt_RPn_freq_mhz", "gt_RP0_freq_mhz")
    XE = ("act_freq", "cur_freq", "rpn_freq", "rp0_freq")

    def __init__(self, card, driver, freq_dir, files):
        self.card, self.driver, self.freq_dir, self.files = card, driver, freq_dir, files

    @classmethod
    def find(cls):
        base = os.path.join(SYS, "class/drm")
        try:
            cards = sorted(n for n in os.listdir(base) if re.fullmatch(r"card\d+", n))
        except OSError:
            return None
        for n in cards:
            dev = os.path.join(base, n, "device")
            if (read(os.path.join(dev, "vendor"), "") or "").lower() not in ("0x8086", ""):
                continue
            driver = os.path.basename(os.path.realpath(os.path.join(dev, "driver"))) \
                if os.path.exists(os.path.join(dev, "driver")) else ""
            if driver == "i915":
                d, files = os.path.join(base, n), cls.I915
            elif driver == "xe":
                d, files = os.path.join(dev, "tile0/gt0/freq0"), cls.XE
            else:
                continue
            if read_int(os.path.join(d, files[0])) is not None or read_int(os.path.join(d, files[1])) is not None:
                return cls(n, driver, d, files)
        return None

    def snapshot(self):
        act, cur, lo, hi = (read_int(os.path.join(self.freq_dir, f)) for f in self.files)
        return {"driver": self.driver, "card": self.card, "act": act, "cur": cur, "min": lo, "max": hi}


class ChargeControl:
    """Ladelimit über die Standard-Attribute der power_supply-Klasse. Schreiben nur über pkexec."""
    TYPE_NAMES = {"Standard": N_("Standard"), "Fast": N_("Fast"), "Trickle": N_("Trickle"),
                  "Adaptive": N_("Adaptive"), "Custom": N_("Custom thresholds"), "Long_Life": N_("Long life"),
                  "Bypass": N_("Bypass")}

    def __init__(self, battery_path):
        self.path = battery_path
        self.bat = os.path.basename(battery_path) if battery_path else ""
        p = (lambda name: os.path.join(battery_path, name)) if battery_path else (lambda name: "")
        self.end_path = p("charge_control_end_threshold")
        self.start_path = p("charge_control_start_threshold")
        self.types_path = p("charge_types")
        self.has_end = bool(battery_path) and os.path.exists(self.end_path)
        self.has_start = bool(battery_path) and os.path.exists(self.start_path)
        self.has_types = bool(battery_path) and os.path.exists(self.types_path)

    @property
    def available(self):
        return self.has_end or self.has_types

    def snapshot(self):
        s = {"end": read_int(self.end_path) if self.has_end else None,
             "start": read_int(self.start_path) if self.has_start else None, "types": [], "type": None}
        if self.has_types:
            for tok in (read(self.types_path, "") or "").split():
                name = tok.strip("[]")
                s["types"].append(name)
                if tok.startswith("["):
                    s["type"] = name
        return s

    @staticmethod
    def persistent():
        return os.path.exists(CHARGE_UNIT)

    @staticmethod
    def manager():
        """Dienst, der Ladeschwellen selbst verwaltet und TuxPilot überschreiben würde."""
        for name, label in (("tlp", "TLP"), ("tccd", "TUXEDO Control Center")):
            if service_active(name):
                return label
        return None

    def apply_argv(self, end=None, start=None, ctype=None, current=None):
        """argv für einen einzigen pkexec-Aufruf, der die Werte schreibt (und ggf. für den Neustart sichert)."""
        current = current or self.snapshot()
        writes = []
        if ctype is not None and self.has_types:
            writes.append((self.types_path, ctype))
        pair = []
        if start is not None and self.has_start:
            pair.append((self.start_path, str(int(start))))
        if end is not None and self.has_end:
            pair.append((self.end_path, str(int(end))))
        # Reihenfolge so wählen, dass start < end auch zwischendurch gilt
        if len(pair) == 2 and current.get("end") is not None and int(start) >= current["end"]:
            pair.reverse()
        writes += pair
        conf, text = "", ""
        if self.persistent():
            conf = CHARGE_CONF
            text = "".join(f"{self.bat} {os.path.basename(path)} {value}\n" for path, value in writes)
        script = ('set -e\nconf="$1"; text="$2"; shift 2\n'
                  'while [ "$#" -gt 1 ]; do printf "%s" "$2" > "$1"; shift 2; done\n'
                  'if [ -n "$conf" ]; then mkdir -p "${conf%/*}"; printf "%s" "$text" > "$conf.new"; '
                  'mv "$conf.new" "$conf"; fi\n')
        args = [conf, text] + [a for w in writes for a in w]
        # Bei einem nachgebauten /sys (Testprofil) ohne pkexec schreiben
        prefix = [] if FAKE_ROOT else ["pkexec"]
        return prefix + ["/bin/sh", "-c", script, "tuxpilot-charge-limit"] + args


class KeyboardLight:
    """Alle Tastatur-LEDs (*kbd_backlight) inklusive RGB über multi_intensity."""

    def __init__(self, paths):
        self.paths = paths
        rgb = [p for p in paths if os.path.exists(os.path.join(p, "multi_intensity"))]
        self.rgb_paths = rgb
        main = sorted(rgb or paths, key=lambda p: (len(os.path.basename(p)), p))[0]
        self.backlight = Backlight("leds", main)

    @classmethod
    def find(cls):
        base = os.path.join(SYS, "class/leds")
        try:
            names = sorted(os.listdir(base))
        except OSError:
            return None
        paths = [os.path.join(base, n) for n in names if "kbd_backlight" in n]
        return cls(paths) if paths else None

    @property
    def rgb(self):
        return bool(self.rgb_paths)

    def channels(self):
        idx = (read(os.path.join(self.rgb_paths[0], "multi_index"), "") or "").split() if self.rgb_paths else []
        return idx or ["red", "green", "blue"]

    def color(self):
        if not self.rgb_paths:
            return None
        vals = (read(os.path.join(self.rgb_paths[0], "multi_intensity"), "") or "").split()
        chans = self.channels()
        try:
            m = {c: int(v) for c, v in zip(chans, vals)}
        except ValueError:
            return None
        return tuple(m.get(c, 0) for c in ("red", "green", "blue"))

    def color_argv(self, r, g, b):
        rgb = {"red": r, "green": g, "blue": b}
        value = " ".join(str(int(rgb.get(c, 0))) for c in self.channels())
        script = 'v="$1"; shift; for f in "$@"; do printf "%s" "$v" > "$f/multi_intensity"; done'
        prefix = [] if FAKE_ROOT else ["pkexec"]
        return prefix + ["/bin/sh", "-c", script, "tuxpilot-keyboard-color", value] + self.rgb_paths


def tuxedo_status():
    """TUXEDO-Treiber: geladene Module und ob es /dev/tuxedo_io gibt (Lüfterwerte nur per ioctl)."""
    mods = [m for m in ("tuxedo_keyboard", "tuxedo_io", "clevo_acpi", "clevo_wmi", "uniwill_wmi",
                        "tuxedo_nb04_sensors", "uniwill_laptop") if os.path.isdir(os.path.join(SYS, "module", m))]
    return {"modules": mods, "io": os.path.exists(os.path.join(DEV, "tuxedo_io"))}


# --------------------------------------------------------------------------- Farben & Zeichnen

def accent_rgba():
    sm = Adw.StyleManager.get_default()
    if hasattr(sm, "get_accent_color_rgba"):
        return sm.get_accent_color_rgba()
    c = Gdk.RGBA()
    c.parse("#3584e4")
    return c


LEVELS = {  # (hell, dunkel) aus der GNOME-Palette
    "ok": ("#26a269", "#33d17a"), "warn": ("#c88800", "#f6d32d"),
    "hot": ("#e66100", "#ffa348"), "crit": ("#e01b24", "#f66151"), "accent": (None, None),
}


def level_rgba(level):
    if level == "accent":
        return accent_rgba()
    light, dark = LEVELS[level]
    c = Gdk.RGBA()
    c.parse(dark if Adw.StyleManager.get_default().get_dark() else light)
    return c


def level_for(value, warn, hot, crit):
    if value is None:
        return "accent"
    return "crit" if value >= crit else "hot" if value >= hot else "warn" if value >= warn else "ok"


def fg_color(widget):
    try:
        return widget.get_color()
    except AttributeError:
        c = Gdk.RGBA()
        c.parse("#888888")
        return c


class Gauge(Gtk.Overlay):
    """Ringanzeige mit großer Zahl in der Mitte."""

    def __init__(self, unit="", size=128, line=11):
        super().__init__(halign=Gtk.Align.CENTER)
        self.frac, self.level, self.line = 0.0, "accent", line
        self.area = Gtk.DrawingArea(content_width=size, content_height=size)
        self.area.set_draw_func(self._draw)
        self.set_child(self.area)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.value_label = Gtk.Label(label="–", css_classes=["gauge-value", "numeric"])
        self.unit_label = Gtk.Label(label=unit, css_classes=["gauge-unit"])
        box.append(self.value_label)
        box.append(self.unit_label)
        self.add_overlay(box)

    def update(self, frac, text, level="accent", unit=None):
        self.frac = 0.0 if frac is None else max(0.0, min(1.0, frac))
        self.level = level
        self.value_label.set_label(text)
        if unit is not None:
            self.unit_label.set_label(unit)
        self.area.queue_draw()

    def _draw(self, area, cr, w, h):
        r = min(w, h) / 2 - self.line / 2 - 2
        cx, cy = w / 2, h / 2
        start, sweep = math.radians(135), math.radians(270)
        fg = fg_color(area)
        cr.set_line_width(self.line)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.10)
        cr.arc(cx, cy, r, start, start + sweep)
        cr.stroke()
        if self.frac > 0.003:
            c = level_rgba(self.level)
            cr.set_source_rgba(c.red, c.green, c.blue, 1)
            cr.arc(cx, cy, r, start, start + sweep * self.frac)
            cr.stroke()


class HistoryGraph(Gtk.DrawingArea):
    """Verlaufsgraph mit einer oder zwei Linien, fester oder automatischer Skala."""
    SECOND = ("#9141ac", "#dc8add")  # (hell, dunkel) für die zweite Linie

    def __init__(self, lo, hi, height=130, series=1, auto=False):
        super().__init__(content_height=height, hexpand=True)
        self.lo, self.hi, self.auto = lo, hi, auto
        self.series = [deque(maxlen=HISTORY_LEN) for _i in range(series)]
        self.data = self.series[0]
        self.set_draw_func(self._draw)

    def push(self, *values):
        if values and values[0] is not None:
            for s, v in zip(self.series, values):
                s.append(v if v is not None else 0)
            self.queue_draw()

    @classmethod
    def series_rgba(cls, idx):
        if idx == 0:
            return accent_rgba()
        c = Gdk.RGBA()
        c.parse(cls.SECOND[1] if Adw.StyleManager.get_default().get_dark() else cls.SECOND[0])
        return c

    def _draw(self, area, cr, w, h):
        fg = fg_color(area)
        pad = 4
        cr.set_line_width(1)
        for i in range(1, 4):
            y = round(h * i / 4) + 0.5
            cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.07)
            cr.move_to(0, y)
            cr.line_to(w, y)
            cr.stroke()
        if len(self.data) < 2:
            return
        hi = self.hi
        if self.auto:
            peak = max((max(s) for s in self.series if s), default=0)
            hi = max(self.hi, peak * 1.25)
        span = hi - self.lo
        step = w / (HISTORY_LEN - 1)

        def y_of(v):
            f = max(0.0, min(1.0, (v - self.lo) / span))
            return h - pad - f * (h - 2 * pad)

        for idx in reversed(range(len(self.series))):
            data = self.series[idx]
            if len(data) < 2:
                continue
            x0 = w - (len(data) - 1) * step
            pts = [(x0 + i * step, y_of(v)) for i, v in enumerate(data)]
            c = self.series_rgba(idx)
            cr.move_to(pts[0][0], h)
            for x, y in pts:
                cr.line_to(x, y)
            cr.line_to(pts[-1][0], h)
            cr.close_path()
            grad = cairo.LinearGradient(0, 0, 0, h)
            grad.add_color_stop_rgba(0, c.red, c.green, c.blue, 0.30 if idx == 0 else 0.18)
            grad.add_color_stop_rgba(1, c.red, c.green, c.blue, 0.02)
            cr.set_source(grad)
            cr.fill()
            cr.set_line_width(2)
            cr.set_line_join(cairo.LINE_JOIN_ROUND)
            cr.set_source_rgba(c.red, c.green, c.blue, 1)
            cr.move_to(*pts[0])
            for p in pts[1:]:
                cr.line_to(*p)
            cr.stroke()
            x, y = pts[-1]
            cr.arc(x - 1, y, 3.5, 0, 2 * math.pi)
            cr.fill()


def legend_dot(idx):
    """Kleiner Farbpunkt passend zur Linie idx eines HistoryGraph."""
    area = Gtk.DrawingArea(content_width=10, content_height=10, valign=Gtk.Align.CENTER)

    def draw(_a, cr, w, h):
        c = HistoryGraph.series_rgba(idx)
        cr.set_source_rgba(c.red, c.green, c.blue, 1)
        cr.arc(w / 2, h / 2, 4, 0, 2 * math.pi)
        cr.fill()
    area.set_draw_func(draw)
    return area


def card(*children, css=("card", "stat-card"), spacing=8):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing, css_classes=list(css))
    for ch in children:
        box.append(ch)
    return box


def value_label(text="–"):
    return Gtk.Label(label=text, css_classes=["numeric", "dim-label"], valign=Gtk.Align.CENTER)


def info_row(title, subtitle=None, icon=None):
    row = Adw.ActionRow(title=title)
    row.set_use_markup(False)
    if subtitle:
        row.set_subtitle(subtitle)
    if icon:
        row.add_prefix(Gtk.Image(icon_name=icon))
    lbl = value_label()
    lbl.set_selectable(True)
    row.add_suffix(lbl)
    row.value = lbl
    return row


def scrolled_clamp(child, max_size=1040):
    clamp = Adw.Clamp(maximum_size=max_size, tightening_threshold=700, child=child)
    return Gtk.ScrolledWindow(child=clamp, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)


# --------------------------------------------------------------------------- Paketverwaltung

def _run_capture(argv, timeout=60):
    """Befehl mit LC_ALL=C ausführen, Ausgabe als Text (oder None, wenn er fehlt)."""
    env = dict(os.environ, LC_ALL="C", LANG="C")
    try:
        r = subprocess.run(argv, capture_output=True, text=True, env=env, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout


class PackageBackend:
    """Gemeinsame Schnittstelle für pacman, apt und dnf."""
    name = None
    cache_dirs = ()
    remove_command = ""
    orphan_warning = None

    @staticmethod
    def detect():
        for cls in (PacmanBackend, AptBackend, DnfBackend):
            if shutil.which(cls.name):
                return cls()
        return None

    def cache_dir(self):
        for d in self.cache_dirs:
            if os.path.isdir(d):
                return d
        return None

    def cache_files(self, d):
        return 0

    def clean_action(self):
        """(argv, button label, success message) oder None."""
        return None

    def clean2_action(self):
        """(title, subtitle, argv, button label, success message) oder None."""
        return None

    def clean_missing_hint(self):
        return None

    def orphans(self):
        return []


class PacmanBackend(PackageBackend):
    name = "pacman"
    cache_dirs = ("/var/cache/pacman/pkg",)
    remove_command = "sudo pacman -Rns $(pacman -Qdtq)"

    def cache_files(self, d):
        return len([f for f in os.listdir(d) if ".pkg.tar" in f and not f.endswith(".sig")])

    def clean_action(self):
        if not shutil.which("paccache"):
            return None
        return (["pkexec", "paccache", "-rk2"], _("Delete old versions"),
                _("Package cache cleaned, 2 versions per package are kept"))

    def clean2_action(self):
        if not shutil.which("paccache"):
            return None
        return (_("Cache of uninstalled packages"), _("Packages that are no longer installed at all"),
                ["pkexec", "paccache", "-ruk0"], _("Remove"), _("Cache of uninstalled packages emptied"))

    def clean_missing_hint(self):
        return None if shutil.which("paccache") else _("Requires pacman-contrib (official repository)")

    def orphans(self):
        out = _run_capture(["pacman", "-Qdtq"])
        return None if out is None else [ln.strip() for ln in out.splitlines() if ln.strip()]


class AptBackend(PackageBackend):
    name = "apt-get"
    cache_dirs = ("/var/cache/apt/archives",)
    remove_command = "sudo apt autoremove"

    @property
    def orphan_warning(self):
        return _("Note: apt autoremove may also remove old kernels. Please check the list carefully.")

    def cache_files(self, d):
        return len([f for f in os.listdir(d) if f.endswith(".deb")])

    def clean_action(self):
        return (["pkexec", "apt-get", "clean"], _("Empty"), _("Package cache emptied"))

    def clean2_action(self):
        return (_("Outdated packages in cache"), _("Package files that can no longer be downloaded"),
                ["pkexec", "apt-get", "autoclean"], _("Remove"), _("Outdated packages removed from cache"))

    def orphans(self):
        out = _run_capture(["apt-get", "-s", "autoremove"])
        if out is None:
            return None
        return [ln.split()[1] for ln in out.splitlines() if ln.startswith("Remv ") and len(ln.split()) > 1]


class DnfBackend(PackageBackend):
    name = "dnf"
    cache_dirs = ("/var/cache/libdnf5", "/var/cache/dnf")
    remove_command = "sudo dnf autoremove"

    def cache_files(self, d):
        count = 0
        for _root, _dirs, files in os.walk(d, onerror=lambda e: None):
            count += sum(1 for f in files if f.endswith(".rpm"))
        return count

    def clean_action(self):
        return (["pkexec", "dnf", "clean", "packages"], _("Empty"), _("Package cache emptied"))

    def orphans(self):
        out = _run_capture(["dnf", "-C", "-q", "repoquery", "--unneeded", "--queryformat", "%{name}\\n"], timeout=90)
        if out is None:
            return None
        return sorted({ln.strip() for ln in out.splitlines() if ln.strip() and " " not in ln.strip()})


class Flatpak:
    """Ungenutzte Flatpak-Laufzeiten finden und entfernen."""

    @staticmethod
    def available():
        return shutil.which("flatpak") is not None

    @staticmethod
    def parse_unused(output):
        """Liest die Ref-Liste aus der Ausgabe von `flatpak uninstall --unused` (Antwort „n“)."""
        refs = []
        for ln in (output or "").splitlines():
            if "?" in ln or ln.strip().startswith("ID"):
                continue
            for tok in ln.split():
                ref = tok.split("/")[1] if tok.startswith(("runtime/", "app/")) else tok.split("/")[0]
                if re.fullmatch(r"[A-Za-z][\w-]*(\.[\w-]+){2,}", ref):
                    refs.append(ref)
                    break
        return refs

    @staticmethod
    def unused():
        found = {}
        for scope in ("--user", "--system"):
            env = dict(os.environ, LC_ALL="C", LANG="C")
            try:
                r = subprocess.run(["flatpak", "uninstall", scope, "--unused"], input="n\n", capture_output=True,
                                   text=True, env=env, timeout=60)
            except (OSError, subprocess.TimeoutExpired):
                continue
            found[scope] = Flatpak.parse_unused(r.stdout)
        return found


def os_release():
    info = {}
    for ln in (read("/etc/os-release", "") or "").splitlines():
        k, _sep, v = ln.partition("=")
        info[k] = v.strip('"')
    return info


def distro_family():
    info = os_release()
    ids = (info.get("ID", "") + " " + info.get("ID_LIKE", "")).lower().split()
    if any(i in ids for i in ("arch", "manjaro", "endeavouros")):
        return "arch"
    if any(i in ids for i in ("debian", "ubuntu", "linuxmint", "pop")):
        return "debian"
    if any(i in ids for i in ("fedora", "rhel", "centos")):
        return "fedora"
    return None


def install_command(package):
    names = {
        "power-profiles-daemon": {"arch": "power-profiles-daemon", "debian": "power-profiles-daemon",
                                  "fedora": "tuned-ppd"},
        "pacman-contrib": {"arch": "pacman-contrib"},
    }[package]
    fam = distro_family()
    pkg = names.get(fam)
    if not pkg:
        return package
    return {"arch": f"sudo pacman -S {pkg}", "debian": f"sudo apt install {pkg}", "fedora": f"sudo dnf install {pkg}"}[fam]


def service_active(name):
    out = _run_capture(["systemctl", "is-active", name], timeout=5)
    return (out or "").strip() == "active"



# --------------------------------------------------------------------------- Speicher & Netzwerk (Daten)

def _system_bus():
    try:
        return Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    except GLib.Error:
        return None


def dbus_get_all(bus, name, path, iface):
    try:
        v = bus.call_sync(name, path, "org.freedesktop.DBus.Properties", "GetAll", GLib.Variant("(s)", (iface,)),
                          GLib.VariantType.new("(a{sv})"), Gio.DBusCallFlags.NONE, 3000, None)
        return v.unpack()[0]
    except GLib.Error:
        return {}


def filesystems():
    """Echte Dateisysteme (Blockgeräte), jedes nur einmal."""
    out, seen = [], set()
    for ln in (read("/proc/mounts", "") or "").splitlines():
        parts = ln.split()
        if len(parts) < 3:
            continue
        dev, mnt, fstype = parts[0], parts[1].replace("\\040", " "), parts[2]
        if not dev.startswith("/dev/") or dev.startswith("/dev/loop") or fstype in ("squashfs", "iso9660"):
            continue
        try:
            st = os.statvfs(mnt)
            key = os.stat(mnt).st_dev
        except OSError:
            continue
        if key in seen or dev in seen:
            continue
        seen.update((key, dev))
        total = st.f_blocks * st.f_frsize
        if total == 0:
            continue
        out.append({"device": dev, "mount": mnt, "fstype": fstype, "total": total,
                    "free": st.f_bavail * st.f_frsize, "used": total - st.f_bfree * st.f_frsize})
    home = GLib.get_home_dir()
    order = {"/": 0, home: 1, "/home": 1, "/boot": 2, "/boot/efi": 3, "/efi": 3}
    return sorted(out, key=lambda f: (order.get(f["mount"], 9), f["mount"]))


def drives():
    """Laufwerke mit SMART-Daten über udisks2 (ohne root). None, wenn udisks2 fehlt."""
    bus = _system_bus()
    if bus is None:
        return None
    try:
        v = bus.call_sync("org.freedesktop.UDisks2", "/org/freedesktop/UDisks2",
                          "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", None,
                          GLib.VariantType.new("(a{oa{sa{sv}}})"), Gio.DBusCallFlags.NONE, 5000, None)
    except GLib.Error:
        return None
    out = []
    for path, ifaces in v.unpack()[0].items():
        d = ifaces.get("org.freedesktop.UDisks2.Drive")
        if not d or not d.get("Size"):
            continue
        info = {"path": path, "model": " ".join(x for x in (d.get("Vendor", ""), d.get("Model", "")) if x).strip(),
                "size": d.get("Size", 0), "serial": d.get("Serial", ""), "firmware": d.get("Revision", ""),
                "rotational": d.get("RotationRate", 0) not in (0, -1), "removable": d.get("Removable", False),
                "bus": d.get("ConnectionBus", ""), "smart": None}
        ata = ifaces.get("org.freedesktop.UDisks2.Drive.Ata")
        nvme = ifaces.get("org.freedesktop.UDisks2.NVMe.Controller")
        if ata and ata.get("SmartSupported"):
            temp_k = ata.get("SmartTemperature", 0)
            info["smart"] = {
                "enabled": ata.get("SmartEnabled", False), "updated": ata.get("SmartUpdated", 0),
                "failing": ata.get("SmartFailing", False), "hours": ata.get("SmartPowerOnSeconds", 0) / 3600,
                "temp": temp_k - 273.15 if temp_k else None, "bad_sectors": ata.get("SmartNumBadSectors", 0),
                "attr_failing": ata.get("SmartNumAttributesFailing", 0)}
        elif nvme and nvme.get("SmartUpdated", 0):
            temp_k = nvme.get("SmartTemperature", 0)
            info["smart"] = {
                "enabled": True, "updated": nvme.get("SmartUpdated", 0),
                "failing": bool(nvme.get("SmartCriticalWarning", [])), "hours": nvme.get("SmartPowerOnHours", 0),
                "temp": temp_k - 273.15 if temp_k else None, "bad_sectors": 0, "attr_failing": 0}
        out.append(info)
    return sorted(out, key=lambda d: (d["removable"], d["model"]))


class NetworkInfo:
    """Netzwerkdetails über NetworkManager, sonst über ip und /etc/resolv.conf."""
    NM = "org.freedesktop.NetworkManager"
    NM_PATH = "/org/freedesktop/NetworkManager"

    def __init__(self):
        self.bus = _system_bus()

    def nm_available(self):
        if self.bus is None:
            return False
        try:
            v = self.bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                   "NameHasOwner", GLib.Variant("(s)", (self.NM,)), GLib.VariantType.new("(b)"),
                                   Gio.DBusCallFlags.NONE, 2000, None)
            return v.unpack()[0]
        except GLib.Error:
            return False

    def snapshot(self):
        if self.nm_available():
            try:
                return self._from_nm()
            except (GLib.Error, KeyError, TypeError, ValueError):
                pass
        return self._from_system()

    @staticmethod
    def _ssid(raw):
        try:
            return bytes(raw).decode("utf-8", errors="replace")
        except (TypeError, ValueError):
            return ""

    def _ipconfig(self, path, version):
        if not path or path == "/":
            return [], "", []
        props = dbus_get_all(self.bus, self.NM, path, f"{self.NM}.IP{version}Config")
        addrs = [f"{a['address']}/{a['prefix']}" for a in props.get("AddressData", []) if "address" in a]
        dns = [d["address"] for d in props.get("NameserverData", []) if isinstance(d, dict) and "address" in d]
        if not dns and version == 4:
            dns = [".".join(str(b) for b in n.to_bytes(4, "little")) for n in props.get("Nameservers", [])]
        return addrs, props.get("Gateway", ""), dns

    def _from_nm(self):
        root = dbus_get_all(self.bus, self.NM, self.NM_PATH, self.NM)
        out = {"nm": True, "wifi_enabled": root.get("WirelessEnabled"),
               "wifi_hw": root.get("WirelessHardwareEnabled", True), "ifaces": {}}
        dns_cfg = dbus_get_all(self.bus, self.NM, self.NM_PATH + "/DnsManager",
                               self.NM + ".DnsManager").get("Configuration", [])
        dns_by_iface = {}
        for entry in dns_cfg:
            dns_by_iface.setdefault(entry.get("interface", ""), []).extend(entry.get("nameservers", []))
        for dev in root.get("Devices", []):
            d = dbus_get_all(self.bus, self.NM, dev, f"{self.NM}.Device")
            name = d.get("Interface")
            if not name or d.get("DeviceType") not in (1, 2, 29, 16):  # Ethernet, WLAN, WireGuard, Tun
                continue
            info = {"state": d.get("State", 0), "driver": d.get("Driver", ""), "connection": ""}
            ac = d.get("ActiveConnection", "/")
            if ac and ac != "/":
                info["connection"] = dbus_get_all(self.bus, self.NM, ac, f"{self.NM}.Connection.Active").get("Id", "")
            info["ipv4"], info["gw4"], dns4 = self._ipconfig(d.get("Ip4Config"), 4)
            info["ipv6"], info["gw6"], dns6 = self._ipconfig(d.get("Ip6Config"), 6)
            dns = dns_by_iface.get(name) or dns4 + dns6
            info["dns"] = list(dict.fromkeys(dns))
            if d.get("DeviceType") == 2:
                w = dbus_get_all(self.bus, self.NM, dev, f"{self.NM}.Device.Wireless")
                info["bitrate"] = (w.get("Bitrate", 0) or 0) / 1000
                ap = w.get("ActiveAccessPoint", "/")
                if ap and ap != "/":
                    a = dbus_get_all(self.bus, self.NM, ap, f"{self.NM}.AccessPoint")
                    info.update(ssid=self._ssid(a.get("Ssid", [])), signal=a.get("Strength"),
                                freq=a.get("Frequency"))
            out["ifaces"][name] = info
        return out

    @staticmethod
    def _from_system():
        out = {"nm": False, "wifi_enabled": None, "wifi_hw": True, "ifaces": {}}
        addr = _run_capture(["ip", "-j", "addr"], timeout=5)
        try:
            for item in json.loads(addr or "[]"):
                v4 = [f"{a['local']}/{a['prefixlen']}" for a in item.get("addr_info", []) if a.get("family") == "inet"]
                v6 = [f"{a['local']}/{a['prefixlen']}" for a in item.get("addr_info", [])
                      if a.get("family") == "inet6" and a.get("scope") != "link"]
                out["ifaces"][item["ifname"]] = {"ipv4": v4, "ipv6": v6, "gw4": "", "gw6": "", "dns": []}
        except (ValueError, KeyError, TypeError):
            pass
        route = _run_capture(["ip", "-j", "route", "show", "default"], timeout=5)
        try:
            for r in json.loads(route or "[]"):
                if r.get("dev") in out["ifaces"] and r.get("gateway"):
                    out["ifaces"][r["dev"]]["gw4"] = r["gateway"]
        except (ValueError, TypeError):
            pass
        dns = [ln.split()[1] for ln in (read("/etc/resolv.conf", "") or "").splitlines()
               if ln.startswith("nameserver") and len(ln.split()) > 1]
        for info in out["ifaces"].values():
            info["dns"] = dns
        wifi = (read("/proc/net/wireless", "") or "").splitlines()[2:]
        for ln in wifi:
            parts = ln.split()
            if len(parts) > 3:
                name = parts[0].rstrip(":")
                try:
                    quality = float(parts[2].rstrip("."))
                    out["ifaces"].setdefault(name, {})["signal"] = round(min(100, quality / 70 * 100))
                except ValueError:
                    pass
        return out

    def set_wifi(self, enabled, on_error=None):
        if self.bus is None:
            return

        def done(bus, res):
            try:
                bus.call_finish(res)
            except GLib.Error as exc:
                if on_error:
                    on_error(exc)
        self.bus.call(self.NM, self.NM_PATH, "org.freedesktop.DBus.Properties", "Set",
                      GLib.Variant("(ssv)", (self.NM, "WirelessEnabled", GLib.Variant("b", enabled))),
                      None, Gio.DBusCallFlags.NONE, 5000, None, done)


# --------------------------------------------------------------------------- Seiten

class OverviewPage:
    def __init__(self, win):
        self.win = win
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18,
                        margin_top=24, margin_bottom=24, margin_start=18, margin_end=18)

        self.model_label = Gtk.Label(css_classes=["title-1"], xalign=0, wrap=True)
        self.sub_label = Gtk.Label(css_classes=["dim-label"], xalign=0, wrap=True)
        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        head.append(self.model_label)
        head.append(self.sub_label)
        self.quick_label = Gtk.Label(css_classes=["caption", "dim-label", "numeric"], xalign=0, wrap=True)
        head.append(self.quick_label)
        self.cpu_info = cpu_info()
        if self.cpu_info["vendor"] and not self.cpu_info["intel"]:
            head.append(Gtk.Label(label=_("TuxPilot is built for laptops with Intel processors, "
                                          "some areas may stay empty on this device."),
                                  css_classes=["caption", "dim-label"], xalign=0, wrap=True))
        outer.append(head)

        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                           max_children_per_line=5, min_children_per_line=2,
                           column_spacing=12, row_spacing=12)
        self.gauges = {}
        self.cards = {}
        self.hidden_cards = {"fan", "gpu"}
        flow.set_filter_func(lambda child: child.card_key not in self.hidden_cards)
        self.flow = flow
        for key, title, unit in (("temp", _("CPU temperature"), "°C"), ("fan", _("Fans"), rpm_unit()),
                                 ("gpu", _("Graphics"), "MHz"),
                                 ("cpu", _("CPU load"), "%"), ("mem", _("Memory"), "%"),
                                 ("bat", _("Battery"), "%")):
            g = Gauge(unit)
            t = Gtk.Label(label=title, css_classes=["card-title"])
            s = Gtk.Label(label="", css_classes=["caption", "dim-label"], ellipsize=3, max_width_chars=18)
            box = card(t, g, s)
            child = Gtk.FlowBoxChild(child=box, focusable=False)
            child.card_key = key
            flow.append(child)
            self.gauges[key] = (g, s)
            self.cards[key] = child
        outer.append(flow)

        graphs = Gtk.Box(spacing=12, homogeneous=True)
        self.temp_graph = HistoryGraph(30, 100)
        self.load_graph = HistoryGraph(0, 100)
        self.temp_now = Gtk.Label(css_classes=["numeric", "dim-label"], hexpand=True, xalign=1)
        self.load_now = Gtk.Label(css_classes=["numeric", "dim-label"], hexpand=True, xalign=1)
        for title, graph, now in ((_("Temperature history"), self.temp_graph, self.temp_now),
                                  (_("Load history"), self.load_graph, self.load_now)):
            top = Gtk.Box()
            top.append(Gtk.Label(label=title, css_classes=["card-title"], xalign=0))
            top.append(now)
            foot = Gtk.Label(label=_("last 3 minutes"), css_classes=["caption", "dim-label"], xalign=0)
            graphs.append(card(top, graph, foot))
        outer.append(graphs)

        self.top_group = Adw.PreferencesGroup(title=_("What’s heating up?"),
                                              description=_("The three processes with the highest CPU load"))
        self.top_rows = []
        for _i in range(3):
            row = info_row("–")
            self.top_rows.append(row)
            self.top_group.add(row)
        outer.append(self.top_group)

        self.widget = scrolled_clamp(outer)

    def update(self, d):
        info = d["sys"]
        self.model_label.set_label(info["model"])
        self.sub_label.set_label(_("{distro}  ·  Kernel {kernel}  ·  up for {uptime}").format(
            distro=info["distro"], kernel=info["kernel"], uptime=human_duration(info["uptime"])))
        quick = []
        try:
            st = os.statvfs("/")
            quick.append(_("{free} free on the system drive").format(free=human_bytes(st.f_bavail * st.f_frsize)))
        except OSError:
            pass
        if self.cpu_info["pretty"]:
            quick.insert(0, self.cpu_info["pretty"])
        net = d.get("net") or {}
        if net.get("rx") is not None:
            quick.append(_("Network ↓ {down}  ↑ {up}").format(down=human_rate(net["rx"]), up=human_rate(net["tx"])))
        self.quick_label.set_label("  ·  ".join(quick))

        t = d["cpu_temp"]
        g, s = self.gauges["temp"]
        g.update(None if t is None else (t - 30) / 70, "–" if t is None else f"{t:.0f}",
                 level_for(t, 70, 82, 92))
        s.set_label(_("no sensor") if t is None else (_("All relaxed") if t < 70 else
                    _("Warm") if t < 82 else _("Hot") if t < 92 else _("Very hot")))
        self.temp_graph.push(t)
        self.temp_now.set_label("" if t is None else f"{num(t)} °C")

        g, s = self.gauges["fan"]
        fans = d["fans"]
        gpu = d.get("gpu")
        # Ohne Lüftersensor zeigt die Kachel die Intel-Grafik (Hinweis zu den Lüftern steht bei Thermik)
        hidden = {"gpu"} if (fans or gpu is None) else {"fan"}
        if hidden != self.hidden_cards:
            self.hidden_cards = hidden
            self.flow.invalidate_filter()
        if gpu is not None:
            gg, gs = self.gauges["gpu"]
            mhz = gpu["act"] if gpu["act"] is not None else gpu["cur"]
            lo, hi = gpu["min"] or 0, gpu["max"] or 0
            frac = (mhz - lo) / (hi - lo) if (mhz is not None and hi > lo) else None
            gg.update(frac if mhz else 0, "–" if mhz is None else num(mhz, 0), "accent")
            gs.set_label(_("idle") if mhz == 0 else
                         _("up to {max} MHz").format(max=num(hi, 0)) if hi else _("Intel graphics"))
        if fans:
            rpm = sum(f["rpm"] for f in fans) / len(fans)
            lo = min((f["min"] or 0) for f in fans)
            hi = max((f["max"] or 6000) for f in fans)
            frac = (rpm - lo) / (hi - lo) if hi > lo else 0
            g.update(frac, num(rpm, 0), level_for(frac * 100, 45, 70, 90))
            label = ngettext("{n} fan", "{n} fans", len(fans)).format(n=len(fans))
            s.set_label(label + (" · " + _("idle") if frac < 0.08 else ""))
        else:
            g.update(None, "–")
            s.set_label(_("no fan sensor"))

        cpu = d["cpu"]
        g, s = self.gauges["cpu"]
        g.update(cpu["total"] / 100, f"{cpu['total']:.0f}", level_for(cpu["total"], 60, 80, 95))
        threads = _("{n} threads").format(n=len(cpu["cores"]))
        s.set_label(_("{ghz} GHz avg · {threads}").format(ghz=num(cpu["ghz"], 2), threads=threads)
                    if cpu["ghz"] else threads)
        self.load_graph.push(cpu["total"])
        self.load_now.set_label(f"{num(cpu['total'])} %")

        m = d["mem"]
        g, s = self.gauges["mem"]
        g.update(m["pct"] / 100, f"{m['pct']:.0f}", level_for(m["pct"], 70, 85, 95))
        s.set_label(_("{used} of {total}").format(used=human_bytes(m["used"]), total=human_bytes(m["total"])))

        b = d["bat"]
        g, s = self.gauges["bat"]
        if b.get("present") and b.get("capacity") is not None:
            cap = b["capacity"]
            g.update(cap / 100, f"{cap}", level_for(100 - cap, 70, 80, 90))
            extra = f" · {num(b['power_w'])} W" if b.get("power_w") else ""
            s.set_label(b["status"] + extra)
        else:
            g.update(None, "–")
            s.set_label(_("No battery found"))

        top = sorted(d["procs"], key=lambda p: p["cpu"], reverse=True)[:3]
        for row, p in zip(self.top_rows, top):
            row.set_title(p["name"])
            row.set_subtitle(_("PID {pid} · {ram} RAM").format(pid=p["pid"], ram=human_bytes(p["rss"])))
            row.value.set_label(f"{num(p['cpu'])} %")


class BatteryPage:
    def __init__(self, win):
        self.win = win
        page = Adw.PreferencesPage()
        hero = Adw.PreferencesGroup()
        hb = Gtk.Box(spacing=12, homogeneous=True)
        self.health_g = Gauge("% " + _("health"), size=150, line=13)
        self.charge_g = Gauge("% " + _("charged"), size=150, line=13)
        self.health_caption = Gtk.Label(css_classes=["caption", "dim-label"], wrap=True, justify=2)
        self.charge_caption = Gtk.Label(css_classes=["caption", "dim-label"], wrap=True, justify=2)
        hb.append(card(Gtk.Label(label=_("Battery health"), css_classes=["card-title"]),
                       self.health_g, self.health_caption))
        hb.append(card(Gtk.Label(label=_("Charge level"), css_classes=["card-title"]),
                       self.charge_g, self.charge_caption))
        hero.add(hb)
        page.add(hero)

        g1 = Adw.PreferencesGroup(title=_("Condition"))
        self.r_status = info_row(_("Status"), icon="battery-level-80-symbolic")
        self.r_ac = info_row(_("Power adapter"))
        self.r_power = info_row(_("Power draw"))
        self.r_time = info_row(_("Time remaining (estimated)"))
        self.r_volt = info_row(_("Voltage"))
        for r in (self.r_status, self.r_ac, self.r_power, self.r_time, self.r_volt):
            g1.add(r)
        page.add(g1)

        self._build_charge_limit(page, win)

        g2 = Adw.PreferencesGroup(title=_("Wear"),
                                  description=_("Health compares today’s full capacity with the design capacity. "
                                                "Below about 80 %, a battery replacement is worth considering."))
        self.r_cycles = info_row(_("Charge cycles"))
        self.r_now = info_row(_("Current charge"))
        self.r_full = info_row(_("Full capacity today"))
        self.r_design = info_row(_("Design capacity"))
        for r in (self.r_cycles, self.r_now, self.r_full, self.r_design):
            g2.add(r)
        page.add(g2)

        g3 = Adw.PreferencesGroup(title=_("Hardware"))
        self.r_maker = info_row(_("Manufacturer"))
        self.r_model = info_row(_("Model"))
        self.r_tech = info_row(_("Technology"))
        for r in (self.r_maker, self.r_model, self.r_tech):
            g3.add(r)
        page.add(g3)
        self.widget = page

    def update(self, d):
        b = d["bat"]
        if not b.get("present"):
            self.health_g.update(None, "–")
            self.charge_g.update(None, "–")
            self.health_caption.set_label(_("No battery found"))
            return
        h = b.get("health")
        self.health_g.update(None if h is None else h / 100, "–" if h is None else f"{h:.0f}",
                             level_for(100 - (h or 100), 15, 20, 35))
        if h is None:
            self.health_caption.set_label(_("Capacity values not available"))
        elif h >= 80:
            self.health_caption.set_label(_("Good condition"))
        elif h >= 65:
            self.health_caption.set_label(_("Noticeably aged, replacement recommended"))
        else:
            self.health_caption.set_label(_("Heavily aged, replacement strongly recommended"))
        cap = b.get("capacity")
        self.charge_g.update(None if cap is None else cap / 100, "–" if cap is None else f"{cap}",
                             level_for(100 - (cap or 0), 70, 80, 90))
        self.charge_caption.set_label(b["status"])

        self.r_status.value.set_label(b["status"])
        self.r_ac.value.set_label(_("Connected") if b["ac_online"] else _("Not connected"))
        self.r_power.value.set_label(f"{num(b['power_w'])} W" if b.get("power_w") is not None else "–")
        if b.get("time_left"):
            dur = human_duration(b["time_left"])
            self.r_time.value.set_label(_("until full: {time}").format(time=dur)
                                        if b["status_raw"] == "Charging" else dur)
        else:
            self.r_time.value.set_label("–")
        self.r_volt.value.set_label(f"{num(b['voltage'], 2)} V" if b.get("voltage") else "–")
        cyc = b.get("cycles")
        if cyc:
            self.r_cycles.value.set_label(num(cyc, 0))
        else:
            self.r_cycles.value.set_label(_("not reported by the battery"))
        for row, key in ((self.r_now, "now_wh"), (self.r_full, "full_wh"), (self.r_design, "design_wh")):
            v = b.get(key)
            row.value.set_label(f"{num(v)} Wh" if v is not None else "–")
        self.r_maker.value.set_label(b.get("manufacturer") or "–")
        self.r_model.value.set_label(b.get("model") or "–")
        self.r_tech.value.set_label(b.get("technology") or "–")
        self._sync_charge_limit()

    # ------------------------------------------------------------------ Ladelimit

    def _build_charge_limit(self, page, win):
        self.cc = ChargeControl(win.battery.path)
        self._cc_dirty = False
        self._cc_updating = False
        if not self.cc.available:
            self.cc_group = None
            return
        self.cc_manager = ChargeControl.manager()
        g = Adw.PreferencesGroup(title=_("Charge limit"))
        self.cc_group = g
        self.cc_type = None
        if self.cc.has_types:
            self.cc_type_ids = self.cc.snapshot()["types"]
            names = Gtk.StringList()
            for t in self.cc_type_ids:
                names.append(_(ChargeControl.TYPE_NAMES[t]) if t in ChargeControl.TYPE_NAMES else t.replace("_", " "))
            self.cc_type = Adw.ComboRow(title=_("Charging mode"), model=names)
            self.cc_type.add_prefix(Gtk.Image(icon_name="tuxpilot-battery-symbolic"))
            self.cc_type.connect("notify::selected", self._cc_changed)
            g.add(self.cc_type)
        self.cc_end = self.cc_start = None
        if self.cc.has_end:
            self.cc_end = Adw.SpinRow.new_with_range(20, 100, 1)
            self.cc_end.set_title(_("Stop charging at"))
            self.cc_end.set_subtitle(_("Percent of full capacity"))
            self.cc_end.connect("notify::value", self._cc_changed)
            g.add(self.cc_end)
        if self.cc.has_start:
            self.cc_start = Adw.SpinRow.new_with_range(0, 99, 1)
            self.cc_start.set_title(_("Start charging below"))
            self.cc_start.set_subtitle(_("Percent of full capacity"))
            self.cc_start.connect("notify::value", self._cc_changed)
            g.add(self.cc_start)
        self.cc_apply = Gtk.Button(valign=Gtk.Align.CENTER, css_classes=["pill-small", "suggested-action"],
                                   sensitive=False)
        content = Gtk.Box(spacing=6)
        content.append(Gtk.Image(icon_name="tuxpilot-shield-symbolic"))
        content.append(Gtk.Label(label=_("Apply")))
        self.cc_apply.set_child(content)
        self.cc_apply.connect("clicked", self._cc_apply)
        g.set_header_suffix(self.cc_apply)
        if self.cc_manager:
            g.set_description(_("{service} manages the charge thresholds, TuxPilot only shows them here.").format(
                service=self.cc_manager))
            for w in (self.cc_type, self.cc_end, self.cc_start, self.cc_apply):
                if w is not None:
                    w.set_sensitive(False)
        elif ChargeControl.persistent():
            g.set_description(_("Asks for your password via polkit. The limit is restored after every restart."))
        else:
            g.set_description(_("Asks for your password via polkit. Many laptops forget the limit on restart, "
                                "run ./install.sh --charge-service once to keep it."))
        page.add(g)

    def _sync_charge_limit(self):
        if self.cc_group is None or self._cc_dirty:
            return
        snap = self.cc.snapshot()
        self._cc_updating = True
        if self.cc_type is not None and snap["type"] in self.cc_type_ids:
            self.cc_type.set_selected(self.cc_type_ids.index(snap["type"]))
        if self.cc_end is not None and snap["end"] is not None:
            self.cc_end.set_value(snap["end"])
        if self.cc_start is not None and snap["start"] is not None:
            self.cc_start.set_value(snap["start"])
        self._cc_thresholds_sensitive()
        self._cc_updating = False

    def _cc_thresholds_sensitive(self):
        # Bei charge_types gelten die Schwellen nur im Modus „Custom“ (sofern es den gibt)
        if self.cc_type is None or "Custom" not in self.cc_type_ids or self.cc_manager:
            return
        custom = self.cc_type_ids[self.cc_type.get_selected()] == "Custom"
        for w in (self.cc_end, self.cc_start):
            if w is not None:
                w.set_sensitive(custom)

    def _cc_changed(self, *_a):
        if self._cc_updating:
            return
        self._cc_dirty = True
        self.cc_apply.set_sensitive(True)
        self._cc_thresholds_sensitive()

    def _cc_apply(self, _btn):
        end = int(self.cc_end.get_value()) if self.cc_end is not None else None
        start = int(self.cc_start.get_value()) if self.cc_start is not None else None
        if end is not None and start is not None and start >= end:
            self.win.toast(_("The start value must be below the stop value."))
            return
        ctype = self.cc_type_ids[self.cc_type.get_selected()] if self.cc_type is not None else None
        argv = self.cc.apply_argv(end=end, start=start, ctype=ctype)
        try:
            proc = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_MERGE)
        except GLib.Error as exc:
            self.win.toast(_("Could not start: {error}").format(error=exc.message))
            return
        self.cc_apply.set_sensitive(False)

        def done(p, res):
            try:
                _ok, out, _err = p.communicate_utf8_finish(res)
            except GLib.Error as exc:
                out = exc.message
            code = p.get_exit_status()
            self._cc_dirty = False
            if code == 0:
                self.win.toast(_("Charge limit set"))
            elif code in (126, 127) and argv[0] == "pkexec":
                self.win.toast(_("Cancelled or not authorized"))
            else:
                last = (out or "").strip().splitlines()[-1:] or [_("Exit code {code}").format(code=code)]
                self.win.toast(_("The battery rejected the value: {error}").format(error=last[0]))
            self._sync_charge_limit()

        proc.communicate_utf8_async(None, None, done)


class ThermalPage:
    def __init__(self, win):
        self.win = win
        self.page = Adw.PreferencesPage()
        self.fan_group = Adw.PreferencesGroup(
            title=_("Fans"),
            description=_("Display only. The embedded controller controls the fans on its own."))
        self.page.add(self.fan_group)

        self.perf_group = Adw.PreferencesGroup(
            title=_("Processor and graphics"),
            description=_("Display only. The power profile and the firmware set these values."))
        self.r_cpu = info_row(_("Processor"))
        self.r_freq = info_row(_("Current frequency"), _("Average of all threads"))
        self.r_driver = info_row(_("Frequency driver"))
        self.r_epp = info_row(_("Energy performance preference (EPP)"))
        self.r_turbo = info_row(_("Turbo Boost"))
        self.r_gpu = info_row(_("Intel graphics"))
        for r in (self.r_cpu, self.r_freq, self.r_driver, self.r_epp, self.r_turbo, self.r_gpu):
            self.perf_group.add(r)
        self.page.add(self.perf_group)
        self._cpu = cpu_info()
        self.temp_group = Adw.PreferencesGroup(title=_("Temperatures"))
        self.page.add(self.temp_group)

        warn = Adw.PreferencesGroup(title=_("Heat warning"),
                                    description=_("Desktop notification while TuxPilot is running"))
        self.sw_warn = Adw.SwitchRow(title=_("Warn at high CPU temperature"))
        self.sw_warn.set_active(win.config["heat_warning"])
        self.sw_warn.connect("notify::active", self._on_warn)
        self.sp_thr = Adw.SpinRow.new_with_range(70, 100, 1)
        self.sp_thr.set_title(_("Threshold in °C"))
        self.sp_thr.set_value(win.config["heat_threshold"])
        self.sp_thr.connect("notify::value", self._on_thr)
        warn.add(self.sw_warn)
        warn.add(self.sp_thr)
        self.page.add(warn)

        self.fan_rows, self.temp_rows = None, {}
        self.widget = self.page

    def _on_warn(self, sw, _p):
        self.win.config["heat_warning"] = sw.get_active()
        save_config(self.win.config)

    def _on_thr(self, sp, _p):
        self.win.config["heat_threshold"] = int(sp.get_value())
        save_config(self.win.config)

    def update(self, d):
        fans, temps = d["fans"], d["temps"]
        if self.fan_rows is None or set(self.fan_rows) != {f["key"] for f in fans} | ({"_none"} if not fans else set()):
            for row, _bar, _lbl in (self.fan_rows or {}).values():
                self.fan_group.remove(row)
            self.fan_rows = {}
            for i, f in enumerate(fans):
                row = Adw.ActionRow(title=Hwmon.pretty_fan(f, i, len(fans)))
                row.add_prefix(Gtk.Image(icon_name="tuxpilot-fan-symbolic"))
                bar = Gtk.LevelBar(min_value=0, max_value=1, valign=Gtk.Align.CENTER, width_request=180)
                for name in ("low", "high", "full"):
                    bar.remove_offset_value(name)
                lbl = value_label()
                lbl.set_width_chars(11)
                lbl.set_xalign(1)
                row.add_suffix(bar)
                row.add_suffix(lbl)
                self.fan_group.add(row)
                self.fan_rows[f["key"]] = (row, bar, lbl)
            if not fans:
                tux = tuxedo_status()
                hint = (_("The TUXEDO drivers report fan speeds only through /dev/tuxedo_io, "
                          "which TuxPilot doesn’t use.") if tux["io"] else
                        _("This device doesn’t report fan speeds to the kernel. The fans keep working normally."))
                row = Adw.ActionRow(title=_("No fan sensors found"), subtitle=hint)
                row.add_prefix(Gtk.Image(icon_name="tuxpilot-fan-symbolic"))
                self.fan_group.add(row)
                self.fan_rows["_none"] = (row, None, None)
        for f in fans:
            row, bar, lbl = self.fan_rows[f["key"]]
            lo, hi = f["min"] or 0, f["max"] or 6000
            bar.set_value(max(0, min(1, (f["rpm"] - lo) / (hi - lo))) if hi > lo else 0)
            lbl.set_label(f"{num(f['rpm'], 0)} {rpm_unit()}")
            if f["min"] and f["max"]:
                row.set_subtitle(_("Range {min} to {max} {unit}").format(
                    min=num(f["min"], 0), max=num(f["max"], 0), unit=rpm_unit()))

        temps = sorted(temps, key=lambda t: (t["chip"] not in ("coretemp", "x86_pkg_temp"),
                                             not t["label"].startswith("Package"),
                                             t.get("core", 0),
                                             Hwmon.pretty_temp(t)[0]))
        keys = [t["key"] for t in temps]
        if list(self.temp_rows) != keys:
            for row, _lbl in self.temp_rows.values():
                self.temp_group.remove(row)
            self.temp_rows = {}
            for t in temps:
                title, sub = Hwmon.pretty_temp(t)
                row = Adw.ActionRow(title=title, subtitle=sub)
                row.set_use_markup(False)
                lbl = Gtk.Label(css_classes=["numeric", "temp-value"], valign=Gtk.Align.CENTER)
                row.add_suffix(lbl)
                self.temp_group.add(row)
                self.temp_rows[t["key"]] = (row, lbl)
        for t in temps:
            _row, lbl = self.temp_rows[t["key"]]
            lbl.set_label(f"{num(t['c'])} °C")
            for c in ("lvl-ok", "lvl-warn", "lvl-hot", "lvl-crit"):
                lbl.remove_css_class(c)
            lbl.add_css_class("lvl-" + level_for(t["c"], 65, 80, 92))
        self.temp_group.set_description(_("{n} sensors active").format(n=len(temps)) if temps else
                                        _("No temperature sensors found"))
        self._update_perf(d)

    def _update_perf(self, d):
        cpu, f, gpu = self._cpu, d["cpufreq"], d.get("gpu")
        self.r_cpu.value.set_label(cpu["pretty"] or "–")
        self.r_cpu.set_subtitle(_("{n} threads").format(n=cpu["threads"]) if cpu["threads"] else "")
        ghz = d["cpu"].get("ghz")
        self.r_freq.value.set_label(f"{num(ghz, 2)} GHz" if ghz else "–")
        if f["min_ghz"] and f["max_ghz"]:
            self.r_freq.set_subtitle(_("Average of all threads, range {min} to {max} GHz").format(
                min=num(f["min_ghz"], 1), max=num(f["max_ghz"], 1)))
        driver = f["driver"] or "–"
        if f["pstate"]:
            driver += f" ({f['pstate']})"
        self.r_driver.value.set_label(driver)
        self.r_driver.set_subtitle(_("Governor: {governor}").format(governor=f["governor"]) if f["governor"] else "")
        self.r_epp.set_visible(f["epp"] is not None)
        if f["epp"]:
            self.r_epp.value.set_label(_(EPP_NAMES[f["epp"]]) if f["epp"] in EPP_NAMES else f["epp"])
            self.r_epp.set_subtitle(f["epp"])
        self.r_turbo.set_visible(f["turbo"] is not None)
        if f["turbo"] is not None:
            self.r_turbo.value.set_label(_("On") if f["turbo"] else _("Off"))
        self.r_gpu.set_visible(gpu is not None)
        if gpu:
            mhz = gpu["act"] if gpu["act"] is not None else gpu["cur"]
            self.r_gpu.value.set_label("–" if mhz is None else (_("idle") if mhz == 0 else f"{num(mhz, 0)} MHz"))
            sub = f"{gpu['driver']} · {gpu['card']}"
            if gpu["min"] and gpu["max"]:
                sub += "  ·  " + _("range {min} to {max} MHz").format(min=num(gpu["min"], 0), max=num(gpu["max"], 0))
            self.r_gpu.set_subtitle(sub)


class StoragePage:
    def __init__(self, win):
        self.win = win
        page = Adw.PreferencesPage()

        io = Adw.PreferencesGroup()
        self.io_graph = HistoryGraph(0, 1 << 20, series=2, auto=True)
        self.io_read = Gtk.Label(css_classes=["numeric", "dim-label"], xalign=1)
        self.io_write = Gtk.Label(css_classes=["numeric", "dim-label"], xalign=1)
        top = Gtk.Box(spacing=12)
        top.append(Gtk.Label(label=_("Drive activity"), css_classes=["card-title"], xalign=0, hexpand=True))
        top.append(legend_dot(0))
        top.append(self.io_read)
        top.append(legend_dot(1))
        top.append(self.io_write)
        foot = Gtk.Label(label=_("read and write, last 3 minutes"), css_classes=["caption", "dim-label"], xalign=0)
        io.add(card(top, self.io_graph, foot))
        page.add(io)

        self.fs_group = Adw.PreferencesGroup(title=_("File systems"))
        refresh = Gtk.Button(icon_name="view-refresh-symbolic", css_classes=["flat"],
                             tooltip_text=_("Recalculate"), valign=Gtk.Align.CENTER)
        refresh.connect("clicked", lambda *_a: self.refresh())
        self.fs_group.set_header_suffix(refresh)
        page.add(self.fs_group)

        self.drive_group = Adw.PreferencesGroup(
            title=_("Drives"),
            description=_("Health data (SMART) comes from udisks2 and needs no root privileges"))
        page.add(self.drive_group)
        self._fs_rows, self._drive_rows = [], []
        self._loaded = False
        self.widget = page

    def on_shown(self):
        if not self._loaded:
            self._loaded = True
            self.refresh()
        else:
            self._show_fs(filesystems())

    def refresh(self):
        self._show_fs(filesystems())
        run_in_thread(drives, self._show_drives)

    def update(self, d):
        io = d["disk"]
        self.io_graph.push(io["read"], io["write"])
        self.io_read.set_label(_("read {rate}").format(rate=human_rate(io["read"])))
        self.io_write.set_label(_("write {rate}").format(rate=human_rate(io["write"])))

    def _show_fs(self, fss):
        for r in self._fs_rows:
            self.fs_group.remove(r)
        self._fs_rows = []
        home = GLib.get_home_dir()
        for f in fss:
            title = {"/": _("System"), home: _("Home folder"), "/home": _("Home folder")}.get(f["mount"], f["mount"])
            row = Adw.ActionRow(title=title, subtitle=_("{free} free of {total}").format(
                free=human_bytes(f["free"]), total=human_bytes(f["total"])) + f"  ·  {f['device']}  ·  {f['fstype']}")
            row.set_use_markup(False)
            icon = "drive-removable-media-symbolic" if f["mount"].startswith(("/run/media", "/media")) \
                else "drive-harddisk-symbolic"
            row.add_prefix(Gtk.Image(icon_name=icon))
            frac = f["used"] / f["total"] if f["total"] else 0
            bar = Gtk.LevelBar(min_value=0, max_value=1, value=frac, valign=Gtk.Align.CENTER, width_request=200)
            for name in ("low", "high", "full"):
                bar.remove_offset_value(name)
            if frac >= 0.95:
                bar.add_css_class("fill-crit")
            elif frac >= 0.85:
                bar.add_css_class("fill-warn")
            row.add_suffix(bar)
            pct = value_label(f"{frac * 100:.0f} %")
            pct.set_width_chars(5)
            pct.set_xalign(1)
            row.add_suffix(pct)
            self.fs_group.add(row)
            self._fs_rows.append(row)

    def _show_drives(self, drv):
        for r in self._drive_rows:
            self.drive_group.remove(r)
        self._drive_rows = []
        if isinstance(drv, Exception) or drv is None:
            row = Adw.ActionRow(title=_("udisks2 is not available"),
                                subtitle=_("Without udisks2 TuxPilot can’t read drive health data."))
            self.drive_group.add(row)
            self._drive_rows.append(row)
            return
        for dv in drv:
            row = Adw.ExpanderRow(title=dv["model"] or _("Unknown drive"),
                                  subtitle=self._drive_summary(dv))
            row.set_use_markup(False)
            icon = ("drive-removable-media-symbolic" if dv["removable"] or dv["bus"] == "usb" else
                    "drive-harddisk-symbolic" if dv["rotational"] else "drive-harddisk-solidstate-symbolic")
            row.add_prefix(Gtk.Image(icon_name=icon))
            s = dv["smart"]
            if s is not None:
                status = Gtk.Label(label=_("SMART: problem") if s["failing"] else _("SMART: OK"),
                                   css_classes=["temp-value", "lvl-crit" if s["failing"] else "lvl-ok"],
                                   valign=Gtk.Align.CENTER)
                row.add_suffix(status)
            for title, value in self._drive_details(dv):
                r = info_row(title)
                r.value.set_label(value)
                row.add_row(r)
            self.drive_group.add(row)
            self._drive_rows.append(row)
        if not drv:
            row = Adw.ActionRow(title=_("No drives found"))
            self.drive_group.add(row)
            self._drive_rows.append(row)

    @staticmethod
    def _kind(dv):
        if dv["removable"] or dv["bus"] == "usb":
            return _("removable drive")
        return _("hard disk") if dv["rotational"] else _("SSD")

    @classmethod
    def _drive_summary(cls, dv):
        parts = [human_bytes(dv["size"]), cls._kind(dv)]
        s = dv["smart"]
        if s and s["temp"] is not None:
            parts.append(f"{num(s['temp'], 0)} °C")
        return "  ·  ".join(parts)

    @classmethod
    def _drive_details(cls, dv):
        rows = [(_("Capacity"), human_bytes(dv["size"])), (_("Type"), cls._kind(dv))]
        if dv["firmware"]:
            rows.append((_("Firmware"), dv["firmware"]))
        if dv["serial"]:
            rows.append((_("Serial number"), dv["serial"]))
        s = dv["smart"]
        if s is None:
            rows.append((_("Health (SMART)"), _("not available")))
            return rows
        if not s["updated"]:
            rows.append((_("Health (SMART)"), _("not read yet")))
            return rows
        rows.append((_("Health (SMART)"), _("problem detected") if s["failing"] else _("no problems")))
        if s["temp"] is not None:
            rows.append((_("Temperature"), f"{num(s['temp'], 0)} °C"))
        if s["hours"]:
            rows.append((_("Power-on time"), _("{hours} hours").format(hours=num(s["hours"], 0))))
        if s["bad_sectors"]:
            rows.append((_("Bad sectors"), str(s["bad_sectors"])))
        if s["attr_failing"]:
            rows.append((_("Failing attributes"), str(s["attr_failing"])))
        return rows


class NetworkPage:
    def __init__(self, win):
        self.win = win
        self.info = NetworkInfo()
        self._busy = False
        self._updating = False
        self._pending_until = 0
        page = Adw.PreferencesPage()

        tp = Adw.PreferencesGroup()
        self.graph = HistoryGraph(0, 64 << 10, series=2, auto=True)
        self.lbl_rx = Gtk.Label(css_classes=["numeric", "dim-label"], xalign=1)
        self.lbl_tx = Gtk.Label(css_classes=["numeric", "dim-label"], xalign=1)
        top = Gtk.Box(spacing=12)
        top.append(Gtk.Label(label=_("Throughput"), css_classes=["card-title"], xalign=0, hexpand=True))
        top.append(legend_dot(0))
        top.append(self.lbl_rx)
        top.append(legend_dot(1))
        top.append(self.lbl_tx)
        self.lbl_total = Gtk.Label(css_classes=["caption", "dim-label"], xalign=0)
        tp.add(card(top, self.graph, self.lbl_total))
        page.add(tp)

        self.wifi_group = Adw.PreferencesGroup(title=_("Wi-Fi"))
        self.sw_wifi = Adw.SwitchRow(title=_("Wi-Fi"), subtitle=_("Switch the wireless network on or off"))
        self.sw_wifi.add_prefix(Gtk.Image(icon_name="network-wireless-symbolic"))
        self.sw_wifi.connect("notify::active", self._on_wifi)
        self.sw_wifi.set_visible(False)
        self.wifi_group.add(self.sw_wifi)
        page.add(self.wifi_group)

        self.iface_group = Adw.PreferencesGroup(title=_("Connections"))
        page.add(self.iface_group)
        self._iface_rows = {}
        self._details = {}
        self.widget = page

    def update(self, d):
        net = d["net"]
        self.graph.push(net["rx"], net["tx"])
        self.lbl_rx.set_label(_("down {rate}").format(rate=human_rate(net["rx"])))
        self.lbl_tx.set_label(_("up {rate}").format(rate=human_rate(net["tx"])))
        tot_rx = sum(i["rx"] for i in net["ifaces"].values())
        tot_tx = sum(i["tx"] for i in net["ifaces"].values())
        self.lbl_total.set_label(_("since system start: {down} received, {up} sent").format(
            down=human_bytes(tot_rx), up=human_bytes(tot_tx)))
        self._sys = net["ifaces"]
        if self.win.stack.get_visible_child_name() == "network":
            self.on_shown()
        else:
            self._render()

    def on_shown(self):
        if not self._busy:
            self._busy = True
            run_in_thread(self.info.snapshot, self._apply)

    def _apply(self, details):
        self._busy = False
        if not isinstance(details, Exception):
            self._details = details
        self._render()

    def _render(self):
        sysd = getattr(self, "_sys", {})
        det = self._details or {}
        has_wifi = any(i["kind"] == "wifi" for i in sysd.values())
        self.wifi_group.set_visible(has_wifi)
        if has_wifi and det.get("nm") and det.get("wifi_enabled") is not None:
            self._updating = True
            self.sw_wifi.set_visible(True)
            if time.monotonic() > self._pending_until:
                self.sw_wifi.set_active(bool(det["wifi_enabled"]))
            self.sw_wifi.set_sensitive(det.get("wifi_hw", True))
            self.sw_wifi.set_subtitle(_("Switch the wireless network on or off") if det.get("wifi_hw", True)
                                      else _("Switched off by hardware"))
            self._updating = False
        else:
            self.sw_wifi.set_visible(False)
        if has_wifi and not det.get("nm"):
            self.wifi_group.set_description(_("Without NetworkManager only basic Wi-Fi data is available."))
        else:
            self.wifi_group.set_description("")

        names = list(sysd)
        if list(self._iface_rows) != names:
            for row in self._iface_rows.values():
                self.iface_group.remove(row)
            self._iface_rows = {}
            for name in names:
                row = Adw.ExpanderRow()
                icon = {"wifi": "network-wireless-symbolic", "ethernet": "network-wired-symbolic"}.get(
                    sysd[name]["kind"], "network-vpn-symbolic")
                row.add_prefix(Gtk.Image(icon_name=icon))
                row.rate = value_label()
                row.add_suffix(row.rate)
                row.detail_rows = []
                self.iface_group.add(row)
                self._iface_rows[name] = row
        if not names:
            self.iface_group.set_description(_("No network interfaces found"))
        else:
            self.iface_group.set_description("")
        for name, s in sysd.items():
            row = self._iface_rows[name]
            info = det.get("ifaces", {}).get(name, {})
            kind = {"wifi": _("Wi-Fi"), "ethernet": _("Ethernet"), "vpn": _("VPN")}[s["kind"]]
            up = s["state"] == "up" or info.get("state") == 100 or (s["kind"] == "vpn" and s["state"] == "unknown")
            title = f"{kind}  ·  {name}"
            if s["kind"] == "wifi" and info.get("ssid") and up:
                sub = _("Connected to “{ssid}”").format(ssid=info["ssid"])
                if info.get("signal") is not None:
                    sub += "  ·  " + _("Signal {pct} %").format(pct=info["signal"])
            elif up:
                sub = _("Connection active") + (f"  ·  {info['connection']}" if info.get("connection") else "")
            else:
                sub = _("No connection")
            row.set_title(title)
            row.set_subtitle(sub)
            row.rate.set_label("" if not up else "↓ " + human_rate(s["rate_rx"]) + "   ↑ " + human_rate(s["rate_tx"]))
            details = self._iface_details(s, info, up)
            if [r.get_title() for r in row.detail_rows] != [t for t, _v in details]:
                for r in row.detail_rows:
                    row.remove(r)
                row.detail_rows = []
                for t, _v in details:
                    r = info_row(t)
                    r.set_use_markup(False)
                    row.add_row(r)
                    row.detail_rows.append(r)
            for r, (_t, v) in zip(row.detail_rows, details):
                r.value.set_label(v)

    @staticmethod
    def _iface_details(s, info, up):
        rows = []
        if s["kind"] == "wifi" and up:
            if info.get("ssid"):
                rows.append((_("Network (SSID)"), info["ssid"]))
            if info.get("signal") is not None:
                rows.append((_("Signal strength"), f"{info['signal']} %"))
            if info.get("freq"):
                band = "2,4 GHz" if info["freq"] < 3000 else ("5 GHz" if info["freq"] < 5925 else "6 GHz")
                if LANG != "de":
                    band = band.replace(",", ".")
                rows.append((_("Frequency band"), f"{band}  ({info['freq']} MHz)"))
            if info.get("bitrate"):
                rows.append((_("Link speed"), f"{num(info['bitrate'], 0)} Mbit/s"))
        if s["kind"] == "ethernet" and up and s.get("speed") and s["speed"] > 0:
            rows.append((_("Link speed"), f"{num(s['speed'], 0)} Mbit/s"))
        for a in info.get("ipv4", []):
            rows.append((_("IPv4 address"), a))
        for a in info.get("ipv6", []):
            rows.append((_("IPv6 address"), a))
        if info.get("gw4"):
            rows.append((_("Gateway"), info["gw4"]))
        if info.get("dns"):
            rows.append((_("DNS servers"), ", ".join(info["dns"][:3])))
        if s.get("mac"):
            rows.append((_("MAC address"), s["mac"]))
        if s.get("driver"):
            rows.append((_("Driver"), s["driver"]))
        rows.append((_("Received / sent"), f"{human_bytes(s['rx'])} / {human_bytes(s['tx'])}"))
        return rows

    def _on_wifi(self, sw, _p):
        if self._updating:
            return
        on = sw.get_active()
        self._pending_until = time.monotonic() + 5

        def failed(e):
            self._pending_until = 0
            self.win.toast(_("Wi-Fi could not be switched: {error}").format(error=e.message))
            self._render()
        self.info.set_wifi(on, on_error=failed)
        self.win.toast(_("Wi-Fi is switching on …") if on else _("Wi-Fi is switching off …"))


class ControlsPage:
    def __init__(self, win):
        self.win = win
        page = Adw.PreferencesPage()
        self._last_user = {}
        self._updating = False

        g = Adw.PreferencesGroup(title=_("Lighting"),
                                 description=_("Set via systemd-logind, without any root privileges"))
        self.lights = []
        self.kbd = KeyboardLight.find()
        for title, icon, dev in ((_("Screen"), "display-brightness-symbolic", Backlight.find_display()),
                                 (_("Keyboard"), "keyboard-brightness-symbolic",
                                  self.kbd.backlight if self.kbd else None)):
            row = Adw.ActionRow(title=title)
            row.add_prefix(Gtk.Image(icon_name=icon))
            if dev and dev.max:
                scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
                scale.set_draw_value(False)
                scale.set_size_request(300, -1)
                scale.set_valign(Gtk.Align.CENTER)
                pct = value_label()
                pct.set_width_chars(5)
                pct.set_xalign(1)
                row.add_suffix(scale)
                row.add_suffix(pct)
                row.set_subtitle(dev.name)
                scale.connect("value-changed", self._on_scale, dev, pct)
                self.lights.append((dev, scale, pct))
            else:
                row.set_subtitle(_("Not found"))
            g.add(row)
        if self.kbd and self.kbd.rgb:
            self._add_color_row(g)
        page.add(g)

        g2 = Adw.PreferencesGroup(title=_("Power"))
        self.pp = PowerProfiles()
        self.pp_buttons = {}
        row = Adw.ActionRow(title=_("Power profile"))
        row.add_prefix(Gtk.Image(icon_name="power-profile-balanced-symbolic"))
        if self.pp.available and self.pp.profiles():
            box = Gtk.Box(css_classes=["linked"], valign=Gtk.Align.CENTER)
            first = None
            for p in self.pp.profiles():
                b = Gtk.ToggleButton(label=_(PROFILE_NAMES[p]) if p in PROFILE_NAMES else p)
                if first:
                    b.set_group(first)
                first = first or b
                b.connect("toggled", self._on_profile, p)
                box.append(b)
                self.pp_buttons[p] = b
            row.add_suffix(box)
            row.set_subtitle("power-profiles-daemon")
            self.pp.proxy.connect("g-properties-changed", lambda *_a: self._sync_profile())
            self._sync_profile()
        else:
            row.set_subtitle(self._power_hint())
            row.set_subtitle_selectable(True) if hasattr(row, "set_subtitle_selectable") else None
        g2.add(row)

        self.sw_awake = Adw.SwitchRow(title=_("Stay awake"),
                                      subtitle=_("Prevents screen lock and suspend while active"))
        self.sw_awake.add_prefix(Gtk.Image(icon_name="tuxpilot-coffee-symbolic"))
        self.sw_awake.connect("notify::active", self._on_awake)
        self._cookie = 0
        g2.add(self.sw_awake)
        page.add(g2)
        self.widget = page

    def _add_color_row(self, group):
        n = len(self.kbd.rgb_paths)
        row = Adw.ActionRow(title=_("Keyboard color"),
                            subtitle=(_("{n} lighting zones or keys, TuxPilot sets one color for all of them").format(n=n)
                                      if n > 1 else _("Asks for your password via polkit")))
        row.add_prefix(Gtk.Image(icon_name="tuxpilot-palette-symbolic"))
        self.color_btn = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False), valign=Gtk.Align.CENTER)
        cur = self.kbd.color()
        if cur:
            c = Gdk.RGBA()
            c.red, c.green, c.blue, c.alpha = cur[0] / 255, cur[1] / 255, cur[2] / 255, 1
            self.color_btn.set_rgba(c)
        apply = Gtk.Button(valign=Gtk.Align.CENTER, css_classes=["pill-small"])
        content = Gtk.Box(spacing=6)
        content.append(Gtk.Image(icon_name="tuxpilot-shield-symbolic"))
        content.append(Gtk.Label(label=_("Apply")))
        apply.set_child(content)
        apply.connect("clicked", self._on_color)
        row.add_suffix(self.color_btn)
        row.add_suffix(apply)
        group.add(row)

    def _on_color(self, btn):
        c = self.color_btn.get_rgba()
        argv = self.kbd.color_argv(round(c.red * 255), round(c.green * 255), round(c.blue * 255))
        try:
            proc = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_MERGE)
        except GLib.Error as exc:
            self.win.toast(_("Could not start: {error}").format(error=exc.message))
            return
        btn.set_sensitive(False)

        def done(p, res):
            btn.set_sensitive(True)
            try:
                p.communicate_utf8_finish(res)
            except GLib.Error:
                pass
            code = p.get_exit_status()
            if code == 0:
                self.win.toast(_("Keyboard color set"))
            elif code in (126, 127) and argv[0] == "pkexec":
                self.win.toast(_("Cancelled or not authorized"))
            else:
                self.win.toast(_("Could not set the keyboard color"))
        proc.communicate_utf8_async(None, None, done)

    @staticmethod
    def _power_hint():
        if service_active("tlp"):
            return _("TLP manages power, so the profiles are hidden here.")
        if service_active("tuned"):
            return _("tuned manages power. With tuned-ppd the profiles appear here.")
        return _("power-profiles-daemon is not running. Install it with: {command}").format(
            command=install_command("power-profiles-daemon"))

    def _on_scale(self, scale, dev, pct):
        pct.set_label(f"{scale.get_value():.0f} %")
        if self._updating:
            return
        self._last_user[dev.name] = time.monotonic()
        value = round(scale.get_value() / 100 * dev.max)
        if dev.subsystem == "backlight":
            value = max(value, 1)  # nie ganz schwarz
        dev.set(value, on_error=lambda e: self.win.toast(_("Could not set brightness: {error}").format(error=e)))

    def _on_profile(self, button, profile):
        if button.get_active() and not self._updating and self.pp.active() != profile:
            self.pp.set_active(profile, on_error=lambda e: self.win.toast(
                _("Switching the profile failed: {error}").format(error=e.message)))

    def _sync_profile(self):
        self._updating = True
        act = self.pp.active()
        if act in self.pp_buttons:
            self.pp_buttons[act].set_active(True)
        self._updating = False

    def _on_awake(self, sw, _p):
        app = self.win.get_application()
        if sw.get_active() and not self._cookie:
            self._cookie = app.inhibit(self.win, Gtk.ApplicationInhibitFlags.IDLE |
                                       Gtk.ApplicationInhibitFlags.SUSPEND, _("TuxPilot: Stay awake"))
            self.win.toast(_("Your laptop stays awake until you switch this off again"))
        elif not sw.get_active() and self._cookie:
            app.uninhibit(self._cookie)
            self._cookie = 0

    def update(self, _d):
        self._updating = True
        for dev, scale, pct in self.lights:
            if time.monotonic() - self._last_user.get(dev.name, 0) > 1.5:
                scale.set_value(dev.fraction() * 100)
                pct.set_label(f"{scale.get_value():.0f} %")
        self._updating = False


class ProcessPage:
    ROWS = 15

    def __init__(self, win):
        self.win = win
        self.sort = "cpu"
        page = Adw.PreferencesPage()
        self.group = Adw.PreferencesGroup(title=_("Processes"),
                                          description=_("CPU share of the total power of all cores"))
        sw = Gtk.Box(css_classes=["linked"], valign=Gtk.Align.CENTER)
        b_cpu = Gtk.ToggleButton(label="CPU", active=True)
        b_mem = Gtk.ToggleButton(label="RAM", group=b_cpu)
        b_cpu.connect("toggled", lambda b: b.get_active() and self._set_sort("cpu"))
        b_mem.connect("toggled", lambda b: b.get_active() and self._set_sort("rss"))
        sw.append(b_cpu)
        sw.append(b_mem)
        self.group.set_header_suffix(sw)
        self.rows = []
        for _i in range(self.ROWS):
            row = Adw.ActionRow(title="–")
            row.set_use_markup(False)
            lbl = value_label()
            lbl.set_width_chars(9)
            lbl.set_xalign(1)
            btn = Gtk.Button(icon_name="tuxpilot-stop-symbolic", valign=Gtk.Align.CENTER,
                             css_classes=["flat", "circular"], tooltip_text=_("End process"))
            row.add_suffix(lbl)
            row.add_suffix(btn)
            row.proc = None
            btn.connect("clicked", self._ask_kill, row)
            row.value, row.btn = lbl, btn
            self.group.add(row)
            self.rows.append(row)
        page.add(self.group)
        self.widget = page
        self._last = []

    def _set_sort(self, key):
        self.sort = key
        self._render()

    def update(self, d):
        self._last = d["procs"]
        self._render()

    def _render(self):
        procs = sorted(self._last, key=lambda p: p[self.sort], reverse=True)[:self.ROWS]
        for row, p in zip(self.rows, procs):
            row.proc = p
            row.set_visible(True)
            row.set_title(p["name"])
            row.set_subtitle(_("PID {pid} · {ram} RAM").format(pid=p["pid"], ram=human_bytes(p["rss"]))
                             if self.sort == "cpu" else
                             _("PID {pid} · {cpu} % CPU").format(pid=p["pid"], cpu=num(p["cpu"])))
            row.value.set_label(f"{num(p['cpu'])} %" if self.sort == "cpu" else human_bytes(p["rss"]))
            row.btn.set_sensitive(p["own"])
            row.btn.set_tooltip_text(_("End process") if p["own"] else _("Belongs to another user"))
        for row in self.rows[len(procs):]:
            row.set_visible(False)

    def _ask_kill(self, _btn, row):
        p = row.proc
        if not p:
            return
        heading = _("End “{name}”?").format(name=p["name"])
        body = _("PID {pid} receives a SIGTERM. Unsaved data in this program may be lost.").format(pid=p["pid"])
        dlg_cls = getattr(Adw, "AlertDialog", None)
        if dlg_cls:
            dlg = dlg_cls(heading=heading, body=body)
        else:
            dlg = Adw.MessageDialog(transient_for=self.win, heading=heading, body=body)
        dlg.add_response("cancel", _("Cancel"))
        dlg.add_response("kill", _("End"))
        dlg.set_response_appearance("kill", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_default_response("cancel")
        dlg.set_close_response("cancel")
        dlg.connect("response", self._on_kill_response, p)
        if dlg_cls:
            dlg.present(self.win)
        else:
            dlg.present()

    def _on_kill_response(self, _dlg, response, p):
        if response != "kill":
            return
        try:
            os.kill(p["pid"], signal.SIGTERM)
            self.win.toast(_("{name} (PID {pid}) has been ended").format(name=p["name"], pid=p["pid"]))
        except ProcessLookupError:
            self.win.toast(_("The process is no longer running"))
        except PermissionError:
            self.win.toast(_("No permission, the process belongs to another user"))


class MaintenancePage:
    JOURNAL = "/var/log/journal"

    def __init__(self, win):
        self.win = win
        self.backend = PackageBackend.detect()
        page = Adw.PreferencesPage()

        g = Adw.PreferencesGroup(title=_("Clean up"),
                                 description=_("Actions with a shield icon ask for your password via polkit"))
        refresh = Gtk.Button(icon_name="view-refresh-symbolic", css_classes=["flat"],
                             tooltip_text=_("Recalculate"), valign=Gtk.Align.CENTER)
        refresh.connect("clicked", lambda *_a: self.refresh())
        g.set_header_suffix(refresh)
        self.r_cache = self.r_cache2 = None
        if self.backend:
            clean = self.backend.clean_action()
            self.r_cache = self._action_row(_("Package cache"), "tuxpilot-package-symbolic",
                                            clean[1] if clean else _("Delete old versions"),
                                            lambda: self._run_backend(self.backend.clean_action(), self.r_cache))
            g.add(self.r_cache)
            clean2 = self.backend.clean2_action()
            if clean2 or isinstance(self.backend, PacmanBackend):
                title = clean2[0] if clean2 else _("Cache of uninstalled packages")
                label = clean2[3] if clean2 else _("Remove")
                self.r_cache2 = self._action_row(title, "tuxpilot-package-symbolic", label,
                                                 lambda: self._run_backend2(self.backend.clean2_action(),
                                                                            self.r_cache2))
                g.add(self.r_cache2)
        self.r_journal = self._action_row(_("System journal"), "tuxpilot-journal-symbolic",
                                          _("Shrink to 200 MB"), self._vacuum_journal)
        self.r_thumbs = self._action_row(_("Thumbnail cache"), "tuxpilot-image-symbolic",
                                         _("Empty"), self._clear_thumbs, privileged=False)
        g.add(self.r_journal)
        g.add(self.r_thumbs)
        self.r_flatpak = None
        if Flatpak.available():
            self.r_flatpak = self._action_row(_("Unused Flatpak runtimes"), "tuxpilot-package-symbolic",
                                              _("Remove"), self._clean_flatpak, privileged=False)
            g.add(self.r_flatpak)
        page.add(g)

        self.orphans = None
        if self.backend:
            desc = _("Installed as a dependency, but no longer needed by anything. "
                     "Please check the list before removing.")
            if self.backend.orphan_warning:
                desc += "\n" + self.backend.orphan_warning
            g2 = Adw.PreferencesGroup(title=_("Orphaned packages"), description=desc)
            self.orphans = Adw.ExpanderRow(title=_("Checking …"))
            self.orphans.add_prefix(Gtk.Image(icon_name="tuxpilot-package-symbolic"))
            copy = Gtk.Button(label=_("Copy command"), valign=Gtk.Align.CENTER, css_classes=["flat"])
            copy.connect("clicked", self._copy_orphan_cmd)
            self.orphans.add_suffix(copy)
            g2.add(self.orphans)
            page.add(g2)
        self._orphan_children = []
        self._flatpak_unused = {}

        self.widget = page
        self._loaded = False

    def _action_row(self, title, icon, label, cb, privileged=True):
        row = Adw.ActionRow(title=title, subtitle=_("Calculating …"))
        row.add_prefix(Gtk.Image(icon_name=icon))
        btn = Gtk.Button(valign=Gtk.Align.CENTER, css_classes=["pill-small"])
        content = Gtk.Box(spacing=6)
        if privileged:
            content.append(Gtk.Image(icon_name="tuxpilot-shield-symbolic"))
        content.append(Gtk.Label(label=label))
        btn.set_child(content)
        btn.connect("clicked", lambda *_a: cb())
        row.add_suffix(btn)
        row.btn = btn
        return row

    def ensure_loaded(self):
        if not self._loaded:
            self._loaded = True
            self.refresh()

    def refresh(self):
        backend = self.backend
        flatpak = self.r_flatpak is not None

        def gather():
            out = {}
            if backend:
                d = backend.cache_dir()
                if d:
                    out["cache"] = (dir_size(d), backend.cache_files(d))
                out["orphans"] = backend.orphans()
            out["journal"] = dir_size(self.JOURNAL) if os.path.isdir(self.JOURNAL) else None
            thumbs = os.path.join(GLib.get_user_cache_dir(), "thumbnails")
            out["thumbs"] = dir_size(thumbs) if os.path.isdir(thumbs) else 0
            if flatpak:
                out["flatpak"] = Flatpak.unused()
            return out

        run_in_thread(gather, self._show)

    def _show(self, out):
        if isinstance(out, Exception):
            self.win.toast(_("Error while calculating: {error}").format(error=out))
            return
        b = self.backend
        if b and self.r_cache:
            hint = b.clean_missing_hint()
            if "cache" in out:
                size, count = out["cache"]
                sub = ngettext("{size} in {n} package file", "{size} in {n} package files", count).format(
                    size=human_bytes(size), n=count)
                self.r_cache.set_subtitle(sub + (f" · {hint}" if hint else ""))
            else:
                self.r_cache.set_subtitle(_("No package cache found"))
            self.r_cache.btn.set_sensitive(b.clean_action() is not None and "cache" in out)
            if self.r_cache2:
                c2 = b.clean2_action()
                self.r_cache2.set_subtitle(hint if hint else (c2[1] if c2 else ""))
                if "cache" not in out:
                    self.r_cache2.set_subtitle(_("No package cache found"))
                self.r_cache2.btn.set_sensitive(c2 is not None and "cache" in out)

        j = out["journal"]
        self.r_journal.set_subtitle(_("{size} of logs").format(size=human_bytes(j)) if j is not None
                                    else _("No persistent journal"))
        self.r_journal.btn.set_sensitive(j is not None and shutil.which("journalctl") is not None)
        self.r_thumbs.set_subtitle(human_bytes(out["thumbs"]))
        self.r_thumbs.btn.set_sensitive(out["thumbs"] > 0)

        if self.r_flatpak is not None:
            self._flatpak_unused = out.get("flatpak", {})
            total = sum(len(v) for v in self._flatpak_unused.values())
            self.r_flatpak.set_subtitle(_("Nothing unused") if total == 0 else
                                        ngettext("{n} unused runtime or extension",
                                                 "{n} unused runtimes or extensions", total).format(n=total))
            self.r_flatpak.btn.set_sensitive(total > 0)

        if self.orphans is not None:
            for ch in self._orphan_children:
                self.orphans.remove(ch)
            self._orphan_children = []
            orph = out.get("orphans")
            if orph is None:
                self.orphans.set_title(_("Could not determine orphaned packages"))
                self.orphans.set_subtitle("")
                self.orphans.set_enable_expansion(False)
            elif not orph:
                self.orphans.set_title(_("No orphaned packages"))
                self.orphans.set_subtitle(_("All clean"))
                self.orphans.set_enable_expansion(False)
            else:
                self.orphans.set_enable_expansion(True)
                self.orphans.set_title(ngettext("{n} orphaned package", "{n} orphaned packages",
                                                len(orph)).format(n=len(orph)))
                self.orphans.set_subtitle(_("Expand to see the list"))
                for name in orph[:200]:
                    r = Adw.ActionRow(title=name)
                    r.set_use_markup(False)
                    self.orphans.add_row(r)
                    self._orphan_children.append(r)

    def _run(self, argv, ok_msg, btn=None, then=None):
        try:
            proc = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_MERGE)
        except GLib.Error as exc:
            self.win.toast(_("Could not start: {error}").format(error=exc.message))
            return
        if btn:
            btn.set_sensitive(False)

        def done(p, res):
            try:
                _ok, out, _err = p.communicate_utf8_finish(res)
            except GLib.Error as exc:
                self.win.toast(_("Error: {error}").format(error=exc.message))
                return
            code = p.get_exit_status()
            if code == 0:
                self.win.toast(ok_msg)
            elif code in (126, 127) and argv[0] == "pkexec":
                self.win.toast(_("Cancelled or not authorized"))
            else:
                last = (out or "").strip().splitlines()[-1:] or [_("Exit code {code}").format(code=code)]
                self.win.toast(_("Failed: {error}").format(error=last[0]))
            if then:
                then()
            else:
                self.refresh()

        proc.communicate_utf8_async(None, None, done)

    def _run_backend(self, action, row):
        if action:
            argv, _label, ok = action
            self._run(argv, ok, row.btn)

    def _run_backend2(self, action, row):
        if action:
            _title, _sub, argv, _label, ok = action
            self._run(argv, ok, row.btn)

    def _vacuum_journal(self):
        self._run(["pkexec", "journalctl", "--vacuum-size=200M"], _("Journal shrunk to 200 MB"),
                  self.r_journal.btn)

    def _clear_thumbs(self):
        path = os.path.join(GLib.get_user_cache_dir(), "thumbnails")

        def work():
            shutil.rmtree(path, ignore_errors=True)
            return True

        run_in_thread(work, lambda _r: (self.win.toast(_("Thumbnails deleted, they are recreated when needed")),
                                        self.refresh()))

    def _clean_flatpak(self):
        scopes = [s for s, refs in self._flatpak_unused.items() if refs]
        if not scopes:
            return
        self.r_flatpak.btn.set_sensitive(False)
        msg = _("Unused Flatpak runtimes removed")

        def next_scope(i=0):
            if i >= len(scopes):
                self.refresh()
                return
            self._run(["flatpak", "uninstall", scopes[i], "--unused", "-y", "--noninteractive"], msg,
                      then=lambda: next_scope(i + 1))
        next_scope()

    def _copy_orphan_cmd(self, _btn):
        cmd = self.backend.remove_command
        Gdk.Display.get_default().get_clipboard().set(cmd)
        self.win.toast(_("Copied: {command}").format(command=cmd))


# --------------------------------------------------------------------------- Fenster & App

CSS = """
.stat-card { padding: 16px 14px 14px 14px; }
.card-title { font-weight: 700; font-size: 0.92em; opacity: 0.8; }
.gauge-value { font-size: 23pt; font-weight: 800; }
.gauge-unit { font-size: 0.82em; opacity: 0.6; margin-top: -2px; }
.temp-value { font-weight: 700; }
.lvl-ok { color: @success_color; }
.lvl-warn { color: @warning_color; }
.lvl-hot { color: mix(@warning_color, @error_color, 0.5); }
.lvl-crit { color: @error_color; }
.pill-small { border-radius: 9999px; padding: 4px 14px; }
levelbar.fill-warn block.filled { background-color: @warning_bg_color; }
levelbar.fill-crit block.filled { background-color: @error_bg_color; }
flowboxchild { padding: 0; }
"""


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title=APP_NAME, default_width=1220, default_height=780)
        self.set_size_request(520, 480)
        self.config = load_config()
        self._last_heat_note = 0

        self.battery = Battery()
        self.gpu = IntelGpu.find()
        self.toasts = Adw.ToastOverlay()
        self.stack = Adw.ViewStack()
        self.toasts.set_child(self.stack)

        self.pages = {
            "overview": OverviewPage(self),
            "battery": BatteryPage(self),
            "thermal": ThermalPage(self),
            "storage": StoragePage(self),
            "network": NetworkPage(self),
            "controls": ControlsPage(self),
            "processes": ProcessPage(self),
            "maintenance": MaintenancePage(self),
        }
        for key, title, icon in (("overview", _("Overview"), "tuxpilot-gauge-symbolic"),
                                 ("battery", _("Battery"), "tuxpilot-battery-symbolic"),
                                 ("thermal", _("Thermals"), "tuxpilot-thermo-symbolic"),
                                 ("storage", _("Storage"), "tuxpilot-disk-symbolic"),
                                 ("network", _("Network"), "tuxpilot-network-symbolic"),
                                 ("controls", _("Controls"), "tuxpilot-sliders-symbolic"),
                                 ("processes", _("Processes"), "tuxpilot-list-symbolic"),
                                 ("maintenance", _("Cleanup"), "tuxpilot-broom-symbolic")):
            self.stack.add_titled_with_icon(self.pages[key].widget, key, title, icon)
        self.stack.connect("notify::visible-child-name", self._on_page)
        start = os.environ.get("TUXPILOT_PAGE")  # nur für Screenshots und Tests
        if start in self.pages:
            self.stack.set_visible_child_name(start)

        header = Adw.HeaderBar()
        self.switcher = Adw.ViewSwitcher(stack=self.stack, policy=Adw.ViewSwitcherPolicy.WIDE)
        header.set_title_widget(self.switcher)
        menu = Gio.Menu()
        langs = Gio.Menu()
        langs.append(_("System Default"), "win.language::system")
        langs.append("Deutsch", "win.language::de")
        langs.append("English", "win.language::en")
        menu.append_submenu(_("Language"), langs)
        sec = Gio.Menu()
        sec.append(_("About TuxPilot"), "app.about")
        sec.append(_("Quit"), "app.quit")
        menu.append_section(None, sec)
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu,
                                       tooltip_text=_("Main Menu"), primary=True))
        self.header = header

        act = Gio.SimpleAction.new_stateful("language", GLib.VariantType.new("s"),
                                            GLib.Variant("s", self.config.get("language", "system")))
        act.connect("change-state", self._on_language)
        self.add_action(act)

        self.switcher_bar = Adw.ViewSwitcherBar(stack=self.stack)
        tv = Adw.ToolbarView()
        tv.add_top_bar(header)
        tv.set_content(self.toasts)
        tv.add_bottom_bar(self.switcher_bar)
        self.set_content(tv)

        if hasattr(Adw, "Breakpoint"):
            bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 1160sp"))
            bp.connect("apply", lambda *_a: (header.set_title_widget(Adw.WindowTitle(title=APP_NAME)),
                                             self.switcher_bar.set_reveal(True)))
            bp.connect("unapply", lambda *_a: (header.set_title_widget(self.switcher),
                                               self.switcher_bar.set_reveal(False)))
            self.add_breakpoint(bp)

        self.cpu = CpuSampler()
        self.procs = ProcSampler()
        self.disk = DiskSampler()
        self.net = NetSampler()
        self.cpu.sample()
        self.procs.sample()
        self.disk.sample()
        self.net.sample()
        GLib.timeout_add(400, self._tick_once)
        self._timer = GLib.timeout_add_seconds(TICK_SECONDS, self._tick)
        self.connect("close-request", self._on_close)

    def toast(self, text):
        t = Adw.Toast(title=GLib.markup_escape_text(text), timeout=4)
        self.toasts.add_toast(t)

    def _on_language(self, act, value):
        lang = value.get_string()
        if lang == self.config.get("language", "system"):
            return
        act.set_state(value)
        self.config["language"] = lang
        save_config(self.config)
        target = lang if lang in SUPPORTED_LANGS else system_language()
        t = translation_for(target) if target != "en" else gettext.NullTranslations()
        self.toast(t.gettext("Restart TuxPilot to switch the language."))

    def _on_page(self, *_a):
        name = self.stack.get_visible_child_name()
        if name == "maintenance":
            self.pages["maintenance"].ensure_loaded()
        elif name in ("storage", "network"):
            self.pages[name].on_shown()

    def _on_close(self, *_a):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        return False

    def collect(self):
        temps, fans = Hwmon.scan()
        return {
            "sys": system_info(), "temps": temps, "fans": fans, "cpu_temp": Hwmon.cpu_temp(temps),
            "cpufreq": cpufreq_info(), "gpu": self.gpu.snapshot() if self.gpu else None,
            "cpu": self.cpu.sample(), "mem": memory_info(), "bat": self.battery.snapshot(),
            "procs": self.procs.sample(), "disk": self.disk.sample(), "net": self.net.sample(),
        }

    def _tick_once(self):
        self._tick()
        return False

    def _tick(self):
        d = self.collect()
        for key in ("overview", "battery", "thermal", "storage", "network", "controls", "processes"):
            try:
                self.pages[key].update(d)
            except Exception as exc:  # noqa: BLE001 – eine kaputte Seite soll nicht alles stoppen
                print(f"[TuxPilot] error on page {key}: {exc!r}", file=sys.stderr)
        self._heat_check(d["cpu_temp"])
        return True

    def _heat_check(self, t):
        cfg = self.config
        if not cfg["heat_warning"] or t is None or t < cfg["heat_threshold"]:
            return
        if time.monotonic() - self._last_heat_note < 300:
            return
        self._last_heat_note = time.monotonic()
        n = Gio.Notification.new(_("CPU at {temp} °C").format(temp=f"{t:.0f}"))
        n.set_body(_("Your laptop is getting very hot right now. A look at the process list shows who is to blame."))
        n.set_priority(Gio.NotificationPriority.HIGH)
        n.set_default_action("app.show-processes")
        self.get_application().send_notification("tuxpilot-heat", n)


class TuxPilotApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS
                         if hasattr(Gio.ApplicationFlags, "DEFAULT_FLAGS") else Gio.ApplicationFlags.FLAGS_NONE)
        GLib.set_application_name(APP_NAME)
        self.win = None
        for name, cb, accels in (("quit", lambda *_a: self.quit(), ["<primary>q"]),
                                 ("about", self._about, []),
                                 ("show-processes", self._show_processes, [])):
            act = Gio.SimpleAction.new(name, None)
            act.connect("activate", cb)
            self.add_action(act)
            if accels:
                self.set_accels_for_action(f"app.{name}", accels)

    def do_startup(self):
        Adw.Application.do_startup(self)
        provider = Gtk.CssProvider()
        if hasattr(provider, "load_from_string"):
            provider.load_from_string(CSS)
        else:
            provider.load_from_data(CSS.encode())
        display = Gdk.Display.get_default()
        Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        theme = Gtk.IconTheme.get_for_display(display)
        for d in (os.path.join(HERE, "icons"), os.path.join(GLib.get_user_data_dir(), "tuxpilot", "icons")):
            if os.path.isdir(d):
                theme.add_search_path(d)

    def do_activate(self):
        if not self.win:
            self.win = MainWindow(self)
        self.win.present()

    def _show_processes(self, *_a):
        self.activate()
        self.win.stack.set_visible_child_name("processes")

    def _about(self, *_a):
        kw = dict(application_name=APP_NAME, application_icon=APP_ID, version=VERSION,
                  developer_name="Frankie & Claudia",
                  comments=_("Control center for Linux laptops with Intel processors: battery and charge limit, "
                             "thermals, brightness, power profiles, processes and system maintenance. "
                             "A spin-off of MacPilot."),
                  website="https://github.com/netlusche/TuxPilot",
                  translator_credits=_("translator-credits"),
                  license_type=Gtk.License.MIT_X11)
        if hasattr(Adw, "AboutDialog"):
            Adw.AboutDialog(**kw).present(self.win)
        else:
            Adw.AboutWindow(transient_for=self.win, **kw).present()


def diagnose():
    print(_("{app} {version} – diagnostics (sysfs: {sys})").format(app=APP_NAME, version=VERSION, sys=SYS) + "\n")
    info = system_info()
    dev = device_info()
    cpu = cpu_info()
    nf = _("not found")
    print(_("Device:   {model}").format(model=info["model"]))
    raw = dev["raw"]
    print("          DMI: " + " / ".join(f"{k}={raw[k] or '–'}" for k in
                                         ("sys_vendor", "product_name", "product_version", "board_name")))
    print(_("System:   {distro}, kernel {kernel}").format(distro=info["distro"], kernel=info["kernel"]))
    print(_("Language: {lang}").format(lang=LANG))
    print(f"libadwaita {Adw.get_major_version()}.{Adw.get_minor_version()}, "
          f"GTK {Gtk.get_major_version()}.{Gtk.get_minor_version()}\n")

    print(_("Processor: {model} ({vendor}, {n} threads)").format(
        model=cpu["model"] or nf, vendor=cpu["vendor"] or "?", n=cpu["threads"]))
    if cpu["vendor"] and not cpu["intel"]:
        print("          " + _("Not an Intel processor, TuxPilot is built for Intel laptops."))
    f = cpufreq_info()
    print(_("cpufreq:   driver {driver}, status {status}, governor {governor}").format(
        driver=f["driver"] or nf, status=f["pstate"] or "–", governor=f["governor"] or "–"))
    if f["min_ghz"] and f["max_ghz"]:
        print("          " + _("range {min} to {max} GHz, turbo {turbo}").format(
            min=num(f["min_ghz"], 2), max=num(f["max_ghz"], 2),
            turbo="–" if f["turbo"] is None else (_("on") if f["turbo"] else _("off"))))
    print(_("EPP:       {epp}  (available: {choices})").format(epp=f["epp"] or nf,
                                                              choices=" ".join(f["epp_choices"]) or "–"))
    gpu = IntelGpu.find()
    if gpu:
        g = gpu.snapshot()
        print(_("Graphics:  {driver} on {card}, now {act} MHz (requested {cur}), range {min} to {max} MHz").format(
            driver=g["driver"], card=g["card"], act=g["act"], cur=g["cur"], min=g["min"], max=g["max"]))
        print(f"          {gpu.freq_dir}")
    else:
        print(_("Graphics:  {state}").format(state=_("no readable Intel graphics (i915/xe) found")))

    b = Battery()
    print("\n" + _("Battery:  {path}").format(path=b.path or nf))
    if b.path:
        s = b.snapshot()
        if s.get("health"):
            print("          " + _("{capacity} %, {status}, health {health} %, cycles {cycles}").format(
                capacity=s.get("capacity"), status=s.get("status"), health=num(s["health"]),
                cycles=s.get("cycles") or "–"))
        cc = ChargeControl(b.path)
        snap = cc.snapshot()
        for name, have, value in (("charge_control_end_threshold", cc.has_end, snap["end"]),
                                  ("charge_control_start_threshold", cc.has_start, snap["start"]),
                                  ("charge_types", cc.has_types, " ".join(snap["types"]) +
                                   (f" (active: {snap['type']})" if snap["type"] else ""))):
            print(f"          {name:<31} {value if have else nf}")
        print("          " + _("Charge limit service: {state}").format(
            state=_("installed") if ChargeControl.persistent() else _("not installed")))
        mgr = ChargeControl.manager()
        if mgr:
            print("          " + _("Managed by: {service}").format(service=mgr))

    temps, fans = Hwmon.scan()
    print("\n" + _("hwmon chips:"))
    for h, chip, driver in Hwmon.hwmon_chips():
        print(f"  {h:<9} {chip:<18} {driver}")
    zones = Hwmon.thermal_zones()
    if zones:
        print(_("Thermal zones: {zones}").format(zones=", ".join(f"{z['chip']} {num(z['c'])} °C" for z in zones)))
    print("\n" + _("Temperature sensors: {n}").format(n=len(temps)))
    for t in temps:
        title, sub = Hwmon.pretty_temp(t)
        print(f"  {t['c']:6.1f} °C  {title} ({sub})")
    print("\n" + _("Fans: {n}").format(n=len(fans)))
    for i, fan in enumerate(fans):
        print(f"  {fan['rpm']:5d} {rpm_unit()}  {Hwmon.pretty_fan(fan, i, len(fans))}  "
              f"(min {fan['min']}, max {fan['max']})")
    tux = tuxedo_status()
    if tux["modules"] or tux["io"] or "TUXEDO" in (dev["vendor"] or ""):
        print(_("TUXEDO drivers: {modules}, /dev/tuxedo_io {io}").format(
            modules=", ".join(tux["modules"]) or _("not loaded"), io=_("present") if tux["io"] else _("missing")))
        if tux["io"] and not fans:
            print("  " + _("Fan speeds are only available via ioctl (tuxedo_io), TuxPilot doesn’t use that."))

    d = Backlight.find_display()
    k = KeyboardLight.find()
    print("\n" + _("Display backlight:  {path}").format(path=d.path if d else nf))
    print(_("Keyboard backlight: {path}").format(path=k.backlight.path if k else nf))
    if k:
        print("  " + ngettext("{n} LED, ", "{n} LEDs, ", len(k.paths)).format(n=len(k.paths)) +
              (_("RGB ({channels}), color {color}").format(channels=" ".join(k.channels()), color=k.color())
               if k.rgb else _("single color")))
    pp = PowerProfiles()
    if pp.available:
        print(_("Power profiles:     {profiles}, active: {active}").format(profiles=", ".join(pp.profiles()),
                                                                          active=pp.active()))
    else:
        print(_("Power profiles:     {hint}").format(hint=ControlsPage._power_hint()))
    backend = PackageBackend.detect()
    print("\n" + _("Distribution family: {family}").format(family=distro_family() or "–"))
    print(_("Package manager:     {name}").format(name=backend.name if backend else nf))
    print(_("Flatpak:             {state}").format(state=_("yes") if Flatpak.available() else _("no")))
    drv = drives()
    print("\n" + _("udisks2:             {state}").format(
        state=_("not available") if drv is None else ngettext("{n} drive", "{n} drives", len(drv)).format(n=len(drv))))
    for dv in drv or []:
        sm = dv["smart"]
        health = _("no SMART data") if not sm or not sm["updated"] else (
            _("SMART: problem") if sm["failing"] else _("SMART: OK"))
        print(f"  {dv['model'] or '?'}  ({human_bytes(dv['size'])}, {health})")
    for fs in filesystems():
        print(f"  {fs['mount']:<14} {human_bytes(fs['free']):>10} / {human_bytes(fs['total']):<10} "
              f"{fs['device']} ({fs['fstype']})")
    ni = NetworkInfo()
    print("\n" + _("NetworkManager:      {state}").format(state=_("yes") if ni.nm_available() else _("no")))
    for name, kind in NetSampler.interfaces():
        print(f"  {name:<12} {kind}")


def main():
    setup_language(load_config().get("language", "system"))
    if "--diagnose" in sys.argv:
        diagnose()
        return 0
    if "--version" in sys.argv:
        print(f"{APP_NAME} {VERSION}")
        return 0
    app = TuxPilotApp()
    return app.run([a for a in sys.argv if not a.startswith("--diagnose")])


if __name__ == "__main__":
    sys.exit(main())
