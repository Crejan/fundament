"""A host keeps a SMART warning someone reads: where smartd is switched off, the `smart` pack's
alerts leave the alertmanager the site's alerting renders for a receiver that sends them on, and
the pack's rules fire on what smartd's default configuration mailed. The route is read from the
alertmanager role's own template; the rule cases run under promtool where it is on PATH (or
PROMTOOL names it)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import jinja2
import pytest
import yaml

from fundament_model.bindings import (
    bind_alertmanager,
    bind_prometheus,
    bind_smart_exporter,
    providers_of,
    smart_scraped,
)
from fundament_model.profile_table import role_list

OBSERVABILITY = (Path(__file__).resolve().parents[2] / "collections/ansible_collections/fundament"
                 / "observability/roles")
PROMTOOL = os.environ.get("PROMTOOL") or shutil.which("promtool")
SMART_ROLE = "fundament.observability.smart_exporter"
ALERTING = "alerts:\n  type: alerting\n  provided_by: {host: store}\n  segments: [office]\n"
SITES = ("site", "second", "copy")


def _env(role: str) -> jinja2.Environment:
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(OBSERVABILITY / role)),
                             trim_blocks=True, undefined=jinja2.StrictUndefined)
    env.filters["to_json"] = json.dumps  # ansible's filter
    return env


def _pack(site) -> list[dict]:
    bound = bind_prometheus(site, "store")
    text = _env("prometheus/templates/rules").get_template("smart.yml.j2").render(
        **bound, item={"key": "smart", "value": bound["prometheus_rule_packs"]["smart"]})
    return [r for g in yaml.safe_load(text)["groups"] for r in g["rules"]]


def _alertmanager(site, host: str) -> dict:
    """The routing tree the alertmanager role renders for the site, as the role binds it."""
    values = {**yaml.safe_load((OBSERVABILITY / "alertmanager/defaults/main.yml").read_text()),
              **{k: v for k, v in bind_alertmanager(site, host).items()}}
    values["alertmanager_chat"] = bool(values["alertmanager_zulip_stream"])
    values["alertmanager_issues"] = bool(values["alertmanager_github_repo"])
    values["alertmanager_mail"] = bool(values["alertmanager_smtp_smarthost"])
    text = _env("alertmanager/templates").get_template("alertmanager.yml.j2").render(**values)
    return yaml.safe_load(text)


def _matches(matchers: list[str], labels: dict[str, str]) -> bool:
    for m in matchers:
        name, op, value = re.fullmatch(r'(\w+)(=~|!~|!=|=)"(.*)"', m).groups()
        have = labels.get(name, "")
        if not {"=": have == value, "!=": have != value, "=~": re.fullmatch(value, have),
                "!~": not re.fullmatch(value, have)}[op]:
            return False
    return True


def _receivers(route: dict, labels: dict[str, str]) -> set[str]:
    """The receivers an alert reaches by alertmanager's routing: the first matching child
    ends the walk unless it says `continue`; a node without a matching child keeps its own."""
    reached: set[str] = set()
    for child in route.get("routes") or ():
        if _matches(child.get("matchers", []), labels):
            reached |= _receivers({"receiver": child.get("receiver", route["receiver"]),
                                   **child}, labels)
            if not child.get("continue"):
                break
    return reached or {route["receiver"]}


def _reaches_a_receiver(site, rule: dict, host: str) -> bool:
    labels = {"alertname": rule["alert"], "severity": rule["labels"]["severity"],
              "instance": host, "device": "sda"}
    return _receivers(_alertmanager(site, providers_of(site, "alerting")[0])["route"],
                      labels) - {"discard"} != set()


def _smart_hosts(site) -> list[str]:
    return [h for h in sorted(site.hosts) if any(r.role == SMART_ROLE for r in role_list(site, h))]


def a_host_keeps_a_smart_warning_someone_reads(site) -> None:
    """For every host that runs the role: smartd stays, or every alert of the pack reaches a
    receiver that sends it on, and the host's metrics are scraped."""
    hosts = _smart_hosts(site)
    assert hosts
    for host in hosts:
        if bind_smart_exporter(site, host)["smart_exporter_alerted"]:
            assert smart_scraped(site, host), host
            assert providers_of(site, "alerting"), host
            for rule in _pack(site):
                assert _reaches_a_receiver(site, rule, host), (host, rule["alert"])


def test_the_fixture_sites_keep_a_warning_for_someone_to_read(site, second, copy_hosted):
    for s in (site, second, copy_hosted.load()):
        a_host_keeps_a_smart_warning_someone_reads(s)


def _alerted(site) -> dict[str, bool]:
    return {h: bind_smart_exporter(site, h)["smart_exporter_alerted"] for h in _smart_hosts(site)}


