"""NfsClientMountstatsMissing and the collector it watches follow one fact, a scraped host that
mounts NFS: its exporter runs the collector by binding, the alert's gate matches the series the
model's scrape jobs produce for it whatever those jobs are named, and the alert names the one
client that is up without a working collector. The rule cases run under promtool where it is on
PATH (or PROMTOOL names it)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import jinja2
import pytest
import yaml

from fundament_model import ModelError
from fundament_model.bindings import bind_node_exporter, bind_prometheus, nfs_mounts

OBSERVABILITY = (Path(__file__).resolve().parents[2] / "collections/ansible_collections/fundament"
                 / "observability/roles")
TEMPLATES = OBSERVABILITY / "prometheus/templates/rules"
EXPORTER = OBSERVABILITY / "node_exporter"
ALERT = "NfsClientMountstatsMissing"
NODE_METRICS = "  monitoring: {via: [admin, office, remote]}\n"
PROMTOOL = os.environ.get("PROMTOOL") or shutil.which("promtool")


def _pack(site) -> str:
    bound = bind_prometheus(site, "store")
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(TEMPLATES)), trim_blocks=True,
                             undefined=jinja2.StrictUndefined)
    return env.get_template("nfs-server.yml.j2").render(
        **bound, item={"key": "nfs-server", "value": bound["prometheus_rule_packs"]["nfs-server"]})


def _gate(site):
    """The alert's `up` selectors, each as [(label, pattern)]; None where it is not rendered."""
    exprs = [r["expr"] for g in yaml.safe_load(_pack(site))["groups"] for r in g["rules"]
             if r["alert"] == ALERT]
    return None if not exprs else [
        re.findall(r'(\w+)=~?"([^"]*)"', s) for s in re.findall(r"\bup\{([^}]*)\}", exprs[0])]


def _fires(site, up) -> bool:
    """With no mountstats collector anywhere and the targets `up(job, host)` says are scraped."""
    series = [{"job": job, **t["labels"]}
              for job, spec in bind_prometheus(site, "store")["prometheus_scrape_jobs"].items()
              for t in spec["targets"] if up(job, t["labels"]["instance"])]
    return any(all(re.fullmatch(pattern, s.get(label, "")) for label, pattern in selector)
               for selector in _gate(site) or () for s in series)


def test_missing_client_metrics_alert_on_a_site_whose_job_has_another_name(site, copy):
    assert _fires(site, lambda job, host: True)
    # Not where the clients are merely unreachable: the server up, or another exporter of theirs.
    clients = {h for h in site.hosts if nfs_mounts(site, h)}
    assert {"desk1", "hv1"} <= clients and "store" not in clients
    assert not _fires(site, lambda job, host: host not in clients)
    copy.append("services.yml", "gpus: {type: gpu-exporter, provided_by: {class: workstation}}\n")
    assert not _fires(copy.load(), lambda job, host: job != "node")

    copy.replace("services.yml", NODE_METRICS,
                 NODE_METRICS.replace("{", "{exporter: machines, "))
    renamed = copy.load()
    assert _fires(renamed, lambda job, host: True)
    assert _fires(renamed, lambda job, host: (job, host) == ("machines", "desk1"))
    assert not _fires(renamed, lambda job, host: host not in clients)

    copy.replace("services.yml", NODE_METRICS.replace("{", "{exporter: machines, "),
                 "  monitoring: false\n")
    assert _gate(copy.load()) is None


def _exec_start(site, host: str) -> list[str]:
    values = {**yaml.safe_load((EXPORTER / "defaults/main.yml").read_text()),
              **bind_node_exporter(site, host)}
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(EXPORTER / "templates")),
                             trim_blocks=True, undefined=jinja2.StrictUndefined)
    unit = env.get_template("node_exporter.service.j2").render(**values)
    return unit.split("ExecStart=", 1)[1].split("\n\n", 1)[0].split()


