"""What reaches a user, and what cannot be turned off.

The gate is one line in service.notify(), so the tests that matter are the
ones that pin its two sides: a state the allowlist drops really is not sent,
and a failure really is sent to somebody who asked for nothing. The rest cover
the pieces that only show up over time - a heartbeat that stays quiet with an
empty queue, a warning that must not repeat after a restart - and the bot's
new routing, which now sees every message in the notification channel and must
answer only the one topic.
"""

from __future__ import annotations

import time

import pytest
from booking_fakes import FakeHost, FakeVerda, FakeZulip, inline_threads

from fundament_booking import accounts, clonepool
from fundament_booking import bot as bot_mod
from fundament_booking import service as service_mod
from fundament_booking.model import BookingConfig, JobState, NotifyPrefs, UserRecord
from fundament_booking.service import BookingService
from fundament_booking.store import load_prefs, save_prefs

REQUEST = '''
max_wait = "8h"
name = "run"

[[hardware]]
type = "1V100.6V"
'''

UID = 10001
# Not the defaults: every test here runs against configured names.
COMMAND_TOPIC = "commands-example"
GENERAL_TOPIC = "notices-example"
ZULIP_ID = 7


@pytest.fixture(autouse=True)
def _fast_clone_polls(monkeypatch):
    monkeypatch.setattr(clonepool, "CLONE_POLL_SECONDS", 0)


@pytest.fixture
def lab(tmp_path):
    """A service with a recording Zulip attached, and the pieces to poke it."""
    accounts.USERS.clear()
    accounts.USERS["alice"] = UserRecord(uid=UID, gid=9000, gecos="Alice Example",
                                          pubkeys=["ssh-ed25519 AAAA alice"])
    verda = FakeVerda()
    verda.add_volume("cuda13", region="FIN-01", is_os_volume=True)
    verda.add_volume("cuda13", region="FIN-02", is_os_volume=True)
    config = BookingConfig(
        state_file=str(tmp_path / "state.yaml"),
        poll_interval=60, warm_cache=False, max_concurrent_instances=20,
        node_group="nodes", node_group_gid=9000,
        zulip_command_topic=COMMAND_TOPIC, zulip_general_topic=GENERAL_TOPIC,
        template=[{"prefix": "1V100", "region": "FIN-01", "name": "cuda13"},
                  {"prefix": "1V100", "region": "FIN-02", "name": "cuda13"}],
    )
    zulip = FakeZulip(ids={"alice": ZULIP_ID})
    svc = BookingService(config, verda, zulip)
    svc.sh = FakeHost()
    svc.tick()
    zulip.sent.clear()
    return svc, verda, zulip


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


# --- the settings themselves ----------------------------------------------
def test_preferences_survive_the_round_trip(tmp_path):
    path = str(tmp_path / "state.yaml")
    prefs = {"alice": NotifyPrefs(states=["ready", "paused"],
                                   heartbeat_minutes=60, digest_minutes=0,
                                   expiry_percent=50, stall_minutes=5)}
    save_prefs(path, prefs)
    back = load_prefs(path)["alice"]
    assert back.heartbeat_minutes == 60 and back.digest_minutes == 0
    assert back.expiry_percent == 50 and back.stall_minutes == 5
    # stranded is merged back in whatever the caller asked for.
    assert back.states == ["ready", "paused", "stranded"]


def test_an_unknown_state_is_refused_by_name():
    with pytest.raises(ValueError, match="nonsense"):
        NotifyPrefs(states=["ready", "nonsense"])


def test_a_user_who_set_nothing_gets_the_service_defaults(lab):
    svc, _, _ = lab
    svc.config.notify_digest_minutes = 720
    assert svc.prefs_for("nobody").digest_minutes == 720


# --- the gate -------------------------------------------------------------
def test_a_state_left_off_the_allowlist_is_not_sent(lab):
    svc, _, zulip = lab
    svc.save_prefs_for("alice", NotifyPrefs(states=["failed"]))
    job_id = submit(svc)
    run(svc)
    assert job_of(svc, job_id).state == JobState.READY
    assert "ready" not in zulip.headlines(), zulip.sent


def test_a_state_on_the_allowlist_is_sent(lab):
    svc, _, zulip = lab
    svc.save_prefs_for("alice", NotifyPrefs(states=["ready"]))
    submit(svc)
    run(svc)
    assert "ready" in zulip.headlines(), zulip.sent


def test_a_failure_reaches_a_user_who_asked_for_nothing(lab):
    svc, verda, zulip = lab
    # Everything selectable turned off. A strand still has to arrive: its
    # instance is running and billing.
    svc.save_prefs_for("alice", NotifyPrefs(states=[]))
    svc.sh.fail_on("fundament-booking-startup", "the script exited 3")
    job_id = submit(svc, toml=REQUEST + '\n[startup]\nscript = "true"\n')
    run(svc)
    assert job_of(svc, job_id).state == JobState.STRANDED
    assert "stranded" in zulip.headlines(), zulip.sent


