#!/usr/bin/env python3
"""Build a fake root (sys/, proc/, dev/, etc/) from a test profile in tests/profiles/*.json.

Usage: tools/mkprofile.py tests/profiles/tuxedo-n150cu.json OUTDIR
Then:  TUXPILOT_SYSFS=OUTDIR/sys ./tuxpilot.py --diagnose
"""
import json
import os
import shutil
import sys


def write(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"{value}\n")


def link_driver(sysdir, dev_dir, driver, bus="platform"):
    """dev_dir/driver → sys/bus/<bus>/drivers/<driver> (the target exists so the link resolves)."""
    target = os.path.join(sysdir, "bus", bus, "drivers", driver)
    os.makedirs(target, exist_ok=True)
    os.makedirs(dev_dir, exist_ok=True)
    link = os.path.join(dev_dir, "driver")
    if not os.path.lexists(link):
        os.symlink(os.path.relpath(target, dev_dir), link)


def build(profile, out):
    if os.path.exists(out):
        shutil.rmtree(out)
    s = os.path.join(out, "sys")

    for k, v in profile.get("dmi", {}).items():
        write(os.path.join(s, "class/dmi/id", k), v)

    cpu = profile["cpu"]
    blocks = []
    for n in range(cpu["threads"]):
        blocks.append(f"processor\t: {n}\nvendor_id\t: {cpu['vendor']}\nmodel name\t: {cpu['model']}\n")
        pol = os.path.join(s, f"devices/system/cpu/cpu{n}/cpufreq")
        f = cpu.get("cpufreq", {})
        for k, v in f.items():
            if k != "cur_mhz":
                write(os.path.join(pol, k), v)
        cur = f.get("cur_mhz", [1800])
        write(os.path.join(pol, "scaling_cur_freq"), int(cur[n % len(cur)]) * 1000)
    write(os.path.join(out, "proc/cpuinfo"), "\n".join(blocks))
    for k, v in cpu.get("intel_pstate", {}).items():
        write(os.path.join(s, "devices/system/cpu/intel_pstate", k), v)

    for i, h in enumerate(profile.get("hwmon", [])):
        d = os.path.join(s, f"class/hwmon/hwmon{i}")
        write(os.path.join(d, "name"), h["name"])
        if h.get("driver"):
            link_driver(s, os.path.join(d, "device"), h["driver"], h.get("bus", "platform"))
        for j, t in enumerate(h.get("temps", []), 1):
            write(os.path.join(d, f"temp{j}_input"), int(t["c"] * 1000))
            if t.get("label"):
                write(os.path.join(d, f"temp{j}_label"), t["label"])
        for j, fan in enumerate(h.get("fans", []), 1):
            write(os.path.join(d, f"fan{j}_input"), fan["rpm"])
            for k in ("min", "max", "label"):
                if k in fan:
                    write(os.path.join(d, f"fan{j}_{k}"), fan[k])

    for i, z in enumerate(profile.get("thermal_zones", [])):
        d = os.path.join(s, f"class/thermal/thermal_zone{i}")
        write(os.path.join(d, "type"), z["type"])
        write(os.path.join(d, "temp"), int(z["c"] * 1000))

    for name, attrs in profile.get("power_supply", {}).items():
        for k, v in attrs.items():
            write(os.path.join(s, "class/power_supply", name, k), v)

    for name, attrs in profile.get("leds", {}).items():
        for k, v in attrs.items():
            write(os.path.join(s, "class/leds", name, k), v)
    for name, attrs in profile.get("backlight", {}).items():
        for k, v in attrs.items():
            write(os.path.join(s, "class/backlight", name, k), v)

    for card, c in profile.get("drm", {}).items():
        d = os.path.join(s, "class/drm", card)
        write(os.path.join(d, "device/vendor"), c.get("vendor", "0x8086"))
        link_driver(s, os.path.join(d, "device"), c["driver"], "pci")
        base = d if c["driver"] == "i915" else os.path.join(d, "device/tile0/gt0/freq0")
        for k, v in c.get("freq", {}).items():
            write(os.path.join(base, k), v)

    for name, n in profile.get("net", {}).items():
        d = os.path.join(s, "class/net", name)
        for k, v in (("operstate", n.get("state", "up")), ("address", n.get("mac", "00:00:00:00:00:00")),
                     ("statistics/rx_bytes", n.get("rx", 0)), ("statistics/tx_bytes", n.get("tx", 0))):
            write(os.path.join(d, k), v)
        if n.get("kind") == "wifi":
            os.makedirs(os.path.join(d, "wireless"), exist_ok=True)
        if n.get("driver"):
            link_driver(s, os.path.join(d, "device"), n["driver"], "pci")

    for m in profile.get("modules", []):
        os.makedirs(os.path.join(s, "module", m), exist_ok=True)
    for name in profile.get("dev", []):
        write(os.path.join(out, "dev", name), "")
    for rel, text in profile.get("etc", {}).items():
        write(os.path.join(out, "etc", rel), text)


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    with open(argv[0], encoding="utf-8") as f:
        profile = json.load(f)
    build(profile, argv[1])
    print(os.path.join(argv[1], "sys"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
