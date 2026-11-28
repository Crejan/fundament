"""A travelling node's roaming uplink: the fence admits nothing new from the uplink, `away` hands
the home port to it, and the block loads only where it can hold. The rendered files are the roles'
own templates through Ansible's templar, with the fixture node's bound values."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest
import yaml

from fundament_model import ModelError, load_site
from fundament_model.bindings import bind_roaming_uplink, proxmox_network

ROOT = Path(__file__).resolve().parents[2]
ROLES = ROOT / "collections/ansible_collections/fundament"
ROLE = ROLES / "network/roles/roaming_uplink"
SITES = ROOT / "tests/model/fixtures/sites"
NODE = "hv2"


def _template(path: Path, variables: dict) -> str:
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar, trust_as_template

    return Templar(loader=DataLoader(), variables=variables).template(
        trust_as_template(path.read_text()))


def _render(name: str, site=None, **extra) -> str:
    defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
    bound = bind_roaming_uplink(site or load_site(SITES / "example-two"), NODE)
    return _template(ROLE / "templates" / name, {**defaults, **bound, **extra})


def _chain(table: str, name: str) -> list[str]:
    body = re.search(rf"chain {name} {{\n(.*?)\n\t}}", table, re.S).group(1)
    return [line.strip() for line in body.splitlines()[1:]]


def test_roaming_uplink_admits_nothing_inbound():
    """From the uplink's group only replies and DHCP answers come in, and only replies are
    forwarded; the table replaces itself alone and never flushes the ruleset."""
    table = _render("uplink-fence.nft.j2")
    group = "iifgroup 77"
    assert [r for r in _chain(table, "input") if r.startswith(group)] == [
        f"{group} ct state established,related accept",
        f"{group} meta nfproto ipv4 udp sport 67 udp dport 68 accept",
        f"{group} drop"]
    assert [r for r in _chain(table, "forward") if r.startswith(group)] == [
        f"{group} ct state established,related accept", f"{group} drop"]
    assert not [line for line in table.splitlines()
                if "flush" in line and not line.lstrip().startswith("#")]
    assert table.index("delete table inet fundament_uplink") < table.index(
        "table inet fundament_uplink {")


@pytest.mark.parametrize("away", [False, True])
def test_away_hands_the_home_port_to_the_uplink(tmp_path, away):
    """Away, the home default route's bridge renders port-less, still ignoring its routes
    without carrier, its port has no stanza, and the wired match no longer leaves the port out;
    at home all three stay."""
    shutil.copytree(SITES / "example-two", tmp_path / "example-two")
    host = tmp_path / "example-two/hosts/hv2.yml"
    if away:
        host.write_text(host.read_text().replace("wireless: true}", "wireless: true, away: true}"))
    site = load_site(tmp_path / "example-two")
    interfaces = _template(ROLES / "virt/roles/proxmox/templates/interfaces.j2",
                           {"proxmox_network": proxmox_network(site, NODE)})
    bridge = re.search(r"^iface vmbr0 .*?(?=^\S|\Z)", interfaces, re.M | re.S).group(0)
    assert "ignore_routes_with_linkdown=1" in bridge
    assert ("bridge-ports none" if away else "bridge-ports lan0") in bridge
    assert bool(re.search(r"^iface lan0 ", interfaces, re.M)) is not away
    wired = _render("uplink.network.j2", site, item={"kind": "wired", "metric": 1})
    assert bool(re.search(r"^Name=!.*\blan0\b", wired, re.M)) is not away


@pytest.mark.parametrize(("rel", "old", "new", "problem"), [
    ("hosts/hv1.yml", "network_managed: false\n",
     "network_managed: false\nroaming_uplink: {wired: true}\n",
     "only on a node whose /etc/network/interfaces fundament.virt.proxmox writes"),
    ("hosts/hv1.yml", "network_managed: false\n", "roaming_uplink: {wired: true}\n",
     "the default route's bridge vmbr0 carries a guest port"),
    ("hosts/hv1.yml", "network_managed: false\n", "roaming_uplink: {wired: true, away: true}\n",
     "the default route's bridge is over no single Ethernet port of the table"),
])
def test_a_roaming_uplink_loads_only_where_it_holds(tmp_path, rel, old, new, problem):
    shutil.copytree(SITES / "example-two", tmp_path / "example-two")
    path = tmp_path / "example-two" / rel
    assert old in path.read_text()
    path.write_text(path.read_text().replace(old, new))
    with pytest.raises(ModelError, match=re.escape(problem)):
        load_site(tmp_path / "example-two")
