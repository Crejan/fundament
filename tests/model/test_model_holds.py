"""A role holds groups of tier entitlement: the load checks, and the memberships a local site
derives (doc/model/groups.md#what-a-role-holds)."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError, entitlement_holders, local_users
from fundament_model.bindings import bind_ipa_cert, bind_ipa_group_pubkeys, bind_ldap_client
from fundament_model.people import directory_services
from fundament_model.profile_table import role_list
from fundament_model.query import providers

HELD = "ent-thread-scheduling-use"


def _change(copy, rel: str, change) -> None:
    data = copy.data(rel)
    change(data)
    copy.write(rel, data)


def _fails(copy, problem: str) -> None:
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def _local(copy, holds: list[str], rows: dict | None = None) -> None:
    """The local fixture site with the broker and a service for agents, and `team` holding."""
    release = {"url": "https://releases.example.net/tools.tar.gz", "sha256": "0" * 64}
    _change(copy, "services.yml", lambda s: s.update({
        "approvals": {"type": "approval-broker", "provided_by": {"host": "jump"},
                      "params": {"release": release}},
        "agents": {"type": "player", "provided_by": {"host": "quorum"},
                   "params": {"groups": ["team"], "release": release}}}))

    def identity(data):
        data["groups"]["team"]["holds"] = holds
        data["groups"].update({HELD: {"tier": "entitlement", "gid": 2003}} | (rows or {}))
    _change(copy, "identity.yml", identity)


@pytest.mark.parametrize("holds, rows, problem", [
    (["team"], None, "identity group team: holds team: a role never holds itself"),
    (["family"], {"family": {"tier": "role", "gid": 2004}},
     "holds family: a group of tier role; a role holds groups of tier entitlement alone"),
    (["ent-nothing"], None, "holds ent-nothing: no identity group; it is neither a row of"),
    (["ent-place-admin"], None, "which is not in force on this site, so the group does not"),
    ([HELD, HELD], None, "holds lists ent-thread-scheduling-use twice"),
    (["ent-extra"], {"ent-extra": {"tier": "entitlement"}},
     "identity group ent-extra: needs a gid for local users; the role team holds it"),
    ([], {HELD: {"tier": "entitlement", "gid": 2003, "holds": ["ent-extra"]},
          "ent-extra": {"tier": "entitlement", "gid": 2004}},
     "holds is a role group's; this one is of tier entitlement"),
])
def test_the_load_refuses_a_hold_that_is_none(copy_two, holds, rows, problem):
    _local(copy_two, holds, rows)
    _fails(copy_two, problem)


def test_a_profile_never_lists_what_its_role_holds(copy_two):
    _local(copy_two, [HELD])

    def profile(people):
        name, row = next((n, p) for n, p in people["profiles"].items() if "team" in p["groups"])
        row["groups"].append(HELD)
    _change(copy_two, "people.yml", profile)
    _fails(copy_two, f"{HELD} is held by its role team")


def _directory(copy, holds: dict[str, list[str]]) -> None:
    """The directory fixture site, its roles holding what is named; the profiles drop it."""
    def identity(data):
        for role, held in holds.items():
            data["groups"][role]["holds"] = held
    _change(copy, "identity.yml", identity)

    def profiles(people):
        for row in people["profiles"].values():
            held = {g for role in row["groups"] for g in holds.get(role, ())}
            row["groups"] = [g for g in row["groups"] if g not in held]
    _change(copy, "people.yml", profiles)


def _local_carol(site):
    return next(u for u in local_users(site, "quorum") if u.name == "carol")


def _directory_server(site):
    return providers(site, directory_services(site)[0])[0]


def _hosted_grant_groups(site):
    host = next(h for h in sorted(site.hosts) if any(
        r.role == "fundament.linux.ldap_client" for r in role_list(site, h)))
    grants = {g["name"]: g for g in bind_ldap_client(site, host)["ldap_client_grants"]}
    return grants["ops"]["groups"]


def _hosted_ops(copy, holds: list[str]) -> None:
    def identity(data):
        data["groups"]["ent-ops"] = {"tier": "entitlement", "gid": 20100}
        data["groups"]["engineers"]["holds"] = holds
        data["grants"]["ops"] = {"description": "x", "group": "ent-ops",
                                 "commands": ["/usr/bin/true"]}
    _change(copy, "identity.yml", identity)


def test_a_held_group_reaches_every_reader_of_it(copy_two, copy, copy_hosted):
    _local(copy_two, [HELD])
    site = copy_two.load()
    assert (HELD, 2003) in _local_carol(site).groups
    assert "carol" in entitlement_holders(site, "thread-scheduling-use")

    _directory(copy, {"team": ["files-users", "ent-remote"]})
    site = copy.load()
    server = _directory_server(site)
    assert bind_ipa_group_pubkeys(site, server)["ipa_group_pubkeys_accounts"]["demo"] == ["team"]
    assert bind_ipa_cert(site, server)["ipa_cert_required_groups"] == ["ent-remote", "team"]
    # The directory makes nobody a member: no person's or account's groups change.
    assert "ent-remote" not in site.identity.accounts["svc-desktops"].groups

    _hosted_ops(copy_hosted, ["ent-ops"])
    assert _hosted_grant_groups(copy_hosted.load()) == ["ent-ops", "engineers"]


def test_a_dropped_hold_ends_the_right(copy_two, copy, copy_hosted):
    _local(copy_two, [HELD])
    _local(copy_two, [])
    site = copy_two.load()
    assert not any(g == HELD for u in local_users(site, "quorum") for g, _ in u.groups)

    _directory(copy, {"team": ["files-users", "ent-remote"]})
    _directory(copy, {"team": []})
    site = copy.load()
    bound = bind_ipa_cert(site, _directory_server(site))
    assert bound["ipa_cert_required_groups"] == ["ent-remote"]

    _hosted_ops(copy_hosted, ["ent-ops"])
    _hosted_ops(copy_hosted, [])
    assert _hosted_grant_groups(copy_hosted.load()) == ["ent-ops"]


def test_a_one_name_reader_never_drops_holders_silently(copy):
    _directory(copy, {"team": ["ent-cloud"]})
    _fails(copy, "identity group team: holds ent-cloud, which the booking service and its "
                 "nodes (estate lab, group) reads as one group name")


def test_an_entitlement_nobody_holds_is_a_finding_until_a_role_holds_it(copy):
    def unheld(site):
        return [f for f in site.findings if f.startswith("entitlement network-admin:")]
    assert len(unheld(copy.load())) == 1
    _directory(copy, {"team": ["ent-network-admin"]})
    assert unheld(copy.load()) == []
