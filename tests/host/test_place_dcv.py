"""The dcv adapter of procession's place against what it speaks to: the settings the role
writes, the seat's forced command and the metrics server's answer."""

from __future__ import annotations

import json
import shlex
import tomllib
from pathlib import Path

import jinja2
import pytest

from fundament_host import place_dcv, seat_command
from fundament_host.http import HttpResponse

ROOT = Path(__file__).resolve().parents[2]
SETTINGS = (ROOT / "collections" / "ansible_collections" / "fundament" / "workstation" / "roles"
            / "place" / "templates" / "p-lace.toml.j2")


@pytest.fixture
def config() -> dict:
    """The adapter's settings as the role renders them: place hands every key but its own two."""
    env = jinja2.Environment(trim_blocks=True, undefined=jinja2.StrictUndefined)
    env.filters["to_json"] = json.dumps
    text = env.from_string(SETTINGS.read_text()).render(
        ansible_managed="x", place_adapter_build="x", place_adapter_python="/x/python",
        place_admin_groups=["admins"], place_ssh_user="place-dcv", place_token_ttl="8h",
        place_prometheus_url="http://metrics.example.org/prometheus")
    table = tomllib.loads(text)["adapters"]["dcv"]
    return {k: v for k, v in table.items() if k not in ("command", "timeout")}


def test_the_seat_runs_the_adapters_two_helpers_and_nothing_else(config):
    reservation = {"holder": "ann", "holder_mail": "ann@example.org",
                   "holder_name": "Ann 'A' Sample; reboot $(id)",
                   "shared_with": [{"login": "bo", "mail": "bo@example.org"}]}
    for argv in (place_dcv.claim(config, reservation, "ann", "desktop"),
                 place_dcv.release(config)):
        assert seat_command.allowed(shlex.join(argv)) == ["/usr/bin/sudo", *argv[1:]]
    for command in ("", "sudo -n /bin/sh", f"sudo {config['claim_helper']}",
                    f"{config['release_helper']}", "sudo -n -u root " + config["claim_helper"]):
        with pytest.raises(ValueError):
            seat_command.allowed(command)


def test_a_seat_without_metrics_is_unreachable_never_free(config, monkeypatch):
    answer = json.dumps({"status": "success", "data": {"result": []}}).encode()
    monkeypatch.setattr(place_dcv, "http_request",
                        lambda url, timeout: HttpResponse(200, answer, "", False))
    with pytest.raises(place_dcv.Unreachable):
        place_dcv.metrics(config, "desk1")


def reservation(holder, sharees=(), logins=()):
    return {"id": "r1", "holder": holder, "logins": list(logins),
            "shared_with": [{"login": s, "mail": ""} for s in sharees]}


@pytest.mark.parametrize(("holder", "released", "drift"), [
    ("ann", True, False),  # the holder before a hand-over, under the same identifier
    ("lab", True, False),
    ("cy", True, False),
    ("bo", False, False),
    ("dee", False, False),
    ("eve", False, True),
    ("", False, False)])
def test_a_seat_is_released_only_for_a_login_the_register_ended(config, monkeypatch, holder,
                                                                released, drift):
    applied = [reservation("ann", sharees=["cy"], logins=["lab"]), reservation("bo")]
    now = [reservation("bo", sharees=["dee"])]
    seat = {"holder": holder, "expires": 0, "sessions": []}
    sent = []
    monkeypatch.setattr(place_dcv, "metrics", lambda config, resource: seat)
    monkeypatch.setattr(place_dcv, "on_seat", lambda config, host, argv: sent.append(argv))
    place_dcv.reconcile(config, {"id": "desk1", "settings": {"host": "desk1"}}, now, applied)
    assert sent == ([place_dcv.release(config)] if released else [])
    said = place_dcv.status(seat, now, applied)
    assert (said["differs"] is not None, said["foreign_holder"] is not None) == (released, drift)
    # A row with no state yet ends nobody's seat.
    assert place_dcv.status(seat, now, None)["differs"] is None
