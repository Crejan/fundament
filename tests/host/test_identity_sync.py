"""The ticket sync, branch by branch (identity/client 3.6, host programs 3.12), ported
from the reference's unit tests.

The live cases - a three-day job on one host whose owner logs in on another, an `ssh -K`
session on an SSH-only host outliving its ticket life - take days to stage, so the
decisions are driven here over real FILE ccaches in a temp directory standing in for /tmp,
built byte for byte by identity_ccache_bytes. The runner's own uid plays the user and a
second temp directory their NFS home; a fake clock throughout; kinit, setpriv, the
filesystem type of the home and systemctl are injected, never run.
"""

from __future__ import annotations

import json
import os
import types

import pytest
from identity_ccache_bytes import (
    REALM,
    build_ccache,
    credential,
    tgt_principal,
    user_principal,
)

from fundament_host.identity import ccache, kick, step, sync, tickets
from fundament_host.process import Result

NOW = 1_800_000_000
HOUR = 3600
LIFE = 18 * HOUR
WEEK = 7 * 24 * HOUR
UID = os.getuid()
USER = "alice"
PRINCIPAL = f"{USER}@{REALM}"
DELEGATED = f"krb5cc_{UID}_AbCdEfGh12"
DELEGATED_2 = f"krb5cc_{UID}_ZyXwVu9876"
SETTINGS_PATH = "/etc/fundament/krb-sync.json"


def tgt_bytes(
    user=USER, *, authtime, endtime=None, renew_till=None, starttime=None, realm=REALM, extra=b""
) -> bytes:
    """A whole ccache: one TGT of `user`, plus whatever `extra` credentials."""
    endtime = authtime + LIFE if endtime is None else endtime
    renew_till = authtime + WEEK if renew_till is None else renew_till
    cred = credential(
        user_principal(user, realm),
        tgt_principal(realm),
        authtime=authtime,
        starttime=authtime if starttime is None else starttime,
        endtime=endtime,
        renew_till=renew_till,
    )
    return build_ccache(user_principal(user, realm), [cred]) + extra


def cred(**kw):
    base = dict(
        client=PRINCIPAL,
        server=f"krbtgt/{REALM}@{REALM}",
        authtime=NOW - HOUR,
        endtime=NOW - HOUR + LIFE,
        renew_till=NOW - HOUR + WEEK,
        ticket_flags=0,
    )
    base.update(kw)
    base.setdefault("starttime", base["authtime"])
    return ccache.Cred(**base)


def result(returncode=0, stdout="", stderr="", timed_out=False):
    return Result(returncode, stdout, stderr, timed_out, True)


def settings(tmp_path, **overrides):
    s = {key: default for key, (_kind, default) in tickets.SCHEMA.items()}
    s.update(
        realm=REALM, min_uid=0, ccache_dir=str(tmp_path / "tmp"), renew=True, share=True, sweep=True
    )
    s.update(overrides)
    return s


@pytest.fixture
def box(tmp_path):
    """/tmp and the user's home as two temp directories; the directory of the shared copy
    is not there until a step, or `put`, makes it."""
    (tmp_path / "tmp").mkdir()
    home = tmp_path / "home" / USER
    home.mkdir(parents=True)
    return types.SimpleNamespace(
        tmp=tmp_path / "tmp",
        home=home,
        share=home / step.SHARE_DIR,
        root=tmp_path,
        s=settings(tmp_path),
        canonical=tmp_path / "tmp" / f"krb5cc_{UID}",
        shared=home / step.SHARE_DIR / step.SHARE_FILE,
    )


def put(path, data, *, mtime=None):
    path.parent.mkdir(mode=0o700, exist_ok=True)
    path.write_bytes(data)
    path.chmod(0o600)
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def fake_pw(uid=UID, name=USER, home="/nonexistent"):
    def getpwuid(u):
        if u != uid:
            raise KeyError(u)
        return types.SimpleNamespace(pw_name=name, pw_uid=uid, pw_gid=uid, pw_dir=str(home))

    return getpwuid


def on_nfs(home):
    return step.home_refusal(home, fstype=lambda path: "nfs4")


def run_step(box, *, share=False, now=NOW, **kw):
    logs, errs = [], []
    kw.setdefault("log", lambda msg, **f: logs.append((msg, f)))
    kw.setdefault("home_refusal", on_nfs)
    rc = step.user_step(
        box.s,
        share=share,
        now=lambda: now,
        getuid=lambda: UID,
        getpwuid=fake_pw(home=box.home),
        err=errs.append,
        **kw,
    )
    return rc, logs, errs


# =============================================================================
# the decisions
# =============================================================================


