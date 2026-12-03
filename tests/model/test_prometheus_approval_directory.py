"""The approval broker's directory.json is watched through the general means: the collector the
service type registers, over `page status`, and the type's rule pack. The rule cases run under
promtool where it is on PATH (or PROMTOOL names it)."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import jinja2
import pytest
import yaml

from fundament_host.approval_directory import age_metrics
from fundament_host.metrics import render_metrics
from fundament_model.bindings import bind_node_exporter, bind_prometheus

PACK = "approval-directory"
TEMPLATES = (Path(__file__).resolve().parents[2] / "collections/ansible_collections/fundament"
             / "observability/roles/prometheus/templates/rules")
PROMTOOL = os.environ.get("PROMTOOL") or shutil.which("promtool")
LIMIT = 259200


def _broker_on(copy, host: str):
    """The fixture site (a directory site) with the broker on `host`."""
    services = copy.data("services.yml")
    services["approvals"] = {"type": "approval-broker", "provided_by": {"host": host},
                             "params": {"release": {"path": "/srv/tools.tar.gz",
                                                    "sha256": "0" * 64}}}
    copy.write("services.yml", services)
    return copy.load()


def _pack(site) -> str:
    bound = bind_prometheus(site, "store")
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(TEMPLATES)), trim_blocks=True,
                             undefined=jinja2.StrictUndefined)
    return env.get_template(f"{PACK}.yml.j2").render(
        **bound, item={"key": PACK, "value": bound["prometheus_rule_packs"][PACK]})


def _published(limit: object, as_of: str) -> list[dict[str, str]]:
    """The collector's families on the broker's host as input series, `as_of` over time."""
    status = f"directory age seconds: 0 (directory_max_age_seconds: {limit})\n"
    lines = [line.split() for line in render_metrics(age_metrics(status, 0)).splitlines()
             if not line.startswith("#")]
    return [{"series": f'{name}{{instance="jump", job="node"}}',
             "values": as_of if name.endswith("_as_of_seconds") else f"{value}x120"}
            for name, value in lines]


def _firing(tmp_path: Path, pack: str, series: list, at: str, alerts: list[str]) -> None:
    (tmp_path / "pack.yml").write_text(pack)
    up = {"series": 'up{instance="jump", job="node"}', "values": "1x120"}
    (tmp_path / "test.yml").write_text(yaml.safe_dump({
        "rule_files": ["pack.yml"],
        "evaluation_interval": "1m",
        "tests": [{"interval": "1m", "input_series": [up, *series], "promql_expr_test": [{
            "expr": 'count by (alertname) (ALERTS{alertstate="firing"})', "eval_time": at,
            "exp_samples": [{"labels": f'{{alertname="{a}"}}', "value": 1} for a in alerts]}]}]}))
    run = subprocess.run([PROMTOOL, "test", "rules", "test.yml"], cwd=tmp_path,
                         capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stdout + run.stderr


def test_the_brokers_host_runs_the_collector_in_the_fast_tier(copy):
    collectors = bind_node_exporter(_broker_on(copy, "jump"), "jump")["node_exporter_collectors"]
    assert collectors[PACK] == {"tier": "fast", "entry": "fundament-approval-directory-age"}


@pytest.mark.skipif(PROMTOOL is None, reason="promtool is not on PATH and PROMTOOL is unset")
def test_an_old_directory_json_alerts_before_the_broker_refuses_it(copy, copy_two, tmp_path):
    pack = _pack(_broker_on(copy, "jump"))
    stuck = _published(LIMIT, "0x120")
    _firing(tmp_path, pack, stuck, "20m", ["ApprovalDirectoryOld"])  # far under LIMIT
    # A sync every five minutes never alerts.
    healthy = _published(LIMIT, " ".join(f"{300 * n}x4" for n in range(24)))
    _firing(tmp_path, pack, healthy, "90m", [])
    # A local site's broker has no limit: its file ages from a commit and never alerts.
    _firing(tmp_path, _pack(_broker_on(copy_two, "jump")), _published("not set", "0x120"),
            "90m", [])


@pytest.mark.skipif(PROMTOOL is None, reason="promtool is not on PATH and PROMTOOL is unset")
def test_an_age_nobody_publishes_alerts_on_a_directory_site(copy, tmp_path):
    _firing(tmp_path, _pack(_broker_on(copy, "jump")), [], "90m", ["ApprovalDirectoryAgeMissing"])
