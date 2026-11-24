"""`fundament flows` and policy.lock: one model gives one lock byte for byte; a model edit
shows as lock lines and exit 1 until --apply; --baseline writes only the first lock; the
loader accepts the file and never reads it."""

from __future__ import annotations

import json

import yaml

from fundament_intake.cli import flows_main
from fundament_model import load_site
from fundament_model.policy_lock import LOCK_FILE, lock_text


def test_the_lock_is_byte_stable_for_one_model(site_dir, tmp_path):
    first = lock_text(load_site(site_dir))
    assert first == lock_text(load_site(site_dir))
    policy = site_dir / "policy.yml"
    data = yaml.safe_load(policy.read_text())
    data["flows"] = dict(reversed(data["flows"].items()))
    policy.write_text(yaml.safe_dump(data, sort_keys=False))
    assert lock_text(load_site(site_dir)) == first


def test_a_widened_source_is_a_changed_line_and_exit_1_until_apply(site_dir, capsys):
    assert flows_main(["--site", str(site_dir), "--baseline"]) == 0
    assert flows_main(["--site", str(site_dir)]) == 0
    policy = site_dir / "policy.yml"
    policy.write_text(policy.read_text().replace(
        "scrape: {from: operators,", "scrape: {from: staff,"))
    capsys.readouterr()
    assert flows_main(["--site", str(site_dir), "--json"]) == 1
    result = json.loads(capsys.readouterr().out)["result"]
    assert result["changed"] and {c["how"] for c in result["changed"]} == {"widened"}
    assert all(" flow scrape explicit" in c["new"] for c in result["changed"])
    assert flows_main(["--site", str(site_dir), "--apply"]) == 0
    assert flows_main(["--site", str(site_dir)]) == 0


def test_baseline_refuses_over_an_existing_lock(site_dir, capsys):
    (site_dir / LOCK_FILE).write_text("# kept\n")
    assert flows_main(["--site", str(site_dir), "--baseline"]) == 1
    assert "[lock-exists]" in capsys.readouterr().err
    assert (site_dir / LOCK_FILE).read_text() == "# kept\n"


def test_the_layout_accepts_the_lock_and_the_loader_ignores_its_content(site_dir):
    (site_dir / LOCK_FILE).write_text("flows: [not yaml\n")
    load_site(site_dir)


def test_a_kind_not_applied_has_no_lock_line(site_dir):
    """The lock reads the rendered rule set (`derived.rendered_flows`): a kind in check or
    manual renders nothing, so it writes no line."""
    assert " implicit scrape" in lock_text(load_site(site_dir))
    with (site_dir / "site.yml").open("a") as handle:
        handle.write("policy: {kinds: {scrape: check}}\n")
    assert " implicit scrape" not in lock_text(load_site(site_dir))
