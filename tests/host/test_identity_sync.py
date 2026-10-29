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
import stat
import sys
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
from fundament_host.process import TIMED_OUT, Result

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


def authtime_of(path):
    _, creds = ccache.read_ccache(str(path))
    return ccache.tgt_of(creds, REALM).authtime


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


def test_an_equal_ticket_is_not_rewritten():
    c = cred()
    assert not tickets.should_replace(c, c, NOW, **KW)


def test_a_copy_that_dies_before_the_next_tick_is_never_written():
    dying = cred(authtime=NOW - 60, endtime=NOW + 600)
    assert not tickets.should_replace(dying, None, NOW, **KW)
    assert not tickets.should_replace(
        dying, cred(authtime=NOW - LIFE, endtime=NOW + 100), NOW, **KW
    )


def test_a_dead_ticket_takes_any_live_one_even_an_older_login():
    dead = cred(authtime=NOW - HOUR, endtime=NOW - 10)
    older_renewed = cred(authtime=NOW - 3 * 24 * HOUR, endtime=NOW + LIFE)
    assert tickets.should_replace(older_renewed, dead, NOW, **KW)


def test_a_newer_login_with_a_shorter_renew_window_does_not_cut_a_live_job_short():
    job = cred(authtime=NOW - 20 * HOUR, endtime=NOW + 10 * HOUR, renew_till=NOW + 5 * 24 * HOUR)
    short = cred(authtime=NOW - 60, endtime=NOW + LIFE, renew_till=NOW + LIFE)
    assert not tickets.should_replace(short, job, NOW, **KW)


def test_a_ccache_without_a_tgt_takes_any_ticket_that_outlives_the_tick():
    assert tickets.should_replace(cred(), None, NOW, **KW)


def ok(primary=PRINCIPAL, tgt=None, path="/x"):
    return tickets.Ccache(path, tickets.OK, b"x", primary, tgt)


def test_may_write_into():
    assert tickets.may_write_into(tickets.Ccache("/x", tickets.MISSING), PRINCIPAL)
    assert tickets.may_write_into(ok(tgt=cred()), PRINCIPAL)
    assert tickets.may_write_into(ok(tgt=None), PRINCIPAL)  # config entries only
    assert not tickets.may_write_into(tickets.Ccache("/x", tickets.UNREADABLE), PRINCIPAL)
    assert not tickets.may_write_into(
        ok(primary=f"admin@{REALM}", tgt=cred(client=f"admin@{REALM}")), PRINCIPAL
    )
    assert not tickets.may_write_into(ok(tgt=cred(client=f"bob@{REALM}")), PRINCIPAL)


def test_best_of_ignores_other_principals_dead_tickets_and_missing_files():
    mine = ok(tgt=cred(authtime=NOW - 5 * HOUR), path="/a")
    newer_admin = ok(
        primary=f"admin@{REALM}", tgt=cred(client=f"admin@{REALM}", authtime=NOW - 60), path="/b"
    )
    newer_dead = ok(tgt=cred(authtime=NOW - HOUR, endtime=NOW - 1), path="/c")
    assert (
        tickets.best_of(
            [mine, newer_admin, newer_dead, tickets.Ccache("/d", tickets.MISSING), None],
            PRINCIPAL,
            NOW,
        )
        is mine
    )
    assert tickets.best_of([newer_admin], PRINCIPAL, NOW) is None


# =============================================================================
# inspect
# =============================================================================


def test_inspect_tells_missing_unreadable_and_ok_apart(tmp_path):
    assert tickets.inspect(str(tmp_path / "nope"), UID, REALM).state == tickets.MISSING
    garbage = put(tmp_path / "garbage", b"\x05\x04nonsense")
    assert tickets.inspect(str(garbage), UID, REALM).state == tickets.UNREADABLE
    good = put(tmp_path / "good", tgt_bytes(authtime=NOW))
    found = tickets.inspect(str(good), UID, REALM)
    assert (found.state, found.primary, found.tgt.authtime) == (tickets.OK, PRINCIPAL, NOW)
    assert found.data == good.read_bytes()


def test_inspect_never_follows_a_symlink(tmp_path):
    target = put(tmp_path / "target", tgt_bytes(authtime=NOW))
    link = tmp_path / "link"
    link.symlink_to(target)
    assert tickets.inspect(str(link), UID, REALM).state == tickets.UNREADABLE


def test_inspect_refuses_a_file_of_another_owner(tmp_path):
    good = put(tmp_path / "good", tgt_bytes(authtime=NOW))
    assert tickets.inspect(str(good), UID + 1, REALM).state == tickets.UNREADABLE


# =============================================================================
# the user step, local ccaches only
# =============================================================================


def test_a_delegated_ticket_on_an_ssh_only_host_becomes_the_canonical_one(box):
    """sshd's copy is the user's only ticket there and dies with the session;
    the canonical ccache is where it outlives it and where renewal finds it."""
    src = put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - HOUR))
    rc, logs, _ = run_step(box)
    assert rc == step.EXIT_OK
    assert box.canonical.read_bytes() == src.read_bytes()
    assert stat.S_IMODE(box.canonical.stat().st_mode) == 0o600
    assert box.canonical.stat().st_uid == UID
    assert [f["ACTION"] for _, f in logs] == ["copied"]


def test_a_fresh_login_is_written_into_a_live_session_s_delegated_ccache(box):
    """The session's KRB5CCNAME names its own file; the path must stay, the
    content must become the fresher ticket."""
    put(box.canonical, tgt_bytes(authtime=NOW - 60))
    old = put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 16 * HOUR))
    inode = old.stat().st_ino
    run_step(box)
    assert (box.tmp / DELEGATED).read_bytes() == box.canonical.read_bytes()
    assert (box.tmp / DELEGATED).stat().st_ino != inode  # renamed over, not written in place
    assert stat.S_IMODE((box.tmp / DELEGATED).stat().st_mode) == 0o600


def test_every_delegated_ccache_of_the_uid_is_brought_up(box):
    put(box.canonical, tgt_bytes(authtime=NOW - 60))
    put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 10 * HOUR))
    put(box.tmp / DELEGATED_2, tgt_bytes(authtime=NOW - 12 * HOUR))
    run_step(box)
    assert authtime_of(box.tmp / DELEGATED) == authtime_of(box.tmp / DELEGATED_2) == NOW - 60


