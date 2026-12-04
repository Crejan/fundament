"""A role holds groups of tier entitlement: the load checks, and the memberships a local site
derives (doc/model/groups.md#what-a-role-holds)."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError, entitlement_holders, local_users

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


def test_a_local_user_in_a_role_is_in_what_it_holds_until_the_line_goes(copy_two):
    _local(copy_two, [HELD])
    site = copy_two.load()
    carol = next(u for u in local_users(site, "quorum") if u.name == "carol")
    assert (HELD, 2003) in carol.groups
    assert "carol" in entitlement_holders(site, "thread-scheduling-use")
    _local(copy_two, [])
    site = copy_two.load()
    assert not any(g == HELD for u in local_users(site, "quorum") for g, _ in u.groups)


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
