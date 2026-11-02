"""Targets, tier role orders, the run's files and the report (runner design note 6, 8)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from fundament_cli.converge import report
from fundament_cli.converge.errors import Refused
from fundament_cli.converge.targets import (
    RUN_VAR,
    Targets,
    _merge,
    run_vars,
    site_role_sources,
    targets,
    tier_roles,
    tiers,
    write_run_files,
)
from fundament_model import load_site, run_slots
from fundament_model.entities import TIERS
from fundament_model.inventory import PROJECTED, inventory
from fundament_model.profile_table import RoleEntry, role_list

ROOT = Path(__file__).resolve().parents[2]


class UnsafeLoader(yaml.SafeLoader):
    """Reads `!unsafe` as the mapping it tags (Ansible's loader marks it untrusted)."""


UnsafeLoader.add_constructor(
    "!unsafe", lambda loader, node: loader.construct_mapping(node, deep=True))
EXAMPLE = ROOT / "tests" / "model" / "fixtures" / "sites" / "example"


@pytest.fixture(scope="module")
def site():
    return load_site(EXAMPLE)


@pytest.fixture(scope="module")
def inv(site):
    return inventory(site)


def test_without_a_limit_every_managed_host(site, inv):
    t = targets(site, inv, [])
    assert t.hosts == inv.groups["managed"] and t.hub_only == () and t.hubs == {}


def test_a_host_limit_adds_its_managed_hubs_and_drops_the_rest(site, inv):
    """Review 1 finding 1: a hub the product does not manage (the firewall appliance) is
    dropped and reported; its refresh is not this theme's."""
    t = targets(site, inv, ["anchor1"])
    assert t.hosts == ("anchor1",) and t.hub_only == ("store",)
    assert t.hubs == {"store": {"for": ["anchor1"], "reasons": ["scrape"]}}
    assert t.dropped == {"fw": {"for": ["anchor1"], "reasons": ["dhcp", "dns", "router"]}}


def test_no_hubs_drops_them(site, inv):
    assert targets(site, inv, ["anchor1"], no_hubs=True) == Targets(("anchor1",), ())
    assert targets(site, inv, ["anchor1"], no_hubs=True).dropped == {}


def test_a_hub_that_is_a_target_is_no_hub_only(site, inv):
    t = targets(site, inv, ["anchor1", "store"])
    assert t.hosts == ("anchor1", "store") and "store" not in t.hub_only


def test_a_class_limit_maps_to_its_group_and_adds_hubs(site, inv):
    t = targets(site, inv, ["hypervisor"])
    assert t.hosts == inv.groups["class_hypervisor"] and "store" in t.hub_only
    assert "fw" in t.dropped and "fw" not in t.hub_only


@pytest.mark.parametrize("name, rule", [
    ("nope", "neither a model host nor a class"),
    ("class_*", "neither a model host nor a class"),
    ("old1", "a parked host or a device"),
    ("kiosk", "no host of the run has class kiosk"),
])
def test_bad_limits_are_refused(site, inv, name, rule):
    with pytest.raises(Refused, match=rule.replace("*", r"\*")):
        targets(site, inv, [name])


def test_a_name_that_is_host_and_class_is_refused(site, inv, monkeypatch):
    monkeypatch.setitem(site.catalogue.classes, "anchor1", site.catalogue.classes["kiosk"])
    with pytest.raises(Refused, match="both a host and a class"):
        targets(site, inv, ["anchor1"])


def test_every_host_list_is_a_subsequence_of_its_tier_order(site, inv):
    roles = tier_roles(site, inv)
    assert list(roles) == list(TIERS)
    for host in inv.groups["managed"]:
        order = [e.role for e in roles[inv.hosts[host]["fundament_tier"]]]
        mine = [e.role for e in role_list(site, host)]
        positions = [order.index(r) for r in mine]
        assert positions == sorted(positions), host


def test_contradicting_orders_are_refused():
    a, b = RoleEntry("a", "os", ()), RoleEntry("b", "os", ())
    with pytest.raises(Refused, match="tier client: the hosts' role orders contradict"):
        _merge([(a, b), (b, a)], "client")


def test_ties_break_by_phase_then_name():
    x = RoleEntry("x", "service", ())
    y = RoleEntry("y", "os", ())
    z = RoleEntry("z", "os", ())
    assert [e.role for e in _merge([(x,), (z,), (y,)], "t")] == ["y", "z", "x"]


def test_the_run_files(site, inv, tmp_path):
    chosen = targets(site, inv, ["anchor1"])
    plan = tiers(inv, chosen)
    assert plan["shared"] == ["anchor1"] and plan["identity"] == ["store"]
    assert plan["appliance"] == []
    assert set(plan) == set(TIERS)
    slots = run_slots(site, [*chosen.hosts, *chosen.hub_only])
    variables = run_vars(EXAMPLE, EXAMPLE, "c1", "r1", chosen, tier_roles(site, inv), plan, slots,
                         site_role_sources(site, EXAMPLE), tmp_path / "site-params")
    assert list(variables) == [RUN_VAR] and RUN_VAR not in PROJECTED
    assert variables[RUN_VAR]["slots"] == list(slots)
    write_run_files(tmp_path, EXAMPLE, variables, chosen)
    text = (tmp_path / "run.yml").read_text()
    assert text.startswith(f"{RUN_VAR}: !unsafe\n")
    assert yaml.load(text, Loader=UnsafeLoader) == variables
    assert (tmp_path / "limit").read_text() == "anchor1\nstore\n"
    assert json.loads((tmp_path / "site.fundament.yml").read_text()) == {
        "plugin": "fundament.core.site", "site": str(EXAMPLE)}


@pytest.mark.parametrize("play, rc, code", [
    (None, 0, 0), (None, 2, 1), ({"exit": None}, 4, 1), ({"exit": 3}, 2, 3),
    ({"exit": 2}, 2, 2), ({"exit": 4}, 2, 4)])
def test_the_exit_code_comes_from_phase_0_first(play, rc, code):
    assert report.exit_code(play, rc) == code


def test_the_report_text_names_everything(tmp_path):
    data = {
        "site": "example", "commit": "c1", "exit": 3,
        "versions": {"fundament-cli": "0.2.0"}, "executables": {"ssh": "/usr/bin/ssh"},
        "targets": ["anchor1"],
        "hubs": {"fw": {"reasons": ["dns"], "for": ["anchor1"]}},
        "dropped": {"sw9": {"reasons": ["dhcp"], "for": ["anchor1"]}},
        "warnings": ["near the bound"],
        "first_contacts": [{"host": "hv1", "fingerprint": "SHA256:x", "matches_public": None}],
        "scans": [{"host": "robot1", "fingerprints": ["SHA256:y"],
                   "ref": "host/robot1/ssh-host-key"}],
        "public_files": ["public/host/hv1/ssh-host-key.pub"],
        "host_trust": {"anchor1": "carried-pre-delivery", "hv1": "first-use",
                       "jump": "half", "spoke1": "refused"},
        "probes": [{"host": "spoke1", "fingerprints": ["SHA256:imp"], "accepted": "none",
                    "line": "spoke1 presented SHA256:imp, which is neither its public half "
                            "(SHA256:h) nor the line carried for it (none)"}],
        "first_use": ["hv1"],
        "log": "/out/ansible.log",
        "play": {"preflight": {"refusals": [], "warnings": ["near the bound"]},
                 "gate": {"generated": {"host/hv1/ssh-host-key": {
                     "type": "ed25519", "fingerprint": "SHA256:z", "public_key": "ssh-ed25519 A"}},
                     "missing": ["site/licence"]},
                 "recap": {"anchor1": {"ok": 3, "failures": 0}}}}
    text = report.write(tmp_path, data)
    assert json.loads((tmp_path / "report.json").read_text()) == data
    assert (tmp_path / "report.txt").read_text() == text
    for piece in ("exit 3", "hub fw: dns (for anchor1)",
                  "hub sw9 dropped: dhcp (for anchor1); not managed, its refresh is not "
                  "this run's", "warning: near the bound",
                  "generated: host/hv1/ssh-host-key (fingerprint SHA256:z, type ed25519)",
                  "missing: site/licence", "first contact: hv1 SHA256:x",
                  "host key of robot1: SHA256:y", "commit: public/host/hv1/ssh-host-key.pub",
                  "recap anchor1: failures=0 ok=3", "log: /out/ansible.log",
                  "host key accepted for anchor1: the line carried for it (its "
                  "pre-delivery key", "host key accepted for jump: its public half",
                  "host key accepted for hv1: first use",
                  "host key accepted for spoke1: none: it presents neither",
                  "probe: spoke1 presented SHA256:imp, which is neither its public half "
                  "(SHA256:h) nor the line carried for it (none)"):
        assert piece in text, piece
    assert text.splitlines()[-1] == ("trusted on first use (no public half, nothing "
                                     "carried; check their fingerprints out of band): hv1")
    assert text.count("near the bound") == 1 and "ssh-ed25519 A" not in text
