#!/usr/bin/env python3
"""Fake system services for testing TuxPilot without real hardware.

Runs on the bus in DBUS_SYSTEM_BUS_ADDRESS (start a private dbus-daemon first, see tools/run-profile.sh)
and provides power-profiles-daemon, systemd-logind (SetBrightness), NetworkManager and udisks2.
SetBrightness writes into the fake sysfs, so the brightness sliders work end to end.

Usage: tools/fake_dbus.py PROFILE.json SYSDIR [--animate]
"""
import json
import os
import random
import sys

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

V = GLib.Variant
NM = "org.freedesktop.NetworkManager"
NMP = "/org/freedesktop/NetworkManager"


def aasv(items):
    return V("aa{sv}", [{k: v for k, v in d.items()} for d in items])


def build_objects(profile, sysdir):
    """{bus name: {path: {interface: {property: [Variant, writable]}}}}"""
    dbus = profile.get("dbus", {})
    services = {}
    if dbus.get("power_profiles", True):
        profiles = [{"Profile": V("s", p), "Driver": V("s", "intel_pstate")}
                    for p in ("power-saver", "balanced", "performance")]
        services["org.freedesktop.UPower.PowerProfiles"] = {
            "/org/freedesktop/UPower/PowerProfiles": {
                "org.freedesktop.UPower.PowerProfiles": {
                    "ActiveProfile": [V("s", dbus.get("active_profile", "balanced")), True],
                    "Profiles": [aasv(profiles), False],
                    "PerformanceDegraded": [V("s", ""), False],
                }}}
    services["org.freedesktop.login1"] = {"/org/freedesktop/login1/session/auto": {"org.freedesktop.login1.Session": {}}}

    wifi = [n for n, d in profile.get("net", {}).items() if d.get("kind") == "wifi"]
    nm = {NMP: {NM: {"WirelessEnabled": [V("b", True), True], "WirelessHardwareEnabled": [V("b", True), False],
                     "Devices": [V("ao", [f"{NMP}/Devices/{i + 1}" for i in range(len(wifi))]), False]}},
          f"{NMP}/DnsManager": {f"{NM}.DnsManager": {"Configuration": [aasv([]), False]}}}
    for i, name in enumerate(wifi, 1):
        dev, ac, ap = f"{NMP}/Devices/{i}", f"{NMP}/ActiveConnection/{i}", f"{NMP}/AccessPoint/{i}"
        ip4, ip6 = f"{NMP}/IP4Config/{i}", f"{NMP}/IP6Config/{i}"
        nm[dev] = {f"{NM}.Device": {"Interface": [V("s", name), False], "DeviceType": [V("u", 2), False],
                                    "State": [V("u", 100), False], "Driver": [V("s", "iwlwifi"), False],
                                    "ActiveConnection": [V("o", ac), False], "Ip4Config": [V("o", ip4), False],
                                    "Ip6Config": [V("o", ip6), False]},
                   f"{NM}.Device.Wireless": {"Bitrate": [V("u", 866700), False], "ActiveAccessPoint": [V("o", ap), False]}}
        nm[ac] = {f"{NM}.Connection.Active": {"Id": [V("s", "Heimnetz"), False]}}
        nm[ap] = {f"{NM}.AccessPoint": {"Ssid": [V("ay", b"Heimnetz"), False], "Strength": [V("y", 78), False],
                                        "Frequency": [V("u", 5180), False]}}
        nm[ip4] = {f"{NM}.IP4Config": {
            "AddressData": [aasv([{"address": V("s", "192.168.178.42"), "prefix": V("u", 24)}]), False],
            "Gateway": [V("s", "192.168.178.1"), False],
            "NameserverData": [aasv([{"address": V("s", "192.168.178.1")}]), False]}}
        nm[ip6] = {f"{NM}.IP6Config": {
            "AddressData": [aasv([{"address": V("s", "2001:db8::42"), "prefix": V("u", 64)}]), False],
            "Gateway": [V("s", ""), False], "NameserverData": [aasv([]), False]}}
    services[NM] = nm
    services["org.freedesktop.UDisks2"] = {"/org/freedesktop/UDisks2": {"org.freedesktop.DBus.ObjectManager": {}}}
    return services


