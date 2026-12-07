"""A backup's scheduled jobs against the shipped rule pack `backup`, under promtool where it is on
PATH (or PROMTOOL names it): the units are those the model installs on the backup host, for an
entry of the kit and one of preserve, and each is aged by its own stale_after."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import jinja2
import pytest
import yaml

from fundament_model import load_site
from fundament_model.backup_plan import jobs, ledger_target, seconds
from fundament_model.bindings import bind_prometheus

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "tests/model/fixtures/sites/example"
RULES = (ROOT / "collections/ansible_collections/fundament/observability/roles/prometheus"
         / "templates/rules")
PROMTOOL = os.environ.get("PROMTOOL") or shutil.which("promtool")
# Fifty hours, closer than Prometheus's lookback, so a series is there at every evaluation.
SAMPLES = "{}+0x600"
PRESERVE_ENTRY = """\
  documents:
    host: jump
    engine: preserve
    source: {tree: [/srv/documents]}
    target: {restic: second}
    schedule: daily
    timeout: 8h
    stale_after: 3d
    prune: {schedule: weekly, keep: {daily: 7}, timeout: 1h, stale_after: 9d}
    check: {schedule: monthly, timeout: 1h, stale_after: 33d}
    verify: {schedule: weekly, timeout: 1h, stale_after: 10d}
