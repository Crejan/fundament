"""Decision 58 on the host: the login gate never trusts a ticket that came from the shared
copy (ruling 2), the root pass removes a krb5cc_<uid> another owner holds (ruling 3) and
renews at most MAX_RENEW_PER_UID paths per uid and tick (ruling 10).

The share cases run the real user step in-process under the real root pass, over FILE
ccaches in temp directories standing in for /tmp, the NFS home and the state directory;
the runner's own uid plays the user and owns the record."""

from __future__ import annotations

import os
import time
import types

import pytest
from identity_ccache_bytes import REALM, build_ccache, credential, tgt_principal, user_principal

from fundament_host.identity import gate, step, sync, tickets
from fundament_host.process import Result

UID = os.getuid()
USER = "alice"
HOUR = 3600
WEEK = 7 * 24 * HOUR
GATE = {"realm": REALM, "max_authtime_age": 8 * HOUR, "renewable_lifetime": WEEK}


def tgt(*, authtime: int, endtime: int, renew_till: int | None = None) -> bytes:
    cred = credential(user_principal(USER), tgt_principal(), authtime=authtime,
                      starttime=authtime, endtime=endtime,
                      renew_till=authtime + WEEK if renew_till is None else renew_till)
    return build_ccache(user_principal(USER), [cred])


def put(path, data: bytes):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_bytes(data)
    path.chmod(0o600)
    return path


@pytest.fixture
def site(tmp_path):
    ns = types.SimpleNamespace(tmp=tmp_path / "tmp", home=tmp_path / "home" / USER,
                               records=tmp_path / "state" / "share-sourced",
                               markers=tmp_path / "markers")
    ns.tmp.mkdir()
    ns.home.mkdir(parents=True)
    ns.canonical = ns.tmp / f"krb5cc_{UID}"
    ns.shared = ns.home / step.SHARE_DIR / step.SHARE_FILE
    ns.settings = {k: d for k, (_t, d) in tickets.SCHEMA.items()}
    ns.settings.update(realm=REALM, min_uid=0, ccache_dir=str(ns.tmp), renew=True, share=True,
                       sweep=False)
    return ns


def _pw(site):
    return types.SimpleNamespace(pw_name=USER, pw_uid=UID, pw_gid=UID, pw_dir=str(site.home))


def agent(site, logs, **kw):
    """The root pass with the user step run in-process, as the user it already is."""
    def run_step(user, argv, timeout):
        rc = step.user_step(site.settings, share="--share" in argv, getpwuid=lambda u: _pw(site),
                            home_refusal=lambda h: None, log=lambda m, **f: None)
        return Result(rc, "", "", False, True)

    args = dict(run_user_step=run_step, username_lookup=lambda u: USER if u == UID else None,
                marker_dir=str(site.markers), record_dir=str(site.records),
                record_owner=UID, log=lambda m, **f: logs.append(f.get("ACTION")),
                in_use=lambda: set())
    args.update(kw)
    return sync.Agent(site.settings, **args)


def gate_admits(site) -> bool:
    return gate.has_fresh_tgt(
        USER, GATE, time.time(), getpwnam=lambda n: _pw(site), ccache_dir=str(site.tmp),
        share_record=lambda uid: tickets.read_record(uid, str(site.records), owner=UID))


def test_a_forged_shared_copy_never_passes_the_gate(site):
    """The review's forged_share.py through the root pass: a ticket the home's writer
    chose lands in the canonical ccache, and the gate still asks for the password."""
    now = int(time.time())
    put(site.shared, tgt(authtime=now - 10, endtime=now + 10 * HOUR))
    put(site.canonical, tgt(authtime=now - 5 * 24 * HOUR, endtime=now + 4 * HOUR,
                            renew_till=now + 24 * HOUR))
    logs = []
    agent(site, logs).run_root_pass()
    assert site.canonical.read_bytes() == site.shared.read_bytes()  # the step copied it
    assert "share-sourced" in logs
    pending, digests = tickets.read_record(UID, str(site.records), owner=UID)
    assert not pending and digests == {tickets.digest(site.canonical.read_bytes())}
    assert gate_admits(site) is False


def test_a_users_own_fresh_login_passes_after_the_record(site):
    """The record names bytes, not the user: a password login's new ticket is trusted."""
    now = int(time.time())
    put(site.shared, tgt(authtime=now - 10, endtime=now + 10 * HOUR))
    put(site.canonical, tgt(authtime=now - 5 * 24 * HOUR, endtime=now + 4 * HOUR,
                            renew_till=now + 24 * HOUR))
    agent(site, []).run_root_pass()
    site.canonical.unlink()
    put(site.canonical, tgt(authtime=now - 5, endtime=now + 10 * HOUR))  # SSSD's, at login
    assert gate_admits(site) is True
    agent(site, []).run_root_pass()  # nothing new from the share: the record is pruned
    assert not (site.records / str(UID)).exists()
    assert gate_admits(site) is True