def test_a_failed_action_is_never_gated(lab):
    svc, verda, zulip = lab
    svc.save_prefs_for("alice", NotifyPrefs(states=[]))
    job_id = submit(svc)
    run(svc)
    job = job_of(svc, job_id)
    job.state = JobState.READY
    assert svc.handle(UID, {"op": "pause", "job_id": job_id})["ok"]
    # The instance is gone from under the pause, so the API call fails.
    verda._instances.clear()
    zulip.sent.clear()
    svc.run_actions()
    assert "pause failed" in zulip.headlines(), zulip.sent


def test_paused_and_resumed_are_off_by_default(lab):
    svc, _, zulip = lab
    assert not svc.prefs_for("alice").wants("paused")
    svc.save_prefs_for("alice", NotifyPrefs(states=["paused"]))
    assert svc.prefs_for("alice").wants("paused")
    assert not svc.prefs_for("alice").wants("resumed")


# --- the periodic notices --------------------------------------------------
def _due(svc, kind, user="alice", seconds_ago=99999):
    svc.state.periodic_at[f"{kind}:{user}"] = time.time() - seconds_ago


def test_the_heartbeat_stays_quiet_with_nothing_queued(lab):
    svc, _, zulip = lab
    svc.save_prefs_for("alice", NotifyPrefs(heartbeat_minutes=1,
                                             digest_minutes=0))
    submit(svc)
    run(svc)                      # the booking reaches ready; nothing queued
    zulip.sent.clear()
    _due(svc, "heartbeat")
    svc.tick()
    assert zulip.in_topic(GENERAL_TOPIC) == [], zulip.sent


def test_the_heartbeat_names_what_is_still_waiting(lab):
    svc, verda, zulip = lab
    verda.free_nothing()
    svc.save_prefs_for("alice", NotifyPrefs(heartbeat_minutes=1,
                                             digest_minutes=0))
    job_id = submit(svc)
    svc.tick()
    _due(svc, "heartbeat")
    zulip.sent.clear()
    svc.tick()
    general = zulip.in_topic(GENERAL_TOPIC)
    assert len(general) == 1 and job_id in general[0], zulip.sent
    assert "still queued" in general[0]


def test_the_digest_lists_open_bookings_and_says_paused_bills(lab):
    svc, _, zulip = lab
    svc.save_prefs_for("alice", NotifyPrefs(digest_minutes=1,
                                             heartbeat_minutes=0))
    job_id = submit(svc)
    run(svc)
    job_of(svc, job_id).state = JobState.PAUSED
    _due(svc, "digest")
    zulip.sent.clear()
    svc.tick()
    general = zulip.in_topic(GENERAL_TOPIC)
    assert len(general) == 1, zulip.sent
    assert job_id in general[0] and "still billing" in general[0]


def test_nothing_open_means_no_digest(lab):
    svc, _, zulip = lab
    svc.save_prefs_for("alice", NotifyPrefs(digest_minutes=1,
                                             heartbeat_minutes=0))
    _due(svc, "digest")
    svc.tick()
    assert zulip.in_topic(GENERAL_TOPIC) == [], zulip.sent


def test_an_interval_turned_off_sends_nothing(lab):
    svc, _, zulip = lab
    svc.save_prefs_for("alice", NotifyPrefs(digest_minutes=0,
                                             heartbeat_minutes=0))
    submit(svc)
    run(svc)
    _due(svc, "digest")
    _due(svc, "heartbeat")
    zulip.sent.clear()
    svc.tick()
    assert zulip.in_topic(GENERAL_TOPIC) == [], zulip.sent


# --- the one-shot warnings -------------------------------------------------
def _age_into_the_warning(svc, job_id):
    job = job_of(svc, job_id)
    now = time.time()
    job.submitted_at = now - 100
    job.deadline = now + 10       # 90% of the wait is gone
    svc.save()
    return job


def test_a_queued_booking_is_warned_once_before_it_expires(lab):
    svc, verda, zulip = lab
    verda.free_nothing()
    job_id = submit(svc)
    svc.tick()
    _age_into_the_warning(svc, job_id)
    zulip.sent.clear()

    svc.tick()
    warnings = [c for c in zulip.headlines() if c == "expiring soon"]
    assert len(warnings) == 1, zulip.sent
    # The hint has to name a command that exists; there is none that extends a
    # booking, so it must say to cancel and resubmit.
    text = zulip.in_topic(f"{job_id} run")[0]
    assert f"fundament-booking job rm {job_id}" in text
    assert "cannot be extended" in text

    zulip.sent.clear()
    svc.tick()
    assert zulip.sent == [], "the warning repeated on the next poll"


def test_the_warning_marker_survives_a_restart(lab):
    svc, verda, zulip = lab
    verda.free_nothing()
    job_id = submit(svc)
    svc.tick()
    _age_into_the_warning(svc, job_id)
    svc.tick()
    assert "expiring soon" in zulip.headlines()

    again = BookingService(svc.config, verda, zulip)
    again.sh = svc.sh
    assert job_of(again, job_id).expiry_warned
    zulip.sent.clear()
    again.tick()
    assert "expiring soon" not in zulip.headlines(), zulip.sent


