"""On a directory site the account table follows the group, and a directory that
did not answer changes nothing.

SSSD is FakeSssd (what it models is in its docstring), the node and the provider
are the lifecycle tests' own. Threads run inline but for the one test about not
waiting.
"""

from __future__ import annotations

import pathlib
import subprocess
import threading

import pytest
import yaml
from booking_fakes import FakeHost, FakeSssd, FakeVerda, inline_threads

from fundament_booking import accounts, clonepool
from fundament_booking import service as service_mod
from fundament_booking.model import BookingConfig, JobState
from fundament_booking.service import BookingService

GROUP = "bookers"
ALICE, BOB = 10001, 10002
REQUEST = '''
max_wait = "8h"
name = "run"

[[hardware]]
type = "1V100.6V"

[startup]
script = "true"
'''
THREAD = threading.Thread


@pytest.fixture
def site(tmp_path, monkeypatch):
    """The service on a directory's client, alice and bob in the group and in the table."""
    monkeypatch.setattr(clonepool, "CLONE_POLL_SECONDS", 0)
    accounts.USERS.clear()
    sssd = FakeSssd(GROUP)
    sssd.add("alice", ALICE, "ssh-ed25519 AAAA alice")
    sssd.add("bob", BOB, "ssh-ed25519 AAAA bob")
    monkeypatch.setattr(subprocess, "run", sssd.run)
    verda = FakeVerda()
    # One per booking: a source serves one clone at a time.
    for region in ("FIN-01", "FIN-02"):
        verda.add_volume("cuda13", region=region, is_os_volume=True)
    config = BookingConfig(
        state_file=str(tmp_path / "state.yaml"), warm_cache=False,
        node_group="nodes", node_group_gid=9000, users_group=GROUP,
        # Missing is what the role renders on a directory site: no account.
        users_file=str(tmp_path / "users.toml"),
        template=[{"prefix": "1V100", "region": "FIN-01", "name": "cuda13"},
                  {"prefix": "1V100", "region": "FIN-02", "name": "cuda13"}])
    svc = BookingService(config, verda)
    svc.sh = FakeHost()
    with inline_threads(service_mod):
        svc.reload_users()
        assert set(accounts.USERS) == {"alice", "bob"}
        svc.tick()
        yield svc, sssd
    accounts.USERS.clear()


def book(svc, name):
    reply = svc.handle(ALICE, {"op": "put", "toml": REQUEST, "name": name})
    assert reply["ok"], reply
    for _ in range(6):
        svc.tick()
    job = svc.job(reply["job_id"])
    assert job.state == JobState.READY, job.message
    return job


def update(svc, job):
    assert svc.handle(ALICE, {"op": "update", "job_id": job.job_id})["ok"]


def pushed(svc):
    """The accounts in each login database a node was given, in order."""
    return [{n for n in ("alice", "bob") if f"keys.new/{n}" in script}
            for _ip, _argv, script in svc.sh.commands
            if "/var/lib/extrausers" in script]


def test_a_removed_member_is_not_on_the_next_booked_node(site):
    svc, sssd = site
    book(svc, "one")
    sssd.members.remove("bob")
    book(svc, "two")
    assert pushed(svc) == [{"alice", "bob"}, {"alice"}]


def test_a_queued_booking_whose_owner_is_gone_is_dropped_and_never_created(site):
    svc, sssd = site
    reply = svc.handle(ALICE, {"op": "put", "toml": REQUEST, "name": "one"})
    assert reply["ok"], reply
    sssd.members.remove("alice")
    for _ in range(6):
        svc.tick()
    assert svc.job(reply["job_id"]).state == JobState.CANCELLED
    assert svc.client.instances() == []


def test_a_push_reads_the_group_without_waiting_for_a_poll(site):
    svc, sssd = site
    job = book(svc, "one")
    sssd.members.remove("bob")
    update(svc, job)
    assert pushed(svc) == [{"alice", "bob"}, {"alice"}]


def test_a_disabled_member_is_not_on_the_next_booked_node(site):
    """Disabled and still in the group: the state between two steps of an
    offboarding, and after a half-failed one."""
    svc, sssd = site
    book(svc, "one")
    sssd.disabled.add("bob")
    book(svc, "two")
    assert pushed(svc) == [{"alice", "bob"}, {"alice"}]