def test_an_older_delegated_ticket_never_overwrites_a_fresher_canonical_one(box):
    fresh = put(box.canonical, tgt_bytes(authtime=NOW - 60)).read_bytes()
    put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 10 * HOUR, endtime=NOW + LIFE))
    run_step(box)
    assert box.canonical.read_bytes() == fresh


def test_a_renewed_copy_of_the_same_login_replaces_the_unrenewed_one(box):
    """A forwarded TGT keeps its source's authtime and renew_till, so the two
    tie until one is renewed; the renewed one then wins on endtime."""
    put(
        box.canonical,
        tgt_bytes(authtime=NOW - 20 * HOUR, starttime=NOW - 60, endtime=NOW - 60 + LIFE),
    )
    put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 20 * HOUR, endtime=NOW + HOUR))
    run_step(box)
    assert (box.tmp / DELEGATED).read_bytes() == box.canonical.read_bytes()


def test_authtime_and_renew_till_travel_unchanged_for_the_password_gate(box):
    """The login gate dates a ticket as renew_till - renewable_lifetime; a
    copy that moved either would open or close the gate wrongly."""
    put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 2 * HOUR, renew_till=NOW - 2 * HOUR + WEEK))
    run_step(box)
    _, creds = ccache.read_ccache(str(box.canonical))
    tgt = ccache.tgt_of(creds, REALM)
    assert (tgt.authtime, tgt.renew_till) == (NOW - 2 * HOUR, NOW - 2 * HOUR + WEEK)


def test_a_second_run_writes_nothing(box):
    put(box.canonical, tgt_bytes(authtime=NOW - 60))
    put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 10 * HOUR))
    run_step(box)
    _, logs, _ = run_step(box)
    assert logs == []


def test_another_principal_in_the_canonical_ccache_is_left_alone(box):
    """An admin's `kinit admin` lands in their canonical ccache; it is theirs."""
    admin = put(box.canonical, tgt_bytes("admin", authtime=NOW - 5 * HOUR)).read_bytes()
    put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 60))
    run_step(box)
    assert box.canonical.read_bytes() == admin


def test_a_ticket_of_another_principal_is_never_a_source(box):
    put(box.canonical, tgt_bytes(authtime=NOW - 10 * HOUR))
    put(box.tmp / DELEGATED, tgt_bytes("bob", authtime=NOW - 60))
    before = box.canonical.read_bytes()
    run_step(box)
    assert box.canonical.read_bytes() == before


def test_a_foreign_realm_ticket_is_never_a_source(box):
    put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 60, realm="OTHER.ORG"))
    run_step(box)
    assert not box.canonical.exists()


def test_an_unparseable_ccache_is_never_written_into(box):
    junk = put(box.canonical, b"\x05\x04" + b"\x00" * 7).read_bytes()
    put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 60))
    run_step(box)
    assert box.canonical.read_bytes() == junk


def test_a_fifo_planted_at_the_canonical_path_neither_hangs_nor_is_replaced(box):
    """/tmp is world-writable and the canonical name predictable."""
    os.mkfifo(box.canonical)
    put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 60))
    rc, _, _ = run_step(box)
    assert rc == step.EXIT_OK
    assert stat.S_ISFIFO(os.lstat(box.canonical).st_mode)


def test_a_gone_delegated_ccache_is_never_recreated(box):
    put(box.canonical, tgt_bytes(authtime=NOW - 60))
    run_step(box)
    assert sorted(p.name for p in box.tmp.iterdir()) == [box.canonical.name]


def test_a_file_named_for_the_uid_but_owned_by_someone_else_is_skipped(box, monkeypatch):
    """discover() drops a name/owner mismatch; faked here with lstat."""
    put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 60))
    real = os.lstat

    def lstat(p):
        st = real(p)
        if os.path.basename(p) == DELEGATED:
            return types.SimpleNamespace(st_mode=st.st_mode, st_uid=UID + 1, st_mtime=st.st_mtime)
        return st

    run_step(box, lstat=lstat)
    assert not box.canonical.exists()


def test_a_failed_local_write_is_reported_with_its_tag(box):
    put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 60))

    def write(path, data, prefix):
        raise PermissionError(13, "denied")

    rc, _, errs = run_step(box, write=write)
    assert rc == step.EXIT_IO_FAILED
    assert errs[0].startswith("local-write-failed: ")


def test_an_unknown_uid_is_no_user(box):
    rc = step.user_step(
        box.s,
        share=False,
        now=lambda: NOW,
        getuid=lambda: UID,
        getpwuid=fake_pw(uid=UID + 1),
        err=lambda _: None,
        log=lambda *a, **k: None,
    )
    assert rc == step.EXIT_NO_USER


# =============================================================================
# the user step with the share
# =============================================================================


def test_a_login_elsewhere_reaches_the_long_job_s_host(box):
    """The requirement's own case: a three-day job on this host, its owner
    logs in with a password on another; the fresh ticket arrives here."""
    put(
        box.canonical,
        tgt_bytes(authtime=NOW - 3 * 24 * HOUR, starttime=NOW - 8 * HOUR, endtime=NOW + 10 * HOUR),
    )
    put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 3 * 24 * HOUR, endtime=NOW + 2 * HOUR))
    fresh = put(box.shared, tgt_bytes(authtime=NOW - 600)).read_bytes()
    rc, logs, _ = run_step(box, share=True)
    assert rc == step.EXIT_OK
    assert box.canonical.read_bytes() == fresh
    assert (box.tmp / DELEGATED).read_bytes() == fresh
    pulled = [f["FILE"] for _, f in logs if f["ACTION"] == "copied" and f["SOURCE"] == "share"]
    assert sorted(pulled) == sorted([str(box.canonical), str(box.tmp / DELEGATED)])


def test_a_fresher_local_ticket_is_published(box):
    put(box.canonical, tgt_bytes(authtime=NOW - 60))
    put(box.shared, tgt_bytes(authtime=NOW - 20 * HOUR, endtime=NOW + 5 * HOUR))
    rc, logs, _ = run_step(box, share=True)
    assert rc == step.EXIT_OK
    assert box.shared.read_bytes() == box.canonical.read_bytes()
    assert "published" in [f["ACTION"] for _, f in logs]