def test_rank_is_login_first_then_renew_wall_then_end():
    older_login_renewed = cred(authtime=NOW - 20 * HOUR, endtime=NOW + LIFE)
    newer_login = cred(authtime=NOW - HOUR, endtime=NOW + 17 * HOUR)
    assert tickets.rank(newer_login) > tickets.rank(older_login_renewed)
    same_login_renewed = cred(authtime=NOW - HOUR, endtime=NOW + LIFE)
    assert tickets.rank(same_login_renewed) > tickets.rank(newer_login)


@pytest.mark.parametrize(
    "endtime,renew_till,due",
    [
        (NOW + HOUR, NOW + WEEK, True),  # short life left, renewable
        (NOW + 10 * HOUR, NOW + WEEK, False),  # SSSD's half-life renewal comes first
        (NOW + HOUR, NOW + HOUR, False),  # at the renew wall: nothing to renew
        (NOW - 1, NOW + WEEK, False),  # expired: the KDC refuses it
    ],
)
def test_renew_due(endtime, renew_till, due):
    c = cred(authtime=NOW - LIFE, endtime=endtime, renew_till=renew_till)
    assert tickets.renew_due(NOW, c, renew_before=2 * HOUR) is due


KW = dict(margin=300, interval=900)


def test_a_newer_login_replaces_a_live_older_one():
    assert tickets.should_replace(
        cred(authtime=NOW - 60), cred(authtime=NOW - 20 * HOUR, endtime=NOW + 10 * HOUR), NOW, **KW
    )


def test_an_older_login_never_replaces_a_live_newer_one():
    assert not tickets.should_replace(
        cred(authtime=NOW - 20 * HOUR, endtime=NOW + LIFE), cred(authtime=NOW - 60), NOW, **KW
    )


def test_a_dead_ticket_takes_any_live_one_even_an_older_login():
    dead = cred(authtime=NOW - HOUR, endtime=NOW - 10)
    older_renewed = cred(authtime=NOW - 3 * 24 * HOUR, endtime=NOW + LIFE)
    assert tickets.should_replace(older_renewed, dead, NOW, **KW)


# =============================================================================
# inspect
# =============================================================================


# =============================================================================
# the user step, local ccaches only
# =============================================================================


def test_a_second_run_writes_nothing(box):
    put(box.canonical, tgt_bytes(authtime=NOW - 60))
    put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 10 * HOUR))
    run_step(box)
    _, logs, _ = run_step(box)
    assert logs == []


def test_a_ticket_of_another_principal_is_never_a_source(box):
    put(box.canonical, tgt_bytes(authtime=NOW - 10 * HOUR))
    put(box.tmp / DELEGATED, tgt_bytes("bob", authtime=NOW - 60))
    before = box.canonical.read_bytes()
    run_step(box)
    assert box.canonical.read_bytes() == before


# =============================================================================
# the user step with the share
# =============================================================================


# =============================================================================
# the root pass
# =============================================================================


class Harness:
    def __init__(self, box, **overrides):
        self.box = box
        self.logs = []
        self.renewed = []
        self.steps = []
        self.step_result = result()
        self.renew_result = result()
        self.used = set()
        kw = dict(
            now=lambda: NOW,
            kinit_renew=self._renew,
            run_user_step=self._step,
            username_lookup=lambda uid: USER if uid == UID else None,
            in_use=lambda: self.used,
            marker_dir=str(box.root / "markers"),
            log=lambda msg, **f: self.logs.append((msg, f)),
            settings_path=SETTINGS_PATH,
            record_dir=str(box.root / "share-sourced"),
            record_owner=os.getuid(),
        )
        kw.update(overrides)
        self.agent = sync.Agent(box.s, **kw)

    def _renew(self, user, path, timeout):
        self.renewed.append((user, os.path.basename(path)))
        return self.renew_result

    def _step(self, user, argv, timeout):
        self.steps.append((user, argv))
        return self.step_result

    def actions(self):
        return [f.get("ACTION") for _, f in self.logs]

    def run(self):
        self.agent.run_root_pass()
        return self


def test_every_ccache_of_the_user_due_for_renewal_is_renewed_in_place(box):
    put(box.canonical, tgt_bytes(authtime=NOW - LIFE + HOUR, endtime=NOW + HOUR))
    put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - LIFE + HOUR, endtime=NOW + HOUR))
    put(box.tmp / DELEGATED_2, tgt_bytes(authtime=NOW - HOUR))  # plenty left
    h = Harness(box).run()
    assert sorted(h.renewed) == sorted([(USER, box.canonical.name), (USER, DELEGATED)])
    assert h.actions().count("renewed") == 2


