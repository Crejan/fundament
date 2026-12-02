"""google-sso: the uid a hosted directory hands out next, and the order the offboarding calls the
Directory API in (module_utils/workspace.py)."""

import pytest
from ansible_collections.fundament.identity.plugins.module_utils import workspace
from ansible_collections.fundament.identity.plugins.module_utils.workspace import next_uid


def test_the_next_uid_follows_the_highest_and_never_reuses_a_retired_one():
    assert next_uid(set(), 10000, 10010, []) == 10000
    assert next_uid({10000, 10003, 99999}, 10000, 10010, [10004]) == 10005


def test_a_full_range_is_refused():
    with pytest.raises(ValueError, match="is full"):
        next_uid({10010}, 10000, 10010, [])


class Call:
    def __init__(self, fn) -> None:
        self.fn = fn

    def execute(self):
        return self.fn()


class Directory:
    """The Directory API's calls the offboarding makes, over one user, in the order they come.
    `fail_on` raises at the first call of that name."""

    def __init__(self, fail_on: str = "") -> None:
        self.user = {"suspended": False, "sshPublicKeys": [{"key": "k"}]}
        self.member_of = ["g1", "g2"]
        self.calls: list[str] = []
        self.fail_on = fail_on

    def note(self, name: str) -> None:
        if name == self.fail_on:
            self.fail_on = ""
            raise RuntimeError(f"{name} refused")
        self.calls.append(name)

    def users(self):
        me = self

        class Users:
            def get(self, userKey, projection):
                return Call(lambda: dict(me.user))

            def update(self, userKey, body):
                def do():
                    me.note("suspend" if "suspended" in body else "keys")
                    me.user.update(body)
                return Call(do)

            def signOut(self, userKey):
                return Call(lambda: me.note("signout"))
        return Users()

    def groups(self):
        me = self

        class Groups:
            def list(self, pageToken, userKey, maxResults):
                return Call(lambda: {"groups": [{"email": g} for g in me.member_of]})
        return Groups()

    def members(self):
        me = self

        class Members:
            def delete(self, groupKey, memberKey):
                def do():
                    me.note("member:" + groupKey)
                    me.member_of.remove(groupKey)
                return Call(do)
        return Members()


INPUTS = {"primary_email": "carol@example.org"}


def offboard(svc: Directory) -> bool:
    _steps, plan = workspace.offboard_plan(svc, INPUTS)
    workspace.offboard_apply(svc, INPUTS, plan)
    return plan["changed"]


def test_hosted_memberships_go_before_the_suspension():
    svc = Directory()
    assert offboard(svc) is True
    assert svc.calls == ["member:g1", "member:g2", "keys", "suspend", "signout"]


def test_a_second_run_finishes_a_half_offboarding():
    svc = Directory(fail_on="suspend")
    with pytest.raises(RuntimeError):
        offboard(svc)
    assert svc.member_of == [] and not svc.user["suspended"]
    assert offboard(svc) is True and svc.user["suspended"]
    assert offboard(svc) is False