def test_the_gate_refuses_while_a_share_step_runs(site):
    """The pending line covers the time between the step's write and the record."""
    now = int(time.time())
    put(site.canonical, tgt(authtime=now - 10, endtime=now + 10 * HOUR))
    seen = []

    def run_step(user, argv, timeout):
        seen.append(gate_admits(site))
        return Result(0, "", "", False, True)

    agent(site, [], run_user_step=run_step).run_root_pass()
    assert seen == [False]
    assert gate_admits(site) is True


@pytest.mark.parametrize("plant", ["link", "foreign-mode", "garbage"])
def test_an_unreadable_record_refuses_every_ticket_of_the_user(site, plant):
    now = int(time.time())
    put(site.canonical, tgt(authtime=now - 10, endtime=now + 10 * HOUR))
    site.records.mkdir(parents=True)
    path = site.records / str(UID)
    if plant == "link":
        os.symlink(site.canonical, path)
    else:
        path.write_text("pending\n" if plant == "foreign-mode" else "not a digest\n")
        path.chmod(0o644 if plant == "foreign-mode" else 0o600)
    assert gate_admits(site) is False


def test_a_renewal_carries_the_record_to_the_renewed_ticket(site):
    now = int(time.time())
    put(site.shared, tgt(authtime=now - 10, endtime=now + HOUR))
    put(site.canonical, tgt(authtime=now - 5 * 24 * HOUR, endtime=now + HOUR // 2,
                            renew_till=now + 24 * HOUR))
    agent(site, []).run_root_pass()
    assert gate_admits(site) is False
    renewed = tgt(authtime=now - 10, endtime=now + 10 * HOUR)

    def kinit_renew(user, path, timeout):
        os.unlink(path)
        put(type(site.canonical)(path), renewed)
        return Result(0, "", "", False, True)

    site.shared.unlink()
    agent(site, [], kinit_renew=kinit_renew).run_root_pass()
    assert site.canonical.read_bytes() == renewed
    assert gate_admits(site) is False


def test_without_a_record_the_step_does_not_run(site):
    now = int(time.time())
    put(site.canonical, tgt(authtime=now - 10, endtime=now + 10 * HOUR))
    site.records.parent.mkdir()
    site.records.write_text("a file where the directory goes")
    steps, logs = [], []
    agent(site, logs, run_user_step=lambda *a: steps.append(a)).run_root_pass()
    assert steps == [] and "record-unreadable" in logs


def test_without_the_share_no_record_is_kept(site):
    now = int(time.time())
    site.settings["share"] = False
    put(site.canonical, tgt(authtime=now - 10, endtime=now + 10 * HOUR))
    agent(site, []).run_root_pass()
    assert not site.records.exists()


# Ruling 3: a squat on the name the user's login writes.

def _foreign(site, kind):
    victim = 1_500_000
    names = [f"krb5cc_{victim}"]
    owner = {f"krb5cc_{victim}": 1_500_001}
    mode = {"file": 0o100644, "fifo": 0o010644, "link": 0o120777}[kind]
    removed = []

    def lstat(path):
        name = os.path.basename(path)
        if name in owner:
            return types.SimpleNamespace(st_mode=mode, st_uid=owner[name], st_mtime=0,
                                         st_size=10)
        raise FileNotFoundError(path)

    def unlink(path):
        removed.append(path)
        owner.pop(os.path.basename(path))

    site.settings.update(min_uid=1_000_000, share=False)
    return victim, names, lstat, unlink, removed


@pytest.mark.parametrize("kind", ["file", "fifo", "link"])
def test_a_foreign_owned_name_of_the_uid_is_removed_and_logged(site, kind):
    victim, names, lstat, unlink, removed = _foreign(site, kind)
    logs = []
    agent(site, logs, listdir=lambda d: names, lstat=lstat, unlink=unlink,
          username_lookup=lambda u: "bob").run_root_pass()
    assert removed == [os.path.join(str(site.tmp), f"krb5cc_{victim}")]
    assert "removed-foreign-owner" in logs


def test_a_name_the_uid_took_over_meanwhile_stays(site):
    victim, names, lstat, unlink, removed = _foreign(site, "file")
    calls = []

    def lstat_flip(path):
        calls.append(path)
        st = lstat(path)
        return st if len(calls) == 1 else types.SimpleNamespace(**{**vars(st), "st_uid": victim})

    agent(site, [], listdir=lambda d: names, lstat=lstat_flip, unlink=unlink,
          username_lookup=lambda u: "bob").run_root_pass()
    assert removed == []


