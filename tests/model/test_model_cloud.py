"""Cloud: the provider entry, a cloud VM's placement, the registry, the estate and its tunnel."""

from __future__ import annotations

import re

import pytest

from fundament_model import (
    ModelError,
    cloud_templates,
    command_accounts,
    grants_on,
    node_tunnel,
    provider_ingress,
)
from fundament_model.cloud import ManagementPeer, NodeTunnel
from fundament_model.secret_slots import derive


def fails(copy, problem: str) -> None:
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def test_the_provider_entry(site):
    cloudy = site.info.providers["cloudy"]
    assert cloudy["accounts"]["booking"] == {"purpose": "booking"}
    assert (cloudy["ipv4_only"], cloudy["ingress"], cloudy["image_prefix"]) == (
        True, True, "_ex_")


@pytest.mark.parametrize("old, new, problem", [
    ("    image_prefix: _ex_\n", "", "provider cloudy: missing image_prefix"),
    ("{svc: {purpose: service},", "{svc: {purpose: vms},",
     "provider cloudy account svc: {purpose}, one of booking, image, service"),
    ("    regions: [eu-1, eu-2]\n", "    regions: eu-1\n",
     "provider cloudy: regions is a list of region names"),
    ("    ipv4_only: true\n", "    ipv4_only: sometimes\n",
     "provider cloudy: ipv4_only is true or false"),
    ("    ingress: true\n", "    ingress: true\n    region: eu-1\n",
     "provider cloudy: unknown key(s) region"),
])
def test_bad_provider_entries_are_refused(copy, old, new, problem):
    copy.replace("site.yml", old, new)
    fails(copy, problem)


def test_a_cloud_vm_placement(site):
    place = site.hosts["spoke1"].cloud
    assert (place.provider, place.account, place.instance_type, place.location) == (
        "cloudy", "svc", "small-2", "eu-1")
    assert (place.image, place.template, place.os_volume, place.spot) == (
        None, "debian", 20, False)
    assert place.instance_name == "spoke1"  # the host name unless an A/B slot
    assert site.hosts["spoke1"].placement is None
    assert site.storage.volumes["data"].type == "ssd"  # the data volume, K5


@pytest.mark.parametrize("old, new, problem", [
    ("  provider: cloudy\n", "  provider: certs\n",
     "cloud_vm spoke1: provider certs is no cloud provider"),
    ("  account: svc\n", "  account: other\n", "cloud_vm spoke1: account other is no account"),
    ("  location: eu-1\n", "  location: us-1\n",
     "cloud_vm spoke1 placement: region us-1 is not one of the provider's eu-1, eu-2"),
    ("  image: {template: debian}\n", "  image: {template: alpine}\n",
     "cloud_vm spoke1: template alpine: no registry row of cloudy carries that family"),
    ("  image: {template: debian}\n", "  image: [debian]\n",
     "image is a provider image name or {template: <family>}"),
    ("  os_volume: {size: 20}\n", "  os_volume: {gb: 20}\n",
     "host spoke1 placement os_volume: missing size"),
])
def test_bad_placements_are_refused(copy, old, new, problem):
    copy.replace("hosts/spoke1.yml", old, new)
    fails(copy, problem)


def test_a_cloud_vm_needs_its_placement(copy):
    text = (copy.root / "hosts/spoke1.yml").read_text()
    copy.write("hosts/spoke1.yml", None)
    (copy.root / "hosts/spoke1.yml").write_text(text[:text.index("placement:")])
    fails(copy, "cloud_vm spoke1: a cloud_vm needs a placement")


def test_auto_location_and_a_provider_image(copy):
    copy.replace("hosts/spoke1.yml", "  location: eu-1\n", "  location: auto\n")
    copy.replace("hosts/spoke1.yml", "  image: {template: debian}\n",
                 "  image: vendor-debian-12\n  instance_name: spoke1-b\n  spot: true\n")
    place = copy.load().hosts["spoke1"].cloud
    assert (place.location, place.image, place.instance_name, place.spot) == (
        "auto", "vendor-debian-12", "spoke1-b", True)


def test_a_volume_type_is_a_cloud_volumes(copy):
    copy.replace("storage.yml", "  data: {host: spoke1, mount: /srv/data, size: 100, type: ssd}",
                 "  data: {host: hv1, mount: /srv/data, size: 100, type: ssd}")
    fails(copy, "volume data: a type is a cloud data volume's; hv1 is no cloud_vm")


def test_the_registry(site):
    assert [r.name for r in cloud_templates(site, "debian")] == ["_ex_ debian 12",
                                                                  "_ex_ desktop 3"]
    assert [r.name for r in cloud_templates(site, "debian", "eu-2")] == ["_ex_ desktop 3"]
    assert cloud_templates(site, "alpine") == []


