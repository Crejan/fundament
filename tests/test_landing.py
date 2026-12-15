"""The landing set takes a slow group where the change touches its area (tools/landing.toml)."""

from __future__ import annotations


def test_a_change_in_a_slow_groups_area_runs_that_group_at_the_landing(run_tool):
    def plan(*paths: str) -> list[str]:
        done = run_tool("landing.py", "--plan", "--paths", *paths)
        assert done.returncode == 0, done.stderr
        return done.stdout.splitlines()

    role = "collections/ansible_collections/fundament/linux/roles/base/tasks/main.yml"
    assert "landing: ran ansible_live" in plan(role)[0]
    assert "landing: left secret_hold to the full check" in plan(role)
    assert any(line.startswith("landing: ran secret_hold")
               for line in plan("python/secret_store/src/fundament_secrets/store.py"))
    assert any(line.startswith("landing: ran hand_scripts")
               for line in plan("tools/probe/handlib.py"))
    assert not any(": ran " in line for line in plan("doc/model/terms.md"))
    assert plan("tests/conftest.py") == ["landing: full check (tests/conftest.py changed)"]
