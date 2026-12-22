"""The chat server's bots: its converge writes their slots, so a run asks for one only where
it converges a reader without the writer, and the writer's roles come first."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from fundament_cli.converge import targets
from fundament_cli.converge.ansible_cfg import child_env, write_config
from fundament_cli.converge.release import collection_root
from fundament_model import ModelError, awaited_slots, converge_waves, host_slots, run_slots
from fundament_model.profile_table import role_list
from fundament_model.secret_slots import derive

ALERT, NOTIFIER = "site/alerting/ops/bot", "site/estate/lab/notifier"
BOTS = {ALERT, NOTIFIER}


def chat_service(copy, name: str, host: str, volume: str | None = None,
                 segment: str | None = "office") -> None:
    """A chat server on `host`, with the volume it keeps the data on where it has none."""
    services = copy.data("services.yml")
    services[name] = {"type": "zulip", "provided_by": {"host": host},
                      "publish": [{"names": [name], "via": "self", "endpoint": "https",
                                   "auth": "none"}]}
    if segment:
        services[name]["segments"] = [segment]
    copy.write("services.yml", services)
    if volume:
        storage = copy.data("storage.yml")
        storage["volumes"][volume] = {"host": host, "mount": f"/srv/{volume}", "size": 50,
                                      "device": "/dev/disk/by-id/ata-EXAMPLE-0009"}
        copy.write("storage.yml", storage)
    stated = copy.data(f"hosts/{host}.yml")
    stated.setdefault("params", {}).update({
        "fundament.edge.zulip.zulip_admin_email": "admin@example.org",
        "fundament.edge.zulip.zulip_enable_push_and_agree_to_terms": False,
        "fundament.edge.zulip.zulip_organization_name": "Example",
        "fundament.edge.zulip.zulip_organization_owner": {
            "email": "admin@example.org", "full_name": "Example Admin"}})
    copy.write(f"hosts/{host}.yml", stated)
    people = copy.data("people.yml")
    for profile in people["profiles"].values():
        profile["deliveries"]["chat"] = False
    copy.write("people.yml", people)


def alerting(copy, host: str) -> None:
    services = copy.data("services.yml")
    services["alerts"] = {"type": "alerting", "provided_by": {"host": host},
                          "segments": ["office"]}
    copy.write("services.yml", services)


@pytest.fixture
def chatting(copy):
    """The chat server and the alerting on `jump`; the booking host `spoke1` notifies in it."""
    chat_service(copy, "chat", "jump", volume="chatdata")
    alerting(copy, "jump")
    return copy


def gates(site) -> dict[str, str]:
    return {d.ref: d.slot.gate for d in derive(site)[0] if d.ref in BOTS}


def test_a_run_that_writes_a_bot_does_not_ask_for_it(chatting):
    site = chatting.load()
    assert gates(site) == dict.fromkeys(BOTS, "mint")
    assert BOTS <= set(run_slots(site, ["jump"])) and awaited_slots(site, ["jump"]) == {}
    assert awaited_slots(site, ["jump", "spoke1"]) == {}
    assert BOTS <= host_slots(site, "jump")  # the writer may look up what it writes
    # Neither writing nor reading one, or reading it on a hub that runs no role: not asked.
    assert not BOTS & set(run_slots(site, ["hv1"]))
    assert not BOTS & set(run_slots(site, ["hv1"], ["jump"]))


def test_a_run_that_reads_a_bot_without_its_writer_awaits_it(chatting):
    site = chatting.load()
    assert NOTIFIER in run_slots(site, ["spoke1"], ["jump"])
    assert awaited_slots(site, ["spoke1"]) == {NOTIFIER: "jump"}


def test_the_writer_of_a_bot_converges_before_its_readers(chatting):
    site = chatting.load()
    assert converge_waves(site) == ({"spoke1": 1}, [])
    roles = [e.role for e in role_list(site, "jump")]
    assert roles.index("fundament.edge.zulip") < roles.index("fundament.observability.alertmanager")


def test_a_converge_that_stopped_before_a_service_was_installed_runs_again_to_the_end(chatting):
    """backup restores a fresh service first, so it runs before the service's role and leaves the
    repository and the guard behind; a seed that runs there, on a rerun after a stop, fails on a
    dump the service does not answer. So the seed runs after the role of the service it reads."""
    services = chatting.data("services.yml")
    services["chat"]["backup"] = "chat-state"
    chatting.write("services.yml", services)
    backups = chatting.data("backups.yml")
    backups["entries"]["chat-state"] = {
        "host": "jump", "source": {"service": "chat"}, "target": {"restic": "offsite"},
        "schedule": "daily", "timeout": "8h", "stale_after": "2d"}
    chatting.write("backups.yml", backups)
    roles = [e.role for e in role_list(chatting.load(), "jump")]
    assert (roles.index("fundament.storage.backup") < roles.index("fundament.edge.zulip")
            < roles.index("fundament.storage.backup_seed"))


@pytest.mark.parametrize("server", ["chat.example.net", "none"])
def test_a_bot_of_a_chat_server_the_site_does_not_run_is_the_operators_import(chatting, server):
    ops = chatting.data("observability.yml")
    ops["alerting"]["receivers"]["ops"]["server"] = server
    chatting.write("observability.yml", ops)
    assert gates(chatting.load()) == dict.fromkeys(BOTS, "stop")


def test_a_reader_of_an_earlier_tier_than_the_writer_does_not_load(copy):
    chat_service(copy, "chat", "jump", volume="chatdata")
    alerting(copy, "store")
    refusal = r"host store \(tier identity\).*host jump \(tier shared\)"
    with pytest.raises(ModelError, match=refusal):
        copy.load()


def test_hosts_that_each_need_a_value_of_the_other_do_not_load(copy):
    chat_service(copy, "chat", "jump", volume="chatdata")
    chat_service(copy, "talk", "spoke1", segment=None)  # a cloud VM, on no site segment
    alerting(copy, "jump")  # reads the alert bot of `talk` on spoke1
    ops = copy.data("observability.yml")
    ops["alerting"]["receivers"]["ops"]["server"] = "talk"
    ops["alerting"]["receivers"]["book"] = {
        "kind": "chat", "driver": "zulip", "server": "chat", "settings": {"stream": "book"},
        "group": "admins"}
    copy.write("observability.yml", ops)
    cloud = copy.data("cloud.yml")
    cloud["estates"]["lab"]["notify"] = {"receiver": "book"}  # spoke1 reads it from jump
    copy.write("cloud.yml", cloud)
    with pytest.raises(ModelError, match=r"hosts jump, spoke1: each needs"):
        copy.load()


# One line per host of the run: what the play sees of the bots and of the run's variables.
SEEN = """\
- hosts: jump,spoke1
  gather_facts: false
  tasks:
    - ansible.builtin.debug:
        msg: "SEEN {{ {'host': inventory_hostname, 'bots': zulip_bots | default([]),
                      'slots': fundament_run.slots, 'awaited': fundament_run.awaited}
                     | to_json }}"
