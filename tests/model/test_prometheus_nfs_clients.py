"""The gate of NfsClientMountstatsMissing matches the series the scrape jobs the model binds
produce for the hosts that mount NFS, whatever those jobs are named: a gate that matches none is
an alert that never fires."""

from __future__ import annotations

import re
from pathlib import Path

import jinja2
import yaml

from fundament_model.bindings import bind_prometheus, nfs_mounts

TEMPLATES = (Path(__file__).resolve().parents[2] / "collections/ansible_collections/fundament"
             / "observability/roles/prometheus/templates/rules")
ALERT = "NfsClientMountstatsMissing"
NODE_METRICS = "  monitoring: {via: [admin, office, remote]}\n"


def _gate(site):
    """The alert's `up` selectors, each as [(label, pattern)]; None where it is not rendered."""
    bound = bind_prometheus(site, "store")
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(TEMPLATES)), trim_blocks=True,
                             undefined=jinja2.StrictUndefined)
    text = env.get_template("nfs-server.yml.j2").render(
        **bound, item={"key": "nfs-server", "value": bound["prometheus_rule_packs"]["nfs-server"]})
    exprs = [r["expr"] for g in yaml.safe_load(text)["groups"] for r in g["rules"]
             if r["alert"] == ALERT]
    return None if not exprs else [
        re.findall(r'(\w+)=~?"([^"]*)"', s) for s in re.findall(r"\bup\{([^}]*)\}", exprs[0])]


def _fires(site, up) -> bool:
    """With no mountstats anywhere and the targets `up(job, host)` says are scraped."""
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
