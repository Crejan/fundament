"""A booking from submission to reaping, against a simulated Verda and node.

These are the service's behaviour tests: nothing is stubbed at the seam being
tested, so a booking really is queued, clone-waited, created, prepared over
"SSH", served, closed and reaped. They cover the paths that have actually gone
wrong in production - a clone booted before it finished copying, two bookings
racing one template, a node that answers SSH with a failure - which is why the
fakes enforce those rules rather than returning canned success.

Threads run inline (see fakes.inline_threads), so there is nothing to sleep on
and nothing to flake.
"""

from __future__ import annotations

import pytest
from booking_fakes import FakeHost, FakeVerda, inline_threads

from fundament_booking import accounts, clonepool
from fundament_booking import service as service_mod
from fundament_booking.model import BookingConfig, JobState, UserRecord
from fundament_booking.service import BookingService
from fundament_booking.wire import VerdaInstance

BARE_REQUEST = '''
max_wait = "8h"
name = "run"

[[hardware]]
type = "1V100.6V"
'''

REQUEST = BARE_REQUEST + '''
[startup]
script = """
#!/bin/bash
echo hello
"""
'''

UID = 10001


@pytest.fixture(autouse=True)
def _fast_clone_polls(monkeypatch):
    """The clone wait is a real wait in production and pointless here."""
    monkeypatch.setattr(clonepool, "CLONE_POLL_SECONDS", 0)


@pytest.fixture
def booking(tmp_path):
    accounts.USERS.clear()
    accounts.USERS["alice"] = UserRecord(uid=UID, gid=9000, gecos="Alice Example",
                                          pubkeys=["ssh-ed25519 AAAA alice"])
    verda = FakeVerda()
    # A golden template is an OS volume; the service refuses to boot from a
    # copy of anything else, and the fake honours that.
    verda.add_volume("cuda13", region="FIN-01", is_os_volume=True)
    verda.add_volume("cuda13", region="FIN-02", is_os_volume=True)
    host = FakeHost()
    config = BookingConfig(
        state_file=str(tmp_path / "state.yaml"),
        poll_interval=60, warm_cache=False, max_concurrent_instances=20,
        node_group="nodes", node_group_gid=9000,
        template=[{"prefix": "1V100", "region": "FIN-01", "name": "cuda13"},
                  {"prefix": "1V100", "region": "FIN-02", "name": "cuda13"}],
    )
    svc = BookingService(config, verda)
    svc.sh = host
    # A request is refused until the first poll has filled the catalog, which
    # is the service's own rule, not a test convenience.
    svc.tick()
    return svc, verda, host


def submit(svc, name="run", toml=REQUEST):
    reply = svc.handle(UID, {"op": "put", "toml": toml, "name": name})
    assert reply["ok"], reply
    return reply["job_id"]


def run(svc, ticks=6):
    with inline_threads(service_mod):
        for _ in range(ticks):
            svc.tick()


def job_of(svc, job_id):
    return next(j for j in svc.state.jobs if j.job_id == job_id)


# --- the happy path --------------------------------------------------------
def test_a_booking_reaches_ready(booking):
    svc, verda, host = booking
    job_id = submit(svc)
    assert job_of(svc, job_id).state == JobState.QUEUED

    run(svc)
    job = job_of(svc, job_id)
    assert job.state == JobState.READY, job.message
    assert job.instance and job.instance.ip

    # The clone was made from a template and booted only once it had landed.
    cloned = [c for c in verda.calls if c[0] == "clone_volume"]
    created = [c for c in verda.calls if c[0] == "create_instance"]
    assert len(cloned) == 1 and len(created) == 1
    assert verda.calls.index(cloned[0]) < verda.calls.index(created[0])

    # The node was given an identity and the booking's own data, over SSH.
    assert any("extrausers" in path for path in host.files), host.files
    assert "/var/lib/fundament-booking/job.env" in host.files
    assert host.commands and host.commands[0][1] == ["true"]  # reachability


def test_booked_node_has_its_accounts_before_ready(booking):
    """Neither a startup script nor the tunnel is what a node needs accounts for."""
    svc, _, host = booking
    assert not svc.vpn.on
    job_id = submit(svc, toml=BARE_REQUEST)

    run(svc)
    job = job_of(svc, job_id)
    assert job.state == JobState.READY, job.message
    assert "extrausers/passwd" in host.files, host.files


def test_the_login_line_names_the_booking(booking):
    svc, _, _ = booking
    job_id = submit(svc)
    run(svc)
    view = svc.handle(UID, {"op": "jobs"})["jobs"][0]
    assert view["job_id"] == job_id
    assert "alice@" in view["login"] and "HostKeyAlias" in view["login"]