def test_smartd_goes_off_only_where_the_alerts_reach_a_receiver(copy):
    # Metrics server and receivers, but no alerting service: nothing carries the alerts.
    assert not any(_alerted(copy.load()).values())

    copy.append("services.yml", ALERTING)
    site = copy.load()
    on = {h for h, v in _alerted(site).items() if v}
    assert on and on == {h for h in _smart_hosts(site) if smart_scraped(site, h)}
    a_host_keeps_a_smart_warning_someone_reads(site)

    # Chat alone, and the digest mail alone, each carry a warning; neither carries none. The
    # estate of the fixture needs its chat receiver, so the receivers change on the loaded site.
    obs = site.observability
    unrelayed = replace(site.info, providers={n: p for n, p in site.info.providers.items()
                                              if p["type"] != "smtp-relay"})
    for name, receivers, relayed, delivered in (
            ("chat alone", obs.receivers, False, True),
            ("mail alone", {"mail": obs.receivers["mail"]}, True, True),
            ("mail without a relay", {"mail": obs.receivers["mail"]}, False, False),
            ("mail without a person", {"mail": replace(obs.receivers["mail"], persons=())},
             True, False),
            ("no receiver", {}, True, False)):
        site_x = replace(site, observability=replace(obs, receivers=receivers),
                         info=site.info if relayed else unrelayed)
        assert {h for h, v in _alerted(site_x).items() if v} == (on if delivered else set()), name
        a_host_keeps_a_smart_warning_someone_reads(site_x)

    # An alerting service that is parked carries nothing.
    parked = replace(site, hosts={**site.hosts, "store": replace(site.hosts["store"],
                                                                  parked=True)})
    assert not any(_alerted(parked).values())


def test_the_pack_alerts_on_what_smartd_mailed(site):
    alerts = {r["alert"]: r["labels"]["severity"] for r in _pack(site)}
    assert alerts == {
        "SmartSelfTestFailed": "warning", "SmartSelfTestOverdue": "warning",
        "SmartHealthFailed": "critical", "SmartPendingSectors": "warning",
        "SmartOfflineUncorrectable": "warning", "SmartErrorLogGrowing": "warning",
        "SmartNvmeCriticalWarning": "critical", "SmartNvmeMediaErrors": "warning",
        "SmartNvmeWearHigh": "warning"}


def _series(name: str, values: str, **labels: str) -> dict[str, str]:
    inner = ", ".join(f'{k}="{v}"' for k, v in {"instance": "hv1", "device": "sda",
                                                 **labels}.items())
    return {"series": f"{name}{{{inner}}}", "values": values}


# Each case: the input series, and the alerts that fire 90 minutes in.
CASES = {
    "a_healthy_drive_is_quiet": (
        [_series("smartmon_device_smart_healthy", "1x180"),
         _series("smartmon_current_pending_sector", "0x180"),
         _series("smartmon_offline_uncorrectable", "0x180"),
         _series("smartmon_error_log_count", "3x180"),
         _series("smartmon_nvme_critical_warning", "0x180", device="nvme0"),
         _series("smartmon_nvme_media_errors", "0x180", device="nvme0"),
         _series("smartmon_nvme_percentage_used", "12x180", device="nvme0")], []),
    "failed_health": (
        [_series("smartmon_device_smart_healthy", "0x180")], ["SmartHealthFailed"]),
    "pending_sectors": (
        [_series("smartmon_current_pending_sector", "8x180")], ["SmartPendingSectors"]),
    "offline_uncorrectable_sectors": (
        [_series("smartmon_offline_uncorrectable", "2x180")], ["SmartOfflineUncorrectable"]),
    "error_log_growing": (
        [_series("smartmon_error_log_count", "3x60 4x120")], ["SmartErrorLogGrowing"]),
    "error_log_steady_at_a_high_count": (
        [_series("smartmon_error_log_count", "40x180")], []),
    "nvme_critical_warning": (
        [_series("smartmon_nvme_critical_warning", "4x180", device="nvme0")],
        ["SmartNvmeCriticalWarning"]),
    "nvme_media_errors_growing": (
        [_series("smartmon_nvme_media_errors", "0x60 2x120", device="nvme0")],
        ["SmartNvmeMediaErrors"]),
    "nvme_wear_below_the_threshold": (
        [_series("smartmon_nvme_percentage_used", "89x180", device="nvme0")], []),
    "nvme_wear_at_the_threshold": (
        [_series("smartmon_nvme_percentage_used", "90x180", device="nvme0")],
        ["SmartNvmeWearHigh"]),
}
WARNING_ALERTS = ("SmartHealthFailed", "SmartPendingSectors", "SmartOfflineUncorrectable",
                  "SmartErrorLogGrowing", "SmartNvmeCriticalWarning", "SmartNvmeMediaErrors",
                  "SmartNvmeWearHigh")


@pytest.mark.skipif(PROMTOOL is None, reason="promtool is not on PATH and PROMTOOL is unset")
@pytest.mark.parametrize("case", CASES)
def test_the_pack_fires_on_the_drive_that_smartd_would_have_mailed_about(site, tmp_path, case):
    series, firing = CASES[case]
    rules = {r["alert"]: r for r in _pack(site)}
    # The expressions, `for` and labels are what fire; the annotations are text for a person.
    (tmp_path / "smart.yml").write_text(yaml.safe_dump({"groups": [{"name": "smart", "rules": [
        {k: v for k, v in r.items() if k != "annotations"} for r in rules.values()]}]}))
    device = {"device": "nvme0"} if "nvme" in case else {"device": "sda"}
    (tmp_path / "test.yml").write_text(yaml.safe_dump({
        "rule_files": ["smart.yml"],
        "evaluation_interval": "1m",
        "tests": [{"interval": "1m", "input_series": series, "alert_rule_test": [
            {"eval_time": "90m", "alertname": alert, "exp_alerts": [{
                "exp_labels": {"severity": rules[alert]["labels"]["severity"],
                               "instance": "hv1", **device}}] if alert in firing else []}
            for alert in WARNING_ALERTS]}]}))
    run = subprocess.run([PROMTOOL, "test", "rules", "test.yml"], cwd=tmp_path,
                         capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stdout + run.stderr