@pytest.mark.parametrize("old, new, problem", [
    ("{provider: cloudy, families: [debian],", "{provider: certs, families: [debian],",
     "cloud.yml template _ex_ debian 12: provider certs is no cloud provider"),
    ("region: eu-1,", "region: us-1,", "cloud.yml template _ex_ debian 12: region us-1"),
])
def test_bad_registry_rows_are_refused(copy, old, new, problem):
    copy.replace("cloud.yml", old, new)
    fails(copy, problem)


def test_virt_yml_has_no_templates_any_more(copy):
    copy.append("virt.yml", "templates: {}\n")
    fails(copy, "virt.yml: unknown key(s) templates")


def test_the_estate(site):
    lab = site.cloud.estates["lab"]
    assert (lab.booking, lab.anchor, lab.tunnel, lab.group, lab.zone) == (
        "booking", "anchor", "nodes", "ent-cloud", "nodes")
    assert lab.warm == {"warm": 2, "per_pair": 1, "max": 4}
    assert (lab.poll_seconds, lab.concurrency, lab.retention_days, lab.max_wait_ceiling) == (
        30, 20, 30, 14)  # one set, the rest product defaults
    assert lab.standby is None and lab.automation_keys


def test_the_node_tunnel(site):
    assert node_tunnel(site, "lab") == NodeTunnel(
        prefix="198.51.100.64/27", anchor="anchor1", anchor_address="198.51.100.65",
        endpoint="nodes-gw.example.org", port=51820,
        destinations=("192.0.2.67/32",),  # the wiki on jump, by the flow from the tunnel
        management_peer=ManagementPeer("spoke1", "198.51.100.66/32"), keepalive=25)
    with pytest.raises(ModelError, match="no estate desk"):
        node_tunnel(site, "desk")


@pytest.mark.parametrize("rel, old, new, problem", [
    ("cloud.yml", "    booking: booking\n", "    booking: wiki\n",
     "estate lab: booking wiki is no cloud-booking service"),
    ("cloud.yml", "    anchor: anchor\n", "    anchor: wiki\n",
     "estate lab: anchor wiki is no node-anchor service"),
    ("cloud.yml", "    families: [desktop]\n", "    families: [desktop, gpu]\n",
     "estate lab: family gpu: no registry row of cloudy"),
    ("cloud.yml", "    node_class: cloud-node\n", "    node_class: cloud-box\n",
     "estate lab: node_class cloud-box is not in the catalogue"),
    ("cloud.yml", "    group: ent-cloud\n", "    group: ent-remote\n",
     "estate lab: group ent-remote is no identity group with a gid"),
    ("cloud.yml", "    notify: {receiver: ops}\n", "    notify: {receiver: pager}\n",
     "estate lab: notify receiver pager is no receiver"),
    ("cloud.yml", "    account: booking\n", "    account: nobody\n",
     "estate lab: account nobody is no account of cloudy"),
    ("cloud.yml", "    tunnel: nodes\n", "    tunnel: remote\n",
     "estate lab: tunnel remote is no segment of role node-tunnel"),
    ("cloud.yml", "    automation_keys: true\n", "    automation_keys: true\n    standby: spoke1\n",
     "estate lab: standby spoke1 is the active booking host"),
    ("cloud.yml", "    automation_keys: true\n", "    automation_keys: true\n    standby: spare\n",
     "estate lab: standby spare is no host"),
    ("cloud.yml", "    warm: {warm: 2, per_pair: 1, max: 4}\n", "    warm: {warm: 2}\n",
     "estate lab warm: missing per_pair, max"),
    ("attachments/nodes.yml", "1: {owner: anchor1", "3: {owner: anchor1",
     "segment nodes: a node tunnel holds two rows, the anchor's at host index 1"),
    ("attachments/nodes.yml", "2: {owner: spoke1, interface: wgb, static: true}\n",
     "2: {owner: spoke1, interface: wgb, static: true}\n"
     "3: {owner: hv1, interface: vmbr0, static: true}\n",
     "segment nodes: a node tunnel holds two rows, the anchor's at host index 1 and the "
     "management peer's; found 3"),
    ("attachments/nodes.yml", "1: {owner: anchor1, interface: wgn",
     "1: {owner: spoke1, interface: wgb",
     "estate lab: tunnel nodes's first host index holds the anchor's row"),
    ("attachments/nodes.yml", "2: {owner: spoke1, interface: wgb, static: true}\n",
     "2: {owner: spoke1, interface: eth0, static: true}\n",
     "segment nodes: spoke1's row is not on a wireguard interface"),
    ("segments.yml", "  role: node-tunnel\n", "  role: node-tunnel\n  dhcp: true\n",
     "tunnel nodes: node addresses are allocated at run time, not leased"),
    ("cloud.yml", "    warm: {warm: 2, per_pair: 1, max: 4}\n",
     "    warm: {warm: 9, per_pair: 5, max: 2}\n",
     "estate lab warm: warm, per_pair above max 2, the bound of the whole pool"),
    ("cloud.yml", "    automation_keys: true\n", "    automation_keys: true\n    standby: sw1\n",
     "estate lab: standby sw1 is a device; the booking service moves to a"),
    ("cloud.yml", "    node_class: cloud-node\n", "    node_class: workstation\n",
     "estate lab: node_class workstation admits no cloud_vm (machine)"),
    ("segments.yml", "  prefix: 198.51.100.64/27\n", "  prefix: 198.51.100.64/30\n",
     "segment nodes: prefix 198.51.100.64/30 leaves no node address beyond the anchor's and "
     "the management peer's"),
    ("cloud.yml", 'name: "_ex_ debian 12"', 'name: "debian 12"',
     "cloud.yml template debian 12: the name does not start with cloudy's image_prefix '_ex_'"),
    ("cloud.yml", "     note: the service VMs' base}\n", "     note: the service VMs' base}\n"
     "  - {provider: cloudy, families: [debian], name: \"_ex_ debian 12b\", region: eu-1}\n",
     "cloud.yml template _ex_ debian 12b: family debian of cloudy in eu-1 is row _ex_ debian "
     "12's already"),
])
def test_bad_estates_are_refused(copy, rel, old, new, problem):
    copy.replace(rel, old, new)
    fails(copy, problem)


