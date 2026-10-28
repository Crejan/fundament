"""Decision 46, ruling 1: every model string that names a remote account is a login name.

The first three cases are the guiding review's `q1-user` reproduction on the load side: a
carrier's login user that ssh would run as a shell command or read as a new config block.
"""

from __future__ import annotations

import re

import pytest
import yaml

from fundament_model import ModelError
from fundament_model._check import LOGIN

RULE = "is not a login name (a lowercase letter or _, then lowercase letters, digits, _ or -, " \
       "at most 32)"
PAYLOADS = [
    "x$(touch M)",
    "x -W [%h]:%p 192.0.2.1\nHost *\n  ProxyCommand /usr/bin/touch M\n#",
    "a b",
]


def fails(copy, expected: str) -> None:
    with pytest.raises(ModelError, match=re.escape(expected)):
        copy.load()


def carrier(copy, user: str) -> None:
    """robot1 a carrier reached directly with `user` as its login, robot2 behind it."""
    copy.write("hosts/robot1.yml", {"kind": "machine",
                                    "login": {"user": user, "become": "none"}})
    copy.write("hosts/robot2.yml", {"kind": "machine",
                                    "login": {"user": "robot", "become": "none"},
                                    "reach": {"via": "robot1"}})
    copy.append("attachments/backend.yml",
                '11: {owner: robot2, static: true, mac: "02:00:00:00:09:02"}\n')


def test_a_benign_carrier_loads(copy):
    carrier(copy, "robot")
    copy.load()


@pytest.mark.parametrize("user", PAYLOADS, ids=["substitution", "newline-host-block", "space"])
def test_a_carrier_login_user_that_is_no_name_is_refused_at_load(copy, user):
    carrier(copy, user)
    fails(copy, f"host robot1 login: user {user!r} {RULE}")


@pytest.mark.parametrize("user", ["robot\n", "Robot", "1robot", "a" * 33, "-oProxy", "r@b",
                                  'r"b', "r%h"])
def test_login_user_takes_the_posix_pattern_only(copy, user):
    copy.write("hosts/robot1.yml", {"kind": "machine", "login": {"user": user, "become": "none"},
                                    "reach": {"via": "jump"}})
    fails(copy, f"host robot1 login: user {user!r} {RULE}")


@pytest.mark.parametrize("user", ["_svc", "ec2_user", "a" * 32, "op-1"])
def test_login_user_takes_underscores_and_32_characters(copy, user):
    copy.write("hosts/robot1.yml", {"kind": "machine", "login": {"user": user, "become": "none"},
                                    "reach": {"via": "jump"}})
    copy.load()


def test_the_pattern_never_admits_a_trailing_newline():
    assert LOGIN.match("robot\n") and not LOGIN.fullmatch("robot\n")


def test_a_grant_runas_is_a_login(copy):
    copy.replace("identity.yml", "    runas: root\n", "    runas: 'root ALL=(ALL)'\n")
    fails(copy, "grant restart-wiki: runas 'root ALL=(ALL)' " + RULE)


@pytest.mark.parametrize("key", ["owner", "group"])
def test_a_share_owner_and_group_are_logins(copy, key):
    copy.replace("storage.yml", f"    {key}: root\n", f"    {key}: 'root;id'\n")
    fails(copy, f"share homes: {key} 'root;id' {RULE}")


def test_an_offsite_account_is_a_login(copy):
    copy.replace("site.yml", "account: u0001}", "account: 'u0001 -oX'}")
    fails(copy, f"provider vault-box: account 'u0001 -oX' {RULE}")


def test_an_offsite_admin_login_is_a_login(copy_two):
    copy_two.replace("site.yml", "admin_login: admin", "admin_login: \"$(id)\"")
    fails(copy_two, f"provider far-box: admin_login '$(id)' {RULE}")


def test_a_web_hosting_account_is_a_login(copy):
    copy.replace("site.yml", "account: site,", 'account: "site\\nx",')
    fails(copy, f"provider webspace: account 'site\\nx' {RULE}")


def test_a_retired_login_is_a_login(copy_two):
    copy_two.replace("people.yml", "login: erin,", "login: Erin,")
    fails(copy_two, "people.yml retired uid 0 login: 'Erin' is not a valid login")


def test_the_product_system_accounts_are_logins():
    from fundament_model.catalogue import product_catalogue  # noqa: F401
    from fundament_model.system_accounts import FILE, system_accounts

    accounts = system_accounts()
    assert accounts.logins and all(LOGIN.fullmatch(n) for n in accounts.logins), FILE
    assert all(LOGIN.fullmatch(n) for n in accounts.groups)


def test_the_payloads_are_valid_yaml_strings(tmp_path):
    """The refusal is the model's, not the YAML parser's: each payload loads as a string."""
    for user in PAYLOADS:
        assert yaml.safe_load(yaml.safe_dump({"u": user}))["u"] == user
