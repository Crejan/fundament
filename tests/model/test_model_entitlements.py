"""Entitlements: declared once with what they bring, delivered on the hosts of their entry
(doc/model/groups.md)."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError, entitlement_effects, entitlement_holders
from fundament_model.bindings import bind_group_limits, bind_player
from fundament_model.entities import Effect
from fundament_model.profile_table import role_list

SHA = "0" * 64
NOBODY = ("host quorum: entitlement thread-scheduling-use brings right thread-scheduling, and no "
          "local user")


def _player(copy) -> None:
    """The broker on jump and the service for agents on quorum, where the team logs in."""
    services = copy.data("services.yml")
    services["approvals"] = {"type": "approval-broker", "provided_by": {"host": "jump"},
                             "params": {"release": {"path": "/srv/tools.tar.gz", "sha256": SHA}}}
    services["agents"] = {"type": "player", "provided_by": {"host": "quorum"},
                          "params": {"groups": ["team"], "release": {
                              "url": "https://releases.example.net/tools.tar.gz",
                              "sha256": SHA}}}
    copy.write("services.yml", services)


def _identity(copy, groups: dict | None = None, entitlements: dict | None = None) -> None:
    identity = copy.data("identity.yml")
    identity["groups"].update(groups or {})
    if entitlements is not None:
        identity["entitlements"] = entitlements
    copy.write("identity.yml", identity)


def _holds(copy, login: str, group: str) -> None:
    persons = copy.data("persons.yml")
    persons[login]["groups"].append(group)
    copy.write("persons.yml", persons)


def fails(copy, problem: str) -> None:
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def test_a_product_entitlement_brings_its_group_and_its_right_to_the_types_providers(copy_two):
    _player(copy_two)
    site = copy_two.load()
    group = site.identity.groups["ent-thread-scheduling-use"]
    assert (group.tier, group.gid) == ("entitlement", None)
    assert [(e.entitlement, e.group, e.effect) for e in entitlement_effects(site, "quorum")] == [
        ("thread-scheduling-use", "ent-thread-scheduling-use",
         Effect("right", "thread-scheduling"))]
    assert [e.entitlement for e in entitlement_effects(site, "jump")] == ["approval-broker-admin"]
    assert bind_player(site, "quorum")["player_user_group"] == "ent-thread-scheduling-use"
    # Nobody holds it: it loads, and check says the right admits nobody.
    assert any(f.startswith(NOBODY) for f in site.findings)


def test_a_holder_with_an_account_on_the_host_clears_the_finding(copy_two):
    _player(copy_two)
    _holds(copy_two, "carol", "ent-thread-scheduling-use")
    # The group a local person names needs a gid: the site states it by writing the row.
    fails(copy_two, "person carol: group ent-thread-scheduling-use needs a gid for local users")
    _identity(copy_two, {"ent-thread-scheduling-use": {"tier": "entitlement", "gid": 2003}})
    site = copy_two.load()
    assert not any(f.startswith(NOBODY) for f in site.findings)
    assert entitlement_holders(site, "thread-scheduling-use") == ("carol",)
    _identity(copy_two, {"ent-thread-scheduling-use": {"tier": "role", "gid": 2003}})
    fails(copy_two, "entitlement thread-scheduling-use: group ent-thread-scheduling-use is a "
                    "role group")


def test_a_site_maps_a_product_entitlement_to_its_own_group_and_never_redefines_it(copy_two):
    _player(copy_two)
    _identity(copy_two, entitlements={"thread-scheduling-use": {"group": "ent-media"}})
    site = copy_two.load()
    assert "ent-thread-scheduling-use" not in site.identity.groups
    assert bind_player(site, "quorum")["player_user_group"] == "ent-media"
    _identity(copy_two, entitlements={"thread-scheduling-use": {"group": "team"}})
    fails(copy_two, "entitlement thread-scheduling-use: group team is a role group")
    _identity(copy_two, entitlements={"thread-scheduling-use": {
        "group": "ent-media", "description": "x", "hosts": ["managed"],
        "brings": [{"right": "thread-scheduling"}]}})
    fails(copy_two, "identity entitlement thread-scheduling-use: an entitlement of service type "
                    "player")


def test_an_effect_is_of_the_vocabulary_and_delivered_where_its_role_runs(copy_two):
    _player(copy_two)
    _identity(copy_two, entitlements={"tuners": {
        "description": "x", "hosts": ["managed"], "brings": [{"ulimit": {"rtprio": 95}}]}})
    fails(copy_two, "identity entitlement tuners brings 0: 'ulimit' is no effect")
    # The site's own entitlement on every managed host: jump runs no player role, and quorum
    # would get the right from two groups.
    _identity(copy_two, entitlements={"tuners": {
        "description": "x", "hosts": ["managed"], "brings": [{"right": "thread-scheduling"}]}})
    with pytest.raises(ModelError) as refused:
        copy_two.load()
    problems = "\n".join(refused.value.problems)
    assert ("host jump: entitlement tuners brings right thread-scheduling, which "
            "fundament.workstation.player delivers, and the host does not run it") in problems
    assert ("host quorum: entitlements thread-scheduling-use and tuners both bring right "
            "thread-scheduling") in problems


def test_limits_reach_the_entitlements_groups_with_the_sites_values_over_the_products(copy_two):
    """The workstation class brings `realtime-use` to desk1; thread-scheduling-use brings no
    limits, so the player's host runs no group_limits. One file per host, one line set per group;
    on a local site a group nobody holds is a finding, and an unprivileged container cannot raise
    a hard limit."""
    _player(copy_two)
    site = copy_two.load()
    assert bind_group_limits(site, "desk1") == {"group_limits_groups": [
        {"group": "ent-realtime-use", "rtprio": 90, "nice": -20, "memlock": "unlimited"}]}
    assert "fundament.linux.group_limits" in {r.role for r in role_list(site, "desk1")}
    assert "fundament.linux.group_limits" not in {r.role for r in role_list(site, "jump")}
    assert "fundament.linux.group_limits" not in {r.role for r in role_list(site, "quorum")}
    assert any(f.startswith("host desk1: entitlement realtime-use brings limits rtprio 90")
               for f in site.findings)
    _identity(copy_two, entitlements={"tuners": {
        "description": "x", "hosts": ["managed"], "brings": [{"limits": {"rtprio": 50}}]}})
    assert any(f.startswith("host quorum: entitlement tuners brings limits to an "
                            "unprivileged container") for f in copy_two.load().findings)
    # A site states values key by key on the mapping row, with or without a group.
    _identity(copy_two, entitlements={"realtime-use": {"group": "ent-media",
                                                   "limits": {"rtprio": 70}}})
    site = copy_two.load()
    assert bind_group_limits(site, "desk1")["group_limits_groups"] == [
        {"group": "ent-media", "rtprio": 70, "nice": -20, "memlock": "unlimited"}]
    _identity(copy_two, entitlements={"realtime-use": {"limits": {"rtprio": 100}}})
    fails(copy_two, "identity entitlement realtime-use limits: rtprio")
    _identity(copy_two, entitlements={"realtime-use": {"limits": {"stack": 8192}}})
    fails(copy_two, "identity entitlement realtime-use limits: unknown key(s) stack")


def test_where_an_entitlement_lands_is_one_answer(copy_two):
    """A site class that takes the workstation profile without the workstation class: the
    realtime limits land on its host through their anchor role, and the query that answers
    where the entitlement lands names that host too."""
    from fundament_model.entitlements import entitlement_hosts, entitlements, group_limits

    copy_two.append("catalogue/classes.yml", "bench-node:\n  description: A bench machine.\n"
                                             "  kinds: [machine]\n  implies: [managed]\n"
                                             "  profiles: [workstation]\n")
    copy_two.replace("hosts/probe.yml", "hardware: generic-server\n",
                     "hardware: generic-server\nclasses: [bench-node]\n")
    site = copy_two.load()
    ent = entitlements(site)["realtime-use"]
    landing = [h for h in sorted(site.hosts) if any(g == ent.group for g, _ in
                                                    group_limits(site, h))]
    assert "probe" in landing
    assert entitlement_hosts(site, ent) == landing
