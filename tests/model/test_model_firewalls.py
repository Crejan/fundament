"""The firewall on the endpoints: a flow to a class (the user ports), a class's field ports and
a sealed one, and what the lock and the findings say where no firewall enforces the rules."""

from __future__ import annotations

from fundament_model import flows_between_segments, flows_to
from fundament_model.policy_lock import lock_lines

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


def test_a_host_without_a_firewall_role_has_no_lock_line_and_one_finding(site, copy):
    assert flows_to(site, "hv1")
    assert not [line for line in lock_lines(site) if line.startswith("host hv1 ")]
    assert [f for f in site.findings if "firewall" in f] == [
        f"host hv1: no role writes its firewall; the {len(flows_to(site, 'hv1'))} rules the "
        "model renders for it are not enforced, and policy.lock leaves them out"]
    copy.replace("catalogue/profiles.yml", "workstation: {params: {",
                 "workstation: {params: {fundament.linux.ufw_base.ufw_base_enabled: false, ")
    off = copy.load()
    assert "host desk1 firewall off" in lock_lines(off)
    assert [f for f in off.findings if "sets the firewall off" in f] == [
        "class workstation sets the firewall off (fundament.linux.ufw_base.ufw_base_enabled "
        "false): 1 hosts (desk1), the rules the model renders for them are not enforced"]
