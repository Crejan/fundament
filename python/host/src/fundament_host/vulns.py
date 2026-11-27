"""fundament-vuln-scan: Grype over each target, the textfile metrics from its JSON.

Grype matches; this program runs it per target and counts. The site's acknowledgements
are Grype ignore rules while their `until` holds: one past it is dropped on every run, so
expiry waits for no converge, and its findings count as open again. A match Grype ignores
by one of these rules counts as acknowledged; one it ignores on its own counts nowhere. A
target whose scan fails publishes scan_success 0 and no counts, so a failed scan never
reads as clean; a database build time it cannot read is -1.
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
from typing import Any

from .log import journal
from .metrics import Metric, metric, write_metrics
from .process import Result, run
from .settings import SettingsError, load_settings

SCHEMA: dict[str, Any] = {
    "grype": str,  # the pinned binary, absolute
    "metrics_file": str,
    "target_timeout_sec": (int, 1800),
    "targets": (list, []),  # {name, artifact, path}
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
    INVENTORY: "Unix time of the inventory the target's last successful scan read.",
}
# Every rule this program hands Grype carries it: an ignore that is Grype's own is no
# acknowledgement of the site's.
MARK = "fundament: "
ALERTING = frozenset({"high", "critical"})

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
         runner: Runner = _run) -> tuple[dict[str, Any] | None, str]:
    """Grype's JSON document for the target, or None and why. The rules go into a config
    file of their own per run (JSON is YAML), so nothing but this run's rules applies."""
    if not os.path.exists(target["path"]):
        return None, f"{target['path']} is not on the host"
    with tempfile.TemporaryDirectory(prefix="fundament-vuln-") as work:
        config = os.path.join(work, "grype.yaml")
        with open(config, "w", encoding="utf-8") as handle:
            json.dump({"ignore": rules}, handle)
        result = runner([grype, "--config", config, "--output", "json", "--quiet",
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


def _fix(vuln: Mapping[str, Any]) -> str:
    """`available` where Grype names a fixed version, else `none`."""
    fix = vuln.get("fix") or {}
    return "available" if fix.get("state") == "fixed" and fix.get("versions") else "none"


def count(doc: Mapping[str, Any]) -> tuple[dict[tuple[str, ...], int], set[tuple[str, ...]]]:
    """(open counts by (kind, severity, fix, acknowledged), fixable alert rows by (package,
    installed, fixed_in, vuln_id, severity, kev)). A finding is one vulnerability of one
    package version: two files carrying it are one."""
    seen: set[tuple[str, ...]] = set()
    counts: dict[tuple[str, ...], int] = {}
    fixable: set[tuple[str, ...]] = set()
    entries = [(m, "false") for m in doc.get("matches") or []]
    entries += [(m, "true") for m in doc.get("ignoredMatches") or [] if _ours(m)]
    for match, acknowledged in entries:
        vuln, artifact = match.get("vulnerability") or {}, match.get("artifact") or {}
        package, installed = str(artifact.get("name", "")), str(artifact.get("version", ""))
        ident = str(vuln.get("id", ""))
        if (package, installed, ident) in seen:
            continue
        seen.add((package, installed, ident))
        severity = str(vuln.get("severity") or "unknown").lower()
        fix = _fix(vuln)
        key = (str(artifact.get("type") or "unknown"), severity, fix, acknowledged)
        counts[key] = counts.get(key, 0) + 1
        if fix == "available" and severity in ALERTING and acknowledged == "false":
            fixable.add((package, installed, ",".join(vuln["fix"]["versions"]), ident, severity,
                         "true" if _kev(match) else "false"))
    return counts, fixable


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


def metrics(built: float, results: Mapping[str, Any]) -> list[Metric]:
    """`results` is target -> (counts, fixable, scanned at) or None for a failed scan."""
    out = [metric(DB_BUILT, HELP[DB_BUILT], built)]
    for name in sorted(results):
        out.append(metric(SUCCESS, HELP[SUCCESS], results[name] is not None, {"target": name}))
    for name in sorted(results):
        if results[name] is not None:
            out.append(metric(INVENTORY, HELP[INVENTORY], results[name][2], {"target": name}))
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


def scan_all(settings: Mapping[str, Any], today: date, runner: Runner = _run,
             clock: Callable[[], float] = time.time) -> tuple[list[Metric], list[str]]:
    """Every target scanned; the metrics and the targets that failed."""
    acks = holding(settings["acknowledgements"], today)
    results: dict[str, Any] = {}
    failed = []
    for target in settings["targets"]:
        doc, why = scan(settings["grype"], target, ignore_rules(target, acks),
                        settings["target_timeout_sec"], runner)
        if doc is None:
            _log.error("%s: %s", target["name"], why)
            results[target["name"]] = None
            failed.append(target["name"])
            continue
        counts, fixable = count(doc)
        results[target["name"]] = (counts, fixable, clock())
        _log.info("%s: %d finding(s), %d fixable high or critical", target["name"],
                  sum(counts.values()), len(fixable))
    return metrics(db_built(settings["grype"], runner), results), failed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fundament-vuln-scan", description=__doc__)
    parser.add_argument("--settings", required=True, help="the JSON settings file")
    args = parser.parse_args(argv)
    journal("fundament-vuln-scan")
    try:
        settings = load_settings(args.settings, SCHEMA)
    except SettingsError as exc:
        _log.error("%s", exc)
        return 1
    found, failed = scan_all(settings, date.today())
    write_metrics(settings["metrics_file"], found)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