def test_a_missing_shared_copy_is_published(box):
    put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 60))
    run_step(box, share=True)
    assert box.shared.read_bytes() == (box.tmp / DELEGATED).read_bytes()
    assert stat.S_IMODE(box.shared.stat().st_mode) == 0o600


def test_the_user_step_creates_the_directory_of_the_shared_copy_0700(box):
    """Nobody provisions it: the first publish, as the user, makes it."""
    put(box.canonical, tgt_bytes(authtime=NOW - 60))
    assert not box.share.exists()
    old_umask = os.umask(0)  # the mode is the code's, not the umask's
    try:
        rc, _, _ = run_step(box, share=True)
    finally:
        os.umask(old_umask)
    assert rc == step.EXIT_OK
    assert box.share == box.home / ".fundament-krb-sync" and box.shared.name == "tgt"
    assert stat.S_IMODE(box.share.stat().st_mode) == 0o700
    assert box.share.stat().st_uid == UID
    assert sorted(p.name for p in box.home.iterdir()) == [".fundament-krb-sync"]


def test_a_directory_someone_opened_up_is_narrowed_again(box):
    put(box.canonical, tgt_bytes(authtime=NOW - 60))
    box.share.mkdir(mode=0o755)
    box.share.chmod(0o755)
    run_step(box, share=True)
    assert stat.S_IMODE(box.share.stat().st_mode) == 0o700


@pytest.mark.parametrize("plant", ["symlink", "file"])
def test_anything_but_a_real_directory_at_that_name_is_refused(box, plant):
    put(box.canonical, tgt_bytes(authtime=NOW - 60))
    elsewhere = box.root / "elsewhere"
    elsewhere.mkdir()
    if plant == "symlink":
        box.share.symlink_to(elsewhere)
    else:
        box.share.write_bytes(b"")
    rc, _, errs = run_step(box, share=True)
    assert rc == step.EXIT_IO_FAILED
    assert errs[0].startswith("share-dir-unusable: ")
    assert list(elsewhere.iterdir()) == []


@pytest.mark.parametrize("fstype", ["ext4", "zfs", "autofs", ""])
def test_a_home_that_is_not_on_nfs_gets_the_local_sync_only(box, fstype):
    """A local account, or a host whose /home never mounted: the delegated
    ticket still reaches the canonical ccache, nothing is written to the home."""
    put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 60))
    rc, _, errs = run_step(
        box, share=True, home_refusal=lambda h: step.home_refusal(h, fstype=lambda p: fstype)
    )
    assert rc == step.EXIT_IO_FAILED
    assert errs[0].startswith("home-not-shared: ") and "not on NFS" in errs[0]
    assert box.canonical.exists()
    assert list(box.home.iterdir()) == []


@pytest.mark.parametrize("state", ["missing", "file"])
def test_a_home_that_is_missing_or_no_directory_gets_the_local_sync_only(box, state):
    put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 60))
    box.home.rmdir()
    if state == "file":
        box.home.write_bytes(b"")
    rc, _, errs = run_step(box, share=True)
    assert rc == step.EXIT_IO_FAILED
    assert errs[0].startswith("home-not-shared: ")
    assert box.canonical.exists()
    assert not box.share.exists()


@pytest.mark.parametrize("home", ["/", "", "relative/home", "//"])
def test_a_passwd_entry_without_a_real_home_is_refused_unseen(home):
    def stat_(path):
        raise AssertionError("never looked at")

    assert step.home_refusal(home, stat_=stat_, fstype=lambda p: "nfs4") == "not a home directory"


def test_a_home_that_cannot_be_reached_is_a_share_failure_not_a_skip(box):
    """EACCES on a krb5p home, a stale handle: reported, never taken for local."""
    put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 60))

    def refusal(home):
        raise PermissionError(13, "Permission denied")

    rc, _, errs = run_step(box, share=True, home_refusal=refusal)
    assert rc == step.EXIT_IO_FAILED
    assert errs[0].startswith("share-unreadable: ")
    assert box.canonical.exists()


def test_the_home_is_the_passwd_entry_s_never_the_environment_s(box, monkeypatch):
    """A site's pam_env may point XDG_CACHE_HOME and XDG_STATE_HOME at local scratch, and
    HOME is / in the child: none of them may place the copy."""
    decoy = box.root / "decoy"
    decoy.mkdir()
    for name in (
        "HOME",
        "XDG_CACHE_HOME",
        "XDG_STATE_HOME",
        "XDG_RUNTIME_DIR",
        "XDG_CONFIG_HOME",
        "XDG_DATA_HOME",
        "TMPDIR",
        "USER",
        "LOGNAME",
    ):
        monkeypatch.setenv(name, str(decoy))
    put(box.canonical, tgt_bytes(authtime=NOW - 60))
    run_step(box, share=True)
    assert box.shared.read_bytes() == box.canonical.read_bytes()
    assert list(decoy.iterdir()) == []
    for module in (step, sync, tickets):
        source = open(module.__file__).read()
        code = "\n".join(line.split("#")[0] for line in source.split('"""', 2)[2].splitlines())
        for forbidden in ("expanduser", "XDG", "environ[", "getenv", '"HOME"]', "os.environ"):
            assert forbidden not in code, (module.__name__, forbidden)


MOUNTINFO = """\
22 1 0:21 / / rw,relatime shared:1 - ext4 /dev/nvme0n1p2 rw
40 22 0:35 / /nfs-homes rw,relatime shared:20 - autofs systemd-1 rw,fd=44
310 40 0:52 / /nfs-homes rw,noatime shared:150 - nfs4 fs.example:/home rw,vers=4.2,hard,sec=krb5p
311 310 0:53 / /nfs-homes/alice rw,noatime shared:151 - nfs4 fs.example:/home/alice rw,vers=4.2
50 22 0:40 / /nfs-homes\\040old rw - zfs tank/old rw
60 22 0:41 / /var/tmp rw - ext4 /dev/nvme0n1p3 rw
garbage line
"""


