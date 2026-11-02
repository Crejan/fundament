"""Every model string that names a remote account is a login name.

The first three cases are the guiding review's `q1-user` reproduction on the load side: a
carrier's login user that ssh would run as a shell command or read as a new config block.
"""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError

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


