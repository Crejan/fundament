"""The report callback fed in-process: phase 0 fields, refs and
public fields only, the exit code a phase 0 failure sets, the recap, what a play stated."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest


@pytest.fixture(scope="module", autouse=True)
def collections():
    from collection_loader import init_collections

    init_collections()


def result(action: str, data: dict):
    task = SimpleNamespace(resolved_action=action, action=action)
    return SimpleNamespace(_task=task, _result=data)


class Stats:
    processed = {"b": 1, "a": 1}
    custom = {"a": {"person_status": [{"holder": "idp", "state": "held"}]}}

    def summarize(self, host):
        return {"ok": 2, "failures": 1 if host == "b" else 0}


def callback(tmp_path):
    from ansible.plugins.loader import callback_loader

    cb = callback_loader.get("fundament.core.report")
    cb.set_options(direct={"path": str(tmp_path / "play.json")})
    return cb


def test_phase_0_and_the_recap(tmp_path):
    cb = callback(tmp_path)
    cb.v2_runner_on_ok(result("fundament.core.preflight", {
        "refusals": [], "warnings": ["near"], "changed": False}))
    cb.v2_runner_on_failed(result("fundament.core.secret_gate", {
        "missing": ["site/licence"], "generated": {}, "to_mint": [], "disabled": [],
        "fundament_exit": 3, "msg": "missing", "value": "never kept"}))
    cb.v2_runner_on_ok(result("ansible.builtin.command", {"stdout": "x"}))
    cb.v2_playbook_on_stats(Stats())
    play = json.loads((tmp_path / "play.json").read_text())
    assert play["exit"] == 3
    assert play["preflight"] == {"refusals": [], "warnings": ["near"], "failed": False}
    assert play["gate"] == {"missing": ["site/licence"], "generated": {}, "to_mint": [],
                            "disabled": [], "failed": True, "msg": "missing"}
    assert play["recap"] == {"a": {"ok": 2, "failures": 0}, "b": {"ok": 2, "failures": 1}}
    assert play["stated"] == Stats.custom
    assert "never kept" not in (tmp_path / "play.json").read_text()
    assert (tmp_path / "play.json").stat().st_mode & 0o777 == 0o600


def test_the_first_phase_0_failure_sets_the_exit(tmp_path):
    cb = callback(tmp_path)
    cb.v2_runner_on_failed(result("fundament.core.preflight", {
        "refusals": ["x: no"], "warnings": [], "fundament_exit": 2, "msg": "no"}))
    cb.v2_playbook_on_stats(Stats())
    assert json.loads((tmp_path / "play.json").read_text())["exit"] == 2
