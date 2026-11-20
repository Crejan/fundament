"""The chain end to end against the fixture, with a lease source, a BMC and a store as
stand-ins: discover, name, adopt (plan, apply), the DHCP items the narrowed network
converge writes, the arm's boot set, the out-of-band boot to the network."""

import json

from intake_fakes import NOW, FakeBmc, FakeSource, bmc_tree, lease

from fundament_intake import adopt, boot, discover, names
from fundament_intake.leases import Probe
from fundament_intake.plan import apply_plan
from fundament_model import load_site
from fundament_model.netboot import boot_hosts, boot_set

BMC_IP, BMC_MAC = "192.0.2.50", "02:00:00:00:0a:10"
LAN0, LAN1 = "02:00:00:00:0a:0e", "02:00:00:00:0a:0f"
NICS = [("Onboard_1", LAN0), ("Onboard_2", LAN1), ("Offboard_1_0", "02:00:00:00:0c:01")]
FACTORY = "# cartons on the shelf\nSN-0001: {user: admin, password: carton-one}\n" \
          "SN-0002: {user: admin, password: carton-two}  # the new box\n"


class Store:
    def __init__(self):
        self.values = {}

    def put(self, ref, data, kind=None, replace=False):
        assert replace or ref not in self.values
        self.values[ref] = data

    def delete(self, ref):
        self.values.pop(ref, None)


def test_discover_name_adopt_converge_arm_boot(site_dir):
    site = load_site(site_dir)
    source = FakeSource([lease(BMC_IP, BMC_MAC, age=600)], (),
                        {BMC_IP: Probe(True, True, True)})
    found = discover.discover(site, source, NOW)
    assert [(c.ip, c.kind) for c in found.candidates] == [(BMC_IP, "bmc")]

    name = names.next_name(site)
    bmc = FakeBmc(bmc_tree(BMC_MAC, NICS, boot_macs=(LAN1, LAN0)), password="carton-two",
                  root_ips={BMC_IP})
    events = []
    deps = adopt.Deps(source, lambda: FACTORY, lambda host: False, connect=bmc.connect,
                      sleep=lambda s: None, now=NOW, fru=lambda ip, login: None,
                      facts_dir=site_dir.parent)
    result = adopt.adopt(site_dir, site, deps, cls="workstation", os_key="debian-12",
                         emit=events.append)
    plan = result.plan
    assert plan.data["host"] == name == "vega" and plan.data["serial"] == "SN-0002"
    assert plan.data["os"] == {"segment": "admin", "index": 2, "address": "192.0.2.2",
                               "interface": "lan0", "mac": LAN0}
    assert [f.path for f in plan.files] == ["hosts/vega.yml", "attachments/admin.yml"]
    assert "carton-two" not in json.dumps(plan.to_dict())  # no password in the plan's data
    assert any(e.kind == "identified" for e in events)
    reservations = plan.data["dhcp_items"]["reservation"]
    assert {r["fields"]["hw_address"] for r in reservations} == {LAN0, BMC_MAC}
    assert "fundament play" in plan.next_steps[1] and "opnsense_converge_owner=vega" in \
        plan.next_steps[1]

    store = Store()
    apply_plan(plan, open_store=lambda d: store)
    assert json.loads(store.values["host/vega/bmc-login"]) == {
        "user": "admin", "password": "carton-two", "serial": "SN-0002"}
    rest = store.values["site/bmc/factory"].decode()
    assert "SN-0002" not in rest and "# cartons on the shelf" in rest

    site = load_site(site_dir)
    host = site.hosts["vega"]
    assert host.serial == "SN-0002" and host.board_serial == "BRD-0001"
    assert [i.name for i in host.interfaces] == ["lan0", "lan1", "port0", "bmc"]
    assert "vega" in boot_hosts(site) and boot_set(site, "vega") == [LAN0]

    # A second run finds the BMC adopted and plans nothing.
    again = adopt.adopt(site_dir, site, deps, cls="workstation", os_key="debian-12")
    assert again.adopted_as == "vega" and again.plan is None

    done = boot.boot(site, "vega", "pxe", [{"user": "admin", "password": "carton-two"}],
                     connect=bmc.connect)
    assert done.via == "redfish" and done.boot_next == "Boot0001"
    patch, reset = bmc.calls
    assert patch[2]["Boot"]["BootNext"] == "Boot0001" and reset[2] == {"ResetType": "On"}
