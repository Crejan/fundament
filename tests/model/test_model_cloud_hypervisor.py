"""A rented VM that carries guests is the tunnel hub with Proxmox installed on its Debian image:
the host has no console, so what it must be is refused at load."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError, role_list
from fundament_model.bindings import Refusal, bind_proxmox
from fundament_model.entities import PHASES

HUB = "anchor1"
FIREWALL = "fundament.cloud.cloud_hub_firewall"
INSTALL = "fundament.virt.proxmox_install"
PINNING = "fundament.network.interface_pinning"


def _hub(copy, classes=("cloud-hub", "hypervisor"), extra=None) -> None:
    """The example site's tunnel anchor as a rented VM that is the hub and a Proxmox node."""
    copy.write(f"hosts/{HUB}.yml", {
        "kind": "cloud_vm", "os": "debian-12", "classes": list(classes),
        "interfaces": [{"name": "eth0", "type": "ethernet", "mac": "02:00:00:00:0a:01"},
                       {"name": "wgn", "type": "wireguard", "listen_port": 51820}],
        "placement": {"provider": "cloudy", "account": "svc", "instance_type": "small-2",
                      "location": "eu-1", "image": {"template": "debian"},
                      "os_volume": {"size": 20}},
        **(extra or {})})


def _fails(copy, expected: str) -> None:
    with pytest.raises(ModelError, match=re.escape(expected)):
        copy.load()


def test_the_hubs_firewall_stands_before_proxmox_is_installed(copy):
    _hub(copy)
    roles = role_list(copy.load(), HUB)
    order = [r.role for r in roles]
    phase = {r.role: PHASES.index(r.phase) for r in roles}
    assert order.index(FIREWALL) < order.index(INSTALL)
    assert phase[FIREWALL] < phase[INSTALL]
    # A rented VM with guests and no hub firewall would be Proxmox on the open internet.
    _hub(copy, classes=("hypervisor",))
    _fails(copy, f"cloud_vm {HUB}: carries guests on Proxmox but runs no {FIREWALL}")


def test_a_proxmox_install_leaves_the_providers_network_as_it_was(copy):
    _hub(copy)
    site = copy.load()
    host = site.hosts[HUB]
    assert not host.network_managed
    assert PINNING not in {r.role for r in role_list(site, HUB)}
    node = bind_proxmox(site, HUB)
    assert node["proxmox_network_managed"] is False
    _hub(copy, extra={"network_managed": True})
    _fails(copy, f"cloud_vm {HUB}: network_managed is the provider's to keep")


def test_a_cloud_hub_resolves_the_sites_names_through_its_own_resolver(copy):
    _hub(copy)
    resolver = ("hub-resolver:\n  type: dns\n  provided_by: {host: %s}\n"
                "  params: {upstreams: %s}\n")
    copy.append("services.yml", resolver % (HUB, "[203.0.113.53]"))
    assert bind_proxmox(copy.load(), HUB)["proxmox_dns_servers"] == ["127.0.0.1", "203.0.113.53"]
    # Unbound starts in phase service: a file naming loopback alone leaves apt without a resolver.
    copy.replace("services.yml", "upstreams: [203.0.113.53]", "upstreams: []")
    assert isinstance(bind_proxmox(copy.load(), HUB)["proxmox_dns_servers"], Refusal)


def test_a_proxmox_install_judges_the_address_base_writes_for_the_nodes_name(copy):
    from fundament_model.bindings import bind_base, bind_proxmox_install

    _hub(copy)
    site = copy.load()
    written = bind_base(site, HUB)["base_hosts_address"]
    assert written != "" and not isinstance(written, Refusal)
    assert bind_proxmox_install(site, HUB)["proxmox_install_hosts_address"] == written


def test_a_rented_vms_provider_port_holds_no_model_address(copy):
    _hub(copy)
    assert not [f for f in copy.load().findings if "a public segment" in f]
    # The provider's port stated as an attachment on a public segment, with a placeholder.
    _hub(copy, extra={"default_route": "uplink"})
    copy.append("attachments/uplink.yml", "3: {owner: anchor1, interface: eth0, static: true}\n")
    found = [f for f in copy.load().findings if "a public segment" in f]
    assert len(found) == 1
    assert f"cloud_vm {HUB}: interface eth0 holds an attachment on segment uplink" in found[0]
    # Naming the port in default_route, with no attachment, is the supported form.
    copy.replace("attachments/uplink.yml", "3: {owner: anchor1, interface: eth0, static: true}\n",
                 "")
    _hub(copy, extra={"default_route": "eth1"})
    host = copy.data(f"hosts/{HUB}.yml")
    host["interfaces"].append({"name": "eth1", "type": "ethernet", "mac": "02:00:00:00:0a:02"})
    copy.write(f"hosts/{HUB}.yml", host)
    assert not [f for f in copy.load().findings if "a public segment" in f]
