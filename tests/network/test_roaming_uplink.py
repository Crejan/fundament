"""A travelling node's roaming uplink: the fence admits nothing new from the uplink, nothing
leaves through it for the site's segments or the named home ranges, and the block loads only
where it can hold. The rendered files are the role's own templates through Ansible's templar,
with the fixture node's bound values."""

from __future__ import annotations

import ipaddress
import re
import shutil
from pathlib import Path

import pytest
import yaml

from fundament_model import ModelError, load_site
from fundament_model.bindings import bind_roaming_uplink

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "collections/ansible_collections/fundament/network/roles/roaming_uplink"
SITES = ROOT / "tests/model/fixtures/sites"
NODE = "hv2"


def _render(name: str, **extra) -> str:
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar, trust_as_template

    defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
    variables = {**defaults, **bind_roaming_uplink(load_site(SITES / "example-two"), NODE),
                 **extra}
    text = (ROLE / "templates" / name).read_text()
    return Templar(loader=DataLoader(), variables=variables).template(trust_as_template(text))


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


def test_roaming_uplink_never_reaches_the_home_ranges():
    """Every segment and every prefix of the named foreign row is in the never-set, which the
    output and forward paths toward the uplink drop and DHCP refuses servers in; IPv6 never
    leaves by it."""
    site = load_site(SITES / "example-two")
    table = _render("uplink-fence.nft.j2")
    never = re.search(r"set never {.*?elements = { (.*?) }", table, re.S).group(1).split(", ")
    nets = [ipaddress.ip_network(n) for n in never]
    wanted = [s.prefix for s in site.segments.values()]
    wanted += [p for p in site.foreign["home-ranges"].prefixes if p.version == 4]
    assert all(any(w.subnet_of(n) for n in nets) for w in wanted)
    assert not [a for a in nets for b in nets if a != b and a.overlaps(b)]
    for chain in ("output", "forward"):
        rules = _chain(table, chain)
        assert "oifgroup 77 ip daddr @never drop" in rules
        assert "oifgroup 77 meta nfproto ipv6 drop" in rules
    for kind in ("wired", "wireless"):
        network = _render("uplink.network.j2", item={"kind": kind, "metric": 1})
        assert re.search(r"^DenyList=(.*)$", network, re.M).group(1).split() == never
        assert "Anonymize=yes" in network and "LinkLocalAddressing=no" in network


@pytest.mark.parametrize(("rel", "old", "new", "problem"), [
    ("hosts/hv2.yml", "never: [home-ranges]", "never: [elsewhere]",
     "never names elsewhere, which is no foreign row"),
    ("hosts/hv1.yml", "network_managed: false\n",
     "network_managed: false\nroaming_uplink: {wired: true, never: []}\n",
     "only on a node whose /etc/network/interfaces fundament.virt.proxmox writes"),
    ("hosts/hv1.yml", "network_managed: false\n", "roaming_uplink: {wired: true, never: []}\n",
     "the default route's bridge vmbr0 carries a guest port"),
])
def test_a_roaming_uplink_loads_only_where_it_holds(tmp_path, rel, old, new, problem):
    shutil.copytree(SITES / "example-two", tmp_path / "example-two")
    path = tmp_path / "example-two" / rel
    assert old in path.read_text()
    path.write_text(path.read_text().replace(old, new))
    with pytest.raises(ModelError, match=re.escape(problem)):
        load_site(tmp_path / "example-two")
