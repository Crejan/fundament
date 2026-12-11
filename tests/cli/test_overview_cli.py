"""`fundament overview`: a page for people to hand on, of a site and its run reports."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from fundament_cli import overview
from fundament_cli.converge import ansible_cfg as cfg
from fundament_cli.converge import release, report, ssh
from fundament_cli.converge.settings import run_id
from fundament_cli.overview import runs
from fundament_model.entities import TIERS

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "tests" / "model" / "fixtures" / "sites" / "example"
PLAYBOOKS = ROOT / "collections" / "ansible_collections" / "fundament" / "core" / "playbooks"
COMMIT = "0" * 40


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


# One role for every host; a host's `fate` says how far its play gets.
STANDIN_ROLE = [
    {"name": "Change nothing", "ansible.builtin.debug": {"msg": "as the model says"}},
    {"name": "Fail", "ansible.builtin.fail": {}, "when": "fate == 'fails'"},
    {"name": "Fail once for the play", "ansible.builtin.fail": {}, "run_once": True,
     "when": "fate == 'fails_once'"},
    {"name": "End the host's play", "ansible.builtin.meta": "end_host",
     "when": "fate == 'ends'"}]


def _check_of_converge(base: Path, tiers: dict[str, dict[str, str]]) -> Path:
    """A `--check` of converge.yml's tier plays by a real ansible-playbook under the
    converge's configuration, over `tiers` (tier: host: fate), and its report as the runner
    writes it; the reports' directory back. Stand-ins: phase 0, the role, the hosts and the
    runner's facts."""
    run, out, book = base / "run", base / "out", base / "book"
    for folder in (run, out, book / "roles" / "standin" / "tasks"):
        folder.mkdir(parents=True)
    (book / "roles" / "standin" / "tasks" / "main.yml").write_text(yaml.safe_dump(STANDIN_ROLE))
    shutil.copytree(PLAYBOOKS / "tasks", book / "tasks")
    zero, *plays = yaml.safe_load((PLAYBOOKS / "converge.yml").read_text())
    assert zero["hosts"] == "all"
    # The lists' refresh would ask this machine's apt (test_package_lists runs it).
    for play in plays:
        play["tasks"] = [t for t in play["tasks"] if t.get("ansible.builtin.include_role", {})
                         .get("name") != "fundament.linux.package_lists"]
    (book / "converge.yml").write_text(yaml.safe_dump(plays, sort_keys=False))
    hosts = {}
    for name, fate in ((n, f) for members in tiers.values() for n, f in members.items()):
        # An unreachable host is one nothing listens for.
        way = ({"ansible_connection": "ssh", "ansible_host": "127.0.0.1", "ansible_port": 1}
               if fate == "gone" else
               {"ansible_connection": "local", "ansible_python_interpreter": sys.executable})
        hosts[name] = way | {
            "fate": fate, "fundament_host": name, "fundament_roles": [{"role": "standin"}],
            # converge.yml refuses a host whose OS is not the model's: this one's own.
            "fundament_os": {
                "name": "this one", "distributions": ["{{ ansible_facts['distribution'] }}"],
                "release": "{{ ansible_facts['distribution_version'].split('.')[0] }}"}}
    (base / "hosts.yml").write_text(yaml.safe_dump({"all": {"hosts": hosts}}))
    row = {"role": "standin", "run": "standin", "source": "", "tags": [], "phase": "base"}
    (run / cfg.RUN_VARS).write_text(yaml.safe_dump({"fundament_run": {
        "targets": list(hosts), "hub_only": [], "waves": [list(hosts)], "site_params": "",
        "tiers": {t: list(tiers.get(t, ())) for t in TIERS},
        "tier_roles": {t: [row] for t in tiers}}}))
    conf = cfg.write_config(run, out, release.collection_root(), shutil.which("ssh"))
    # The run's one inventory source is the model's; this run brings its own.
    conf.write_text(conf.read_text()
                    .replace("enable_plugins = fundament.core.site",
                             "enable_plugins = ansible.builtin.yaml")
                    .replace(f"inventory = {run / cfg.INVENTORY}",
                             f"inventory = {base / 'hosts.yml'}"))
    (run / ssh.SSH_CONFIG).write_text("")
    done = subprocess.run(
        [sys.executable, "-I", "-m", "ansible", "playbook", str(book / "converge.yml"),
         "-e", f"@{run / cfg.RUN_VARS}", *cfg.mode_flags(check=True)],
        env=cfg.child_env(os.environ, run) | {"HOME": str(base)}, cwd=run,
        capture_output=True, text=True, check=False, timeout=300)
    said = done.stdout + done.stderr
    if "Local RPC server did not start" in said:
        pytest.skip("ansible-playbook cannot start in the sandbox")
    play = report.read_play(out / cfg.PLAY_REPORT)
    assert play is not None, said
    rid = run_id()
    (base / "reports" / rid).mkdir(parents=True)
    report.write(base / "reports" / rid, {
        "verb": "converge", "site": "example", "run_id": rid, "commit": COMMIT, "check": True,
        "targets": list(hosts), "tags": None, "versions": release.versions(), "play": play,
        "exit": report.exit_code(play, done.returncode)})
    return base / "reports"


def _states(reports: Path) -> tuple[int, dict[str, str]]:
    """The check's exit and, per target, the state the overview gives the host."""
    [run] = runs.read(reports, "example").runs
    return run.exit, {host: runs.state(host, run, None, COMMIT).word for host in run.targets}


def test_overview_claims_in_sync_only_where_the_hosts_roles_ran_to_the_end(tmp_path):
    """A host whose play did not run all of its roles to the end is never shown in sync: a
    role that failed, a host that fell out, one another host's run_once failure took along
    with nothing counted against it, one a role ended in a check that exits 0, one of a tier
    that did not run. Nor is any host of a report that does not say whose roles ran to the
    end."""
    failing = _check_of_converge(tmp_path / "failing", {
        "hypervisor": {"early": "fine", "broken": "fails", "gone": "gone"},
        "storage": {"first": "fails_once", "other": "fine"},
        "client": {"later": "fine"}})
    ending = _check_of_converge(tmp_path / "ending", {
        "hypervisor": {"done": "fine", "ended": "ends"}})
    assert _states(failing) == (1, {
        "early": "in sync", "broken": "check failed", "gone": "unreachable",
        "first": "check failed", "other": "not known", "later": "not known"})
    assert _states(ending) == (0, {"done": "in sync", "ended": "not known"})
    for reports in (failing, ending):
        [path] = reports.glob(f"*/{runs.REPORT}")
        data = json.loads(path.read_text())
        del data["play"]["completed"]
        path.write_text(json.dumps(data))
        assert "in sync" not in _states(reports)[1].values()
