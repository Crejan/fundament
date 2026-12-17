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


INPUTS = {"primary_email": "carol@example.org", "admin_email": "admin@example.org"}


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


class Chain:
    """One step of the client's call chain, `svc.users().aliases().insert(...).execute()`:
    notes the dotted name of the method, `users.aliases.insert`, when it is executed."""

    def __init__(self, me, path: list[str], kwargs: dict | None = None) -> None:
        self.me, self.path, self.kwargs = me, path, kwargs or {}

    def __call__(self, **kwargs):
        return Chain(self.me, self.path, kwargs)

    def __getattr__(self, name: str):
        return Chain(self.me, [*self.path, name])

    def execute(self):
        name = ".".join(self.path)
        self.me.calls.add(name)
        return self.me.answer(name, self.kwargs)


class Recorder:
    """Any resource and method of the client: notes `resource.method` and answers as little
    as the module needs. `record` is the user the provider has, None for none."""

    def __init__(self, record: dict | None) -> None:
        self.record = record
        self.calls: set[str] = set()

    def __getattr__(self, resource: str):
        return Chain(self, [resource])

    def answer(self, name: str, _kwargs: dict) -> dict:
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
    # The alias is asked for and set at a provider that has no such address yet.
    aliased = Hosted({"carol@example.org": {"primaryEmail": "carol@example.org"}})
    run_onboarding(aliased, {**PERSON, "groups": [], "alias": "carol.example@example.org"})
    svc.calls |= aliased.calls


ACTIONS = {
    "onboard": (onboard, [None, {"sshPublicKeys": []}]),
    "offboard": (offboard, [{"sshPublicKeys": [{"key": "k"}]}]),
    "status": (lambda svc: workspace.status_answer(svc, PERSON), [{}]),
    "vpn_groups": (lambda svc: workspace.member_of(svc, {**PERSON, "groups": {"a": "g1"}}), [{}]),
}


def calls_in_the_source() -> set[str]:
    """Every method the module reaches on `svc`, as `resource.method` or
    `resource.subresource.method`."""
    tree = ast.parse(Path(workspace.__file__).read_text())
    found: set[tuple[str, ...]] = set()
    for node in ast.walk(tree):
        names: list[str] = []
        while isinstance(node, (ast.Attribute, ast.Call)):
            if isinstance(node, ast.Attribute):
                names.append(node.attr)
                node = node.value
            else:
                node = node.func
        if isinstance(node, ast.Name) and node.id == "svc" and len(names) >= 2:
            found.add(tuple(reversed(names)))
    # What follows `.execute()` is the answer's, not the client's.
    methods = {c[:c.index("execute")] if "execute" in c else c for c in found}
    methods = {c for c in methods if len(c) >= 2}
    # `users.aliases` is a resource on the way to `users.aliases.insert`, no call of its own.
    return {".".join(c) for c in methods
            if not any(o != c and o[:len(c)] == c for o in methods)}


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
            *path, method = name.split(".")
            node = {"resources": resources}
            for part in path:
                node = node["resources"][part]
            accepted = node["methods"][method]["scopes"]
            assert set(accepted) & set(workspace.SCOPES[action]), (action, name, accepted)
        made |= calls
    # A call none of the runs above reaches would be a call nothing checked.
    assert made == calls_in_the_source()


class Provider(Recorder):
    """The Directory API with a few groups: `groups.get` answers `status` for a group it does
    not have. Notes each write, so a test sees that none was made."""

    def __init__(self, record: dict | None, have: set[str], status: int = 404) -> None:
        super().__init__(record)
        self.have, self.status = have, status

    @property
    def writes(self) -> set[str]:
        return self.calls & {"users.insert", "users.update", "members.insert"}

    def answer(self, name: str, kwargs: dict) -> dict:
        if name == "groups.get" and kwargs["groupKey"] not in self.have:
            raise HttpError(SimpleNamespace(status=self.status, reason="x"), b"")
        return super().answer(name, kwargs)


@pytest.mark.parametrize("record", [None, {"sshPublicKeys": []}])
def test_an_onboarding_names_a_group_the_provider_does_not_have(record):
    svc = Provider(record, have={"g2"})
    person = {**PERSON, "groups": ["g1", "g2", "g3"]}
    with pytest.raises(ValueError) as refusal:
        _steps, plan = workspace.onboard_plan(svc, person)
        workspace.onboard_apply(svc, person, plan, "x")
    assert "g1, g3" in str(refusal.value) and "g2" not in str(refusal.value)
    assert "create each at the provider, then run again" in str(refusal.value)
    assert svc.writes == set()


