"""The BMC login moves to the desired password; the login record stays the operator's."""
import pytest
from collection_loader import init_collections

init_collections()

from ansible_collections.fundament.enroll.plugins.module_utils.bmc_account import (  # noqa: E402
    ACCOUNTS,
    AccountError,
    converge,
)

USER, OLD, NEW = "admin", "Sticker-pw1", "Fleet-pw2"


class FakeBmc:
    """One BMC; connect(password) hands out a client logged in with that password."""

    def __init__(self, password):
        self.password, self.patches = password, []

    def connect(self, password):
        bmc = self

        class Client:
            def logs_in(self):
                return password == bmc.password

            def members(self, path):
                assert path == ACCOUNTS
                return [ACCOUNTS + "/1", ACCOUNTS + "/2"]

            def read(self, path):
                name = {"1": "operator", "2": USER}[path.rsplit("/", 1)[-1]]
                return {"UserName": name}, f'W/"acct{path[-1]}"'

            def patch(self, path, body, if_match=None):
                bmc.patches.append((path, body, if_match))
                bmc.password = body["Password"]
                return {}

        return Client()


def test_the_desired_password_logging_in_changes_nothing():
    bmc = FakeBmc(NEW)
    assert converge(bmc.connect, USER, OLD, NEW) == {"changed": False, "login": "desired"}
    assert bmc.patches == []


def test_the_old_password_logging_in_patches_the_login_s_own_account():
    bmc = FakeBmc(OLD)
    assert converge(bmc.connect, USER, OLD, NEW) == {"changed": True, "login": "desired"}
    assert bmc.patches == [(ACCOUNTS + "/2", {"Password": NEW}, 'W/"acct2"')]


def test_neither_password_logging_in_fails_without_naming_a_password():
    bmc = FakeBmc("something-else")
    with pytest.raises(AccountError) as exc:
        converge(bmc.connect, USER, OLD, NEW)
    assert OLD not in str(exc.value) and NEW not in str(exc.value)
    assert bmc.patches == []


def test_check_mode_reports_the_working_login_and_changes_nothing():
    bmc = FakeBmc(OLD)
    assert converge(bmc.connect, USER, OLD, NEW, check_mode=True) == {
        "changed": True, "login": "current"}
    assert bmc.patches == []
    assert converge(FakeBmc(NEW).connect, USER, OLD, NEW, check_mode=True)["login"] == "desired"


def test_a_new_password_that_does_not_log_in_fails():
    bmc = FakeBmc(OLD)
    original = bmc.connect

    def connect(password):
        client = original(password)
        if password == NEW:
            client.logs_in = lambda: False
        return client

    with pytest.raises(AccountError, match="does not log in"):
        converge(connect, USER, OLD, NEW)


def test_an_empty_desired_password_fails():
    with pytest.raises(AccountError):
        converge(FakeBmc(OLD).connect, USER, OLD, "")