def test_a_scraped_nfs_client_runs_the_collector_once_and_a_site_value_cannot_add_it(site, copy):
    assert _exec_start(site, "desk1").count("--collector.mountstats") == 1
    assert "--collector.mountstats" not in _exec_start(site, "store")
    # node_exporter exits on a flag given twice, so a level giving it is refused at load.
    copy.replace("catalogue/profiles.yml", "workstation: {params: {",
                 "workstation: {params: {fundament.observability.node_exporter."
                 "node_exporter_extra_args: ['--collector.mountstats'], ")
    with pytest.raises(ModelError, match=r"node_exporter_extra_args: --collector\.mountstats is "
                                         r"given by role fundament\.observability\.node_exporter"):
        copy.load()


def _series(name: str, host: str, value: str, **labels: str) -> dict[str, str]:
    inner = ", ".join(f'{k}="{v}"' for k, v in {"job": "node", "instance": host, **labels}.items())
    return {"series": f"{name}{{{inner}}}", "values": value}


def _up(host: str, on: bool = True):
    return _series("up", host, "1x120" if on else "0x120")


def _collector(host: str):
    return _series("node_scrape_collector_success", host, "1x120", collector="mountstats")


def _mount(host: str):
    return _series("node_mountstats_nfs_total_read_bytes_total", host, "0+1000x120",
                   export="server:/home", protocol="tcp", mountaddr="192.0.2.10")


# desk1 and hv1 mount NFS under the job node; store serves it and mounts nothing.
CASES = {
    "only_a_client_that_mounts_nothing_is_up": (
        [_up("desk1"), _collector("desk1"), _up("hv1", on=False), _up("store")], []),
    "a_client_up_without_the_collector": (
        [_up("desk1"), _up("hv1", on=False)], ["desk1"]),
    "every_client_off": (
        [_up("desk1", on=False), _up("hv1", on=False), _up("store")], []),
    "a_non_client_up_without_the_collector": (
        [_up("store"), _up("desk1"), _collector("desk1"), _up("hv1"), _collector("hv1")], []),
    "one_client_lost_the_collector_while_another_publishes": (
        [_up("desk1"), _collector("desk1"), _mount("desk1"), _up("hv1")], ["hv1"]),
}


@pytest.mark.skipif(PROMTOOL is None, reason="promtool is not on PATH and PROMTOOL is unset")
@pytest.mark.parametrize("case", CASES)
def test_the_alert_names_the_client_without_a_working_collector(site, tmp_path, case):
    series, firing = CASES[case]
    base = bind_prometheus(site, "store")["prometheus_runbook_base"]
    (tmp_path / "nfs-server.yml").write_text(_pack(site))
    (tmp_path / "test.yml").write_text(yaml.safe_dump({
        "rule_files": ["nfs-server.yml"],
        "evaluation_interval": "1m",
        "tests": [{"interval": "1m", "input_series": series, "alert_rule_test": [{
            "eval_time": "90m", "alertname": ALERT, "exp_alerts": [{
                "exp_labels": {"severity": "warning", "job": "node", "instance": host},
                "exp_annotations": {
                    "runbook_url": f"{base}/runbooks/data/nfs-slow.md",
                    "summary": f"NFS client {host} reports no working mountstats collector"},
            } for host in firing]}]}]}))
    run = subprocess.run([PROMTOOL, "test", "rules", "test.yml"], cwd=tmp_path,
                         capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stdout + run.stderr


@pytest.mark.skipif(PROMTOOL is None, reason="promtool is not on PATH and PROMTOOL is unset")
def test_the_rendered_nfs_pack_passes_promtool(site, tmp_path):
    (tmp_path / "nfs-server.yml").write_text(_pack(site))
    run = subprocess.run([PROMTOOL, "check", "rules", "nfs-server.yml"], cwd=tmp_path,
                         capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stdout + run.stderr
