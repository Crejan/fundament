"""fundament-vuln-scan: an acknowledgement past its until counts open again, and a failed scan
never reads as clean.

Grype stands in as a function that applies the ignore rules of the config it is handed the
way Grype v0.122.1 does (grype/match/ignore.go): every criterion a rule names must hold, the
id exactly or, with include-aliases, one of the match's related ids.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from fundament_host import vulns
from fundament_host.metrics import parse_metrics, render_metrics
from fundament_host.process import Result

TODAY = date(2026, 11, 27)
# A Go module match reported under its GHSA, the CVE it aliases in CISA's KEV catalogue.
MATCH = {
    "vulnerability": {"id": "GHSA-aaaa-bbbb-cccc", "severity": "High",
                      "fix": {"state": "fixed", "versions": ["0.38.0"]}},
    "relatedVulnerabilities": [{"id": "CVE-2026-1000",
                                "knownExploited": [{"cve": "CVE-2026-1000"}]}],
    "artifact": {"name": "golang.org/x/net", "version": "0.36.0", "type": "go-module"},
}


def _applies(rule: dict, match: dict) -> bool:
    ids = {match["vulnerability"]["id"]}
    if rule.get("include-aliases"):
        ids |= {r["id"] for r in match["relatedVulnerabilities"]}
    return (("vulnerability" not in rule or rule["vulnerability"] in ids)
            and ("package" not in rule or rule["package"]["name"] == match["artifact"]["name"])
            and ("fix-state" not in rule
                 or rule["fix-state"] == match["vulnerability"]["fix"]["state"]))


def grype(failing: dict[str, Result] | None = None):
    def run(argv: list[str], timeout: float) -> Result:
        if argv[1:3] == ["db", "status"]:
            return Result(0, json.dumps({"built": "2026-11-26T03:00:00Z", "valid": True}), "",
                          False, True)
        for name, result in (failing or {}).items():
            if argv[-1].endswith(name):
                return result
        rules = json.loads(Path(argv[argv.index("--config") + 1]).read_text())["ignore"]
        applied = [r for r in rules if _applies(r, MATCH)]
        doc = {"matches": [] if applied else [MATCH],
               "ignoredMatches": [{**MATCH, "appliedIgnoreRules": applied}] if applied else []}
        return Result(0, json.dumps(doc), "", False, True)
    return run


def settings(tmp_path: Path, names: list[str], acknowledgements: list[dict]) -> dict:
    targets = []
    for name in names:
        (tmp_path / name).mkdir(parents=True)
        targets.append({"name": name, "artifact": name, "path": str(tmp_path / name)})
    return {"grype": "/usr/local/lib/fundament-vuln-scan/grype-0.122.1/grype",
            "metrics_file": str(tmp_path / "fundament_vuln.prom"), "target_timeout_sec": 60,
            "targets": targets, "acknowledgements": acknowledgements}


def samples(metrics, name: str, **labels: str) -> list:
    return [m for m in parse_metrics(render_metrics(metrics)) if m.name == name
            and m.value is not None and all(m.labels.get(k) == v for k, v in labels.items())]


def test_expired_acknowledgement_counts_as_open(tmp_path):
    ack = {"id": "CVE-2026-1000", "targets": ["prometheus"], "package": "", "fix_state": "",
           "reason": "Reached only from the admin segment.", "until": TODAY.isoformat()}
    holds = settings(tmp_path / "a", ["prometheus"], [ack])
    found, failed = vulns.scan_all(holds, TODAY, grype())
    assert failed == []
    assert samples(found, vulns.OPEN, target="prometheus", acknowledged="true")[0].value == 1
    assert not samples(found, vulns.OPEN, acknowledged="false")
    assert not samples(found, vulns.FIXABLE)

    expired = settings(tmp_path / "b", ["prometheus"], [{**ack, "until": (
        TODAY - timedelta(days=1)).isoformat()}])
    found, failed = vulns.scan_all(expired, TODAY, grype())
    assert samples(found, vulns.OPEN, target="prometheus", acknowledged="false",
                   vuln_severity="high", fix="available", kind="go-module")[0].value == 1
    assert not samples(found, vulns.OPEN, acknowledged="true")
    (row,) = samples(found, vulns.FIXABLE, target="prometheus")
    assert row.labels == {"target": "prometheus", "package": "golang.org/x/net",
                          "installed": "0.36.0", "fixed_in": "0.38.0",
                          "vuln_id": "GHSA-aaaa-bbbb-cccc", "vuln_severity": "high",
                          "kev": "true"}


def test_failed_scan_never_reads_as_clean(tmp_path):
    names = ["keycloak", "restic", "uv", "prometheus"]
    given = settings(tmp_path, names, [])
    given["targets"].append({"name": "gone", "artifact": "gone", "path": str(tmp_path / "x")})
    failing = {"keycloak": Result(1, "", "db could not be loaded", False, True),
               "restic": Result(124, "", "", True, True),
               "uv": Result(0, "{not json", "", False, True)}
    found, failed = vulns.scan_all(given, TODAY, grype(failing), clock=lambda: 1764200000.0)
    assert sorted(failed) == ["gone", "keycloak", "restic", "uv"]
    for name in failed:
        assert samples(found, vulns.SUCCESS, target=name)[0].value == 0
        for family in (vulns.OPEN, vulns.FIXABLE, vulns.INVENTORY):
            assert not samples(found, family, target=name), (name, family)
    assert samples(found, vulns.SUCCESS, target="prometheus")[0].value == 1
    assert samples(found, vulns.INVENTORY, target="prometheus")[0].value == 1764200000
    assert samples(found, vulns.DB_BUILT)[0].value > 0