"""


def _units(site) -> list[tuple[str, str, dict[str, str], int]]:
    """(host, series, labels, stale seconds) per scheduled job of every entry: the run by the
    ledger it writes, every other unit by the series a monitored job publishes."""
    out = []
    for host in ("hv1", "jump"):
        installed = jobs(site, host, "/metrics")
        for name, job in installed.items():
            entry = site.backups.entries.get(name.removeprefix("backup-"))
            stale = seconds(job["schedules"][0]["stale_after"], name)
            if entry is None:
                out.append((host, "fundament_job_last_run", {"unit": f"{name}.service"}, stale))
            else:
                out.append((host, "fundament_backup_last_success_timestamp_seconds",
                            {"source": "any", "target": ledger_target(entry)}, stale))
    return out


def _rendered(tmp_path):
    """The fixture site with an entry of preserve beside the kit's, and its rule pack written
    as `rules.yml`."""
    copy = Path(shutil.copytree(SITE, tmp_path / "example"))  # the directory names the site
    backups = copy / "backups.yml"
    text = backups.read_text().replace(
        "pool_classes:\n",
        "  second: {provider: vault-box, path: /repos/second}\npool_classes:\n") + PRESERVE_ENTRY
    # Days read as hours: each job keeps a threshold of its own, and promtool stays quick.
    backups.write_text(re.sub(r"stale_after: (\d+)d", r"stale_after: \1h", text))
    site = load_site(copy)
    bound = bind_prometheus(site, "store")
    (tmp_path / "rules.yml").write_text(jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(RULES)), trim_blocks=True,
        undefined=jinja2.StrictUndefined).get_template("backup.yml.j2").render(**bound))
    return site


def _braces(labels):
    return "{" + ", ".join(f'{k}="{v}"' for k, v in sorted(labels.items())) + "}"


def _asked(at, alerts, *selectors):
    matchers = ", ".join(['alertstate="firing"', *selectors])
    return {"expr": f"count by (alertname, instance, unit, target) (ALERTS{{{matchers}}})",
            "eval_time": at,
            "exp_samples": [{"labels": _braces(a), "value": 1} for a in alerts]}


def _promtool(tmp_path, tests):
    (tmp_path / "test.yml").write_text(yaml.safe_dump(
        {"rule_files": ["rules.yml"], "evaluation_interval": "5m", "tests": tests}))
    run = subprocess.run([PROMTOOL, "test", "rules", "test.yml"], cwd=tmp_path,
                         capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stdout + run.stderr


@pytest.mark.skipif(PROMTOOL is None, reason="promtool is not on PATH and PROMTOOL is unset")
def test_a_backup_job_that_stopped_running_raises_an_alert(tmp_path):
    site = _rendered(tmp_path)
    units = _units(site)
    verbs = {labels["unit"].removesuffix(".service").rsplit("-", 1)[1]
             for _, _, labels, _ in units if "unit" in labels}
    assert verbs == {"prune", "check", "verify"}

    up = [{"series": f'up{{instance="{host}", job="node"}}', "values": SAMPLES.format(1)}
          for host in ("hv1", "jump")]

    tests = []
    for host, series, labels, stale in units:
        # The last run, or success, at time zero and none after it; every other job is silent,
        # so the alerts are asked for this one alone.
        pair = {k: v for k, v in {**labels, "instance": host}.items() if k != "source"}
        alert = "BackupJobStale" if "unit" in labels else "BackupPairStale"
        selectors = [*(f'{k}="{v}"' for k, v in pair.items()), 'alertname=~".*Stale"']
        tests.append({"interval": "5m", "name": f"{host} {pair}", "input_series": [
            *up, {"series": series + _braces({**labels, "instance": host}),
                  "values": SAMPLES.format(0)}],
            "promql_expr_test": [
                _asked(f"{stale}s", [], *selectors),
                _asked(f"{stale + 7200}s", [{"alertname": alert, **pair}], *selectors)]})
    # No job has ever run: nothing to age, and each says so.
    never = [{"alertname": "BackupJobMetricsMissing", "instance": host, **labels}
             for host, _, labels, _ in units if "unit" in labels]
    tests.append({"interval": "5m", "name": "never ran", "input_series": up,
                  "promql_expr_test": [_asked("3h", never)]})
    _promtool(tmp_path, tests)


def _values(until, changes, gap=range(0)):
    """One sample per five minutes up to `until` seconds: each change is (from, value), the
    value held until the next; no sample inside `gap`."""
    return " ".join("_" if at in gap else str([v for since, v in changes if since <= at][-1])
                    for at in range(0, until + 1, 300))


def _job_series(of, until, runs, success, reboot=range(0)):
    """What the host of the job `of` publishes; nothing but a down `up` while it reboots."""
    up = [(0, 1), (reboot.start, 0), (reboot.stop, 1)] if reboot else [(0, 1)]
    return [{"series": f'up{{instance="{of["instance"]}", job="node"}}',
             "values": _values(until, up)},
            {"series": "fundament_job_last_run" + _braces(of),
             "values": _values(until, runs, reboot)},
            {"series": "fundament_job_last_success" + _braces(of),
             "values": _values(until, success, reboot)}]


@pytest.mark.skipif(PROMTOOL is None, reason="promtool is not on PATH and PROMTOOL is unset")
def test_a_backup_job_that_keeps_failing_stays_alerted_across_a_reboot(tmp_path):
    site = _rendered(tmp_path)
    tests = []
    for host, _, labels, stale in _units(site):
        if "unit" not in labels:
            continue
        of = {**labels, "instance": host}
        selectors = [f'{k}="{v}"' for k, v in of.items()]
        failing = [{"alertname": "BackupJobNoRecentSuccess", **of}]

        # A success at zero, then every run fails. The host reboots after the alert fired,
        # which takes the failed unit with it and leaves the textfile. At last a run succeeds.
        half = stale // 600 * 300
        reboot = range(stale + 3 * 3600, stale + 4 * 3600)
        recovered = stale + 8 * 3600
        runs = [(at, at) for at in (*range(0, recovered, half), recovered)]
        tests.append({"interval": "5m", "name": f"{host} {of} keeps failing",
                      "input_series": _job_series(of, recovered + 3600, runs,
                                                  [(0, 1), (half, 0), (recovered, 1)], reboot),
                      "promql_expr_test": [
                          _asked(f"{stale}s", [], *selectors),
                          _asked(f"{stale + 7200}s", failing, *selectors),
                          _asked(f"{reboot.stop + 7200}s", failing, *selectors),
                          _asked(f"{recovered + 600}s", [], *selectors)]})
        # It never succeeded, then the timer stops too: one alert at either time.
        tests.append({"interval": "5m", "name": f"{host} {of} never succeeded",
                      "input_series": _job_series(of, stale + 7200, [(0, 0)], [(0, 0)]),
                      "promql_expr_test": [
                          _asked("2h", failing, *selectors),
                          _asked(f"{stale + 7200}s",
                                 [{"alertname": "BackupJobStale", **of}], *selectors)]})
    _promtool(tmp_path, tests)
