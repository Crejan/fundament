"""The guests of a cloud hub, whichever manager carries them: a published port admits its stated
sources and nothing else, and a guest leaves only through the host's NAT."""

from __future__ import annotations

import pytest

from fundament_model.bindings import bind_cloud_hub_firewall, bind_incus_host, bind_proxmox

OFFICE = {"192.0.2.64/26"}


def _hub(copy) -> None:
    """The example site's node as a cloud hub: the forward of the log sink through it, from the
    office segment, and the host-only backend bridge it gateways."""
    copy.replace("hosts/hv1.yml", "classes: [hypervisor, rack-server]",
                 "classes: [hypervisor, rack-server, cloud-hub]")


def _incus(copy) -> None:
    """The same forward, through a host that carries its guests on Incus."""
    copy.replace("hosts/anchor1.yml", "classes: [managed]", "classes: [managed, incus-host]")
    copy.replace("services.yml", "via: hv1, segment: admin, port: 16514,",
                 "via: anchor1, segment: admin, port: 16514,")


@pytest.mark.parametrize("manager", ["proxmox", "incus"])
def test_a_published_guest_port_is_reachable_only_from_its_stated_sources(copy, manager):
    """The forward states the office as its source. On a Proxmox hub every row is a DNAT that takes
    that source alone, so any other source is not translated and meets the hub's own default
    drop; on Incus the limit chain names the same source. The site's flows are the same, only the
    host's class differs."""
    if manager == "proxmox":
        _hub(copy)
        rows = bind_proxmox(copy.load(), "hv1")["proxmox_nat"]["forwards"]
        stated = {row["source"] for row in rows}
    else:
        _incus(copy)
        rows = bind_incus_host(copy.load(), "anchor1")["incus_host_forward_limits"]
        stated = {s for row in rows for s in row["sources"]}
    assert rows and stated == OFFICE


def test_a_cloud_hubs_guests_reach_out_only_through_the_hosts_nat(copy):
    """The guests' bridge prefix is masqueraded out of the host's default route, and what leaves
    the prefix by any other interface is dropped: one prefix and one interface in both rules, and
    the hub's own firewall (never Proxmox's) holds the drop."""
    _hub(copy)
    site = copy.load()
    (masquerade,) = bind_proxmox(site, "hv1")["proxmox_nat"]["masquerade"]
    egress = bind_cloud_hub_firewall(site, "hv1")["cloud_hub_firewall_guest_egress"]
    assert egress == [{"source": masquerade["source"],
                       "out_interface": masquerade["out_interface"]}]
    assert masquerade["source"] == "198.51.100.0/26"
    assert not masquerade["out_interface"].startswith("!")