"""


@pytest.mark.parametrize("limit", [["jump", "spoke1"], ["spoke1"]])
def test_the_inventory_of_a_site_with_chat_bots_parses_through_real_ansible(chatting, tmp_path,
                                                                            limit):
    """The product's plugin and the runner's run files, read by Ansible itself: a ref is a str
    subclass, which its variable storage and the runner's YAML dumper each refuse."""
    site = chatting.load()
    run = tmp_path / "run"
    run.mkdir()
    write_config(run, run, collection_root(), "/usr/bin/ssh")
    chosen = targets.Targets(tuple(limit), (), {})
    variables = targets.run_vars(
        chatting.root, chatting.root, "0" * 40, "run", chosen, {}, {},
        run_slots(site, limit), awaited_slots(site, limit), [limit], {}, run / "site-params")
    targets.write_run_files(run, chatting.root.resolve(), variables, chosen)
    (run / "seen.yml").write_text(SEEN)
    done = subprocess.run(
        [sys.executable, "-I", "-m", "ansible", "playbook", "-i", str(run / targets.INVENTORY),
         "-e", f"@{run / targets.RUN_VARS}", str(run / "seen.yml")],
        env=child_env(os.environ, run), cwd=run, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "unsupported" not in done.stdout + done.stderr
    seen = {}
    for line in done.stdout.splitlines():
        if line.strip().startswith('"msg": "SEEN '):
            said = json.loads(json.loads(line.strip().removeprefix('"msg": '))[len("SEEN "):])
            seen[said["host"]] = said
    assert [b["ref"] for b in seen["jump"]["bots"]] == [ALERT, NOTIFIER]
    assert seen["spoke1"]["awaited"] == awaited_slots(site, limit)
    assert BOTS & set(seen["spoke1"]["slots"])


def test_chat_push_is_not_registered_without_the_sites_agreement(chatting, preflight_refusals):
    """The installer registers the server at the vendor's push service, so the run must stop at
    the pre-flight, phase 0's first action, before any task of the chat host."""
    value = "zulip_enable_push_and_agree_to_terms"
    for stated in (True, False):
        stated_host = chatting.data("hosts/jump.yml")
        stated_host["params"][f"fundament.edge.zulip.{value}"] = stated
        chatting.write("hosts/jump.yml", stated_host)
        site = chatting.load()
        assert not [r for r in preflight_refusals(site, chatting.root, "jump") if value in r]

    unset = chatting.data("hosts/jump.yml")
    del unset["params"][f"fundament.edge.zulip.{value}"]
    chatting.write("hosts/jump.yml", unset)
    site = chatting.load()  # not set is a finding: the site loads and its other hosts converge
    assert [f for f in site.findings if value in f and "https://zulip.com/policies/terms" in f]
    stopped = [r for r in preflight_refusals(site, chatting.root, "jump") if value in r]
    assert stopped and "https://zulip.com/policies/terms" in stopped[0]
    assert not [r for r in preflight_refusals(site, chatting.root, "spoke1") if value in r]
