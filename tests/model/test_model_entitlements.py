"""Entitlements: declared once with what they bring, delivered on the hosts of their entry
(doc/model/groups.md)."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError, entitlement_effects, entitlement_holders
from fundament_model.bindings import bind_player
from fundament_model.entities import Effect

SHA = "0" * 64
NOBODY = "host quorum: entitlement rt-tuning brings right thread-scheduling, and no local user"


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
    group = site.identity.groups["ent-rt-tuning"]
    assert (group.tier, group.gid) == ("entitlement", None)
    assert [(e.entitlement, e.group, e.effect) for e in entitlement_effects(site, "quorum")] == [
        ("rt-tuning", "ent-rt-tuning", Effect("right", "thread-scheduling"))]
    assert entitlement_effects(site, "jump") == []
    assert bind_player(site, "quorum")["player_user_group"] == "ent-rt-tuning"
    # Nobody holds it: it loads, and check says the right admits nobody.
    assert any(f.startswith(NOBODY) for f in site.findings)


def test_a_holder_with_an_account_on_the_host_clears_the_finding(copy_two):
    _player(copy_two)
    _holds(copy_two, "carol", "ent-rt-tuning")
    # The group a local person names needs a gid: the site states it by writing the row.
    fails(copy_two, "person carol: group ent-rt-tuning needs a gid for local users")
    _identity(copy_two, {"ent-rt-tuning": {"tier": "entitlement", "gid": 2003}})
    site = copy_two.load()
    assert not any(f.startswith(NOBODY) for f in site.findings)
    assert entitlement_holders(site, "rt-tuning") == ("carol",)
    _identity(copy_two, {"ent-rt-tuning": {"tier": "role", "gid": 2003}})
    fails(copy_two, "entitlement rt-tuning: group ent-rt-tuning is a role group")


def test_a_site_maps_a_product_entitlement_to_its_own_group_and_never_redefines_it(copy_two):
    _player(copy_two)
    _identity(copy_two, entitlements={"rt-tuning": {"group": "ent-media"}})
    site = copy_two.load()
    assert "ent-rt-tuning" not in site.identity.groups
    assert bind_player(site, "quorum")["player_user_group"] == "ent-media"
    _identity(copy_two, entitlements={"rt-tuning": {"group": "team"}})
    fails(copy_two, "entitlement rt-tuning: group team is a role group")
    _identity(copy_two, entitlements={"rt-tuning": {
        "group": "ent-media", "description": "x", "hosts": ["managed"],
        "brings": [{"right": "thread-scheduling"}]}})
    fails(copy_two, "identity entitlement rt-tuning: an entitlement of service type player")


def test_an_effect_is_of_the_vocabulary_and_delivered_where_its_role_runs(copy_two):
    _player(copy_two)
    _identity(copy_two, entitlements={"tuners": {
        "description": "x", "hosts": ["managed"], "brings": [{"limits": {"rtprio": 95}}]}})
    fails(copy_two, "identity entitlement tuners brings 0: 'limits' is no effect")
    # The site's own entitlement on every managed host: jump runs no player role, and quorum
    # would get the right from two groups.
    _identity(copy_two, entitlements={"tuners": {
        "description": "x", "hosts": ["managed"], "brings": [{"right": "thread-scheduling"}]}})
    with pytest.raises(ModelError) as refused:
        copy_two.load()
    problems = "\n".join(refused.value.problems)
    assert ("host jump: entitlement tuners brings right thread-scheduling, which "
            "fundament.workstation.player delivers, and the host does not run it") in problems
    assert ("host quorum: entitlements rt-tuning and tuners both bring right "
            "thread-scheduling") in problems