@pytest.mark.parametrize(
    "path,fstype",
    [
        ("/nfs-homes/alice", "nfs4"),  # its own submount (crossmnt)
        ("/nfs-homes/bob", "nfs4"),  # the triggered mount over the autofs point
        ("/nfs-homes old/x", "zfs"),  # an escaped mount point
        ("/nfs-homesick/carol", "ext4"),  # a name prefix is not a path prefix
        ("/var/tmp/x", "ext4"),
    ],
)
def test_fstype_of_reads_the_mount_the_path_lies_on(tmp_path, path, fstype):
    info = tmp_path / "mountinfo"
    info.write_text(MOUNTINFO)
    assert step.fstype_of(path, str(info)) == fstype


def test_fstype_of_an_untriggered_automount_or_no_mountinfo_is_not_nfs(tmp_path):
    info = tmp_path / "mountinfo"
    info.write_text("\n".join(MOUNTINFO.splitlines()[:2]) + "\n")
    assert step.fstype_of("/nfs-homes/alice", str(info)) == "autofs"
    assert step.fstype_of("/nfs-homes/alice", str(tmp_path / "nope")) == ""
    assert not {"autofs", ""} & step.NFS_FSTYPES


def test_an_older_local_ticket_never_overwrites_the_shared_one(box):
    shared = put(box.shared, tgt_bytes(authtime=NOW - 60)).read_bytes()
    put(box.canonical, tgt_bytes(authtime=NOW - 5 * HOUR, endtime=NOW + LIFE))
    run_step(box, share=True)
    assert box.shared.read_bytes() == shared


def test_a_shared_copy_that_dies_before_the_next_tick_is_not_pulled(box):
    local = put(
        box.canonical, tgt_bytes(authtime=NOW - 20 * HOUR, endtime=NOW + 5 * HOUR)
    ).read_bytes()
    put(box.shared, tgt_bytes(authtime=NOW - LIFE + 300, endtime=NOW + 300))
    run_step(box, share=True)
    assert box.canonical.read_bytes() == local


def test_a_shared_copy_of_another_principal_is_never_pulled(box):
    local = put(box.canonical, tgt_bytes(authtime=NOW - 10 * HOUR)).read_bytes()
    put(box.shared, tgt_bytes("mallory", authtime=NOW - 60))
    run_step(box, share=True)
    assert box.canonical.read_bytes() == local


def test_an_expired_shared_copy_is_removed(box):
    """Replaced when this host has something worth publishing; here it has
    only a ticket that dies before the next tick, so it is removed."""
    put(box.canonical, tgt_bytes(authtime=NOW - LIFE + 600, endtime=NOW + 600))
    put(box.shared, tgt_bytes(authtime=NOW - 30 * HOUR, endtime=NOW - HOUR))
    run_step(box, share=True)
    assert not box.shared.exists()


def test_local_ccaches_are_synced_before_the_share_is_touched(box):
    """A share that fails must not keep a delegated ticket out of the
    canonical ccache: the local pass runs first."""
    put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 60))
    put(box.shared, tgt_bytes(authtime=NOW - 20 * HOUR))
    real = ccache.read_owned_bytes

    def read_owned(path, uid=None):
        if path.startswith(str(box.share)):
            raise OSError(5, "Input/output error")
        return real(path, uid)

    rc, _, errs = run_step(box, share=True, read_owned=read_owned)
    assert rc == step.EXIT_IO_FAILED
    assert errs[0].startswith("share-unreadable: ")
    assert box.canonical.exists()


def test_without_a_live_local_ticket_the_home_is_not_touched(box):
    """krb5p needs the user's own ticket; a user whose tickets here are all
    dead would only collect EACCES from it, every tick."""
    put(box.canonical, tgt_bytes(authtime=NOW - 30 * HOUR, endtime=NOW - HOUR))
    touched = []
    refusals = []

    def read_owned(path, uid=None):
        touched.append(path)
        return ccache.read_owned_bytes(path, uid)

    rc, _, _ = run_step(box, share=True, read_owned=read_owned, home_refusal=refusals.append)
    assert rc == step.EXIT_OK
    assert refusals == []
    assert not any(p.startswith(str(box.home)) for p in touched)
    assert not box.share.exists()


def test_share_off_in_the_settings_wins_over_the_flag(box):
    box.s["share"] = False
    put(box.canonical, tgt_bytes(authtime=NOW - 60))
    run_step(box, share=True)
    assert not box.shared.exists()


def test_a_killed_publisher_s_temp_file_is_swept(box):
    put(box.canonical, tgt_bytes(authtime=NOW - 60))
    tmp = put(box.share / ".tgt.desk1.tmp.abc123_x", b"partial", mtime=NOW - 3600)
    young = put(box.share / ".tgt.desk2.tmp.def456_y", b"partial", mtime=NOW - 10)
    run_step(box, share=True)
    assert not tmp.exists()
    assert young.exists()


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


def test_another_principal_s_ticket_is_never_renewed(box):
    put(box.canonical, tgt_bytes("admin", authtime=NOW - LIFE + HOUR, endtime=NOW + HOUR))
    assert Harness(box).run().renewed == []


def test_renewal_off_renews_nothing(box):
    box.s["renew"] = False
    put(box.canonical, tgt_bytes(authtime=NOW - LIFE + HOUR, endtime=NOW + HOUR))
    assert Harness(box).run().renewed == []


def test_a_failed_renewal_logs_once_then_stays_quiet(box):
    put(box.canonical, tgt_bytes(authtime=NOW - LIFE + HOUR, endtime=NOW + HOUR))
    h = Harness(box)
    h.renew_result = result(1, stderr="kinit: KDC unreachable")
    h.run()
    h.run()
    assert h.actions().count("renew-failed") == 1


SHARE_ARGV = [
    sys.executable,
    "-I",
    "-m",
    "fundament_host.identity.step",
    "--settings",
    SETTINGS_PATH,
    "--share",
]


def test_the_user_step_runs_with_the_shared_copy(box):
    put(box.canonical, tgt_bytes(authtime=NOW - HOUR))
    h = Harness(box).run()
    assert h.steps == [(USER, SHARE_ARGV)]


def test_sharing_off_runs_the_user_step_without_it(box):
    box.s["share"] = False
    put(box.canonical, tgt_bytes(authtime=NOW - HOUR))
    h = Harness(box).run()
    assert h.steps == [(USER, SHARE_ARGV[:-1])]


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