def test_a_foreign_name_that_will_not_go_is_logged(site):
    victim, names, lstat, _unlink, _removed = _foreign(site, "file")

    def unlink(path):
        raise IsADirectoryError(21, "Is a directory")

    logs = []
    agent(site, logs, listdir=lambda d: names, lstat=lstat, unlink=unlink,
          username_lookup=lambda u: "bob").run_root_pass()
    assert "foreign-owner-stays" in logs


# Ruling 10.

def test_renewals_are_capped_per_uid_and_tick_canonical_first(site):
    now = int(time.time())
    due = tgt(authtime=now - HOUR, endtime=now + HOUR // 2)
    put(site.canonical, due)
    for n in range(sync.MAX_RENEW_PER_UID + 3):
        put(site.tmp / f"krb5cc_{UID}_Delegated{n}", due)
    renewed, logs = [], []

    def kinit_renew(user, path, timeout):
        renewed.append(os.path.basename(path))
        return Result(0, "", "", False, True)

    site.settings["share"] = False
    agent(site, logs, kinit_renew=kinit_renew, run_user_step=lambda *a: Result(
        0, "", "", False, True)).run_root_pass()
    assert len(renewed) == sync.MAX_RENEW_PER_UID
    assert renewed[0] == site.canonical.name
    assert "renew-capped" in logs


# The review of decision 58's fixes: findings 1 and 2.

class Killed(Exception):
    pass


def test_a_pass_killed_after_the_step_leaves_the_share_copy_recorded(site):
    """interrupted.py: the step copies the share ticket, the pass dies before it records
    the digest; the pending line stands, and the next pass records the canonical as the
    share's instead of clearing it."""
    now = int(time.time())
    put(site.shared, tgt(authtime=now - 10, endtime=now + 10 * HOUR))
    put(site.canonical, tgt(authtime=now - 5 * 24 * HOUR, endtime=now + 4 * HOUR,
                            renew_till=now + 24 * HOUR))
    real = agent(site, []).run_user_step

    def dying(user, argv, timeout):
        real(user, argv, timeout)
        raise Killed

    with pytest.raises(Killed):
        agent(site, [], run_user_step=dying).run_root_pass()
    assert tickets.read_record(UID, str(site.records), owner=UID)[0] is True
    assert gate_admits(site) is False
    logs = []
    agent(site, logs).run_root_pass()
    pending, digests = tickets.read_record(UID, str(site.records), owner=UID)
    assert not pending and digests == {tickets.digest(site.canonical.read_bytes())}
    assert "share-sourced" in logs
    assert gate_admits(site) is False


def test_an_unresolved_name_never_prunes_the_record(site):
    """prune.py: a tick where the uid's name does not resolve keeps its record."""
    now = int(time.time())
    put(site.shared, tgt(authtime=now - 10, endtime=now + 10 * HOUR))
    put(site.canonical, tgt(authtime=now - 5 * 24 * HOUR, endtime=now + 4 * HOUR,
                            renew_till=now + 24 * HOUR))
    agent(site, []).run_root_pass()
    recorded = tickets.read_record(UID, str(site.records), owner=UID)
    agent(site, [], username_lookup=lambda u: None).run_root_pass()
    assert tickets.read_record(UID, str(site.records), owner=UID) == recorded
    agent(site, []).run_root_pass()
    assert gate_admits(site) is False


def test_a_record_goes_only_with_its_canonical_ccache(site):
    now = int(time.time())
    put(site.shared, tgt(authtime=now - 10, endtime=now + 10 * HOUR))
    put(site.canonical, tgt(authtime=now - 5 * 24 * HOUR, endtime=now + 4 * HOUR,
                            renew_till=now + 24 * HOUR))
    agent(site, []).run_root_pass()
    site.canonical.unlink()
    agent(site, []).run_root_pass()
    assert not (site.records / str(UID)).exists()


def test_an_unreadable_record_is_kept_logged_and_runs_no_step(site):
    now = int(time.time())
    put(site.canonical, tgt(authtime=now - 10, endtime=now + 10 * HOUR))
    site.records.mkdir(parents=True)
    path = site.records / str(UID)
    path.write_text("not a digest\n")
    path.chmod(0o600)
    steps, logs = [], []
    agent(site, logs, run_user_step=lambda *a: steps.append(a)).run_root_pass()
    assert steps == [] and "record-unreadable" in logs
    assert path.read_text() == "not a digest\n"
    assert gate_admits(site) is False


def test_a_record_that_cannot_be_written_runs_no_step(site):
    now = int(time.time())
    put(site.canonical, tgt(authtime=now - 10, endtime=now + 10 * HOUR))
    site.records.mkdir(parents=True)
    site.records.chmod(0o500)
    steps, logs = [], []
    try:
        agent(site, logs, run_user_step=lambda *a: steps.append(a)).run_root_pass()
    finally:
        site.records.chmod(0o700)
    assert steps == [] and "record-failed" in logs
