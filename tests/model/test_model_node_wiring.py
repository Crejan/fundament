"""The wiring guards of a node whose interfaces file the proxmox role writes."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError

# A second NIC and a bridge for the public segment beside the fixture hypervisor's inside bridges.
OUTSIDE = """  - {name: lan1, type: ethernet, mac: "02:00:00:00:01:09"}
  - {name: vmbr4, type: bridge}
"""
ON_OUTSIDE = "5: {owner: hv1, interface: vmbr4, static: true}\n"


def fails(copy, expected: str) -> None:
    with pytest.raises(ModelError, match=re.escape(expected)):
        copy.load()


def wired(copy, *interfaces: str) -> None:
    copy.replace("hosts/hv1.yml", "routes:\n", OUTSIDE + "".join(interfaces) + "routes:\n")
    copy.append("attachments/uplink.yml", ON_OUTSIDE)


def test_the_outside_on_a_bridge_of_its_own_loads(copy):
    wired(copy, "  - {name: vlan50, type: vlan, parent: lan1, bridge: vmbr4}\n")
    copy.load()


def test_outside_and_inside_share_no_nic(copy):
    wired(copy, "  - {name: vlan50, type: vlan, parent: lan0, bridge: vmbr4}\n")
    fails(copy, "bridges vmbr4 (public) and vmbr0 share the port lan0")


def test_outside_and_inside_never_share_a_bridge(copy):
    copy.append("attachments/uplink.yml", "6: {owner: hv1, interface: vmbr2, static: true}\n")
    fails(copy, "bridge vmbr2 carries a public segment and another kind")


def test_a_port_is_used_once(copy):
    copy.replace("hosts/hv1.yml", "  - {name: bmc",
                 '  - {name: bond8, type: bond, members: [lan0], mac: "02:00:00:00:01:07"}\n'
                 '  - {name: bond9, type: bond, members: [lan0], mac: "02:00:00:00:01:08"}\n'
                 "  - {name: bmc")
    fails(copy, "interface lan0 is used by bridge vmbr0 and bond bond8 and bond bond9; a port "
                "has one master")


def test_a_node_interface_holds_one_address(copy):
    copy.append("attachments/guest.yml", "5: {owner: hv1, interface: vmbr2, static: true}\n")
    fails(copy, "interface vmbr2 has attachments on office, guest")