def steps_for(box, outcomes):
    """_user_steps over three users; `outcomes` maps a user to the Result of
    their step with --share, everyone else's step succeeds."""
    ran = []

    def step(user, argv, timeout):
        shared = argv[-1] == "--share"
        ran.append((user, shared))
        return outcomes.get(user, result()) if shared else result()

    h = Harness(box, run_user_step=step)
    h.agent._user_steps({1001: "alice", 1002: "bob", 1003: "carol"})
    return h, ran


TIMEOUT = result(TIMED_OUT, timed_out=True)


def test_one_timeout_on_the_home_takes_the_shared_copy_out_of_the_rest_of_the_tick(box):
    """/home is one hard mount of one server: after the first user step hangs
    on it, the others would each wait the timeout out too."""
    h, ran = steps_for(box, {"alice": TIMEOUT})
    assert ran == [("alice", True), ("bob", False), ("carol", False)]
    assert h.actions() == ["share-unreachable"]


def test_a_dead_home_server_is_logged_once_per_host_then_hourly(box):
    h, _ = steps_for(box, {"alice": TIMEOUT})
    h.agent._user_steps({1001: "alice", 1002: "bob"})
    assert h.actions() == ["share-unreachable"]
    assert [p.name for p in (box.root / "markers").iterdir()] == ["share-unreachable"]


def test_the_next_tick_tries_the_home_again_and_a_clean_one_clears_the_marker(box):
    h, _ = steps_for(box, {"bob": TIMEOUT})
    ran = []
    h.agent.run_user_step = lambda user, argv, timeout: ran.append(argv[-1]) or result()
    h.agent._user_steps({1001: "alice", 1002: "bob"})
    assert ran == ["--share", "--share"]
    assert not (box.root / "markers" / "share-unreachable").exists()


def test_a_step_that_fails_without_timing_out_keeps_the_shared_copy_for_the_others(box):
    h, ran = steps_for(
        box,
        {"alice": result(step.EXIT_IO_FAILED, stderr="home-not-shared: /home/alice: missing\n")},
    )
    assert ran == [("alice", True), ("bob", True), ("carol", True)]
    assert h.actions() == ["home-not-shared"]


def test_a_timeout_without_the_shared_copy_is_the_user_s_own_failure(box):
    box.s["share"] = False
    ran = []
    h = Harness(box, run_user_step=lambda user, argv, timeout: ran.append(user) or TIMEOUT)
    h.agent._user_steps({1001: "alice", 1002: "bob"})
    assert ran == ["alice", "bob"]
    assert h.actions() == ["user-step-failed", "user-step-failed"]


def test_a_user_step_failure_is_logged_under_its_own_tag_then_stays_quiet(box):
    put(box.canonical, tgt_bytes(authtime=NOW - HOUR))
    h = Harness(box)
    h.step_result = result(
        step.EXIT_IO_FAILED, stderr="home-not-shared: /home/alice: on ext4, not on NFS\n"
    )
    h.run()
    h.run()
    assert h.actions() == ["home-not-shared"]


def test_an_unresolvable_uid_is_skipped(box):
    put(box.canonical, tgt_bytes(authtime=NOW - LIFE + HOUR, endtime=NOW + HOUR))
    h = Harness(box, username_lookup=lambda uid: None).run()
    assert h.renewed == [] and h.steps == []
    assert h.actions() == ["uid-unresolved"]


# --- the sweep


OLD = NOW - 3600


def test_an_expired_delegated_ccache_no_session_names_is_swept(box):
    put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 30 * HOUR, endtime=NOW - HOUR), mtime=OLD)
    h = Harness(box).run()
    assert not (box.tmp / DELEGATED).exists()
    assert "swept-delegated" in h.actions()


def test_a_delegated_ccache_a_live_session_names_is_kept_even_expired(box):
    """Its session's KRB5CCNAME points there; the next fresh ticket refills it."""
    path = put(
        box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 30 * HOUR, endtime=NOW - HOUR), mtime=OLD
    )
    h = Harness(box)
    h.used = {str(path)}
    h.run()
    assert path.exists()


def test_a_young_delegated_ccache_is_kept_while_its_session_is_set_up(box):
    path = put(
        box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 30 * HOUR, endtime=NOW - HOUR), mtime=NOW - 10
    )
    Harness(box).run()
    assert path.exists()


def test_a_live_delegated_ccache_is_kept_even_when_the_canonical_holds_it(box):
    """/proc shows only a process's initial environment: too little to call a
    live ticket unused, so only an expired one is ever swept."""
    put(box.canonical, tgt_bytes(authtime=NOW - HOUR), mtime=OLD)
    path = put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - HOUR), mtime=OLD)
    Harness(box).run()
    assert path.exists()


def test_an_orphaned_delegated_ccache_fresher_than_the_canonical_is_kept(box):
    """The user step should have copied it; if it did not, the ticket stays."""
    put(box.canonical, tgt_bytes(authtime=NOW - 10 * HOUR), mtime=OLD)
    path = put(box.tmp / DELEGATED, tgt_bytes(authtime=NOW - HOUR), mtime=OLD)
    Harness(box).run()
    assert path.exists()


def test_the_canonical_ccache_is_never_swept(box):
    put(box.canonical, tgt_bytes(authtime=NOW - 30 * HOUR, endtime=NOW - HOUR), mtime=OLD)
    Harness(box).run()
    assert box.canonical.exists()


def test_a_ccache_name_the_user_chose_is_never_swept(box):
    mine = put(
        box.tmp / f"krb5cc_{UID}_mine",
        tgt_bytes(authtime=NOW - 30 * HOUR, endtime=NOW - HOUR),
        mtime=OLD,
    )
    Harness(box).run()
    assert mine.exists()


def test_an_unparseable_or_foreign_realm_delegated_ccache_is_not_swept(box):
    junk = put(box.tmp / DELEGATED, b"\x05\x04junk", mtime=OLD)
    foreign = put(
        box.tmp / DELEGATED_2,
        tgt_bytes(authtime=NOW - 30 * HOUR, endtime=NOW - HOUR, realm="OTHER.ORG"),
        mtime=OLD,
    )
    Harness(box).run()
    assert junk.exists()
    assert foreign.exists()


