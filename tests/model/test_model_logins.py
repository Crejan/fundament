"""Every model string that names a remote account is a login name.

The first three cases are the guiding review's `q1-user` reproduction on the load side: a
carrier's login user that ssh would run as a shell command or read as a new config block.
"""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError
from fundament_model.secret_slots import derive

RULE = "is not a login name (a lowercase letter or _, then lowercase letters, digits, _ or -, " \
       "at most 32)"


def fails(copy, expected: str) -> None:
    with pytest.raises(ModelError, match=re.escape(expected)):
        copy.load()


@pytest.mark.parametrize("user", ["robot\n", "Robot", "1robot", "a" * 33, "-oProxy", "r@b",
                                  'r"b', "r%h"])
def test_login_user_takes_the_posix_pattern_only(copy, user):
    copy.write("hosts/robot1.yml", {"kind": "machine", "login": {"user": user, "become": "none"},
                                    "reach": {"via": "jump"}})
    fails(copy, f"host robot1 login: user {user!r} {RULE}")


@pytest.mark.parametrize("key", ["owner", "group"])
def test_a_share_owner_and_group_are_logins(copy, key):
    copy.replace("storage.yml", f"    {key}: root\n", f"    {key}: 'root;id'\n")
    fails(copy, f"share homes: {key} 'root;id' {RULE}")




# A realm's logins and their secret refs ------------------------------------------

def test_a_login_with_an_underscore_keeps_its_name_and_a_slug_in_its_refs(site):
    assert "svc_reports" in site.identity.accounts
    assert "account/svc-reports/password" in slot_refs_of(site)


@pytest.mark.parametrize(("first", "second"), [("svc_x", "svc-x"), ("_svc_x", "svc_x")])
def test_two_logins_of_one_secret_ref_are_refused(copy, first, second):
    copy.replace("identity.yml",
                 "  svc_reports: {kind: bind, auth: password, rbac_role: read-only}\n",
                 f"  {first}: {{kind: bind, auth: password}}\n"
                 f"  {second}: {{kind: bind, auth: password}}\n")
    fails(copy, "has the same secret refs (account/svc-x/...)")


def test_a_login_without_a_letter_is_refused(copy):
    copy.replace("identity.yml",
                 "  svc_reports: {kind: bind, auth: password, rbac_role: read-only}\n",
                 "  ___: {kind: bind, auth: password}\n")
    fails(copy, "'___' leaves no name for its secret refs")


def test_a_person_name_is_the_login_on_every_host(copy, copy_two, copy_hosted):
    from fundament_model.bindings import bind_local_accounts
    from fundament_model.hosted import onboard_inputs
    from fundament_model.vpn import vpn_identity

    # local: the host's user and the VPN certificate's subject are the row's key.
    two = copy_two.load()
    users = {u["name"] for h in two.hosts for u in bind_local_accounts(two, h)[
        "local_accounts_users"] if u["kind"] == "person"}
    assert users == set(two.persons)
    assert {vpn_identity(two, p).login for p in two.persons} == set(two.persons)
    # hosted: the provider's POSIX username is the row's key, its refs the key's slug.
    copy_hosted.replace("persons.yml", "ann:", "ann_s:")
    on = onboard_inputs(copy_hosted.load(), "ann_s")
    assert (on["login"], on["home"], on["password_ref"]) == (
        "ann_s", "/home/ann_s", "person/ann-s/initial-password")
    # A person's login is never root nor an account the product creates, active or not.
    copy_hosted.write("persons.yml", {n: {"given": "A", "family": "B"}
                                      for n in ("root", "log-pull", "page-svc")})
    with pytest.raises(ModelError) as refused:
        copy_hosted.load()
    said = "\n".join(refused.value.problems)
    assert "person root: root is a system login" in said
    assert "person log-pull: log-pull is an account of service type log-source" in said
    assert "person page-svc: page-svc is an account of a product role" in said
    # directory: a row has no second name to give the realm.
    copy.replace("persons.yml", "alice:\n", "alice:\n  username: alice2\n")
    with pytest.raises(ModelError, match="username"):
        copy.load()
    # One address is one row: a sign-in by mail maps back to exactly one login.
    copy_two.replace("persons.yml", "  uid: 1001\n", "  uid: 1001\n  mail: dave@example.net\n")
    fails(copy_two, "person dave: address dave@example.net is person carol's too")


def slot_refs_of(site) -> set[str]:
    return {d.ref for d in derive(site)[0]}