def test_an_onboarding_gives_no_access_to_a_suspended_user():
    svc = Provider({"suspended": True, "sshPublicKeys": []}, have={"g1", "g2"})
    with pytest.raises(ValueError, match="is suspended at the provider.*by hand"):
        workspace.onboard_plan(svc, {**PERSON, "groups": ["g1", "g2"]})
    assert svc.writes == set()


def test_a_status_that_says_nothing_of_the_group_fails_with_its_address_and_status():
    svc = Provider({"sshPublicKeys": []}, have=set(), status=403)
    with pytest.raises(ValueError, match="group g2 exists.*status 403"):
        workspace.onboard_plan(svc, PERSON)


@pytest.mark.parametrize("record", [None, {"sshPublicKeys": []}])
def test_a_person_in_none_of_the_groups_gets_an_add_line_for_each(record):
    svc = Provider(record, have={"g1", "g2"})
    steps, plan = workspace.onboard_plan(svc, {**PERSON, "groups": ["g1", "g2"]})
    assert [s for s in steps if s.startswith("add")] == [
        "add carol@example.org to g1", "add carol@example.org to g2"]
    assert plan["groups"] == ["g1", "g2"]


@pytest.mark.parametrize("record", [
    {"primaryEmail": "admin@example.org"},
    {"primaryEmail": "Admin@Example.org"},
    {"primaryEmail": "carol@example.org", "aliases": ["admin@example.org"]},
    {"primaryEmail": "carol@example.org", "nonEditableAliases": ["admin@example.org"]},
])
def test_an_offboarding_refuses_the_account_the_provider_is_administered_as(record):
    svc = Provider(record, have=set())
    with pytest.raises(ValueError, match="admin@example.org.*another account.*super admin"):
        _steps, plan = workspace.offboard_plan(svc, INPUTS)
        workspace.offboard_apply(svc, INPUTS, plan)
    assert svc.writes == set() and "users.signOut" not in svc.calls


def test_the_offboarding_of_another_person_is_as_before():
    svc = Provider({"primaryEmail": "carol@example.org", "aliases": ["c@example.org"],
                    "isAdmin": True}, have=set())
    steps, plan = workspace.offboard_plan(svc, INPUTS)
    assert steps[-2:] == ["suspend carol@example.org",
                          "sign carol@example.org out of every session"]
    assert plan["suspend"]


class Hosted(Recorder):
    """A provider with users (each with the aliases it has) and groups, answering the calls an
    onboarding makes and noting the writes in order. `refuse` makes the named call fail with
    that status."""

    def __init__(self, users: dict[str, dict], groups: tuple[str, ...] = (),
                 refuse: dict[str, int] | None = None) -> None:
        super().__init__(None)
        self.accounts, self.known_groups, self.refuse = users, set(groups), refuse or {}
        self.writes: list[str] = []

    def find(self, key: str) -> dict | None:
        key = key.lower()
        return next((u for u in self.accounts.values()
                     if key in {u["primaryEmail"].lower(), *map(str.lower, u.get("aliases", []))}),
                    None)

    def answer(self, name: str, kwargs: dict) -> dict:
        if name in self.refuse:
            raise HttpError(SimpleNamespace(status=self.refuse[name], reason="x"), b"")
        if name == "users.get":
            if (user := self.find(kwargs["userKey"])) is None:
                raise HttpError(SimpleNamespace(status=404, reason="Not Found"), b"")
            return user
        if name == "groups.get":
            if kwargs["groupKey"] not in self.known_groups:
                raise HttpError(SimpleNamespace(status=404, reason="Not Found"), b"")
            return {"email": kwargs["groupKey"]}
        if name == "users.insert":
            self.writes.append(name)
            email = kwargs["body"]["primaryEmail"]
            self.accounts[email] = {"primaryEmail": email, "aliases": []}
        elif name == "users.aliases.insert":
            self.writes.append(f"{name} {kwargs['body']['alias']}")
            self.find(kwargs["userKey"]).setdefault("aliases", []).append(kwargs["body"]["alias"])
        elif name in ("users.update", "members.insert", "users.aliases.delete"):
            self.writes.append(name)
        return {"users.list": {"users": []}, "members.hasMember": {"isMember": False}
                }.get(name, {})


