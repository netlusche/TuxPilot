#!/usr/bin/env python3
"""Hardware tests for TuxPilot against the test profiles in tests/profiles (no real hardware needed).

Usage: tools/test.py          data checks for every profile, plus --diagnose in English and German
       tools/test.py --gui    additionally open every page of every profile under Xvfb (needs Xvfb, dbus-daemon)
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
PY = sys.executable

# Runs inside a fresh interpreter with TUXPILOT_SYSFS pointing at the profile, then prints a JSON report.
PROBE = r'''
import json, os, subprocess, sys
sys.path.insert(0, sys.argv[1])
import tuxpilot as t
t.setup_language("en")
temps, fans = t.Hwmon.scan()
bat = t.Battery()
cc = t.ChargeControl(bat.path)
kbd = t.KeyboardLight.find()
gpu = t.IntelGpu.find()
out = {
    "name": t.device_info()["name"], "cpu": t.cpu_info(), "cpufreq": t.cpufreq_info(),
    "cpu_temp": t.Hwmon.cpu_temp(temps), "fans": len(fans),
    "temp_titles": [t.Hwmon.pretty_temp(x)[0] for x in temps],
    "gpu": gpu.snapshot() if gpu else None, "cc_available": cc.available, "cc": cc.snapshot(),
    "kbd": None if kbd is None else {"paths": len(kbd.paths), "rgb": kbd.rgb, "color": kbd.color(),
                                     "main": kbd.backlight.name},
    "tuxedo": t.tuxedo_status(), "bat": bat.snapshot(),
}
action = sys.argv[2] if len(sys.argv) > 2 else ""
if action == "charge":
    args = json.loads(sys.argv[3])
    argv = cc.apply_argv(**args)
    out["argv0"] = argv[0]
    out["rc"] = subprocess.run(argv).returncode
    out["cc_after"] = cc.snapshot()
elif action == "color" and kbd:
    argv = kbd.color_argv(255, 120, 0)
    out["rc"] = subprocess.run(argv).returncode
    out["color_after"] = kbd.color()
print(json.dumps(out))
'''

failures = []


def check(cond, what):
    print(("  ok   " if cond else "  FAIL ") + what)
    if not cond:
        failures.append(what)


def build(profile, root):
    subprocess.run([PY, os.path.join(HERE, "mkprofile.py"), profile, root], check=True, stdout=subprocess.DEVNULL)
    return os.path.join(root, "sys")


def probe(sysdir, *args):
    env = dict(os.environ, TUXPILOT_SYSFS=sysdir, LANGUAGE="en",
               XDG_CONFIG_HOME=os.path.join(os.path.dirname(sysdir), "config"))
    r = subprocess.run([PY, "-c", PROBE, REPO, *args], capture_output=True, text=True, env=env)
    if r.returncode != 0:
        print(r.stderr)
        raise SystemExit("probe failed")
    return json.loads(r.stdout.strip().splitlines()[-1])


def diagnose(sysdir, lang):
    env = dict(os.environ, TUXPILOT_SYSFS=sysdir, LANGUAGE=lang,
               XDG_CONFIG_HOME=os.path.join(os.path.dirname(sysdir), "config"))
    r = subprocess.run([PY, os.path.join(REPO, "tuxpilot.py"), "--diagnose"], capture_output=True, text=True, env=env)
    return r.returncode, r.stdout + r.stderr


def profile_path(name):
    return os.path.join(REPO, "tests/profiles", name + ".json")


def test_tuxedo(tmp):
    print("tuxedo-n150cu (real structure)")
    s = build(profile_path("tuxedo-n150cu"), os.path.join(tmp, "tux"))
    r = probe(s)
    check(r["name"] == "TUXEDO N150CU", f"device name: {r['name']}")
    check(r["cpu"]["intel"] and r["cpu"]["pretty"] == "Intel Core i7-10510U", f"cpu: {r['cpu']['pretty']}")
    check(r["cpu"]["threads"] == 8, "8 threads")
    check(r["cpu_temp"] == 52.0, f"CPU temperature from coretemp package: {r['cpu_temp']}")
    check(r["fans"] == 0, "no fans")
    check(r["temp_titles"][:1] == ["ACPI zone"] and "CPU core 4" in r["temp_titles"]
          and "Platform controller (PCH)" in r["temp_titles"] and "Wi-Fi" in r["temp_titles"], "sensor names")
    check(r["cpufreq"]["driver"] == "intel_pstate" and r["cpufreq"]["epp"] == "balance_performance", "cpufreq + EPP")
    check(r["cpufreq"]["turbo"] is True, "turbo on")
    check(r["gpu"] and r["gpu"]["driver"] == "i915" and r["gpu"]["act"] == 300 and r["gpu"]["max"] == 1150, "i915")
    check(not r["cc_available"], "no charge limit")
    check(r["kbd"] is None, "no keyboard light without tuxedo-drivers")
    check(r["bat"]["cycles"] is None, "cycle_count 0 is shown as not reported")
    check(not r["tuxedo"]["io"] and not r["tuxedo"]["modules"], "tuxedo drivers not loaded")


def test_tuxedo_drivers(tmp):
    print("tuxedo-n150cu-drivers (hypothetical)")
    s = build(profile_path("tuxedo-n150cu-drivers"), os.path.join(tmp, "tuxd"))
    r = probe(s, "color")
    check(r["kbd"]["rgb"] and r["kbd"]["paths"] == 3 and r["kbd"]["main"] == "rgb:kbd_backlight", "RGB keyboard, 3 zones")
    check(r["kbd"]["color"] == [0, 150, 255], f"color read: {r['kbd']['color']}")
    check(r["rc"] == 0 and r["color_after"] == [255, 120, 0], "color written to all zones")
    zones = [open(os.path.join(s, "class/leds", n, "multi_intensity")).read().strip()
             for n in ("rgb:kbd_backlight", "rgb:kbd_backlight_1", "rgb:kbd_backlight_2")]
    check(zones == ["255 120 0"] * 3, "every zone has the new color")
    check(r["tuxedo"]["io"] and "tuxedo_keyboard" in r["tuxedo"]["modules"], "tuxedo_io detected")
    check(r["gpu"]["act"] == 0, "graphics idle (RC6)")
    check(r["fans"] == 0, "still no fans in hwmon")


def test_thinkpad(tmp):
    print("thinkpad-x1-carbon-gen13 (simulated)")
    s = build(profile_path("thinkpad-x1-carbon-gen13"), os.path.join(tmp, "tp"))
    r = probe(s)
    check(r["name"] == "Lenovo ThinkPad X1 Carbon Gen 13", f"device name: {r['name']}")
    check(r["fans"] == 1, "1 fan via thinkpad hwmon")
    check("CPU core 8" in r["temp_titles"] and "CPU core 17" not in r["temp_titles"], "hybrid cores numbered 1–8")
    check("ThinkPad embedded controller 2" in r["temp_titles"], "unlabeled EC sensors numbered")
    check(r["gpu"]["driver"] == "xe" and r["gpu"]["act"] == 1450 and r["gpu"]["min"] == 400, "xe graphics")
    check(r["cc_available"] and r["cc"]["end"] == 80 and r["cc"]["start"] == 75, "thresholds 75/80")
    check(r["bat"]["cycles"] == 87, "87 cycles")
    r = probe(s, "charge", json.dumps({"end": 60, "start": 50}))
    check(r["argv0"] == "/bin/sh" and r["rc"] == 0, "apply without pkexec on a fake /sys")
    check(r["cc_after"]["end"] == 60 and r["cc_after"]["start"] == 50, "lowered to 50/60")
    r = probe(s, "charge", json.dumps({"end": 95, "start": 85}))
    check(r["rc"] == 0 and r["cc_after"]["end"] == 95 and r["cc_after"]["start"] == 85, "raised to 85/95")
    # persistence: with the service installed the same call writes the config
    os.makedirs(os.path.join(tmp, "tp/etc/systemd/system"), exist_ok=True)
    open(os.path.join(tmp, "tp/etc/systemd/system/tuxpilot-charge-limit.service"), "w").close()
    r = probe(s, "charge", json.dumps({"end": 80, "start": 75}))
    conf = open(os.path.join(tmp, "tp/etc/tuxpilot/charge-limit.conf")).read()
    check(r["rc"] == 0 and conf == "BAT0 charge_control_start_threshold 75\nBAT0 charge_control_end_threshold 80\n",
          "config for the restart written")


def test_dell(tmp):
    print("dell-latitude-7450 (simulated)")
    s = build(profile_path("dell-latitude-7450"), os.path.join(tmp, "dell"))
    r = probe(s)
    check(r["name"] == "Dell Latitude 7450", f"device name: {r['name']}")
    check(r["fans"] == 0, "no fans")
    check(r["cc"]["type"] == "Custom" and "Adaptive" in r["cc"]["types"], "charge_types parsed")
    check(r["kbd"] and not r["kbd"]["rgb"] and r["kbd"]["main"] == "dell::kbd_backlight", "white keyboard light")
    r = probe(s, "charge", json.dumps({"ctype": "Standard"}))
    check(r["rc"] == 0 and open(os.path.join(s, "class/power_supply/BAT0/charge_types")).read() == "Standard",
          "charging mode written")


def test_non_intel(tmp):
    print("non-Intel CPU")
    s = build(profile_path("tuxedo-n150cu"), os.path.join(tmp, "amd"))
    p = os.path.join(tmp, "amd/proc/cpuinfo")
    open(p, "w").write("processor\t: 0\nvendor_id\t: AuthenticAMD\nmodel name\t: AMD Ryzen 7 7840U\n")
    r = probe(s)
    check(r["cpu"]["vendor"] == "AuthenticAMD" and not r["cpu"]["intel"], "AMD detected as not Intel")
    code, out = diagnose(s, "en")
    check(code == 0 and "Not an Intel processor" in out, "--diagnose warns")


def test_diagnose(tmp):
    print("--diagnose in English and German")
    for name in ("tuxedo-n150cu", "tuxedo-n150cu-drivers", "thinkpad-x1-carbon-gen13", "dell-latitude-7450"):
        s = build(profile_path(name), os.path.join(tmp, "diag-" + name))
        for lang in ("en", "de"):
            code, out = diagnose(s, lang)
            check(code == 0 and "Traceback" not in out, f"{name} ({lang})")
    code, out = diagnose(os.path.join(tmp, "diag-tuxedo-n150cu-drivers/sys"), "de")
    check("Lüfterdrehzahlen gibt es nur per ioctl" in out, "German tuxedo_io hint")


def test_gui():
    print("GUI under Xvfb, every page of every profile")
    pages = ("overview", "battery", "thermal", "storage", "network", "controls", "processes", "maintenance")
    for name in ("tuxedo-n150cu", "tuxedo-n150cu-drivers", "thinkpad-x1-carbon-gen13", "dell-latitude-7450"):
        for page in pages:
            with tempfile.TemporaryDirectory() as tmp:
                r = subprocess.run([os.path.join(HERE, "run-profile.sh"), name, "--screenshot", page,
                                    os.path.join(tmp, "s.png"), "--wait", "4"],
                                   capture_output=True, text=True, env=dict(os.environ, PYTHON=PY))
                check(r.returncode == 0, f"{name} / {page}" + ("" if r.returncode == 0 else "\n" + r.stderr[-800:]))


def main(argv):
    with tempfile.TemporaryDirectory() as tmp:
        for test in (test_tuxedo, test_tuxedo_drivers, test_thinkpad, test_dell, test_non_intel, test_diagnose):
            test(tmp)
    if "--gui" in argv:
        test_gui()
    print(f"\n{len(failures)} failure(s)" if failures else "\nall tests passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
