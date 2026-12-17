"""vulnerabilities.yml: an acknowledgement says why and until when, and names what it covers.
The inventory pull reaches a guest behind its parent's masquerade through the parent."""

from __future__ import annotations

from datetime import date

import pytest

from fundament_model import ModelError
from fundament_model.bindings import bind_pull_source, bind_vuln_scan
from fundament_model.derived import rendered_flows
from fundament_model.entities import Ref
from fundament_model.vulns import expired_lines, unpulled_findings

ENTRY = """
- id: CVE-2026-1000
  targets: [keycloak, store]
  reason: |
    Reached only from the admin segment;
    the fix lands with the next release.
  since: 2026-11-01
  until: 2026-12-01
"""


def test_vuln_acknowledgement_needs_reason_and_expiry(copy):
    copy.append("vulnerabilities.yml", """
- id: CVE-2026-1001
  targets: [keycloak]
  since: 2026-11-01
  until: 2026-12-01
- id: GHSA-aaaa-bbbb-cccc
  reason: Accepted.
  since: 2026-11-01
""")
    with pytest.raises(ModelError) as refused:
        copy.load()
    assert "vulnerabilities.yml entry 1 (CVE-2026-1001): no reason" in refused.value.problems[0]
    assert "vulnerabilities.yml entry 2 (GHSA-aaaa-bbbb-cccc): no until" in \
        refused.value.problems[1]

    (copy.root / "vulnerabilities.yml").write_text(ENTRY.replace("store]", "nosuchhost]"))
    with pytest.raises(ModelError, match="target nosuchhost is neither a host of the site nor "
                                         "an artifact the product pins"):
        copy.load()

    (copy.root / "vulnerabilities.yml").write_text(ENTRY)
    site = copy.load()
    assert expired_lines(site, date(2026, 12, 1)) == []
    assert expired_lines(site, date(2026, 12, 2)) == [
        "vulnerabilities.yml: CVE-2026-1000 for keycloak, store expired on 2026-12-01"]


def _half(copy, host):
    path = copy.root / "public" / "host" / host / "ssh-host-key.pub"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleHostKey{host} root@{host}\n")


def test_a_masqueraded_guest_is_pulled_through_its_hop(copy):
    """A guest on a segment nothing routes to, the scanner on none of its segments and routed
    through the appliance: the pull goes through the guest's parent as the controller does. The
    parent's own key line opens that one forward, the flow to the guest comes from the parent's
    address there, and the guest's from= names what arrives; no flow from the scanner stands
    that nothing carries."""
    copy.replace("hosts/store.yml", "classes: [file-server, idp-server]\n",
                 "classes: [file-server, idp-server]\ndefault_route: office\n")
    copy.append("segments.yml", "inner:\n  masquerade: true\n  role: backend\n"
                                "  prefix: 198.51.100.96/28\n  gateway: 1\n")
    copy.write("attachments/inner.yml", {1: {"owner": "hv1", "interface": "vmbr9", "static": True},
                                         4: {"owner": "box1", "interface": "net0",
                                             "static": True}})
    copy.replace("hosts/hv1.yml", "  - {name: vmbr1, type: bridge,",
                 "  - {name: vmbr9, type: bridge}\n  - {name: vmbr1, type: bridge,")
    copy.replace("services.yml", "monitoring: {via: [admin, office, remote]}",
                 "monitoring: {via: [admin, office, remote, inner]}")
    copy.write("hosts/box1.yml", {
        "kind": "container", "os": "debian-12", "classes": ["managed"],
        "interfaces": [{"name": "net0", "type": "ethernet"}],
        "placement": {"parent": "hv1", "vmid": 209, "storage": "guests",
                      "chassis": {"memory": 512, "vcpus": 1, "disk": 4}}})
    for host in ("box1", "hv1"):
        _half(copy, host)
    site = copy.load()
    hosts = {h["name"]: h for h in bind_vuln_scan(site, "store")["vuln_scan_hosts"]}
    assert (hosts["box1"]["host"], hosts["box1"]["jump"]) == (
        "198.51.100.100", {"name": "hv1", "host": hosts["hv1"]["host"], "port": 22,
                           "user": "inventory-pull", "host_key": hosts["hv1"]["host_key"]})
    accounts = {h: bind_pull_source(site, h)["pull_source_accounts"]["inventory-pull"]
                for h in ("hv1", "box1")}
    assert accounts["hv1"]["forward"] == ["198.51.100.100:22"]
    assert (accounts["box1"]["from"], accounts["box1"]["forward"]) == ("198.51.100.97/32", [])
    (flow,) = [f for f in rendered_flows(site) if f.name.startswith("command-inventory-pull-box1")]
    assert (flow.name, flow.source, flow.segments) == (
        "command-inventory-pull-box1-hv1", Ref("address", "hv1/inner"), ("inner",))
    assert not [f for f in unpulled_findings(site) if "committed host key half" not in f]


def test_inventory_pull_trusts_only_the_committed_host_key(copy):
    """The pull is strict on the committed half of the host and of its hop, under the model
    name. A host without a half, or whose hop has none, is not pulled and is named; a host
    without a half is never trusted on first use."""
    _half(copy, "hv1")
    site = copy.load()
    hosts = {h["name"]: h for h in bind_vuln_scan(site, "store")["vuln_scan_hosts"]}
    assert set(hosts) == {"hv1"}
    assert hosts["hv1"]["host_key"] == "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleHostKeyhv1"
    unpulled = unpulled_findings(site)
    assert unpulled and all("no committed host key half of" in f for f in unpulled)
    assert not [f for f in unpulled if "host hv1:" in f]
    (copy.root / "public" / "host" / "hv1" / "ssh-host-key.pub").unlink()
    assert not bind_vuln_scan(copy.load(), "store")["vuln_scan_hosts"]
