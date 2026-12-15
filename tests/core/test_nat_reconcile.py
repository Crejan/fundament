"""Masquerade rules that replace themselves instead of accumulating: the iptables module matches
the whole spec, comment included, and a changed comment appends a second rule. Ownership has to be
narrow: a node's NAT table may hold rules a person put there."""

# ruff: noqa: E501 - saved iptables rules are verbatim lines
import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "nat_reconcile",
    ROOT / "collections/ansible_collections/fundament/virt/plugins/filter/nat_reconcile.py")
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
nat_reconcile = _module.nat_reconcile
forward_reconcile = _module.forward_reconcile

BACKEND = {"source": "198.51.100.0/24", "out_interface": "!vmbr10",
           "comment": "fundament egress backend"}
WAN_BUILD = {"source": "203.0.113.0/30", "out_interface": "vmbr1",
             "comment": "fundament egress wan (build)"}
WAN_FAIR = {"source": "203.0.113.0/30", "out_interface": "wan0",
            "comment": "fundament egress wan"}

# a node exactly as the operator reported it
NODE_TODAY = """*nat
-A POSTROUTING -s 203.0.113.0/30 -o vmbr1 -j MASQUERADE
-A POSTROUTING -s 203.0.113.0/30 -o vmbr1 -m comment --comment "fundament egress wan (build)" -j MASQUERADE
-A POSTROUTING -s 192.0.2.0/24 ! -o vmbr10 -m comment --comment "fundament egress backend" -j MASQUERADE
COMMIT"""


def _plan(saved, desired):
    return nat_reconcile(saved, desired, [d["source"] for d in desired])


def test_the_three_rules_the_operator_found_reduce_to_the_two_that_are_right():
    """The untagged duplicate goes, the LAB's backend range on an island host
    goes, the island's own backend rule arrives, and the BUILD rule stays -
    because in build state it is still the truth."""
    plan = _plan(NODE_TODAY, [BACKEND, WAN_BUILD])
    assert plan["add"] == [BACKEND]
    assert plan["delete"] == [
        "-s 203.0.113.0/30 -o vmbr1 -j MASQUERADE",
        '-s 192.0.2.0/24 ! -o vmbr10 -m comment --comment "fundament egress backend" -j MASQUERADE',
    ]


def test_the_build_rule_ends_when_the_build_does():
    """The reason this could not wait. At departure the comment loses its BUILD
    half and the out-interface becomes the real uplink; without reconciliation
    that appends a third rule and leaves the build-time one behind, still
    claiming island traffic leaves over a site VLAN."""
    after_today = """*nat
-A POSTROUTING -s 198.51.100.0/24 ! -o vmbr10 -m comment --comment "fundament egress backend" -j MASQUERADE
-A POSTROUTING -s 203.0.113.0/30 -o vmbr1 -m comment --comment "fundament egress wan (build)" -j MASQUERADE
COMMIT"""
    plan = _plan(after_today, [BACKEND, WAN_FAIR])
    assert plan["add"] == [WAN_FAIR]
    assert plan["delete"] == [
        '-s 203.0.113.0/30 -o vmbr1 -m comment --comment "fundament egress wan (build)" -j MASQUERADE'
    ]


def test_a_converged_host_changes_nothing():
    converged = """*nat
-A POSTROUTING -s 198.51.100.0/24 ! -o vmbr10 -m comment --comment "fundament egress backend" -j MASQUERADE
-A POSTROUTING -s 203.0.113.0/30 -o vmbr1 -m comment --comment "fundament egress wan (build)" -j MASQUERADE
COMMIT"""
    plan = _plan(converged, [BACKEND, WAN_BUILD])
    assert plan["add"] == [] and plan["delete"] == []
    assert plan["changed"] is False


# --- the site, which must not move -----------------------------------------


OTHER_DESIRED = [{"source": "192.0.2.0/24", "out_interface": "!vmbr10",
                   "comment": "fundament egress backend"}]
OTHER_TODAY = """*nat
-A POSTROUTING -s 192.0.2.0/24 ! -o vmbr10 -m comment --comment "fundament egress backend" -j MASQUERADE
COMMIT"""