DRIVES = {
    "/org/freedesktop/UDisks2/drives/Samsung_SSD_980_PRO_1TB": {
        "org.freedesktop.UDisks2.Drive": {
            "Vendor": V("s", ""), "Model": V("s", "Samsung SSD 980 PRO 1TB"), "Size": V("t", 1000204886016),
            "Serial": V("s", "S5GXNX0T123456"), "Revision": V("s", "5B2QGXA7"), "RotationRate": V("i", 0),
            "Removable": V("b", False), "ConnectionBus": V("s", "")},
        "org.freedesktop.UDisks2.NVMe.Controller": {
            "SmartUpdated": V("t", 1764340000), "SmartTemperature": V("q", 314), "SmartPowerOnHours": V("t", 4210),
            "SmartCriticalWarning": V("as", [])},
    }}

METHODS = {
    "org.freedesktop.login1.Session": '<method name="SetBrightness"><arg type="s" direction="in"/>'
                                      '<arg type="s" direction="in"/><arg type="u" direction="in"/></method>',
    "org.freedesktop.DBus.ObjectManager": '<method name="GetManagedObjects">'
                                          '<arg type="a{oa{sa{sv}}}" direction="out"/></method>',
}


class FakeServices:
    def __init__(self, profile, sysdir):
        self.sysdir = sysdir
        self.services = build_objects(profile, sysdir)
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        self.pending = set(self.services)
        for name, objects in self.services.items():
            for path, ifaces in objects.items():
                for iface, props in ifaces.items():
                    xml = f'<node><interface name="{iface}">{METHODS.get(iface, "")}'
                    for prop, (value, writable) in props.items():
                        access = "readwrite" if writable else "read"
                        xml += f'<property name="{prop}" type="{value.get_type_string()}" access="{access}"/>'
                    xml += "</interface></node>"
                    info = Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0]
                    self.bus.register_object(path, info, self._method, self._get, self._set)
            Gio.bus_own_name_on_connection(self.bus, name, Gio.BusNameOwnerFlags.NONE, self._acquired, None)

    def _acquired(self, _conn, name):
        self.pending.discard(name)
        if not self.pending:
            print("READY", flush=True)

    def _props(self, path, iface):
        for objects in self.services.values():
            if path in objects and iface in objects[path]:
                return objects[path][iface]
        return {}

    def _get(self, _conn, _sender, path, iface, prop):
        return self._props(path, iface)[prop][0]

    def _set(self, conn, _sender, path, iface, prop, value):
        props = self._props(path, iface)
        props[prop][0] = value
        conn.emit_signal(None, path, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                         V("(sa{sv}as)", (iface, {prop: value}, [])))
        return True

    def _method(self, _conn, _sender, _path, iface, method, params, invocation):
        if method == "SetBrightness":
            subsystem, name, value = params.unpack()
            target = os.path.join(self.sysdir, "class", subsystem, os.path.basename(name), "brightness")
            try:
                with open(target, "w") as f:
                    f.write(str(value))
            except OSError as exc:
                invocation.return_dbus_error("org.freedesktop.DBus.Error.Failed", str(exc))
                return
            invocation.return_value(None)
        elif method == "GetManagedObjects":
            invocation.return_value(V("(a{oa{sa{sv}}})", (DRIVES,)))
        else:
            invocation.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", method)


def animate(sysdir):
    """Small changes to temperatures, fans and graphics frequency, so the graphs look alive."""
    files = []
    for root, _dirs, names in os.walk(os.path.join(sysdir, "class")):
        for n in names:
            if n.endswith("_input") or n in ("act_freq", "gt_act_freq_mhz", "gt_cur_freq_mhz", "cur_freq"):
                p = os.path.join(root, n)
                try:
                    base = int(open(p).read().strip())
                except (OSError, ValueError):
                    continue
                if base > 0:
                    files.append((p, base))

    counters = []
    for root, _dirs, names in os.walk(os.path.join(sysdir, "class/net")):
        for n in names:
            if n in ("rx_bytes", "tx_bytes"):
                counters.append(os.path.join(root, n))

    def tick():
        for p, base in files:
            spread = 0.06 if "temp" in p else 0.12
            with open(p, "w") as f:
                f.write(str(max(1, int(base * (1 + random.uniform(-spread, spread))))))
        for p in counters:  # Netzwerkzähler laufen weiter, damit Durchsatz entsteht
            value = int(open(p).read().strip() or 0)
            step = random.randint(40_000, 900_000) if p.endswith("rx_bytes") else random.randint(5_000, 120_000)
            with open(p, "w") as f:
                f.write(str(value + step))
        return True
    GLib.timeout_add(700, tick)


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    with open(argv[0], encoding="utf-8") as f:
        profile = json.load(f)
    FakeServices(profile, argv[1])
    if "--animate" in argv:
        animate(argv[1])
    GLib.MainLoop().run()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