def test_nothing_is_swept_when_proc_cannot_be_read(box):
    path = put(
        box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 30 * HOUR, endtime=NOW - HOUR), mtime=OLD
    )
    h = Harness(box, in_use=lambda: None).run()
    assert path.exists()
    assert "proc-unreadable" in h.actions()


def test_sweep_off_sweeps_nothing(box):
    box.s["sweep"] = False
    path = put(
        box.tmp / DELEGATED, tgt_bytes(authtime=NOW - 30 * HOUR, endtime=NOW - HOUR), mtime=OLD
    )
    Harness(box).run()
    assert path.exists()


def test_a_killed_writer_s_local_temp_file_is_swept(box):
    tmp = put(box.tmp / f".krb5cc_{UID}.tmp.abc_12", b"partial", mtime=OLD)
    Harness(box).run()
    assert not tmp.exists()


def test_ccaches_in_use_reads_krb5ccname_out_of_every_environ(tmp_path):
    proc = tmp_path / "proc"
    for pid, env in {
        "1": b"PATH=/bin\0",
        "42": b"A=b\0KRB5CCNAME=FILE:/tmp/krb5cc_7_AbCdEfGh12\0",
        "43": b"KRB5CCNAME=/tmp/krb5cc_8\0",
        "44": b"KRB5CCNAME=KCM:\0",
    }.items():
        (proc / pid).mkdir(parents=True)
        (proc / pid / "environ").write_bytes(env)
    (proc / "self").mkdir()
    (proc / "99").mkdir()  # gone before its environ was read
    assert sync.ccaches_in_use(str(proc)) == {"/tmp/krb5cc_7_AbCdEfGh12", "/tmp/krb5cc_8"}
    assert sync.ccaches_in_use(str(tmp_path / "nope")) is None


# =============================================================================
# discovery, writing, running as the user
# =============================================================================


@pytest.mark.parametrize("name", ["krb5cc_10007\n", "krb5cc_10007_ABC\n", "krb5cc_1\n0007"])
def test_no_ccache_name_with_a_newline_matches(name):
    assert tickets.CCACHE_RE.fullmatch(name) is None


def test_discover_groups_by_uid_and_reports_a_name_owner_mismatch():
    owners = {
        "krb5cc_10007": 10007,
        "krb5cc_10007_ABCDEFGHIJ": 10007,
        "krb5cc_10008": 6666,
        "krb5cc_5": 5,
    }
    by_uid, skipped = tickets.discover(
        "/tmp",
        1000,
        listdir=lambda d: [*owners, "not-a-ccache"],
        lstat=lambda p: types.SimpleNamespace(st_uid=owners[os.path.basename(p)], st_mode=0o100600),
    )
    assert sorted(by_uid[10007]) == ["/tmp/krb5cc_10007", "/tmp/krb5cc_10007_ABCDEFGHIJ"]
    assert skipped == [(10008, "/tmp/krb5cc_10008")]
    assert 5 not in by_uid


def test_atomic_write_keeps_the_path_and_leaves_no_temp_file(tmp_path):
    target = put(tmp_path / "krb5cc_1", b"old")
    target.chmod(0o644)
    step.atomic_write(str(target), b"new", ".krb5cc_1.tmp.")
    assert target.read_bytes() == b"new"
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert [p.name for p in tmp_path.iterdir()] == ["krb5cc_1"]


def test_the_child_runs_as_the_user_with_home_at_root_and_nothing_else():
    argv, env = sync.as_user(
        USER,
        ["/usr/bin/kinit", "-R"],
        {"KRB5CCNAME": "FILE:/tmp/x"},
        getpwnam=lambda u: types.SimpleNamespace(pw_uid=10007, pw_gid=10007),
    )
    assert argv == [
        "/usr/bin/setpriv",
        "--reuid=10007",
        "--regid=10007",
        "--init-groups",
        "--",
        "/usr/bin/kinit",
        "-R",
    ]
    assert env == {
        "PATH": sync.SYSTEM_PATH,
        "LC_ALL": "C",
        "HOME": "/",
        "KRB5CCNAME": "FILE:/tmp/x",
    }


def test_the_user_step_is_entered_isolated_through_the_library_run():
    seen = {}

    def runner(argv, *, timeout, env, limit):
        seen.update(argv=argv, timeout=timeout, env=env, limit=limit)
        return result()

    getpwnam = lambda u: types.SimpleNamespace(pw_uid=10007, pw_gid=10008)  # noqa: E731
    sync._run_as_user(
        USER, sync.step_argv(SETTINGS_PATH, True), 20, runner=runner, getpwnam=getpwnam
    )
    assert seen["argv"][5:] == [
        sys.executable,
        "-I",
        "-m",
        "fundament_host.identity.step",
        "--settings",
        SETTINGS_PATH,
        "--share",
    ]
    assert seen["env"]["HOME"] == "/" and seen["timeout"] == 20
    assert seen["limit"] == sync.USER_OUTPUT_LIMIT  # review finding 8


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


def test_a_delegated_ccache_alone_kicks_the_sync():
    env = {"PAM_TYPE": "open_session", "PAM_SERVICE": "sshd", "PAM_USER": USER}
    assert kick.should_kick(env, 1000, "/tmp", pw(10007), holding("krb5cc_10007_aB3dE6gH9j"))


@pytest.mark.parametrize(
    "names",
    [
        (),  # a local service account: no ticket, nothing to sync
        ("krb5cc_100070",),  # another uid with this one as a prefix
        ("krb5cc_10008", "krb5cc_10008_aB3dE6gH9j"),
        ("krb5cc_10007_mine",),  # a name the user chose, not sshd's shape
        (".krb5cc_10007.tmp.x",),
    ],
)
def test_a_login_without_a_ccache_of_its_own_does_not_kick(names):
    env = {"PAM_TYPE": "open_session", "PAM_SERVICE": "sshd", "PAM_USER": USER}
    assert not kick.should_kick(env, 1000, "/tmp", pw(10007), holding(*names))


def test_an_unlistable_ccache_dir_does_not_kick():
    def gone(path):
        raise OSError("no such directory")

    env = {"PAM_TYPE": "open_session", "PAM_SERVICE": "sshd", "PAM_USER": USER}
    assert not kick.should_kick(env, 1000, "/nowhere", pw(10007), gone)