def test_the_root_pass_never_touches_a_home(box):
    """Root is squashed there and every name in it is the user's: the pass
    lists, stats, reads and unlinks under the ccache directory only, and what
    it hands the user step names no home."""
    put(box.canonical, tgt_bytes(authtime=NOW - LIFE + HOUR, endtime=NOW + HOUR))
    put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 30 * HOUR, endtime=NOW - HOUR), mtime=OLD)
    put(box.shared, tgt_bytes(authtime=NOW - 60))
    seen = []

    def spy(real):
        def call(path, *a):
            seen.append(str(path))
            return real(path, *a)

        return call

    h = Harness(
        box,
        listdir=spy(os.listdir),
        lstat=spy(os.lstat),
        unlink=spy(os.unlink),
        read_owned=spy(ccache.read_owned_bytes),
    ).run()
    assert seen and all(os.path.dirname(p) in (str(box.tmp), str(box.root)) for p in seen), seen
    assert not any(str(box.home) in arg for _, argv in h.steps for arg in argv)
    root_side = open(sync.__file__).read().split('"""', 2)[2]
    for name in ("pw_dir", "SHARE_DIR", "SHARE_FILE", "home_refusal", "fstype_of", "share_path"):
        assert name not in root_side, name


# --- the sweep


OLD = NOW - 3600


def test_an_expired_delegated_ccache_no_session_names_is_swept(box):
    put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 30 * HOUR, endtime=NOW - HOUR), mtime=OLD)
    h = Harness(box).run()
    assert not (box.tmp / DELEGATED).exists()
    assert "swept-delegated" in h.actions()


def test_the_canonical_ccache_is_never_swept(box):
    put(box.canonical, tgt_bytes(authtime=NOW - 30 * HOUR, endtime=NOW - HOUR), mtime=OLD)
    Harness(box).run()
    assert box.canonical.exists()


# =============================================================================
# discovery, writing, running as the user
# =============================================================================


def test_a_missing_settings_file_switches_everything_off(tmp_path):
    from fundament_host.settings import load_settings

    s = load_settings(str(tmp_path / "missing.json"), tickets.SCHEMA)
    assert s["realm"] == ""
    assert not (s["renew"] or s["share"] or s["sweep"])
    assert sync.main(["--settings", str(tmp_path / "missing.json")]) == 0


# =============================================================================
# the session hook
# =============================================================================


def pw(uid):
    return lambda name: types.SimpleNamespace(pw_uid=uid)


@pytest.mark.parametrize("service", ["sshd", "gdm-password", "dcv", "login"])
def test_a_login_kicks_the_sync(service):
    env = {"PAM_TYPE": "open_session", "PAM_SERVICE": service, "PAM_USER": USER}
    assert kick.should_kick(env, 1000, "/tmp", pw(10007), holding("krb5cc_10007"))


def holding(*names):
    return lambda path: list(names)


@pytest.mark.parametrize(
    "env,floor,uid",
    [
        ({"PAM_TYPE": "close_session", "PAM_SERVICE": "sshd", "PAM_USER": USER}, 1000, 10007),
        ({"PAM_TYPE": "open_session", "PAM_SERVICE": "cron", "PAM_USER": USER}, 1000, 10007),
        ({"PAM_TYPE": "open_session", "PAM_SERVICE": "sudo", "PAM_USER": USER}, 1000, 10007),
        (
            {"PAM_TYPE": "open_session", "PAM_SERVICE": "systemd-user", "PAM_USER": USER},
            1000,
            10007,
        ),
        ({"PAM_TYPE": "open_session", "PAM_SERVICE": "sshd", "PAM_USER": "ansible"}, 1000, 999),
        ({"PAM_TYPE": "open_session", "PAM_SERVICE": "sshd", "PAM_USER": USER}, -1, 10007),
    ],
)
def test_what_does_not_kick(env, floor, uid):
    assert not kick.should_kick(env, floor, "/tmp", pw(uid), holding(f"krb5cc_{uid}"))


def _hook_settings(tmp_path, **extra):
    path = tmp_path / "s.json"
    path.write_text(
        json.dumps({"realm": REALM, "min_uid": 1000, "ccache_dir": str(tmp_path), **extra})
    )
    return str(path)


def test_the_hook_never_fails_a_login(tmp_path):
    (tmp_path / "krb5cc_10007").write_bytes(b"")

    def boom(argv, **kw):
        raise OSError("systemctl missing")

    env = {"PAM_TYPE": "open_session", "PAM_SERVICE": "sshd", "PAM_USER": USER}
    flag = str(tmp_path / "run" / "kick")
    assert kick.main(env, _hook_settings(tmp_path), runner=boom, getpwnam=pw(10007), flag=flag) == 0
    assert (
        kick.main(env, str(tmp_path / "missing.json"), runner=boom, getpwnam=pw(10007), flag=flag)
        == 0
    )


# =============================================================================
# red-team fixes
# =============================================================================


# =============================================================================
# a child that does not die (a step blocked on the hard-mounted home)
# =============================================================================


