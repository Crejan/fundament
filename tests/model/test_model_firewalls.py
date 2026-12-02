"""The firewall on the endpoints: a flow to a class (the user ports), a class's field ports and
a sealed one, what the lock and the findings say where no firewall enforces the rules, and a
Proxmox node's: its lines, its cluster's own traffic, Proxmox's own admissions."""

from __future__ import annotations

import ipaddress

from fundament_model import flows_between_segments, flows_to
from fundament_model.derived import implicit_flows
from fundament_model.firewalls import NODE_WRITER, firewall_role
from fundament_model.masquerade import host_rules
from fundament_model.policy_lock import lock_lines
from fundament_model.resolve import site_addresses

USER_PORTS = """\
  user-ports:
    from: {segment: office}
    to: {class: workstation}
    ports: [{proto: tcp, port: 1024-65535}, {proto: udp, port: 1024-65535}]
    action: allow
    at: [host]
"""
FIELD_PORTS = """\
  field-ports:
    from: any
    to: {interface: {class: workstation, role: field}}
    action: allow
    at: [host]
"""
RIG = """\
  rig:
    from: any
    to: {interface: {host: desk1, name: fb0}}
    ports: [{proto: tcp, port: 502}]
    action: allow
    at: [host]
"""
OFFICE = {"192.0.2.64/26", "2001:db8:0:20::/64"}


def _of(site, flow: str) -> dict[str, list]:
    return {h: found for h in sorted(site.hosts)
            if (found := [r for r in flows_to(site, h) if r.flow == flow])}


def test_user_ports_admit_the_own_segment_only(copy):
    copy.append("policy.yml", USER_PORTS)
    site = copy.load()
    found = _of(site, "user-ports")
    assert set(found) == {"desk1"}
    rules = found["desk1"]
    assert {(r.proto, r.ports.first, r.ports.last) for r in rules} == {
        ("tcp", 1024, 65535), ("udp", 1024, 65535)}
    assert {s for r in rules for s in r.sources} == OFFICE
    assert not any(r.flow == "user-ports" for r in flows_between_segments(site))
    assert any(f.startswith("flow user-ports admits ") for f in site.findings)


def test_a_sealed_field_interface_admits_only_its_row(copy):
    """The class's row passes the port whole; sealed, only the rows that name the port reach
    it (the fixture's own fieldbus row and the rig's)."""
    copy.append("policy.yml", FIELD_PORTS + RIG)
    whole = [r for r in flows_to(copy.load(), "desk1") if r.flow == "field-ports"]
    assert {(r.interface, r.proto, r.ports) for r in whole} == {("fb0", "any", None)}
    copy.replace("hosts/desk1.yml", "role: field, mtu: 1500}",
                 "role: field, sealed: true, mtu: 1500}")
    on_port = [r for r in flows_to(copy.load(), "desk1") if r.interface == "fb0"]
    assert {r.flow for r in on_port} == {"fieldbus", "rig"}
    assert {(r.proto, r.ports.first) for r in on_port if r.flow == "rig"} == {("tcp", 502)}


def _node(site, host: str) -> list[str]:
    return [line for line in lock_lines(site) if line.startswith(f"host {host} ")]


NODE_SWITCH = """\
params:
  fundament.virt.proxmox_firewall.proxmox_firewall_enable: node
"""
HAND_CHECK = '  fundament.virt.proxmox_firewall.proxmox_firewall_hand_check: "2026-12-01"\n'