def test_the_hook_and_the_sync_agree_on_what_a_ccache_is_called():
    for name in ("krb5cc_10007", "krb5cc_10007_aB3dE6gH9j", "krb5cc_10007_mine", "krb5cc_10007_"):
        assert kick.holds_ccache("/tmp", 10007, holding(name)) == bool(
            tickets.CCACHE_RE.fullmatch(name)
        ), name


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


def test_the_hook_leaves_the_flag_and_starts_the_unit_without_waiting(tmp_path):
    (tmp_path / "krb5cc_10007").write_bytes(b"")
    calls = []
    rc = kick.main(
        {"PAM_TYPE": "open_session", "PAM_SERVICE": "sshd", "PAM_USER": USER},
        _hook_settings(tmp_path),
        runner=lambda argv, **kw: calls.append((argv, kw)),
        getpwnam=pw(10007),
        flag=str(tmp_path / "run" / "kick"),
    )
    assert rc == 0
    assert calls == [
        (
            ["/usr/bin/systemctl", "start", "--no-block", "fundament-krb-sync.service"],
            {"timeout": kick.TIMEOUT, "env": {"PATH": kick.SYSTEM_PATH, "LC_ALL": "C"}},
        )
    ]
    assert (tmp_path / "run" / "kick").exists()
    assert stat.S_IMODE((tmp_path / "run").stat().st_mode) == 0o700
    assert kick.KICK_FLAG == tickets.KICK_FLAG == "/run/fundament/krb-sync/kick"


def test_the_hook_refuses_a_link_in_place_of_the_flag(tmp_path):
    (tmp_path / "run").mkdir()
    target = tmp_path / "target"
    (tmp_path / "run" / "kick").symlink_to(target)
    kick.leave_flag(str(tmp_path / "run" / "kick"))
    assert not target.exists()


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


def test_without_a_realm_or_with_a_broken_file_the_hook_kicks_nobody(tmp_path):
    assert kick.settings(str(tmp_path / "missing.json")) == (-1, "")
    assert kick.settings(_hook_settings(tmp_path, realm="")) == (-1, "")
    assert kick.settings(_hook_settings(tmp_path, min_uid="1000")) == (-1, "")
    assert kick.settings(_hook_settings(tmp_path)) == (1000, str(tmp_path))


# =============================================================================
# red-team fixes (review of d9954f28)
# =============================================================================


@pytest.mark.parametrize(
    "stderr",
    [
        "../../../etc/cron.d/x: pwned\n",
        "/etc/passwd: pwned\n",
        "renew-failed.bob.krb5cc_1: pwned\n",
        "KRB-SYNC-RENEWED: fake\n",
    ],
)
def test_c1_a_tag_the_child_printed_never_becomes_a_path_or_a_journal_tag(box, stderr):
    put(box.canonical, tgt_bytes(authtime=NOW - HOUR))
    h = Harness(box)
    h.step_result = result(step.EXIT_IO_FAILED, stderr=stderr)
    h.run()
    assert h.actions() == ["user-step-failed"]
    assert [p.name for p in (box.root / "markers").iterdir()] == [f"user-step-failed.{USER}"]
    assert not (box.root / "etc").exists()


def test_c1_the_reason_is_flattened_and_bounded():
    got = sync.step_failure(
        result(step.EXIT_IO_FAILED, stderr="share-unwritable: a\x1b[31m\tb\x00c\n")
    )
    assert got == ("share-unwritable", "a [31m b c")
    tag, why = sync.step_failure(
        result(step.EXIT_IO_FAILED, stderr="share-unwritable: " + "x" * 5000)
    )
    assert len(why) == tickets.MAX_REASON


def test_c1_every_tag_a_step_raises_is_on_the_allow_list():
    import re as _re

    source = open(step.__file__).read()
    raised = set(_re.findall(r'StepFailed\("([a-z-]+)"', source)) | set(
        _re.findall(r'_inspect\("([a-z-]+)"', source)
    )
    assert raised == step.STEP_TAGS


@pytest.mark.parametrize("key", ["../x", "a/b", "/abs", "a..b", "", "x\ny"])
def test_c1_the_throttle_never_turns_a_bad_key_into_a_path(tmp_path, key):
    t = sync.Throttle(str(tmp_path / "m"), lambda: NOW)
    assert t.should_log(key, "m") is True
    t.clear(key)
    assert not (tmp_path / "m").exists()


def test_h1_every_child_python_runs_isolated_and_by_module():
    assert sync.step_argv(SETTINGS_PATH, False)[:4] == [
        sys.executable,
        "-I",
        "-m",
        "fundament_host.identity.step",
    ]
    assert sync.in_use_argv("/proc")[:4] == [
        sys.executable,
        "-I",
        "-m",
        "fundament_host.identity.sync",
    ]


def test_h2_a_ccache_name_the_user_chose_is_neither_source_nor_renewed(box):
    mine = f"krb5cc_{UID}_mine"
    put(box.tmp / mine, tgt_bytes(authtime=NOW - LIFE + HOUR, endtime=NOW + HOUR))
    h = Harness(box).run()
    assert h.renewed == []
    run_step(box)
    assert not box.canonical.exists()


def test_m3_the_proc_scan_runs_in_a_bounded_child(tmp_path):
    calls = []

    def run(argv, *, timeout):
        calls.append((argv, timeout))
        return result(stdout="/tmp/krb5cc_7_AbCdEfGh12\0/tmp/krb5cc_8")

    assert sync._in_use_child("/proc", 20, runner=run) == {
        "/tmp/krb5cc_7_AbCdEfGh12",
        "/tmp/krb5cc_8",
    }
    assert calls == [
        (
            [
                sys.executable,
                "-I",
                "-m",
                "fundament_host.identity.sync",
                "--in-use",
                "--proc-dir",
                "/proc",
            ],
            20,
        )
    ]
    timed_out = result(TIMED_OUT, timed_out=True)
    assert sync._in_use_child("/proc", 20, runner=lambda a, timeout: timed_out) is None


