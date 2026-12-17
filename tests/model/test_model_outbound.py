"""A host that states `outbound: fenced`: the outbound set the model renders from the flows
that start at it, the loader's words toward the internet, and what the lock and the load say
where nothing enforces the fence."""

from __future__ import annotations

import pytest

from fundament_model import ModelError, flows_between_segments, load_site
from fundament_model.firewalls import egress_role
from fundament_model.policy import flows_from
from fundament_model.policy_lock import lock_lines

WEB = """\
  jump-web:
    from: {host: jump}
    to: internet
    action: allow
    ports: [{proto: tcp, port: 443}]
"""


def _fence(copy, host: str = "jump", flows: str = WEB):
    copy.append(f"hosts/{host}.yml", "outbound: fenced\n")
    copy.append("policy.yml", flows)
    return copy.load()


def test_unfenced_host_renders_no_outbound_rule(site, copy):
    """A site that fences nothing has no outbound set, no `out` line and no outbound finding;
    fencing one host only adds `out` lines to its lock."""
    assert not [h for h in site.hosts if flows_from(site, h)]
    before = lock_lines(site)
    assert not [line for line in before if line.startswith("out ")]
    assert not [f for f in site.findings if "outbound" in f]
    copy.append("hosts/jump.yml", "outbound: fenced\n")
    after = lock_lines(copy.load())
    assert set(before) <= set(after)
    assert all(line.startswith("out jump ") for line in set(after) - set(before))


def test_fenced_host_admits_out_only_what_a_flow_from_it_states(copy):
    """The segment's egress default is not in the set, an internet allow takes its ports and
    never admits a site prefix, and a flow that starts elsewhere is not in it."""
    fenced = _fence(copy)
    rules = flows_from(fenced, "jump")
    assert not [r for r in rules if r.origin == "egress"]
    assert not [r for r in rules if r.flow == "manage"]
    web = [r for r in rules if r.flow == "jump-web"]
    assert {(r.family, r.proto, r.ports.first) for r in web} == {(4, "tcp", 443), (6, "tcp", 443)}
    own = {n for seg in fenced.segments.values() for n in (str(seg.prefix), str(seg.prefix6))}
    assert all(r.exclude and set(r.exclude) <= own for r in web)
    assert "out jump policy drop" in lock_lines(fenced)
    assert any(line.startswith("out jump allow tcp/443 from ") and " to internet flow jump-web"
               in line for line in lock_lines(fenced))
    # the segment of the host reaches the internet by default; only the flow above does for it
    assert {r.flow for r in rules if r.destinations == ("0.0.0.0/0",)} == {"jump-web"}


def test_fence_follows_the_class_and_never_reaches_another_host(copy):
    copy.append("catalogue/classes.yml", "caged:\n  description: A guest that reaches only "
                "what a flow states.\n  kinds: [container]\n  outbound: fenced\n")
    copy.replace("hosts/jump.yml", "classes: [bastion]", "classes: [bastion, caged]")
    fenced = copy.load()
    assert flows_from(fenced, "jump") and not flows_from(fenced, "hv1")


def test_a_fence_the_node_writes_is_live_only_from_the_datacenter_level(copy):
    """The guest of a Proxmox node has the node's role; the lock keeps the lines and says
    `firewall off` while the node's switch is short, with one finding naming the setter."""
    fenced = _fence(copy)
    assert egress_role(fenced, "jump") == "fundament.virt.proxmox_firewall"
    assert "out jump firewall off" in lock_lines(fenced)
    assert [f for f in fenced.findings if "fenced guests (jump)" in f]


def test_a_fenced_host_no_role_writes_is_a_finding_and_leaves_the_lock(copy):
    fenced = _fence(copy, "desk1", WEB.replace("host: jump", "host: desk1"))
    assert egress_role(fenced, "desk1") is None
    assert not [line for line in lock_lines(fenced) if line.startswith("out desk1 ")]
    assert [f for f in fenced.findings
            if f.startswith("host desk1: no role writes its outbound fence; the ")]


def test_a_flow_to_a_host_name_has_no_host_side_form(copy):
    flow = """\
  jump-name:
    from: {host: jump}
    to: {fqdn: updates.example.org}
    action: allow
"""
    fenced = _fence(copy, flows=flow)
    assert [f for f in fenced.findings if f.startswith("flow jump-name: toward the host name")]
    assert not [r for r in flows_from(fenced, "jump") if r.flow == "jump-name"]


def test_outbound_word_and_ports_toward_the_internet_are_checked(copy):
    copy.append("hosts/jump.yml", "outbound: closed\n")
    with pytest.raises(ModelError, match="outbound"):
        copy.load()
    copy.replace("hosts/jump.yml", "outbound: closed\n", "")
    # at host toward the internet renders only where a source is fenced
    copy.append("policy.yml", WEB.replace("action: allow", "action: allow\n    at: [host]"))
    with pytest.raises(ModelError, match="outbound: fenced"):
        copy.load()
    copy.append("hosts/jump.yml", "outbound: fenced\n")
    assert flows_from(copy.load(), "jump")


def test_ports_toward_the_internet_narrow_the_appliance_rule_too(site, copy):
    copy.append("policy.yml", WEB)
    narrowed = load_site(copy.root)
    wide = [r for r in flows_between_segments(site, own="fw") if r.flow == "admin-updates"]
    assert wide and all(r.ports is None for r in wide)
    assert [r.ports for r in flows_between_segments(narrowed, own="fw")
            if r.flow == "jump-web"]
