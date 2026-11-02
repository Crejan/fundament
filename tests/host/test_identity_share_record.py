"""The login gate never trusts a ticket that came from the shared
copy, the root pass removes a krb5cc_<uid> another owner holds and
renews at most MAX_RENEW_PER_UID paths per uid and tick.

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
    """A ticket the home's writer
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


# a squat on the name the user's login writes.