ALIASED = {**PERSON, "groups": [], "alias": "carol.example@example.org"}
ADD = "add the alias carol.example@example.org to carol@example.org"


def run_onboarding(svc: Hosted, inputs: dict = ALIASED) -> list[str]:
    steps, plan = workspace.onboard_plan(svc, inputs)
    workspace.onboard_apply(svc, inputs, plan, "x")
    return steps


@pytest.mark.parametrize("have", [
    None,
    {"primaryEmail": "carol@example.org", "aliases": ["other@example.org", "admin@example.org"],
     "nonEditableAliases": ["carol@other.example"], "sshPublicKeys": [{"key": "k"}],
     "posixAccounts": [{"username": "carol", "uid": "10000", "primary": True}]},
], ids=["no user yet", "a user with other aliases"])
def test_a_person_on_a_hosted_directory_gets_the_alias_of_their_name(have):
    svc = Hosted({"carol@example.org": have} if have else {})
    assert ADD in run_onboarding(svc)
    assert svc.writes[-1] == "users.aliases.insert carol.example@example.org"
    mine = svc.accounts["carol@example.org"].get("aliases")
    assert "carol.example@example.org" in mine
    # What else the account has is not the site's to remove.
    assert {"other@example.org", "admin@example.org"} <= set(mine) or have is None
    assert "users.aliases.delete" not in svc.calls
    # The next onboarding finds it there and says nothing.
    svc.writes.clear()
    assert ADD not in run_onboarding(svc)
    assert not any(w.startswith("users.aliases") for w in svc.writes)


def test_a_person_with_the_alias_gets_no_line_and_no_write():
    have = {"primaryEmail": "carol@example.org", "aliases": ["Carol.Example@Example.org", "x@y.z"],
            "sshPublicKeys": [{"key": "k"}],
            "posixAccounts": [{"username": "carol", "uid": "10000", "primary": True}]}
    svc = Hosted({"carol@example.org": have})
    assert run_onboarding(svc) == [] and svc.writes == []
    assert have["aliases"] == ["Carol.Example@Example.org", "x@y.z"]


def test_a_site_without_the_alias_asks_the_provider_for_none():
    svc = Hosted({})
    run_onboarding(svc, {**ALIASED, "alias": None})
    assert not any(c.startswith("users.aliases") for c in svc.calls)


@pytest.mark.parametrize("holder,named", [
    ({"someone@example.org": {"primaryEmail": "someone@example.org",
                              "aliases": ["carol.example@example.org"]}},
     "user someone@example.org"),
    ({"carol.example@example.org": {"primaryEmail": "carol.example@example.org"}},
     "user carol.example@example.org"),
])
def test_an_alias_another_user_has_fails_the_plan_before_any_write(holder, named):
    svc = Hosted(holder)
    with pytest.raises(ValueError, match=r"alias carol\.example@example\.org is the " + named):
        run_onboarding(svc)
    assert svc.writes == []


def test_an_alias_a_group_has_fails_the_plan_before_any_write():
    svc = Hosted({}, groups=("carol.example@example.org",))
    with pytest.raises(ValueError, match="alias carol.example@example.org is the group"):
        run_onboarding(svc)
    assert svc.writes == []


@pytest.mark.parametrize("call", ["users.get", "groups.get"])
def test_an_answer_that_says_nothing_of_the_alias_fails_with_its_status(call):
    svc = Hosted({}, refuse={call: 403})
    with pytest.raises((ValueError, HttpError)) as refusal:
        run_onboarding(svc)
    assert svc.writes == []
    if isinstance(refusal.value, ValueError):
        assert "carol.example@example.org" in str(refusal.value) and "403" in str(refusal.value)


def test_a_group_the_provider_does_not_have_fails_the_membership_read_with_its_address():
    svc = Hosted({"carol@example.org": {"primaryEmail": "carol@example.org"}},
                 refuse={"members.hasMember": 404})
    with pytest.raises(ValueError, match="group g1"):
        workspace.member_of(svc, {"primary_email": "carol@example.org", "groups": {"a": "g1"}})
