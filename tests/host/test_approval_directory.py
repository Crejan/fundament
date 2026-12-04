"""The approval broker's directory sync: who is active and in which group as the directory
answers it, and nothing written where it did not answer whole.

The directory is a stand-in that answers in `ldapsearch -LLL` form; what a real one lets either
identity read is a hand check (doc/model/approvals.md)."""

from __future__ import annotations

import json

import pytest

from fundament_host import approval_directory
from fundament_host.process import Result

USERS, GROUPS = "cn=users,cn=accounts,dc=example,dc=org", "cn=groups,cn=accounts,dc=example,dc=org"
BEFORE = '{"v": 1, "source": "freeipa", "as_of": "2026-01-01T00:00:00Z"}\n'


def _group(name: str) -> str:
    return f"dn: cn={name},{GROUPS}\ncn: {name}\n\n"


def _user(login: str, *groups: str, lock: str | None = None) -> str:
    lines = [f"dn: uid={login},{USERS}", f"uid: {login}",
             *(f"memberOf: cn={g},{GROUPS}" for g in groups),
             *([f"nsAccountLock: {lock}"] if lock else [])]
    return "\n".join(lines) + "\n\n"


# ann: in team. bea: locked, still in team. cid: in no group of the site. dan: not there.
ANSWERS = {
    GROUPS: _group("team") + _group("operators"),
    USERS: _user("ann", "team", "elsewhere") + _user("bea", "team", lock="TRUE")
    + _user("cid", lock="FALSE"),
}


@pytest.fixture
def directory(tmp_path, monkeypatch):
    """Settings by source, and a fake of every child: kinit says yes, ldapsearch answers what
    `answers` holds for its base; `fail` turns one program's answer into a failure."""
    out = tmp_path / "directory.json"
    out.write_text(BEFORE)
    answers, fail, calls = dict(ANSWERS), {}, []

    def run(argv, *, timeout, env):
        calls.append((argv, env))
        if argv[0] in fail:
            return Result(fail[argv[0]], "", "no", False, True)
        text = answers[argv[argv.index("-b") + 1]] if argv[0] == "ldapsearch" else ""
        return Result(0, text, "", False, True)

    monkeypatch.setattr(approval_directory, "run", run)

    def settings(source: str, **extra: object) -> str:
        cfg = {"source": source, "uri": "ldaps://dir.example.org:636", "user_base": USERS,
               "group_base": GROUPS, "persons": ["ann", "bea", "cid", "dan"],
               "groups": ["team", "operators"], "output": str(out), "ca_cert": "/ca.pem"}
        cfg |= ({"keytab": "/etc/krb5.keytab", "principal": "host/b.example.org@EXAMPLE.ORG"}
                if source == "freeipa" else {"certificate": "/c.crt", "key": "/c.key"})
        cfg |= extra
        path = tmp_path / "settings.json"
        path.write_text(json.dumps(cfg))
        return str(path)

    return settings, out, answers, fail, calls


def test_freeipa_every_unlocked_person_found_is_active_read_as_the_hosts_principal(directory):
    settings, out, _answers, _fail, calls = directory
    assert approval_directory.main(["--settings", settings("freeipa")]) == 0
    written = json.loads(out.read_text())
    assert set(written) == {"v", "source", "as_of", "active", "members"}
    assert written["source"] == "freeipa" and written["as_of"] > "2026-01-01T00:00:00Z"
    assert written["active"] == ["ann", "cid"]
    # A group found without members is a definite empty list.
    assert written["members"] == {"team": ["ann"], "operators": []}
    assert out.stat().st_mode & 0o777 == 0o644
    kinit, groups, users = calls
    assert kinit[0][:4] == ["kinit", "-k", "-t", "/etc/krb5.keytab"]
    for argv, env in (groups, users):
        assert "GSSAPI" in argv and env["KRB5CCNAME"] == kinit[0][5]
        assert env["LDAPTLS_REQCERT"] == "demand"
    assert "(|(uid=ann)(uid=bea)(uid=cid)(uid=dan))" in users[0]