def test_an_instance_name_is_unique_per_provider_account(copy):
    spoke = copy.data("hosts/spoke1.yml")
    copy.write("hosts/spoke2.yml", {
        "kind": "cloud_vm",
        "interfaces": [{"name": "eth0", "type": "ethernet", "mac": "02:00:00:00:05:09"}],
        "placement": {**spoke["placement"], "instance_name": "spoke1"}})
    fails(copy, "cloud_vm spoke2: instance_name spoke1 is spoke1's already in cloudy account "
                "svc")


def test_a_node_tunnel_without_an_estate_is_checked_too(copy):
    data = copy.data("cloud.yml")
    del data["estates"]
    copy.write("cloud.yml", data)
    copy.append("attachments/nodes.yml", "3: {owner: hv1, interface: vmbr0, static: true}\n")
    fails(copy, "segment nodes: a node tunnel holds two rows, the anchor's at host index 1 "
                "and the management peer's; found 3")
    fails(copy, "segment nodes: hv1's row is not on a wireguard interface")


def test_the_anchor_endpoint_needs_a_public_zone(copy):
    copy.replace("cloud.yml", "    endpoint: nodes-gw\n", "    endpoint: nodes-gw.intra\n")
    copy.replace("site.yml", "  dns-host: {type: public-dns, zone: example.org, driver: rfc2136}",
                 "  dns-host: {type: public-dns, zone: pub.example.org, driver: rfc2136}")
    fails(copy, "estate lab: endpoint nodes-gw.intra.example.org is in no public zone")


def test_two_estates_share_no_tunnel(copy):
    text = (copy.root / "cloud.yml").read_text()
    block = text[text.index("  lab:\n"):]
    copy.append("cloud.yml", block.replace("  lab:\n", "  lab2:\n"))
    fails(copy, "estate lab2: tunnel nodes is estate lab's already")


def test_provider_ingress(site, copy):
    rules = provider_ingress(site, "cloudy")
    assert set(rules) == {"spoke1"} and rules["spoke1"]
    copy.replace("site.yml", "    ingress: true\n", "")
    assert provider_ingress(copy.load(), "cloudy") == {}
    with pytest.raises(ModelError, match="no cloud provider certs"):
        provider_ingress(site, "certs")


def test_the_anchor_reconciler_command_and_its_grant(site):
    (acct,) = [a for a in command_accounts(site, "anchor1") if a.name == "anchor-sync"]
    assert acct.command == "/usr/local/sbin/fundament-anchor-sync"
    assert "198.51.100.66/32" in acct.sources  # the booking host, on its tunnel too
    grant = next(g for g in grants_on(site, "anchor1") if g.name == "anchor-apply")
    assert (grant.account, grant.commands) == ("anchor-sync",
                                               ("/usr/local/sbin/fundament-anchor-apply",))
    block = site.catalogue.service_types["node-anchor"].command_accounts["anchor-sync"]
    assert block.grant == "anchor-apply"


def test_a_command_grant_is_its_blocks_and_names_the_account(copy):
    copy.replace("catalogue/service-types.yml", "      at: providers\n",
                 "      at: providers\n      grant: wiki-admin\n")
    fails(copy, "service type wiki command account wiki-mirror: grant wiki-admin is no grant "
                "of service type wiki whose account is wiki-mirror")


def test_cloud_slots(site):
    refs = {d.ref: d.slot for d in derive(site)[0]}
    for account in ("svc", "booking", "bake"):
        assert refs[f"site/provider/cloudy/{account}/token"].gate == "stop"
    assert "site/provider/cloudy/token" not in refs  # the per-account slot replaces it
    assert refs["site/estate/lab/node-key"].generator == "ssh-key"
    assert refs["site/estate/lab/notifier"].gate == "stop"
    assert refs["host/anchor1/wireguard-wgn"].generator == "wireguard"
