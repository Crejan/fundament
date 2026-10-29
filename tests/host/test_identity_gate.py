"""The login gate, branch by branch. The gate reads the user's canonical ccache itself, so
the cases are real FILE ccache v4 files in a temp directory standing in for /tmp, built
byte for byte by identity_ccache_bytes; the runner's own uid plays the user. The one
property every failure case asserts: the gate declines, which costs a password prompt and
never a login."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import types

import pytest
from identity_ccache_bytes import (
    REALM,
    build_ccache,
    credential,
    principal,
    tgt_principal,
    user_principal,
)

from fundament_host.identity import gate

USER = "alice"
UID = os.getuid()
HOUR = 3600
DAY = 24 * HOUR
NOW = 1_800_000_000
MAX_AGE = 64800  # 18h
RENEWABLE = 7 * DAY
LIFE = 18 * HOUR
SETTINGS = {"realm": REALM, "max_authtime_age": MAX_AGE, "renewable_lifetime": RENEWABLE}


def tgt(user=USER, *, authenticated, renewed=None, lifetime=LIFE, window=RENEWABLE,
        realm=REALM, server=None, now=NOW):
    """One credential: `authenticated` and `renewed` are ages in seconds; a renewal moves
    starttime and endtime and leaves authtime and renew_till where the authentication put
    them. window=None: a ticket the KDC granted no renew window."""
    auth = now - authenticated
    start = now - (authenticated if renewed is None else renewed)
    return credential(user_principal(user, realm), server or tgt_principal(realm),
                      authtime=auth, starttime=start, endtime=start + lifetime,
                      renew_till=0 if window is None else auth + window)


def cache(tmp_path, *creds, user=USER, realm=REALM, mode=0o600):
    path = tmp_path / f"krb5cc_{UID}"
    path.write_bytes(build_ccache(user_principal(user, realm), list(creds)))
    path.chmod(mode)
    return path


def me(name):
    if name != USER:
        raise KeyError(name)
    return types.SimpleNamespace(pw_uid=UID)


def check(tmp_path, settings=None, now=NOW, user=USER):
    return gate.has_fresh_tgt(user, settings or SETTINGS, now, getpwnam=me,
                              ccache_dir=str(tmp_path))


# -- the gate ---------------------------------------------------------------------------

def test_a_fresh_authentication_skips_the_password(tmp_path):
    cache(tmp_path, tgt(authenticated=HOUR))
    assert check(tmp_path) is True


def test_an_authentication_older_than_the_maximum_asks_again(tmp_path):
    cache(tmp_path, tgt(authenticated=MAX_AGE + 1))
    assert check(tmp_path) is False


def test_a_renewed_but_old_ticket_asks_again(tmp_path):
    """SSSD renewed it ten minutes ago, so it is valid for hours yet; the password behind
    it is three days old."""
    cache(tmp_path, tgt(authenticated=3 * DAY, renewed=600))
    assert check(tmp_path) is False


def test_the_boundary_is_exclusive(tmp_path):
    cache(tmp_path, tgt(authenticated=MAX_AGE - 1))
    assert check(tmp_path) is True
    cache(tmp_path, tgt(authenticated=MAX_AGE))
    assert check(tmp_path) is False


def test_no_ticket_at_all_asks_for_the_password(tmp_path):
    assert check(tmp_path) is False
    cache(tmp_path)  # a cache with no credential
    assert check(tmp_path) is False


def test_a_file_that_is_no_ccache_fails_closed(tmp_path):
    path = tmp_path / f"krb5cc_{UID}"
    path.write_bytes(b"\x05\x04nonsense")
    path.chmod(0o600)
    assert check(tmp_path) is False


def test_a_ticket_without_a_renew_window_counts_from_its_authtime(tmp_path):
    cache(tmp_path, tgt(authenticated=HOUR, window=None))
    assert check(tmp_path) is True
    cache(tmp_path, tgt(authenticated=2 * DAY, window=None, lifetime=3 * DAY))
    assert check(tmp_path) is False


def test_a_foreign_realms_krbtgt_is_not_the_users(tmp_path):
    cache(tmp_path, tgt(authenticated=HOUR, realm="OTHER.ORG"), realm="OTHER.ORG")
    assert check(tmp_path) is False


def test_a_service_ticket_is_not_a_tgt(tmp_path):
    cache(tmp_path, tgt(authenticated=HOUR,
                        server=principal(["nfs", "files.example.org"], REALM)))
    assert check(tmp_path) is False


def test_an_expired_tgt_asks_for_the_password(tmp_path):
    cache(tmp_path, tgt(authenticated=HOUR, lifetime=HOUR // 2))
    assert check(tmp_path) is False


def test_a_ticket_from_the_future_fails_closed(tmp_path):
    cache(tmp_path, tgt(authenticated=-HOUR))
    assert check(tmp_path) is False


def test_the_newest_authentication_decides_among_several_tgts(tmp_path):
    cache(tmp_path, tgt(authenticated=3 * DAY, renewed=600), tgt(authenticated=HOUR))
    assert check(tmp_path) is True


def test_another_principals_cache_is_refused(tmp_path):
    cache(tmp_path, tgt("someone", authenticated=HOUR), user="someone")
    assert check(tmp_path) is False


# -- the file the gate trusts (review finding 1) ---------------------------------------

def test_a_cache_owned_by_another_uid_is_refused(tmp_path):
    """/tmp is world-writable: user B plants /tmp/krb5cc_<A's uid> with A's principal and
    fresh times. Only the owner's own file is A's ticket."""
    cache(tmp_path, tgt(authenticated=HOUR))
    assert gate.has_fresh_tgt(USER, SETTINGS, NOW, ccache_dir=str(tmp_path),
                              getpwnam=lambda n: types.SimpleNamespace(pw_uid=UID + 1)) \
        is False
    # the same file, named for the other uid, read as that uid: refused by its owner
    os.rename(tmp_path / f"krb5cc_{UID}", tmp_path / f"krb5cc_{UID + 1}")
    assert gate.has_fresh_tgt(USER, SETTINGS, NOW, ccache_dir=str(tmp_path),
                              getpwnam=lambda n: types.SimpleNamespace(pw_uid=UID + 1)) \
        is False


def test_a_link_at_the_cache_name_is_refused(tmp_path):
    real = tmp_path / "elsewhere"
    real.mkdir()
    cache(real, tgt(authenticated=HOUR))
    (tmp_path / f"krb5cc_{UID}").symlink_to(real / f"krb5cc_{UID}")
    assert check(tmp_path) is False


@pytest.mark.parametrize("mode", [0o620, 0o602, 0o666, 0o622])
def test_a_cache_another_user_may_write_is_refused(tmp_path, mode):
    cache(tmp_path, tgt(authenticated=HOUR), mode=mode)
    assert check(tmp_path) is False
    os.chmod(tmp_path / f"krb5cc_{UID}", 0o644)  # readable by others is no hazard
    assert check(tmp_path) is True


def test_a_fifo_at_the_cache_name_neither_hangs_nor_passes(tmp_path):
    os.mkfifo(tmp_path / f"krb5cc_{UID}")
    assert check(tmp_path) is False


def test_an_unknown_login_declines(tmp_path):
    cache(tmp_path, tgt(authenticated=HOUR))
    assert gate.has_fresh_tgt("bob", SETTINGS, NOW, getpwnam=me,
                              ccache_dir=str(tmp_path)) is False


# -- the login time (review finding 6) --------------------------------------------------

def test_a_longer_kdc_window_never_makes_an_old_login_recent(tmp_path):
    """A KDC that grants twice the model's renewable life: the renew wall alone would put
    a three-day-old login half a day ago; the authtime holds it at three days."""
    cache(tmp_path, tgt(authenticated=3 * DAY, renewed=600, window=2 * RENEWABLE))
    assert check(tmp_path) is False


def test_a_shorter_kdc_window_asks_sooner(tmp_path):
    """The renew wall less the model's longer window dates the login earlier: the safe
    side."""
    cache(tmp_path, tgt(authenticated=HOUR, window=RENEWABLE - MAX_AGE))
    assert check(tmp_path) is False


def test_the_login_time_is_the_earlier_of_the_two():
    t = types.SimpleNamespace(authtime=1000, endtime=2000, renew_till=1500 + RENEWABLE)
    assert gate.login_time(t, RENEWABLE) == 1000
    t = types.SimpleNamespace(authtime=1000, endtime=2000, renew_till=500 + RENEWABLE)
    assert gate.login_time(t, RENEWABLE) == 500
    t = types.SimpleNamespace(authtime=1000, endtime=2000, renew_till=0)
    assert gate.login_time(t, RENEWABLE) == 1000


# -- settings ---------------------------------------------------------------------------

def test_a_missing_settings_file_declines_every_shortcut(tmp_path):
    from fundament_host.settings import load_settings

    settings = load_settings(str(tmp_path / "missing.json"), gate.SCHEMA)
    assert settings == {"realm": "", "max_authtime_age": 0, "renewable_lifetime": 0}
    cache(tmp_path, tgt(authenticated=HOUR))
    assert check(tmp_path, settings) is False


@pytest.mark.parametrize("broken", [
    {"realm": REALM, "max_authtime_age": "64800", "renewable_lifetime": RENEWABLE},
    {"realm": REALM, "max_authtime_age": 0, "renewable_lifetime": RENEWABLE},
    {"realm": REALM, "max_authtime_age": MAX_AGE, "renewable_lifetime": 0},
    {"realm": REALM, "max_authtime_age": MAX_AGE, "renewable_lifetime": True},
    {"realm": "", "max_authtime_age": MAX_AGE, "renewable_lifetime": RENEWABLE},
    {"realm": REALM},
])
def test_unusable_settings_fail_closed(tmp_path, broken):
    cache(tmp_path, tgt(authenticated=HOUR))
    assert check(tmp_path, broken) is False


@pytest.mark.parametrize("user", ["root\n", "-u", "a b", "Alice", "", "x" * 33, "../x"])
def test_a_pam_user_that_is_no_login_name_declines_unread(user):
    def getpwnam(name):
        raise AssertionError("never asked")
    assert gate.has_fresh_tgt(user, SETTINGS, NOW, getpwnam=getpwnam) is False


def test_the_gate_starts_no_child_and_imports_no_tls_or_http():
    code = ("import sys, fundament_host.identity.gate; "
            "print(' '.join(sorted(m for m in sys.modules if m.split('.')[0] in "
            "('ssl', 'http', '_ssl', 'subprocess') or m.startswith('fundament_host.http') "
            "or m == 'fundament_host.process')))")
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True,
                          check=True)
    assert done.stdout.strip() == ""


# -- the pam_exec contract --------------------------------------------------------------
# The gate as pam_exec runs it: a process entered with -I, PAM_USER in its environment,
# the exit code the only thing read. The settings path and the ccache directory are
# constants of the program; a -c wrapper points them into the sandbox.

def staged(tmp_path, *, settings=SETTINGS):
    if settings is not None:
        (tmp_path / "gate.json").write_text(json.dumps(settings))
    code = ("import sys; from fundament_host.identity import gate; "
            f"gate.SETTINGS_FILE = {str(tmp_path / 'gate.json')!r}; "
            f"gate.CCACHE_DIR = {str(tmp_path)!r}; sys.exit(gate.main())")

    def run(user):
        env = {} if user is None else {"PAM_USER": user}
        return subprocess.run([sys.executable, "-I", "-c", code], env=env, capture_output=True,
                              text=True, timeout=30)
    return run


def _me():
    import pwd

    return pwd.getpwuid(UID).pw_name


def test_a_fresh_ticket_exits_zero_and_an_old_one_does_not(tmp_path):
    user = _me()
    if not gate.LOGIN.fullmatch(user):
        pytest.skip(f"the test user {user!r} is no login name the gate reads for")
    now = int(time.time())
    cache(tmp_path, tgt(user, authenticated=HOUR, now=now), user=user)
    run = staged(tmp_path)
    assert run(user).returncode == 0
    cache(tmp_path, tgt(user, authenticated=3 * DAY, renewed=600, now=now), user=user)
    assert run(user).returncode == 1


def test_without_pam_user_or_settings_it_falls_through_quietly(tmp_path):
    user = _me()
    cache(tmp_path, tgt(user, authenticated=HOUR, now=int(time.time())), user=user)
    done = staged(tmp_path)(None)
    assert (done.returncode, done.stdout, done.stderr) == (1, "", "")
    (tmp_path / "gate.json").unlink()
    done = staged(tmp_path, settings=None)(user)
    assert (done.returncode, done.stdout, done.stderr) == (1, "", "")
    done = staged(tmp_path, settings={"realm": REALM, "max_authtime_age": "18h"})(user)
    assert (done.returncode, done.stdout, done.stderr) == (1, "", "")


def test_an_exception_is_exit_one_and_never_a_traceback_to_the_user(tmp_path, monkeypatch):
    def boom(*a, **kw):
        raise RuntimeError("unforeseen")

    monkeypatch.setattr(gate, "has_fresh_tgt", boom)
    monkeypatch.setattr(gate, "syslog_journal", lambda ident: None)  # root's handlers stay
    monkeypatch.setattr(gate, "SETTINGS_FILE", str(tmp_path / "gate.json"))
    (tmp_path / "gate.json").write_text(json.dumps(SETTINGS))
    assert gate.main({"PAM_USER": USER}) == 1


def test_a_missing_interpreter_is_an_exec_pam_exec_cannot_make():
    """The kit gone: pam_exec's exec fails, PAM_SYSTEM_ERR, which the gate line's
    `default=ignore` drops; only the password prompt stays. The control is the role's,
    asserted in the core tests; here the exec itself."""
    with pytest.raises(FileNotFoundError):
        subprocess.run(["/nonexistent/prefix/current/venv/bin/python", "-I", "-m",
                        "fundament_host.identity.gate"], check=False)