def test_hosted_a_person_is_active_who_is_found_in_a_group(directory):
    settings, out, _answers, _fail, calls = directory
    assert approval_directory.main(["--settings", settings("hosted-ldap")]) == 0
    written = json.loads(out.read_text())
    # No lock is asked for or read: the provider states none.
    assert written["active"] == ["ann", "bea"]
    assert written["members"] == {"team": ["ann", "bea"], "operators": []}
    assert [argv[0] for argv, _ in calls] == ["ldapsearch", "ldapsearch"]
    argv, env = calls[1]
    assert "-x" in argv and "nsAccountLock" not in argv
    assert (env["LDAPTLS_CERT"], env["LDAPTLS_KEY"]) == ("/c.crt", "/c.key")


def test_a_holding_roles_members_count_as_the_groups_and_a_role_gone_changes_nothing(directory):
    settings, out, answers, _fail, _calls = directory
    cfg = settings("freeipa", groups=["operators"], holders={"operators": ["team"]})
    assert approval_directory.main(["--settings", cfg]) == 0
    assert json.loads(out.read_text())["members"] == {"operators": ["ann"]}
    out.write_text(BEFORE)
    answers[GROUPS] = _group("operators")
    assert approval_directory.main(["--settings", cfg]) == 1
    assert out.read_text() == BEFORE


@pytest.mark.parametrize("broken", [
    "down", "cut short", "no ticket", "a group gone", "a referral", "not LDIF", "two of one name"])
def test_a_directory_that_does_not_answer_whole_changes_nothing(directory, broken):
    settings, out, answers, fail, _calls = directory
    if broken == "down":
        fail["ldapsearch"] = 255
    elif broken == "cut short":
        fail["ldapsearch"] = 4  # sizeLimitExceeded: entries came, not all of them
    elif broken == "no ticket":
        fail["kinit"] = 1
    elif broken == "a group gone":
        answers[GROUPS] = _group("team")
    elif broken == "a referral":
        answers[USERS] += "# refldap://other.example.org/dc=example,dc=org\n"
    elif broken == "not LDIF":
        answers[USERS] += "half a li"
    else:
        answers[USERS] += _user("ann")
    assert approval_directory.main(["--settings", settings("freeipa")]) == 1
    assert out.read_text() == BEFORE


# `page status` as the approval tools print it: the age on a line of its own, also past the
# limit (exit 5), "not set" on a broker without one.
_STATUS = ("conditions: none\npledges connected: 0\n"
           "directory: source freeipa, as of 2026-01-01T00:00:00Z\n"
           "directory age seconds: 400000 (directory_max_age_seconds: {})\n"
           "  names not in the site file: none\n")


@pytest.mark.parametrize(("rc", "limit", "samples", "outcome"), [
    (5, "259200", {"as_of_seconds": 600000, "max_age_seconds": 259200}, 0),
    (0, "not set", {"as_of_seconds": 600000}, 0),
    (3, "259200", {}, 1)])  # no broker answers: nothing of the last run stays
def test_the_age_collector_publishes_what_page_status_says_of_the_held_file(
        tmp_path, monkeypatch, rc, limit, samples, outcome):
    out = tmp_path / "approval-directory.prom"
    out.write_text("fundament_approval_directory_as_of_seconds 1\n")
    monkeypatch.setattr(approval_directory, "run",
                        lambda argv, *, timeout: Result(rc, _STATUS.format(limit), "", False, True))
    monkeypatch.setattr(approval_directory.time, "time", lambda: 1_000_000.0)
    assert approval_directory.age_main(["--out", str(out)]) == outcome
    written = [line.split() for line in out.read_text().splitlines() if not line.startswith("#")]
    assert {name.removeprefix("fundament_approval_directory_"): int(value)
            for name, value in written} == samples