def test_lock_holds_node_lines_once_written(site, copy):
    """The node's rules are in the lock from the first release that writes its firewall, with
    `firewall off` until the site's switch and the hand check's date stand; the finding says
    which of the two is missing. ufw_base's switch reads as before."""
    assert firewall_role(site, "hv1") == NODE_WRITER
    rules = {line for line in _node(site, "hv1") if line != "host hv1 firewall off"}
    assert len(rules) >= len({(r.flow, r.proto, r.ports) for r in host_rules(site, "hv1")}) > 0
    assert "host hv1 firewall off" in _node(site, "hv1")
    assert [f for f in site.findings if "firewall" in f and not f.startswith("slot ")] == [
        "the default of fundament.virt.proxmox_firewall sets the firewall off "
        "(fundament.virt.proxmox_firewall.proxmox_firewall_enable none): 1 hosts (hv1), the "
        "rules the model renders for them are not enforced"]
    copy.append("hosts/hv1.yml", NODE_SWITCH)
    undated = copy.load()
    assert "host hv1 firewall off" in _node(undated, "hv1")
    assert [f for f in undated.findings if "firewall" in f and not f.startswith("slot ")] == [
        "hv1: fundament.virt.proxmox_firewall.proxmox_firewall_enable is node but "
        "fundament.virt.proxmox_firewall.proxmox_firewall_hand_check holds no date: the "
        "converge refuses it; record this node's read-only check of doc/virt.md (localnet, "
        "firewall files, guest flags, pvecm, pveversion), after the product-wide reading of "
        "its two open points, and state its date"]
    copy.append("hosts/hv1.yml", HAND_CHECK)
    on = copy.load()
    assert set(_node(on, "hv1")) == rules
    assert not [f for f in on.findings if "firewall" in f and not f.startswith("slot ")]
    copy.replace("catalogue/profiles.yml", "workstation: {params: {",
                 "workstation: {params: {fundament.linux.ufw_base.ufw_base_enabled: false, ")
    off = copy.load()
    assert "host desk1 firewall off" in lock_lines(off)
    assert [f for f in off.findings if "sets the firewall off" in f] == [
        "class workstation sets the firewall off (fundament.linux.ufw_base.ufw_base_enabled "
        "false): 1 hosts (desk1), the rules the model renders for them are not enforced"]


def test_a_switched_node_without_a_hand_check_date_is_a_finding(copy):
    """Either switched level without the date is one line naming the node; with the date the
    datacenter level is only off for the node's input."""
    copy.append("hosts/hv1.yml", NODE_SWITCH.replace(": node", ": datacenter"))
    undated = [f for f in copy.load().findings if "hand_check" in f]
    assert len(undated) == 1 and undated[0].startswith("hv1: ")
    assert "is datacenter but" in undated[0]
    copy.append("hosts/hv1.yml", HAND_CHECK)
    assert not [f for f in copy.load().findings if "hand_check" in f]


def _admits(site, host: str, source: str, proto: str, port: int) -> bool:
    src = ipaddress.ip_network(source)
    return any(r.action == "allow" and r.proto in (proto, "any") and (
        r.ports is None or r.ports.first <= port <= r.ports.last) and any(
        src.version == n.version and src.subnet_of(n) for n in map(ipaddress.ip_network,
                                                                  r.sources))
        for r in host_rules(site, host))


def test_cluster_members_reach_each_other_on_corosync_ssh_and_api(second):
    """Every member admits every other member's link address on corosync, ssh and the API,
    and the quorum device admits each on qnetd: derived (kind cluster), whether a declared
    flow that holds them renders in their place or they render themselves."""
    cluster = second.virt.clusters["pair"]
    link = {a.owner: a.address for a in site_addresses(second) if a.segment == cluster.link}
    for member in cluster.members:
        for peer in (m for m in cluster.members if m != member):
            for proto, port in (("udp", 5405), ("udp", 5412), ("tcp", 22), ("tcp", 8006)):
                assert _admits(second, member, link[peer], proto, port), (member, peer, port)
        assert _admits(second, cluster.quorum_device, link[member], "tcp", 5403), member
    kinds = {i.flow.name: i.state for i in implicit_flows(second)
             if i.flow.origin == "cluster"}
    assert set(kinds) == {"cluster-pair-hv1-hv2", "cluster-pair-hv2-hv1",
                          "cluster-pair-hv1-quorum", "cluster-pair-hv2-quorum"}
    assert set(kinds.values()) <= {"applied", "covered"}


def test_pve_management_renders_at_the_node_alone(site):
    """What pve-firewall admits by itself stands in the node's rules, from its local network
    and the admin sources (here the group holds the local network: one flow), nowhere else."""
    found = [i for i in implicit_flows(site) if i.flow.origin == "pve-management"]
    assert {i.flow.name for i in found} == {"pve-management-hv1-admin-sources"}
    assert {i.flow.at for i in found} == {("host",)}
    assert {i.state for i in found} <= {"applied", "covered"}
    admin = [str(site.segments[s].prefix) for s in site.groups["admin-sources"].segments]
    for prefix in ("192.0.2.0/26", *admin):
        for port in (3128, 5900, 5999, 60000, 60050):
            assert _admits(site, "hv1", prefix, "tcp", port), (prefix, port)
    assert not [r for r in flows_between_segments(site) if r.origin == "pve-management"]