def test_a_node_is_already_converged_and_is_not_touched():
    """The site's container host carries exactly the rule this role wants, with
    the comment it already has. Keeping the TEXT rather than tagging rules with
    a new marker is what makes that true - a marker would have rewritten the
    site's rule to say the same thing differently."""
    plan = _plan(OTHER_TODAY, OTHER_DESIRED)
    assert plan["add"] == [] and plan["delete"] == []
    assert plan["changed"] is False


def test_a_host_with_no_bridges_has_nothing_owned_and_nothing_done():
    """A node without host-only segments: the role declares no rules there - and must therefore claim none."""
    saved = """*nat
-A POSTROUTING -s 10.0.0.0/8 -o eth0 -j MASQUERADE
COMMIT"""
    plan = nat_reconcile(saved, [], [])
    assert plan["owned"] == 0
    assert plan["add"] == [] and plan["delete"] == []


# --- what must never be claimed -------------------------------------------


def test_a_rule_somebody_added_by_hand_is_never_removed():
    """The dangerous failure mode of any reconciler. An uncommented rule for a
    range this role does not manage belongs to whoever put it there."""
    hand = """*nat
-A POSTROUTING -s 192.168.50.0/24 -o vmbr1 -j MASQUERADE
-A POSTROUTING -s 203.0.113.0/30 -o vmbr1 -j MASQUERADE
COMMIT"""
    plan = _plan(hand, [WAN_BUILD])
    assert plan["owned"] == 1
    assert "192.168.50.0/24" not in " ".join(plan["delete"])


def test_a_rule_with_somebody_elses_comment_is_never_removed():
    """Ownership by comment is by THIS role's texts, not by having a comment."""
    other = """*nat
-A POSTROUTING -s 203.0.113.0/30 -o vmbr1 -m comment --comment "hand-added, do not touch" -j MASQUERADE
COMMIT"""
    plan = _plan(other, [WAN_BUILD])
    assert plan["owned"] == 0
    assert plan["delete"] == []
    assert plan["add"] == [WAN_BUILD]


def test_only_postrouting_masquerade_is_considered():
    """A DNAT in PREROUTING, or a SNAT to a fixed address, is not this role's
    and is not even parsed."""
    mixed = """*nat
-A PREROUTING -d 1.2.3.4/32 -p tcp --dport 443 -j DNAT --to-destination 10.0.0.5
-A POSTROUTING -s 203.0.113.0/30 -o vmbr1 -j SNAT --to-source 10.1.1.1
COMMIT"""
    plan = _plan(mixed, [WAN_BUILD])
    assert plan["delete"] == []
    assert plan["owned"] == 0


def test_a_bare_address_and_a_slash_32_are_the_same_rule():
    """iptables-save prints a /32 for a single address; comparing the strings
    would re-add a rule that is already there on every run."""
    saved = """*nat
-A POSTROUTING -s 10.0.0.1/32 -o vmbr1 -m comment --comment "fundament egress wan" -j MASQUERADE
COMMIT"""
    plan = _plan(saved, [{"source": "10.0.0.1", "out_interface": "vmbr1",
                          "comment": "fundament egress wan"}])
    assert plan["add"] == [] and plan["delete"] == []


# --- how the role applies it ----------------------------------------------

FORWARD = {"address": "192.0.2.5", "proto": "tcp", "port": 2222, "to_address": "192.0.2.9",
           "to_port": 22, "comment": "fundament forward gate", "translate": True}
FORWARD_SAVED = """*nat
-A PREROUTING -d 192.0.2.5/32 -p tcp -m tcp --dport 2222 -m comment --comment "fundament forward gate" -j DNAT --to-destination 192.0.2.9:22
-A POSTROUTING -d 192.0.2.9/32 -p tcp -m tcp --dport 22 -m comment --comment "fundament forward gate" -j MASQUERADE
COMMIT
"""


def test_a_forward_in_place_changes_nothing():
    assert forward_reconcile(FORWARD_SAVED, [FORWARD]) == {"add": [], "delete": []}


def test_a_forward_no_entry_names_is_retired_whole():
    plan = forward_reconcile(FORWARD_SAVED, [])
    assert plan["add"] == [] and len(plan["delete"]) == 2
    assert plan["delete"][0].startswith("PREROUTING ")
