"""The login of an account at an off-site provider is the provider's to name: it may start with a
digit, and it stands unchanged wherever the product writes it."""

from __future__ import annotations

import json
import re

import pytest

from fundament_model import ModelError, web_deploy_inputs
from fundament_model.backup_plan import settings
from fundament_model.mac_backup import target

HOST_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIIqI4910CfGV/VLbLTy6XXLKZwm/HZQSG/N0iAG0D29c"


def _state(copy, repository: str = "12345", admin: str = "1abc", mac: str = "9-{login}"):
    """example-two with the three off-site logins as given and carol's Mac backed up."""
    copy.replace("backups.yml", "account: site}", f"account: {json.dumps(repository)}}}")
    copy.replace("site.yml", "    admin_login: admin\n", f"""    admin_login: {json.dumps(admin)}
    person_backups:
      account: {json.dumps(mac)}
      path: restic
      host_key: "{HOST_KEY}"
      fresh_within_hours: 72
      stale_after_hours: 168
""")
    copy.replace("persons.yml", "  login: key+password\n  root: true\n",
                 "  login: key+password\n  root: true\n  mac_backup: {}\n")


@pytest.mark.parametrize("login", ["12345", "1abc", "ab1234", "ab1234s1", "_x", "1" * 32])
def test_an_offsite_login_the_provider_names_is_accepted_and_written_safely(copy_two, login):
    _state(copy_two, repository=login, admin=login)
    site = copy_two.load()
    flat = settings(site, "hv1", "/m", True)["backups"]["family"]
    assert flat["repository"] == f"sftp:{login}@far.example.net:/backups/site"
    words = flat["sftp_command"].split(" ")
    assert words[0] == "ssh" and words[-3:] == [f"{login}@far.example.net", "-s", "sftp"]
    assert target(site, site.persons["carol"])["user"] == "9-carol"


@pytest.mark.parametrize("login", ["-oProxy", "Robot", "a.b", "r@b", "r:b", "r/b", "r b", "r%h",
                                   'r"b', "r;id", "robot\n", "1" * 33])
@pytest.mark.parametrize("where", ["repository", "admin", "mac"])
def test_an_offsite_login_that_is_not_one_safe_word_is_refused(copy_two, where, login):
    _state(copy_two, **{where: login if where != "mac" else login + "{login}"})
    with pytest.raises(ModelError, match=re.escape("login name (a lowercase letter, a digit")):
        copy_two.load()


def test_an_offsite_login_of_digits_without_quotes_is_refused(copy_two):
    copy_two.replace("backups.yml", "account: site}", "account: 12345}")
    with pytest.raises(ModelError, match="in quotes where it is all digits"):
        copy_two.load()


def test_a_web_hosting_account_the_provider_names_follows_the_offsite_rule(copy):
    copy.replace("site.yml", "account: site, docroot", "account: 1abc, docroot")
    assert web_deploy_inputs(copy.load(), "pages")["account"] == "1abc"
    copy.replace("site.yml", "account: 1abc, docroot", "account: \"r@b\", docroot")
    with pytest.raises(ModelError, match=re.escape("login name (a lowercase letter, a digit")):
        copy.load()