def test_a_job_stuck_in_preparing_is_warned_once(lab):
    svc, _, zulip = lab
    job_id = submit(svc, toml=REQUEST + '\n[startup]\nscript = "true"\n')
    job = job_of(svc, job_id)
    job.state = JobState.PREPARING
    job.preparing_at = time.time() - 3600
    svc.save()
    zulip.sent.clear()

    svc.tick()
    assert zulip.headlines().count("still preparing") == 1, zulip.sent
    zulip.sent.clear()
    svc.tick()
    assert "still preparing" not in zulip.headlines()


def test_the_stall_warning_can_be_turned_off(lab):
    svc, _, zulip = lab
    svc.save_prefs_for("alice", NotifyPrefs(stall_minutes=0))
    job_id = submit(svc, toml=REQUEST + '\n[startup]\nscript = "true"\n')
    job = job_of(svc, job_id)
    job.state = JobState.PREPARING
    job.preparing_at = time.time() - 3600
    svc.save()
    zulip.sent.clear()
    svc.tick()
    assert "still preparing" not in zulip.headlines(), zulip.sent


# --- the settings through both frontends -----------------------------------
def test_the_cli_op_reads_and_writes_the_settings(lab):
    svc, _, _ = lab
    reply = svc.handle(UID, {"op": "notify_set", "digest": "24h",
                             "states": "ready,paused"})
    assert reply["ok"], reply
    assert svc.prefs["alice"].digest_minutes == 1440
    assert svc.prefs["alice"].states == ["ready", "paused", "stranded"]
    shown = svc.handle(UID, {"op": "notify_prefs"})
    assert shown["prefs"]["digest_minutes"] == 1440
    assert "paused" in shown["selectable"] and shown["forced"] == ["stranded"]

    assert svc.handle(UID, {"op": "notify_set", "reset": True})["ok"]
    assert "alice" not in svc.prefs


def test_a_bad_setting_is_refused_with_a_readable_reason(lab):
    svc, _, _ = lab
    bad = svc.handle(UID, {"op": "notify_set", "states": "nonsense"})
    assert not bad["ok"] and "nonsense" in bad["error"]
    bad = svc.handle(UID, {"op": "notify_set", "digest": "soon"})
    assert not bad["ok"] and "duration" in bad["error"]
    bad = svc.handle(UID, {"op": "notify_set"})
    assert not bad["ok"] and "nothing to change" in bad["error"]


def test_a_user_may_not_touch_another_users_settings(lab):
    svc, _, _ = lab
    denied = svc.handle(UID, {"op": "notify_prefs", "user": "someone"})
    assert not denied["ok"] and "only root" in denied["error"]


# --- the bot's routing -----------------------------------------------------
class _Bot(bot_mod.ZulipBot):
    """The bot with its transport replaced: replies are recorded, not posted."""

    def __init__(self, service, notifier):
        super().__init__(service, notifier)
        self._me = 1
        self.replies: list[tuple[str, str, str]] = []

    def _post(self, path, **data):
        self.replies.append((data.get("to"), data.get("topic"),
                             data.get("content")))
        return {"result": "success"}


def message(topic, content="job ls", channel="bookings/alice",
            sender=ZULIP_ID):
    return {"type": "stream", "display_recipient": channel, "subject": topic,
            "sender_id": sender, "content": content}


@pytest.fixture
def chat(lab):
    svc, _, zulip = lab
    return _Bot(svc, zulip)


def test_the_command_topic_is_answered(chat):
    chat.handle_message(message(COMMAND_TOPIC))
    assert len(chat.replies) == 1
    assert chat.replies[0][0] == "bookings/alice"
    assert chat.replies[0][1] == COMMAND_TOPIC


@pytest.mark.parametrize("topic", [GENERAL_TOPIC, "00001 run", "",
                                   "fundament-booking "])
def test_every_other_topic_is_passed_over(chat, topic):
    chat.handle_message(message(topic))
    assert chat.replies == [], topic


def test_another_channel_is_never_answered(chat):
    chat.handle_message(message(COMMAND_TOPIC, channel="bookings/someone-else"))
    chat.handle_message(message(COMMAND_TOPIC, channel="general"))
    # The legacy command channel: dead, and the bot must not adopt it.
    chat.handle_message(message(COMMAND_TOPIC,
                                channel="bookings/alice/fundament-booking"))
    assert chat.replies == []


def test_a_foreign_sender_in_the_command_topic_is_ignored(chat):
    chat.handle_message(message(COMMAND_TOPIC, sender=ZULIP_ID + 1))
    assert chat.replies == []


def test_the_bot_never_answers_itself(chat):
    chat.handle_message(message(COMMAND_TOPIC, sender=chat._me))
    assert chat.replies == []


def test_the_settings_are_reachable_from_chat(chat):
    """The bot runs the CLI, so a new subcommand should need nothing here -
    this is the check that it really does."""
    reply = chat.command(UID, "notify set --digest 12h")
    assert ":cross_mark:" not in reply, reply
    assert chat.service.prefs["alice"].digest_minutes == 720
    assert "12h" in chat.command(UID, "notify")