def test_a_disabled_member_leaves_while_nobodys_keys_can_be_read(site):
    """A silent responder keeps the records of those who stay, not his."""
    svc, sssd = site
    alice = accounts.USERS["alice"]
    sssd.disabled.add("bob")
    sssd.state = "keys-down"
    svc.tick()
    assert {"alice": alice} == accounts.USERS


def test_a_member_who_cannot_be_read_leaves_while_sssd_answers(site):
    svc, sssd = site
    del sssd.users["bob"]  # deleted; the group's cached line still names him
    svc.tick()
    assert set(accounts.USERS) == {"alice"}


def test_a_reading_sssd_stops_in_the_middle_of_removes_nobody(site, monkeypatch):
    svc, sssd = site
    before = dict(accounts.USERS)

    def stopping(argv, timeout=None, **_ignored):
        if argv[-1] == "bob":
            sssd.state = "stopped"
        return sssd.run(argv, timeout)

    monkeypatch.setattr(subprocess, "run", stopping)
    svc.tick()
    assert sssd.state == "stopped" and before == accounts.USERS


@pytest.mark.parametrize("state", ["stopped", "hung", "memory-cache", "keys-down"])
def test_a_directory_that_does_not_answer_leaves_the_table(site, state):
    svc, sssd = site
    before = dict(accounts.USERS)
    sssd.state = state
    svc.reload_users()
    assert before == accounts.USERS
    book(svc, "one")
    assert pushed(svc) == [{"alice", "bob"}]


def test_a_member_removed_while_no_details_are_answered_still_leaves(site):
    """The group's line is the answer about who is in it; the lookups that fail
    after it keep the records of those who stay, not of those who left."""
    svc, sssd = site
    alice = accounts.USERS["alice"]
    sssd.members.remove("bob")
    sssd.state = "memory-cache"
    svc.tick()
    assert {"alice": alice} == accounts.USERS


def test_the_last_member_removed_leaves_an_empty_table(site):
    svc, sssd = site
    job = book(svc, "one")
    sssd.members.clear()
    svc.tick()
    assert accounts.USERS == {}
    # Nobody is an answer, so it reaches a running node like any other.
    update(svc, job)
    assert pushed(svc) == [{"alice", "bob"}, set()]


@pytest.mark.parametrize("state", ["stopped", "memory-cache"])
def test_a_start_without_an_answer_strips_no_node_and_takes_the_first_answer(site, state):
    svc, sssd = site
    job = book(svc, "one")
    accounts.USERS.clear()
    sssd.state = state
    again = BookingService(svc.config, svc.client)
    again.sh = svc.sh
    again.first_users()
    update(again, again.job(job.job_id))
    assert pushed(again) == [{"alice", "bob"}]
    sssd.state = "up"
    again.tick()
    assert set(accounts.USERS) == {"alice", "bob"}


def test_a_slow_directory_holds_a_push_for_a_bounded_time(site, monkeypatch):
    """The caller goes on with the table in place, without who left the group; the
    one reading under way ends on its own and lands then."""
    svc, sssd = site
    sssd.members.remove("bob")
    sssd.users["alice"] = (ALICE, "ssh-ed25519 BBBB alice")
    answer = threading.Event()

    def slow(argv, timeout=None, **_ignored):
        if "group" not in argv:
            answer.wait(timeout)
        return sssd.run(argv, timeout)

    with monkeypatch.context() as real:
        real.setattr(threading, "Thread", THREAD)
        real.setattr(subprocess, "run", slow)
        svc.follow_directory(wait=0.5)
        reading = svc._reading
        assert reading.is_alive() and set(accounts.USERS) == {"alice"}
        svc.follow_directory(wait=0)
        assert svc._reading is reading
        answer.set()
        reading.join(5)
    assert accounts.USERS["alice"].pubkeys == ["ssh-ed25519 BBBB alice"]


def test_the_infopipe_admits_the_account_the_service_runs_as():
    """InfoPipe refuses every other caller, and then no member can be read."""
    root = pathlib.Path(__file__).resolve().parents[2]
    types = yaml.safe_load((root / "python/model/src/fundament_model/catalogue"
                            / "service-types.yml").read_text())
    defaults = yaml.safe_load((root / "collections/ansible_collections/fundament/cloud"
                               / "roles/booking/defaults/main.yml").read_text())
    assert types["cloud-booking"]["infopipe_readers"] == [defaults["booking_user"]]
