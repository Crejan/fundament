"""Cloud: the provider entry, a cloud VM's placement, the registry, the estate and its tunnel."""

from __future__ import annotations

import re

import pytest

from fundament_model import (
    ModelError,
    cloud_templates,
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


def test_a_region_keeps_the_providers_spelling(copy):
    """The region grammar is the driver's; upper case and digits load as written."""
    copy.replace("site.yml", "regions: [eu-1, eu-2]", "regions: [eu-1, FIN-03]")
    copy.replace("hosts/spoke1.yml", "location: eu-1", "location: FIN-03")
    copy.replace("cloud.yml", "region: eu-1,", "region: FIN-03,")
    site = copy.load()
    assert site.hosts["spoke1"].cloud.location == "FIN-03"
    assert site.cloud.templates[0].region == "FIN-03"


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
    ("  location: eu-1\n", "  location: auto\n",
     "cloud_vm spoke1 placement: location auto takes no image {template: debian}: a template is "
     "a volume in a location, and auto picks the location only at the order; state a region as "
     "location, or a provider image name as image"),
    ("  image: {template: debian}\n", "  image: [debian]\n",
     "image is a provider image name or {template: <family>}"),
    ("  os_volume: {size: 20}\n", "  os_volume: {gb: 20}\n",
     "host spoke1 placement os_volume: missing size"),
    # The candidates of a placement: one form or the other, a list of distinct regional rows.
    ("  location: eu-1\n", "  candidates: [{instance_type: a, location: eu-1}]\n",
     "placement: candidates replace instance_type: state one combination or the list, not both"),
    ("  location: eu-1\n", "", "placement: missing location (or candidates"),
    ("  instance_type: small-2\n  location: eu-1\n", "  candidates: []\n",
     "placement: candidates is a non-empty list"),
    ("  instance_type: small-2\n  location: eu-1\n",
     "  candidates: [{instance_type: a, location: eu-1}, {instance_type: a, location: eu-1}]\n",
     "candidates row 2: a in eu-1 is row 1's already"),
    ("  instance_type: small-2\n  location: eu-1\n",
     "  candidates: [{instance_type: a, location: auto}]\n",
     "candidates row 1: location auto is no row"),
    ("  instance_type: small-2\n  location: eu-1\n",
     "  candidates: [{instance_type: a, location: us-1}]\n",
     "placement: region us-1 is not one of the provider's eu-1, eu-2"),
    ("  instance_type: small-2\n  location: eu-1\n",
     "  candidates: [{instance_type: a, location: eu-1}, {instance_type: a, location: eu-2}]\n",
     "image {template: debian} is a volume in one location, and the candidates name eu-1, eu-2"),
])
def test_bad_placements_are_refused(copy, old, new, problem):
    copy.replace("hosts/spoke1.yml", old, new)
    fails(copy, problem)


def test_a_cloud_vm_needs_its_placement(copy):
    text = (copy.root / "hosts/spoke1.yml").read_text()
    copy.write("hosts/spoke1.yml", None)
    (copy.root / "hosts/spoke1.yml").write_text(text[:text.index("placement:")])
    fails(copy, "cloud_vm spoke1: a cloud_vm needs a placement")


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


def test_a_node_tunnel_without_a_management_peer(copy):
    """A booking host that reaches the anchor routed or on its bridge holds no row."""
    copy.replace("attachments/nodes.yml", "2: {owner: spoke1, interface: wgb, static: true}\n", "")
    tunnel = node_tunnel(copy.load(), "lab")
    assert (tunnel.anchor, tunnel.management_peer) == ("anchor1", None)
    # A peer the estate names needs its row.
    copy.replace("cloud.yml", "    automation_keys: true\n",
                 "    automation_keys: true\n    management_peer: spoke1\n")
    with pytest.raises(ModelError, match="estate lab: management_peer spoke1 holds no row on "
                                         "tunnel nodes"):
        copy.load()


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
    # The management peer is its own fact, the booking host or its standby.
    ("cloud.yml", "    automation_keys: true\n",
     "    automation_keys: true\n    standby: hv1\n    management_peer: desk1\n",
     "estate lab: management_peer desk1 is neither the booking host (spoke1) nor its standby "
     "(hv1)"),
    ("cloud.yml", "    automation_keys: true\n",
     "    automation_keys: true\n    standby: hv1\n    management_peer: hv1\n",
     "estate lab: tunnel nodes's second row is the management peer's (hv1), not spoke1's"),
    ("cloud.yml", "    warm: {warm: 2, per_pair: 1, max: 4}\n", "    warm: {warm: 2}\n",
     "estate lab warm: missing per_pair, max"),
    ("attachments/nodes.yml", "1: {owner: anchor1", "3: {owner: anchor1",
     "segment nodes: a node tunnel holds the anchor's row at host index 1"),
    ("attachments/nodes.yml", "2: {owner: spoke1, interface: wgb, static: true}\n",
     "2: {owner: spoke1, interface: wgb, static: true}\n"
     "3: {owner: hv1, interface: vmbr0, static: true}\n",
     "segment nodes: a node tunnel holds the anchor's row at host index 1 and at most the "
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
     "estate lab: node_class workstation admits no cloud_vm (machine, vm)"),
    ("segments.yml", "  prefix: 198.51.100.64/27\n", "  prefix: 198.51.100.64/30\n",
     "segment nodes: prefix 198.51.100.64/30 leaves no node address beyond the tunnel's rows"),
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


def test_provider_ingress(site, copy):
    rules = provider_ingress(site, "cloudy")
    assert set(rules) == {"spoke1"} and rules["spoke1"]
    copy.replace("site.yml", "    ingress: true\n", "")
    assert provider_ingress(copy.load(), "cloudy") == {}
    with pytest.raises(ModelError, match="no cloud provider certs"):
        provider_ingress(site, "certs")


def test_cloud_slots(site):
    refs = {d.ref: d.slot for d in derive(site)[0]}
    for account in ("svc", "booking", "bake"):
        assert refs[f"site/provider/cloudy/{account}/token"].gate == "stop"
    assert "site/provider/cloudy/token" not in refs  # the per-account slot replaces it
    assert refs["site/estate/lab/node-key"].generator == "ssh-key"
    assert refs["site/estate/lab/notifier"].gate == "stop"
    assert refs["host/anchor1/wireguard-wgn"].generator == "wireguard"