# --- the rules the fakes enforce -------------------------------------------
def test_one_clone_per_source_makes_the_second_booking_wait(booking):
    svc, verda, _ = booking
    # Only FIN-01 has capacity and one template volume there, so both bookings
    # want the same source, and the second may start once the first clone landed
    # and was booted.
    verda._free = {("1V100.6V", "FIN-01")}
    verda.delete_volume(next(v.id for v in verda.volumes()
                             if v.region == "FIN-02"), permanent=True)
    first, second = submit(svc, "one"), submit(svc, "two")

    with inline_threads(service_mod):
        svc.tick()

    states = {j.job_id: j for j in svc.state.jobs}
    assert states[first].state != JobState.QUEUED
    waiting = states[second]
    assert waiting.state == JobState.QUEUED
    assert "waiting" in waiting.message, waiting.message

    run(svc)
    assert job_of(svc, second).state == JobState.READY, job_of(svc, second).message


def test_no_free_hardware_says_so(booking):
    svc, verda, _ = booking
    verda.free_nothing()
    job_id = submit(svc)
    run(svc, ticks=2)
    job = job_of(svc, job_id)
    assert job.state == JobState.QUEUED
    assert job.message == "waiting for free hardware: 1V100.6V", job.message


# --- what goes wrong -------------------------------------------------------
def test_a_failing_startup_strands_the_booking_and_keeps_the_instance(booking):
    svc, verda, host = booking
    host.fail_on("fundament-booking-startup", "the script exited 3")
    job_id = submit(svc)
    run(svc)

    job = job_of(svc, job_id)
    assert job.state == JobState.STRANDED, job.message
    # Stranded means it BILLS: the instance must still be there, and the
    # message must say what to do about it.
    assert verda.instances(), "a stranded booking lost its instance"
    assert f"job rm {job_id}" in job.message


def test_an_unreachable_node_strands_rather_than_hanging(booking):
    svc, verda, host = booking
    host.reachable = False
    svc.config.ssh_wait_seconds = 0
    job_id = submit(svc)
    run(svc)
    assert job_of(svc, job_id).state == JobState.STRANDED


# --- closing and reaping ---------------------------------------------------
def test_rm_deletes_the_instance_and_its_os_volume(booking):
    svc, verda, _ = booking
    job_id = submit(svc)
    run(svc)
    instance_id = job_of(svc, job_id).instance.instance_id

    assert svc.handle(UID, {"op": "rm", "job_id": job_id})["ok"]
    run(svc)

    assert not [i for i in verda.instances() if i.id == instance_id]
    assert job_of(svc, job_id).state == JobState.REMOVED
    # The OS volume dies with it; the templates it was cloned from do not.
    assert sorted(v.name for v in verda.volumes()) == ["cuda13", "cuda13"]


def test_a_foreign_instance_is_never_reaped(booking):
    svc, verda, _ = booking
    # A hostname that looks exactly like ours, and a description that is not.
    verda._instances["inst-hand"] = VerdaInstance(
        id="inst-hand", name="alice-run", region="FIN-01", status="running",
        description="made by hand in the console")

    run(svc, ticks=8)
    assert "inst-hand" in verda._instances, \
        "an instance carrying no description of ours was deleted"


def test_an_adopted_instance_is_never_called_ready(booking, tmp_path):
    """A lost state leaves a live node nobody knows was prepared."""
    svc, verda, host = booking
    job_id = submit(svc)
    run(svc)

    lost = BookingService(
        svc.config.model_copy(update={"state_file": str(tmp_path / "lost.yaml")}),
        verda)
    lost.sh = host
    lost.tick()
    run(lost)

    adopted = job_of(lost, job_id)
    assert adopted.state == JobState.STRANDED, adopted.state
    assert adopted.instance.instance_id == job_of(svc, job_id).instance.instance_id
    assert adopted.instance.instance_id in verda._instances


# --- persistence -----------------------------------------------------------
def test_a_restart_finds_its_bookings(booking, tmp_path):
    svc, verda, host = booking
    job_id = submit(svc)
    run(svc)

    again = BookingService(svc.config, verda)
    again.sh = host
    revived = job_of(again, job_id)
    assert revived.state == JobState.READY
    assert revived.instance.instance_id == job_of(svc, job_id).instance.instance_id
    # The job body lives in its own file, not in the index.
    assert "1V100.6V" not in (tmp_path / "state.yaml").read_text()
