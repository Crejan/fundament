"""google-sso: the uid a hosted directory hands out next, the order the offboarding calls the
Directory API in, and the scopes each action asks for (module_utils/workspace.py)."""

import ast
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from ansible_collections.fundament.identity.plugins.module_utils import workspace
from ansible_collections.fundament.identity.plugins.module_utils.workspace import next_uid
from googleapiclient.discovery_cache import get_static_doc
from googleapiclient.errors import HttpError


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


class Recorder:
    """Any resource and method of the client: notes `resource.method` and answers as little
    as the module needs. `record` is the user the provider has, None for none."""

    def __init__(self, record: dict | None) -> None:
        self.record = record
        self.calls: set[str] = set()

    def __getattr__(self, resource: str):
        me = self

        class Resource:
            def __getattr__(self, method: str):
                name = f"{resource}.{method}"

                def call(**_kwargs):
                    me.calls.add(name)
                    return Call(lambda: me.answer(name))
                return call
        return Resource

    def answer(self, name: str) -> dict:
        if name == "users.get":
            if self.record is None:
                raise HttpError(SimpleNamespace(status=404, reason="Not Found"), b"")
            return self.record
        return {"groups.list": {"groups": [{"email": "g1"}]},
                "members.hasMember": {"isMember": False}}.get(name, {})


PERSON = {**INPUTS, "login": "carol", "given": "Carol", "family": "Example", "keys": ["k"],
          "home": "/home/carol", "shell": "/bin/bash", "id_range": [10000, 10010],
          "retired_uids": [], "groups": ["g2"]}


def onboard(svc: Recorder) -> None:
    _steps, plan = workspace.onboard_plan(svc, PERSON)
    workspace.onboard_apply(svc, PERSON, plan, "x")


ACTIONS = {
    "onboard": (onboard, [None, {"sshPublicKeys": []}]),
    "offboard": (offboard, [{"sshPublicKeys": [{"key": "k"}]}]),
    "status": (lambda svc: workspace.status_answer(svc, PERSON), [{}]),
    "vpn_groups": (lambda svc: workspace.member_of(svc, {**PERSON, "groups": {"a": "g1"}}), [{}]),
}


def calls_in_the_source() -> set[str]:
    """Every `svc.<resource>().<method>` the module writes."""
    tree = ast.parse(Path(workspace.__file__).read_text())
    return {f"{node.value.func.attr}.{node.attr}" for node in ast.walk(tree)
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Attribute)
            and isinstance(node.value.func.value, ast.Name) and node.value.func.value.id == "svc"}


def test_every_directory_call_is_covered_by_a_scope_its_action_asks_for():
    """Which scopes a method accepts is Google's own statement: the discovery document the
    client ships and builds the service from."""
    resources = json.loads(get_static_doc("admin", "directory_v1"))["resources"]
    assert set(ACTIONS) == set(workspace.SCOPES)
    made: set[str] = set()
    for action, (run, records) in ACTIONS.items():
        calls: set[str] = set()
        for record in records:
            svc = Recorder(record)
            run(svc)
            calls |= svc.calls
        for name in calls:
            resource, method = name.split(".")
            accepted = resources[resource]["methods"][method]["scopes"]
            assert set(accepted) & set(workspace.SCOPES[action]), (action, name, accepted)
        made |= calls
    # A call none of the runs above reaches would be a call nothing checked.
    assert made == calls_in_the_source()
