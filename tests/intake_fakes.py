"""Stand-ins for intake: a lease source and a BMC that answer from tables (a helper module:
every test directory has a conftest, so `from conftest import` resolves to whichever loaded
first)."""

from __future__ import annotations

import json
import urllib.error
from pathlib import Path

from fundament_intake.leases import Lease, Probe, Snapshot

SITES = Path(__file__).resolve().parent / "model" / "fixtures" / "sites"
NOW = 1_800_000_000


class FakeSource:
    name = "fw.admin.example.org"

    def __init__(self, leases=(), reservations=(), probes=None):
        self.snap = Snapshot(tuple(leases), tuple(reservations), "csv")
        self.probes = probes or {}
        self.closed = False

    def snapshot(self, now):
        return self.snap

    def probe(self, ips):
        return {ip: self.probes.get(ip, Probe(False, False, False)) for ip in ips}

    def close(self):
        self.closed = True


def lease(ip, mac, age=60, hostname=""):
    return Lease(ip, mac, hostname, NOW - age + 3600, 3600)


class FakeBmc:
    """A BMC as a table of Redfish paths; one login works. `connect` hands out clients."""

    def __init__(self, tree, user="admin", password="secret", root_ips=()):
        self.tree, self.user, self.password = tree, user, password
        self.root_ips = set(root_ips)
        self.calls = []

    def connect(self, ip, user=None, password=None):
        return FakeClient(self, ip, user, password)


class FakeClient:
    def __init__(self, bmc, ip, user, password):
        self.bmc, self.ip, self.user, self.password = bmc, ip, user, password

    def _check(self, path):
        if path == "/redfish/v1":
            if self.ip not in self.bmc.root_ips:
                raise OSError("no route")
            return
        if (self.user, self.password) != (self.bmc.user, self.bmc.password):
            raise urllib.error.HTTPError(path, 401, "Unauthorized", {}, None)

    def get(self, path):
        self._check(path)
        if path not in self.bmc.tree:
            raise urllib.error.HTTPError(path, 404, "Not Found", {}, None)
        return json.loads(json.dumps(self.bmc.tree[path]))

    def request(self, method, path, body=None, headers=None):
        self._check(path)
        self.bmc.calls.append((method, path, body))
        return {}, {}

    def members(self, path):
        return [m["@odata.id"] for m in self.get(path).get("Members", [])]

    def system(self):
        path = self.members("/redfish/v1/Systems")[0]
        return path, self.get(path), None

    def logs_in(self):
        try:
            self.get("/redfish/v1/Systems")
        except urllib.error.HTTPError:
            return False
        return True


def coll(*paths):
    return {"Members": [{"@odata.id": p} for p in paths]}


def bmc_tree(bmc_mac, nics, cpu="Example CPU 16", model="ES-1100", board_serial="BRD-0001",
             boot_macs=()):
    """A machine: its system, manager, chassis with one add-in card, and boot options."""
    s = "/redfish/v1/Systems/Self"
    tree = {
        "/redfish/v1": {"RedfishVersion": "1.11.0", "Oem": {"Vendor": {"MACAddress": bmc_mac}}},
        "/redfish/v1/Systems": coll(s),
        s: {"Manufacturer": "Example Systems", "Model": model, "SerialNumber": "Default string",
            "BiosVersion": "1.0", "ProcessorSummary": {"Model": cpu},
            "Processors": {"@odata.id": s + "/Processors"},
            "EthernetInterfaces": {"@odata.id": s + "/EthernetInterfaces"},
            "PowerState": "Off",
            "Boot": {"BootOptions": {"@odata.id": s + "/BootOptions"},
                     "BootOrder": [f"Boot000{i}" for i in range(len(boot_macs))]}},
        s + "/Processors": coll(s + "/Processors/0"),
        s + "/Processors/0": {"Model": cpu},
        s + "/EthernetInterfaces": coll(*(f"{s}/EthernetInterfaces/{i}" for i, _ in nics)),
        s + "/BootOptions": coll(*(f"{s}/BootOptions/{i}" for i in range(len(boot_macs)))),
        "/redfish/v1/Managers": coll("/redfish/v1/Managers/Self"),
        "/redfish/v1/Managers/Self": {"EthernetInterfaces": {
            "@odata.id": "/redfish/v1/Managers/Self/EthernetInterfaces"}},
        "/redfish/v1/Managers/Self/EthernetInterfaces": coll("/redfish/v1/Managers/Self/E/0"),
        "/redfish/v1/Managers/Self/E/0": {"Id": "0", "MACAddress": bmc_mac},
        "/redfish/v1/Chassis": coll("/redfish/v1/Chassis/Self"),
        "/redfish/v1/Chassis/Self": {"Model": model,
                                     "Oem": {"ExampleOem": {"BoardSerial": board_serial}},
                                     "PCIeDevices": {"@odata.id": "/redfish/v1/Chassis/Self/P"}},
        "/redfish/v1/Chassis/Self/P": coll("/redfish/v1/Chassis/Self/P/00_41_00"),
        "/redfish/v1/Chassis/Self/P/00_41_00": {
            "Id": "00_41_00", "Manufacturer": "Example", "Model": "Example 2-port NIC",
            "Links": {"PCIeFunctions": [{"@odata.id": "/redfish/v1/Chassis/Self/P/F0"}]}},
        "/redfish/v1/Chassis/Self/P/F0": {"Links": {"EthernetInterfaces": [
            {"@odata.id": f"{s}/EthernetInterfaces/{i}"} for i, _ in nics
            if i.startswith("Offboard")]}},
        "/redfish/v1/AccountService": {"AccountLockoutThreshold": 5},
    }
    for i, mac in nics:
        tree[f"{s}/EthernetInterfaces/{i}"] = {"Id": i, "PermanentMACAddress": mac}
    for i, mac in enumerate(boot_macs):
        tree[f"{s}/BootOptions/{i}"] = {
            "BootOptionReference": f"Boot000{i}", "DisplayName": f"UEFI PXE IPv4 port {i}",
            "UefiDevicePath": f"PciRoot(0x0)/MAC({mac.replace(':', '').upper()},0x1)/IPv4(0.0.0.0)"}
    return tree
