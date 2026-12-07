"""The two labels the backup alerts and dashboards select by, from the model to the series: an
off-site run's `offsite_provider`, through the unit the monitored_job role renders and the
program its ExecStopPost runs, and a rotation pool's scrub `target`, through the settings the
model derives and the check that scrubs. The shipped rule pack and dashboards are read as they
are; their expressions run under promtool where it is on PATH (or PROMTOOL names it)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import jinja2
import pytest
import yaml
from fake_command import fake

from fundament_host import jobmetric, parse_metrics
from fundament_host.backup_engines import cli as program
from fundament_model import load_site
from fundament_model.backup_plan import settings
from fundament_model.bindings import bind_backup, bind_prometheus

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "tests/model/fixtures/sites/example"
ROLES = ROOT / "collections/ansible_collections/fundament"
DASHBOARDS = ROLES / "observability/roles/grafana/files/dashboards"
RULES = ROLES / "observability/roles/prometheus/templates/rules"
PROMTOOL = os.environ.get("PROMTOOL") or shutil.which("promtool")
# The fixture's entries on a repository, whose provider is vault-box.
OFFSITE_RUNS = {("hv1", "backup-homes.service"), ("jump", "backup-wiki-state.service")}
SCRUBBED = "  scan: scrub repaired 0B in 04:12:33 with 0 errors on Sun Jul  6 07:12:33 2026\n"


def _environment(site, host: str, tmp_path: Path):
    """Per unit of the host's backup jobs, the environment its rendered service states."""
    role = ROLES / "linux/roles/monitored_job"
    template = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(role / "templates")), trim_blocks=True,
        undefined=jinja2.StrictUndefined).get_template("job.service.j2")
    values = {**yaml.safe_load((role / "defaults/main.yml").read_text()),
              "monitored_job_textfile_dir": str(tmp_path), "monitored_job_kit_prefix": "/kit"}
    units = [{"name": job["name"], "job": job, "schedule": schedule}
             for job in bind_backup(site, host)["backup_jobs"] for schedule in job["schedules"]]
    for unit in units:
        text = template.render(**{**values, "item": unit, "monitored_job_units": units})
        name = f"{unit['name']}.service"
        yield name, dict(line.removeprefix("Environment=").replace("%n", name).split("=", 1)
                         for line in text.splitlines() if line.startswith("Environment="))


def test_offsite_run_series_carry_their_provider(tmp_path, monkeypatch):
    site = load_site(SITE)
    labelled = {}
    for host in ("hv1", "jump"):
        for unit, environment in _environment(site, host, tmp_path):
            with monkeypatch.context() as patch:
                patch.delenv("FUNDAMENT_OFFSITE_PROVIDER", raising=False)
                for name, value in {**environment, "SERVICE_RESULT": "success"}.items():
                    patch.setenv(name, value)
                assert jobmetric.main() == 0
            written = tmp_path / f"fundament_job_{unit.removesuffix('.service')}.prom"
            series = [m for m in parse_metrics(written.read_text()) if m.value is not None]
            assert {m.name for m in series} == {"fundament_job_last_run",
                                               "fundament_job_last_success"}
            for m in series:
                labelled.setdefault((host, unit), set()).add(m.labels.get("offsite_provider"))
    assert {k: v for k, v in labelled.items() if v != {None}} == dict.fromkeys(
        OFFSITE_RUNS, {"vault-box"})
    assert len(labelled) > len(OFFSITE_RUNS)  # prune, check, verify and the rotation run


@pytest.mark.parametrize("dashboard", ["zfs-backup", "cloud-backup"])
def test_the_dashboards_find_the_offsite_runs_by_that_label(dashboard):
    panels = json.loads((DASHBOARDS / f"{dashboard}.json").read_text())["panels"]
    selectors = [s for p in panels for t in p.get("targets", ())
                 for s in re.findall(r"fundament_job_\w+(?:\{[^}]*\})?", t["expr"])]
    assert selectors and all('offsite_provider!=""' in s for s in selectors), selectors


