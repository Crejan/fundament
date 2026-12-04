"""`fundament overview`: a page for people to hand on, of a site and its run reports."""

import json
from pathlib import Path

import pytest

from fundament_cli import overview

EXAMPLE = Path(__file__).resolve().parents[1] / "model" / "fixtures" / "sites" / "example"


def test_overview_page_holds_no_secret_value(tmp_path, monkeypatch):
    """The store stays shut, and of a report only the commit, the exit, the tags, the counts
    and the task names reach the page: whatever else a run or a play put there does not."""
    monkeypatch.setattr("fundament_secrets.open_store",
                        lambda *a, **k: pytest.fail("store opened"))
    value = "not-for-any-page"
    run = tmp_path / "runs" / "20261201T080000Z-0000"
    run.mkdir(parents=True)
    (run / "report.json").write_text(json.dumps({
        "verb": "converge", "site": "example", "run_id": run.name, "commit": "0" * 40,
        "check": True, "exit": 0, "targets": ["anchor1"], "tags": None, "refusals": [value],
        "steps": [value], "play": {
            "recap": {"anchor1": {"ok": 2, "changed": 1}}, "reached": ["anchor1"],
            "tasks": {"anchor1": {"changed": ["a role : a task"]}},
            "stated": {"anchor1": {"answer": value}},
            "gate": {"generated": {"site/x": {"field": value}}},
            "preflight": {"msg": value}}}))
    page = tmp_path / "page.html"
    assert overview.main(["--site", str(EXAMPLE), "--runs", str(tmp_path / "runs"),
                          "--out", str(page)]) == 0
    text = page.read_text()
    assert "a role : a task" in text  # the report was read
    assert value not in text
