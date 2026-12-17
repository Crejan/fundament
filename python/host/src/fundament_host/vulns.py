"""fundament-vuln-scan: Grype over each target, the textfile metrics from its JSON.

Grype matches; this program runs it per target and counts. A target is a product pin
(unpacked by the role) or a host, whose package inventory (os-release and dpkg's status or
rpm's rpmdb.sqlite, laid out as on the host) `--pull` mirrors read-only over the inventory
account (`fundament_host.pull`, through the host's parent where nothing else routes to it),
every hour, so a host that is up only now and then is pulled while it is. Grype reads the tree
as a root file system and matches the packages against the distribution's own tracker. A
host's inventory time is the age of those files, which the host's collector stamps on every
run: a pull or a collector that stopped reads as stale, never as clean. A host expected up
(`presence` always) that was never pulled fails its scan; one up only now and then is left out
until its first pull, and its inventory time carries its presence, which the rule pack reads
to report that age without alerting on it.

Ubuntu without Pro: Grype is run twice on an Ubuntu inventory, its ESM channel off (what the
host can install) and on (what Ubuntu Pro would install). A finding the first run has no fix
for and the second has is `fix="esm"`: counted, listed, never an alert.

The site's acknowledgements are Grype ignore rules while their `until` holds: one past it is
dropped on every run, so expiry waits for no converge, and its findings count as open again.
A match Grype ignores by one of these rules counts as acknowledged; one it ignores on its own
counts nowhere. A target whose scan fails publishes scan_success 0 and no counts, so a failed
scan never reads as clean; a database build time it cannot read is -1. Every target's findings
go to `<findings_dir>/<target>.tsv`, one line each.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import tempfile
import time
from collections.abc import Callable, Iterable, Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .files import atomic_write
from .log import journal
from .metrics import Metric, metric, write_metrics
from .names import TEMP_PREFIX
from .process import Result, run
from .pull import rsync_args
from .settings import SettingsError, load_settings

SCHEMA: dict[str, Any] = {
    "grype": str,  # the pinned binary, absolute
    "metrics_file": str,
    "findings_dir": (str, ""),
    "target_timeout_sec": (int, 1800),
    "targets": (list, []),  # {name, artifact, path}
    "hosts": (list, []),  # {name, path, host, port, user, presence, jump}
    "pull": (dict, {}),  # {key, known_hosts, connect_timeout, io_timeout, rsync_command, ...}
    "acknowledgements": (list, []),  # {id, targets, package, fix_state, reason, until}
}
STATUS_TIMEOUT_SEC = 120.0
UNKNOWN = -1

OPEN = "fundament_vuln_open"
FIXABLE = "fundament_vuln_fixable_info"
DB_BUILT = "fundament_vuln_db_built_timestamp_seconds"
SUCCESS = "fundament_vuln_scan_success"
INVENTORY = "fundament_vuln_inventory_timestamp_seconds"
HELP = {
    OPEN: "Vulnerability matches of a target by package kind, severity, fix and acknowledgement.",
    FIXABLE: "A high or critical vulnerability with a fix, not acknowledged; always 1.",
    DB_BUILT: "Unix time the scanner's database was built; -1 when it cannot be read.",
    SUCCESS: "1 when the target's last scan succeeded, 0 when it failed.",
    INVENTORY: "Unix time of the inventory the target's last successful scan read; a host's "
               "carries its presence.",
}
# Every rule this program hands Grype carries it: an ignore that is Grype's own is no
# acknowledgement of the site's.
MARK = "fundament: "
ALERTING = frozenset({"high", "critical"})
# A host's inventory as the collector lays it out: os-release and one package database.
OS_RELEASE = "etc/os-release"
DATABASES = ("var/lib/dpkg/status", "var/lib/rpm/rpmdb.sqlite")
UBUNTU = "ubuntu"
COLUMNS = ("vuln_id", "vuln_severity", "package", "installed", "fix", "fixed_in", "acknowledged")

_log = logging.getLogger("fundament-vuln-scan")
Runner = Callable[[list[str], float], Result]


def _run(argv: list[str], timeout: float) -> Result:
    return run(argv, timeout=timeout)


def holding(acknowledgements: Iterable[Mapping[str, Any]], today: date) -> list[Mapping[str, Any]]:
    """The acknowledgements that hold today: an `until` today or later, or none at all (a
    kernel hold's, which lasts as long as the model holds the kernel)."""
    return [a for a in acknowledgements
            if not a.get("until") or date.fromisoformat(a["until"]) >= today]


def ignore_rules(target: Mapping[str, Any], acknowledgements: Iterable[Mapping[str, Any]],
                 ) -> list[dict[str, Any]]:
    """Grype's ignore rules for one target: every acknowledgement without targets, or naming
    the target or its artifact. A rule's criteria must all match (Grype's own semantics);
    the id is compared with the match's id and its aliases."""
    names = {target["name"], target.get("artifact", target["name"])}
    rules = []
    for ack in acknowledgements:
        if ack.get("targets") and not names & set(ack["targets"]):
            continue
        rule: dict[str, Any] = {"reason": MARK + (ack.get("reason") or "")}
        if ack.get("id"):
            rule |= {"vulnerability": ack["id"], "include-aliases": True}
        if ack.get("package"):
            rule["package"] = {"name": ack["package"]}
        if ack.get("fix_state"):
            rule["fix-state"] = ack["fix_state"]
        rules.append(rule)
    return rules


def source(path: str) -> str:
    """Grype's source argument: a directory tree or one file."""
    return f"dir:{path}" if os.path.isdir(path) else f"file:{path}"


def scan(grype: str, target: Mapping[str, Any], rules: list[dict[str, Any]], timeout: float,
         runner: Runner = _run, esm: str | None = None) -> tuple[dict[str, Any] | None, str]:
    """Grype's JSON document for the target, or None and why. The rules go into a config
    file of their own per run (JSON is YAML), so nothing but this run's rules applies; `esm`
    sets Grype's Ubuntu ESM channel (`never` or `always`) where given."""
    if not os.path.exists(target["path"]):
        return None, f"{target['path']} is not on the host"
    config: dict[str, Any] = {"ignore": rules}
    if esm is not None:
        config["fix-channel"] = {"ubuntu-esm": {"apply": esm}}
    with tempfile.TemporaryDirectory(prefix="fundament-vuln-") as work:
        path = os.path.join(work, "grype.yaml")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(config, handle)
        result = runner([grype, "--config", path, "--output", "json", "--quiet",
                         source(target["path"])], timeout)
    if not result.ok:
        why = "timed out" if result.timed_out else f"exit {result.returncode}"
        return None, f"grype {why}: {result.stderr.strip()[-500:]}"
    try:
        doc = json.loads(result.stdout)
    except ValueError as exc:
        return None, f"grype printed no JSON document ({exc})"
    if not isinstance(doc, dict) or not isinstance(doc.get("matches"), list):
        return None, "grype's document holds no matches list"
    return doc, ""


def _ours(ignored: Mapping[str, Any]) -> bool:
    return any(str(rule.get("reason", "")).startswith(MARK)
               for rule in ignored.get("appliedIgnoreRules") or [])


def _kev(match: Mapping[str, Any]) -> bool:
    """Known exploited: CISA's KEV entry on the vulnerability or on one of its aliases, the
    CVE a GHSA match relates to."""
    vulns = [match.get("vulnerability") or {}, *(match.get("relatedVulnerabilities") or [])]
    return any(v.get("knownExploited") for v in vulns)


def _fixed_in(vuln: Mapping[str, Any]) -> list[str]:
    """The fixed versions where Grype says the vulnerability is fixed, else none."""
    fix = vuln.get("fix") or {}
    return list(fix.get("versions") or []) if fix.get("state") == "fixed" else []


def _key(match: Mapping[str, Any]) -> tuple[str, str, str]:
    artifact, vuln = match.get("artifact") or {}, match.get("vulnerability") or {}
    return (str(artifact.get("name", "")), str(artifact.get("version", "")),
            str(vuln.get("id", "")))


def esm_fixes(doc: Mapping[str, Any] | None) -> dict[tuple[str, str, str], list[str]]:
    """(package, version, id) -> the fixed versions of a run with the ESM channel on."""
    if doc is None:
        return {}
    every = [*(doc.get("matches") or []), *(doc.get("ignoredMatches") or [])]
    return {_key(m): versions for m in every
            if (versions := _fixed_in(m.get("vulnerability") or {}))}


def count(doc: Mapping[str, Any], esm: Mapping[tuple[str, str, str], list[str]] | None = None,
          ) -> tuple[dict[tuple[str, ...], int], set[tuple[str, ...]], list[tuple[str, ...]]]:
    """(open counts by (kind, severity, fix, acknowledged), fixable alert rows by (package,
    installed, fixed_in, vuln_id, severity, kev), every finding as a row of COLUMNS). A
    finding is one vulnerability of one package version: two files carrying it are one. `fix`
    is `available` where Grype names a fixed version, `esm` where only the run with Ubuntu's
    ESM channel does (`esm`), else `none`; only `available` can alert."""
    seen: set[tuple[str, str, str]] = set()
    counts: dict[tuple[str, ...], int] = {}
    fixable: set[tuple[str, ...]] = set()
    rows: list[tuple[str, ...]] = []
    entries = [(m, "false") for m in doc.get("matches") or []]
    entries += [(m, "true") for m in doc.get("ignoredMatches") or [] if _ours(m)]
    for match, acknowledged in entries:
        key = _key(match)
        if key in seen:
            continue
        seen.add(key)
        vuln, artifact = match.get("vulnerability") or {}, match.get("artifact") or {}
        package, installed, ident = key
        severity = str(vuln.get("severity") or "unknown").lower()
        versions, fix = _fixed_in(vuln), "available"
        if not versions:
            versions = list((esm or {}).get(key, []))
            fix = "esm" if versions else "none"
        group = (str(artifact.get("type") or "unknown"), severity, fix, acknowledged)
        counts[group] = counts.get(group, 0) + 1
        rows.append((ident, severity, package, installed, fix, ",".join(versions), acknowledged))
        if fix == "available" and severity in ALERTING and acknowledged == "false":
            fixable.add((package, installed, ",".join(versions), ident, severity,
                         "true" if _kev(match) else "false"))
    return counts, fixable, sorted(rows)


def db_built(grype: str, runner: Runner = _run) -> float:
    """When the database was built, from `grype db status`; UNKNOWN when it cannot tell."""
    result = runner([grype, "db", "status", "--output", "json"], STATUS_TIMEOUT_SEC)
    try:
        status = json.loads(result.stdout) if result.ok else {}
        return datetime.fromisoformat(status["built"]).timestamp()
    except (ValueError, KeyError, TypeError):
        _log.warning("cannot read the database's build time: %s",
                     (result.stderr or result.stdout).strip()[-500:])
        return UNKNOWN


def pull(host: Mapping[str, Any], settings: Mapping[str, Any], runner: Runner = _run) -> str:
    """Mirror the host's published inventory into its path; why it failed, or empty. Only the
    committed key under the host's name is trusted; a temp file the collector is writing is
    never taken."""
    given = settings["pull"]
    try:
        job = {"user": host["user"], "host": host["host"], "port": host.get("port", 22),
               "jump": host.get("jump"), "remote": "/", "dest": host["path"], "key": given["key"],
               "known_hosts": given["known_hosts"], "host_key_alias": host["name"],
               "connect_timeout": given.get("connect_timeout", 15),
               "io_timeout": given.get("io_timeout", 300), "exclude": [f"{TEMP_PREFIX}*"]}
        argv = [given.get("rsync_command", "/usr/bin/rsync"),
                *rsync_args(job, given.get("ssh_command", "/usr/bin/ssh"))]
        os.makedirs(host["path"], exist_ok=True)
    except (KeyError, OSError) as exc:
        return f"cannot pull: {type(exc).__name__} {exc}"
    result = runner(argv, settings["target_timeout_sec"])
    if result.ok:
        return ""
    why = "timed out" if result.timed_out else f"exit {result.returncode}"
    return f"rsync {why}: {result.stderr.strip()[-300:] or 'no message'}"


def inventory_time(path: str) -> float | None:
    """When the host's collector last published what the tree holds: the older of
    os-release and the package database. None where either is missing."""
    root = Path(path)
    database = next((root / d for d in DATABASES if (root / d).is_file()), None)
    if database is None or not (root / OS_RELEASE).is_file():
        return None
    return min((root / OS_RELEASE).stat().st_mtime, database.stat().st_mtime)


def pull_all(settings: Mapping[str, Any], runner: Runner = _run) -> list[str]:
    """Every host's inventory pulled, one after the other; the hosts whose pull failed, each
    a warning: a host that is off is pulled the next hour it is up."""
    failed = []
    for host in settings["hosts"]:
        if why := pull(host, settings, runner):
            _log.warning("%s: %s", host["name"], why)
            failed.append(host["name"])
    _log.info("%d of %d inventories pulled", len(settings["hosts"]) - len(failed),
              len(settings["hosts"]))
    return failed


def expected(host: Mapping[str, Any]) -> bool:
    """The host is expected up: a missing inventory is a failure, not a host still off."""
    return host.get("presence", "always") == "always"


def scan_host(settings: Mapping[str, Any], host: Mapping[str, Any],
              acks: list[Mapping[str, Any]], runner: Runner = _run) -> tuple[Any, str]:
    """((counts, fixable, rows, inventory time), "") for one host's last pulled inventory, or
    (None, why)."""
    published = inventory_time(host["path"])
    if published is None:
        return None, f"no inventory under {host['path']}: never pulled"
    rules, timeout = ignore_rules(host, acks), settings["target_timeout_sec"]
    doc, why = scan(settings["grype"], host, rules, timeout, runner, esm="never")
    if doc is None:
        return None, why
    distro = str((doc.get("distro") or {}).get("name") or "")
    if not distro:
        return None, "grype identified no distribution in the inventory: nothing to match"
    esm: dict[tuple[str, str, str], list[str]] = {}
    if distro == UBUNTU:
        pro, why = scan(settings["grype"], host, rules, timeout, runner, esm="always")
        if pro is None:
            return None, f"the ESM view: {why}"
        esm = esm_fixes(pro)
    return (*count(doc, esm), published), ""


def metrics(built: float, results: Mapping[str, Any],
            presence: Mapping[str, str] | None = None) -> list[Metric]:
    """`results` is target -> (counts, fixable, rows, inventory time) or None for a failed
    scan; `presence` is host target -> its presence, a label of its inventory time."""
    presence = presence or {}
    out = [metric(DB_BUILT, HELP[DB_BUILT], built)]
    for name in sorted(results):
        out.append(metric(SUCCESS, HELP[SUCCESS], results[name] is not None, {"target": name}))
    for name in sorted(results):
        if results[name] is not None:
            labels = {"target": name} | ({"presence": presence[name]} if name in presence else {})
            out.append(metric(INVENTORY, HELP[INVENTORY], results[name][3], labels))
    out.append(metric(OPEN, HELP[OPEN], None))
    for name in sorted(results):
        if results[name] is None:
            continue
        for (kind, severity, fix, acknowledged), n in sorted(results[name][0].items()):
            out.append(metric(OPEN, HELP[OPEN], n, {
                "target": name, "kind": kind, "vuln_severity": severity, "fix": fix,
                "acknowledged": acknowledged}))
    out.append(metric(FIXABLE, HELP[FIXABLE], None))
    for name in sorted(results):
        if results[name] is None:
            continue
        for package, installed, fixed_in, ident, severity, kev in sorted(results[name][1]):
            out.append(metric(FIXABLE, HELP[FIXABLE], 1, {
                "target": name, "package": package, "installed": installed,
                "fixed_in": fixed_in, "vuln_id": ident, "vuln_severity": severity,
                "kev": kev}))
    return out


def write_findings(directory: str, results: Mapping[str, Any]) -> None:
    """One tab-separated file per scanned target; a failed target's and a gone target's file
    is removed, so a list on disk is always its target's last successful scan."""
    if not directory:
        return
    os.makedirs(directory, exist_ok=True)
    for name, result in results.items():
        path = os.path.join(directory, f"{name}.tsv")
        if result is None:
            Path(path).unlink(missing_ok=True)
            continue
        lines = ["\t".join(COLUMNS), *("\t".join(row) for row in result[2])]
        atomic_write(path, "\n".join(lines) + "\n", mode=0o644)
    for entry in os.listdir(directory):
        if entry.endswith(".tsv") and entry.removesuffix(".tsv") not in results:
            Path(directory, entry).unlink(missing_ok=True)


def scan_all(settings: Mapping[str, Any], today: date, runner: Runner = _run,
             clock: Callable[[], float] = time.time) -> tuple[list[Metric], list[str]]:
    """Every pin and every host scanned; the metrics and the targets that failed. A host
    not expected up that was never pulled is no target yet: no success line, no counts."""
    acks = holding(settings["acknowledgements"], today)
    results: dict[str, Any] = {}
    whys: dict[str, str] = {}
    for target in settings["targets"]:
        doc, whys[target["name"]] = scan(settings["grype"], target, ignore_rules(target, acks),
                                         settings["target_timeout_sec"], runner)
        results[target["name"]] = None if doc is None else (*count(doc), clock())
    for host in settings["hosts"]:
        if not expected(host) and inventory_time(host["path"]) is None:
            _log.info("%s: not pulled yet, %s: nothing to scan", host["name"], host["presence"])
            continue
        results[host["name"]], whys[host["name"]] = scan_host(settings, host, acks, runner)
    failed = []
    for name, result in results.items():
        if result is None:
            failed.append(name)
            _log.error("%s: %s", name, whys[name])
        else:
            _log.info("%s: %d finding(s), %d fixable high or critical, inventory of %s", name,
                      sum(result[0].values()), len(result[1]),
                      datetime.fromtimestamp(result[3]).isoformat(timespec="minutes"))
    write_findings(settings["findings_dir"], results)
    presence = {h["name"]: h.get("presence", "always") for h in settings["hosts"]}
    return metrics(db_built(settings["grype"], runner), results, presence), failed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fundament-vuln-scan", description=__doc__)
    parser.add_argument("--settings", required=True, help="the JSON settings file")
    parser.add_argument("--pull", action="store_true",
                        help="pull the hosts' inventories only; their age is the scan's to read")
    args = parser.parse_args(argv)
    journal("fundament-vuln-scan")
    try:
        settings = load_settings(args.settings, SCHEMA)
    except SettingsError as exc:
        _log.error("%s", exc)
        return 1
    if args.pull:
        pull_all(settings)
        return 0
    found, failed = scan_all(settings, date.today())
    write_metrics(settings["metrics_file"], found)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
