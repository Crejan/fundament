"""`fundament flows` and policy.lock: one model gives one lock byte for byte; a model edit
shows as lock lines and exit 1 until --apply; --baseline writes only the first lock; the
loader accepts the file and never reads it. policy.proposed.yml: never loaded; --accept
moves a proposed row into policy.yml and refuses what it may not."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import yaml

from fundament_intake.cli import flows_main
from fundament_model import load_site
from fundament_model.policy_lock import LOCK_FILE, lock_text, proposed_finding
from fundament_model.relations import PROPOSED_FILE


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


def _committed_site(site_dir, kinds: str) -> None:
    with (site_dir / "site.yml").open("a") as handle:
        handle.write(f"policy: {{kinds: {kinds}}}\n")
    for args in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.email=t@example.org", "-c", "user.name=t", "commit", "-qm", "s"]):
        subprocess.run(["git", "-C", str(site_dir), *args], check=True, capture_output=True)


def test_the_proposed_file_is_never_loaded(site_dir):
    (site_dir / PROPOSED_FILE).write_text("flows: {broken: [not yaml\n")
    load_site(site_dir)


def test_an_accepted_row_silences_its_finding_and_keeps_the_files_comments(site_dir, capsys):
    _committed_site(site_dir, "{proxy: check}")
    before = (site_dir / "policy.yml").read_text()
    assert proposed_finding(load_site(site_dir), site_dir)
    assert flows_main(["--site", str(site_dir), "--baseline"]) == 0
    assert proposed_finding(load_site(site_dir), site_dir) is None
    assert "  # implicit proxy-proxy-login (proxy)" in (site_dir / PROPOSED_FILE).read_text()
    assert any("implicit proxy-proxy-login is not applied" in f
               for f in load_site(site_dir).findings)
    assert flows_main(["--site", str(site_dir), "--accept", "explicit-proxy-proxy-login"]) == 0
    after = (site_dir / "policy.yml").read_text()
    assert after.startswith(before.rstrip("\n"))  # comments and order kept, the row appended
    assert "# implicit proxy-proxy-login (proxy)" in after
    assert not any("proxy-proxy-login" in f for f in load_site(site_dir).findings)
    assert "explicit-proxy-proxy-login" not in (site_dir / PROPOSED_FILE).read_text()
    capsys.readouterr()
    assert flows_main(["--site", str(site_dir), "--accept", "explicit-proxy-proxy-login"]) == 1
    assert "in policy.yml already" in capsys.readouterr().err


def test_accept_refuses_what_is_not_proposed_and_leaves_policy_yml_alone(site_dir, capsys):
    _committed_site(site_dir, "{proxy: check}")
    policy = (site_dir / "policy.yml").read_text()
    assert flows_main(["--site", str(site_dir), "--accept", "explicit-scrape-store-metrics"]) == 1
    assert "kind scrape is auto" in capsys.readouterr().err
    (site_dir / "policy.yml").write_text(policy + "\n")
    assert flows_main(["--site", str(site_dir), "--accept", "explicit-proxy-proxy-login"]) == 1
    assert "uncommitted changes" in capsys.readouterr().err
    assert (site_dir / "policy.yml").read_text() == policy + "\n"


def test_the_review_names_the_rows_that_hold_implicit_flows_and_keeps_the_exit_code(
        site_dir, capsys):
    """A declared row that holds an implicit flow takes its place silently, by rule; the
    review says so, with whether the implicit flow alone admits less, as information."""
    assert flows_main(["--site", str(site_dir), "--baseline"]) == 0
    capsys.readouterr()
    assert flows_main(["--site", str(site_dir)]) == 0
    assert ("held: flow office-logs holds implicit forward-logs-office (forward); without "
            "office-logs less is admitted at host store") in capsys.readouterr().out
    assert flows_main(["--site", str(site_dir), "--json"]) == 0
    held = {h["row"]: h for h in json.loads(capsys.readouterr().out)["result"]["held"]}
    assert held["office-logs"] == {
        "row": "office-logs", "implicit": [{"name": "forward-logs-office", "kind": "forward"}],
        "less": ["host store"], "more": []}


def test_flows_answers_for_a_site_and_each_part_and_writes_the_load_named(tmp_path, capsys):
    """Given the site, the lock of the site and then of each part, each section naming its
    part, exit 1 while one differs; a write is for the load named, a part's lock lies beside
    its file and is no part to the loader; --accept edits a site's policy.yml alone."""
    home = Path(__file__).resolve().parents[1] / "model" / "fixtures" / "sites" / "example-home"
    site = Path(shutil.copytree(home, tmp_path / home.name))
    part = site / "example-away"
    assert flows_main(["--site", str(site), "--baseline"]) == 0
    assert not (site / "parts" / "example-away.lock").exists()
    capsys.readouterr()
    assert flows_main(["--site", str(site)]) == 1
    out = capsys.readouterr().out
    assert f"{LOCK_FILE}: equal to the model" in out and "part example-away:" in out
    assert "no parts/example-away.lock; --baseline writes the first one" in out
    assert flows_main(["--site", str(part), "--baseline"]) == 0
    assert (site / "parts" / "example-away.lock").read_text() == lock_text(load_site(part))
    assert flows_main(["--site", str(site)]) == 0
    assert flows_main(["--site", str(part)]) == 0
    assert load_site(site).part_hosts == {"case": "example-away", "kiosk": "example-away"}
    assert flows_main(["--site", str(part), "--accept", "any"]) == 2