@pytest.fixture
def scrubbed(tmp_path, monkeypatch):
    """(site, pool, series) after the check of the fixture's entry on a pool class with one drive
    of the class attached: the settings are the model's, only the commands and paths stand in."""
    copy = Path(shutil.copytree(SITE, tmp_path / "example"))  # the directory names the site
    backups = copy / "backups.yml"
    backups.write_text(backups.read_text().replace(
        "    target: {zpool_class: rotation}\n",
        "    target: {zpool_class: rotation}\n"
        "    check: {schedule: monthly, timeout: 1h, stale_after: 40d}\n"))
    site = load_site(copy)
    entry = settings(site, "hv1", str(tmp_path), True)["backups"]["replica"]
    pool = entry["pool_prefix"] + "1"
    answers = {
        # The first word of the answers that is in the call decides: `health` before `list`.
        "zpool": {"-N": {}, "health": {"out": "ONLINE\n"}, "export": {}, "wait": {}, "-s": {},
                  "scrub": {}, "status": {"out": SCRUBBED}, "list": {"out": f"{pool}\n"},
                  "*": {"out": f"   pool: {pool}\n"}},
        "zfs": {"load-key": {}, "get": {"out": f"{tmp_path}/key\n"}},
        "status_exporter": {"*": {}},
    }
    for name, answer in answers.items():
        entry[f"{name}_command"] = fake(tmp_path / name, answer)
    entry.update(pool_lock=str(tmp_path / "pool.lock"), group_lock=None,
                 scratch_dir=str(tmp_path / "scratch"))
    (tmp_path / "settings.json").write_text(json.dumps({"backups": {"replica": entry}}))
    monkeypatch.setenv("FUNDAMENT_BACKUP_SETTINGS", str(tmp_path / "settings.json"))
    assert program.main(["check", "replica"]) == 0
    written = Path(entry["scrub_file"]).read_text()
    return site, pool, [m for m in parse_metrics(written) if m.value is not None]


def test_rotation_scrub_series_carry_their_pool_class(scrubbed):
    _site, pool, series = scrubbed
    assert {m.name: m.labels for m in series} == dict.fromkeys(
        ("zfs_pool_last_scrub_timestamp", "zfs_pool_last_scrub_errors"),
        {"pool": pool, "target": "zpool_class:rotation"})


@pytest.mark.skipif(PROMTOOL is None, reason="promtool is not on PATH and PROMTOOL is unset")
def test_each_scrub_alert_and_the_data_pools_age_take_their_own_pools(scrubbed, tmp_path):
    site, pool, series = scrubbed
    bound = bind_prometheus(site, "store")
    pack = yaml.safe_load(jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(RULES)), trim_blocks=True,
        undefined=jinja2.StrictUndefined).get_template("zfs-backup.yml.j2").render(
            **bound, item={"key": "zfs-backup",
                           "value": bound["prometheus_rule_packs"]["zfs-backup"]}))
    exprs = {r["alert"]: r["expr"] for g in pack["groups"] for r in g["rules"]}
    panels = json.loads((DASHBOARDS / "zfs-backup.json").read_text())["panels"]
    [data_age] = [p["targets"][0]["expr"] for p in panels
                  if p["title"] == "Scrub age (data pools)"]

    # The rotation pool's series as the check wrote them, a data pool's as the status collector
    # writes them. Both pools are imported, so the data alert's gate lets either through.
    [rotation] = [m for m in series if m.name == "zfs_pool_last_scrub_timestamp"]
    node = {"instance": "hv1", "job": "node"}

    def line(name, labels, value):
        inner = ", ".join(f'{k}="{v}"' for k, v in {**labels, **node}.items())
        return {"series": f"{name}{{{inner}}}", "values": f"{value}+0x2400"}

    scrub = "zfs_pool_last_scrub_timestamp"
    inputs = [line(scrub, rotation.labels, 1), line(scrub, {"pool": "tank"}, 100),
              *(line("zfs_pool_scrub_in_progress", {"pool": p}, 0) for p in (pool, "tank"))]
    now = 2400 * 3600  # past both thresholds

    def sample(labels, value):
        inner = ", ".join(f'{k}="{v}"' for k, v in sorted(labels.items()))
        return {"labels": f"{{{inner}}}", "value": value}

    expected = {
        exprs["ZfsUsbScrubOverdue"]: [sample({**rotation.labels, **node}, now - 1)],
        exprs["ZfsScrubOverdue"]: [sample({"pool": "tank", **node}, now - 100)],
        data_age: [sample({}, now - 100)],
    }
    (tmp_path / "test.yml").write_text(yaml.safe_dump({"tests": [{
        "interval": "1h", "input_series": inputs, "promql_expr_test": [
            {"expr": expr, "eval_time": "2400h", "exp_samples": samples}
            for expr, samples in expected.items()]}]}))
    run = subprocess.run([PROMTOOL, "test", "rules", "test.yml"], cwd=tmp_path,
                         capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stdout + run.stderr