def test_m3_the_in_use_mode_prints_nul_separated_paths(tmp_path, capsys):
    (tmp_path / "5").mkdir()
    (tmp_path / "5" / "environ").write_bytes(b"KRB5CCNAME=FILE:/tmp/krb5cc_1_AbCdEfGh12\0")
    assert sync.main(["--in-use", "--proc-dir", str(tmp_path)]) == 0
    assert capsys.readouterr().out == "/tmp/krb5cc_1_AbCdEfGh12"
    assert sync.main(["--in-use", "--proc-dir", str(tmp_path / "nope")]) == 1


def test_m4_an_oversized_canonical_is_reported_once_and_left_alone(box):
    bloated = put(box.canonical, tgt_bytes(authtime=NOW - HOUR) + b"\0" * (ccache.MAX_SIZE + 1))
    size = bloated.stat().st_size
    h = Harness(box)
    h.run()
    h.run()
    assert h.actions().count("local-unreadable") == 1
    assert box.canonical.stat().st_size == size


def test_m5_a_login_during_a_tick_runs_it_once_more(tmp_path):
    flag = tmp_path / "kick"
    flag.touch()
    passes = []

    def run_pass():
        passes.append(1)
        if len(passes) == 1:
            flag.touch()  # a login while the first pass runs

    assert sync.run_ticks(run_pass, str(flag)) == 2
    assert not flag.exists()


def test_m5_a_login_storm_cannot_keep_one_start_running(tmp_path):
    flag = tmp_path / "kick"
    assert sync.run_ticks(lambda: flag.touch(), str(flag), max_reruns=3) == 4


def test_m6_an_older_ticket_landing_on_top_of_a_publish_is_put_back(box):
    put(box.canonical, tgt_bytes(authtime=NOW - 60))
    older = tgt_bytes(authtime=NOW - 10 * HOUR)
    writes = []

    def write(path, data, prefix):
        step.atomic_write(path, data, prefix)
        writes.append(path)
        if path == str(box.shared) and len([w for w in writes if w == path]) == 1:
            box.shared.write_bytes(older)  # another host's rename lands after ours

    rc, logs, _ = run_step(box, share=True, write=write)
    assert rc == step.EXIT_OK
    assert box.shared.read_bytes() == box.canonical.read_bytes()
    assert "republished" in [f["ACTION"] for _, f in logs]


def test_l1_a_temp_file_owned_by_someone_else_is_never_unlinked(box):
    tmp = put(box.tmp / f".krb5cc_{UID}.tmp.abc_12", b"partial", mtime=OLD)
    real = os.lstat

    def lstat(p):
        st = real(p)
        if os.path.basename(p).startswith(".krb5cc_"):
            return types.SimpleNamespace(st_mode=st.st_mode, st_uid=UID + 1, st_mtime=st.st_mtime)
        return st

    Harness(box, lstat=lstat).run()
    assert tmp.exists()


def test_l3_the_pam_line_is_found_by_regexp_and_removed_when_disabled():
    import re as _re
    from pathlib import Path

    import yaml

    role = (
        Path(__file__).resolve().parents[2]
        / "collections"
        / "ansible_collections"
        / "fundament"
        / "core"
        / "roles"
        / "ticket_sync"
    )
    enable = yaml.safe_load((role / "tasks" / "enable.yml").read_text())
    disable = yaml.safe_load((role / "tasks" / "disable.yml").read_text())
    regexp = yaml.safe_load((role / "vars" / "main.yml").read_text())["ticket_sync_pam_regexp"]
    add = next(t["ansible.builtin.lineinfile"] for t in enable if "ansible.builtin.lineinfile" in t)
    drop = next(
        t["ansible.builtin.lineinfile"] for t in disable if "ansible.builtin.lineinfile" in t
    )
    assert add["regexp"] == drop["regexp"] == "{{ ticket_sync_pam_regexp }}"
    assert drop["state"] == "absent"
    line = add["line"].replace("{{ ticket_sync_kit_prefix }}", "/opt/fundament")
    assert _re.search(regexp, line)
    assert _re.search(
        regexp,
        "session optional pam_exec.so quiet type=open_session "
        "/old/prefix/current/venv/bin/python -I -m "
        "fundament_host.identity.kick",
    )
    assert line.startswith("session optional pam_exec.so quiet type=open_session ")
    assert line.endswith("/current/venv/bin/python -I -m fundament_host.identity.kick")


# =============================================================================
# a child that does not die (a step blocked on the hard-mounted home)
# =============================================================================


def test_a_user_step_stuck_past_its_kill_is_abandoned_and_the_tick_goes_on(box, monkeypatch):
    """The library's run, not a private runner (host-core entry 14): a step that survives
    the kill (D state on a hard-mounted home) is reaped for REAP_GRACE_SEC and abandoned,
    and the rest of the tick runs without the shared copy. Python cannot make a child that
    ignores SIGKILL; the library's seam turns the kill into a no-op."""
    import signal
    import subprocess
    import time

    from fundament_host import process

    spawned = []
    real = subprocess.Popen

    class Spy(real):
        def __init__(self, *args, **kw):
            super().__init__(*args, **kw)
            spawned.append(self)

    monkeypatch.setattr(process.subprocess, "Popen", Spy)
    monkeypatch.setattr(process, "_kill", lambda child, own_session: None)
    monkeypatch.setattr(process, "REAP_GRACE_SEC", 0.3)
    box.s["share_timeout"] = 1
    ran, results = [], []

    def stepper(user, argv, timeout):
        ran.append((user, argv[-1] == "--share"))
        if user != "alice":
            return result()
        got = process.run([sys.executable, "-c", "import time; time.sleep(20)"], timeout=timeout)
        results.append(got)
        return got

    h = Harness(box, run_user_step=stepper)
    started = time.monotonic()
    try:
        h.agent._user_steps({1001: "alice", 1002: "bob"})
        assert time.monotonic() - started < 5
        assert results[0].timed_out and results[0].abandoned
        assert ran == [("alice", True), ("bob", False)]
        assert h.actions() == ["share-unreachable"]
    finally:
        for child in spawned:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait(timeout=5)


def test_the_unit_s_start_timeout_covers_one_hung_home_not_one_per_user():
    """Renewals come before the user steps, so a hung home never costs one."""
    source = open(sync.__file__).read()
    body = source.split("def run_root_pass")[1].split("def _remove_foreign")[0]
    assert body.index("_renew_paths") < body.index("_user_steps") < body.index("_sweep")
