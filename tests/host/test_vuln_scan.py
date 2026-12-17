"""fundament-vuln-scan: an acknowledgement past its until counts open again, a failed scan
never reads as clean, a fix only Ubuntu Pro carries raises no alert, a stale or missing
inventory of a host expected up never reads as clean, a host up only now and then fails
nothing before its first pull, and a pull through a hop carries its key.

Grype stands in as a function that applies the ignore rules of the config it is handed the
way Grype v0.122.1 does (grype/match/ignore.go): every criterion a rule names must hold, the
id exactly or, with include-aliases, one of the match's related ids; and that answers a run
with the config's `fix-channel.ubuntu-esm.apply` set as Grype's dpkg matcher does
(grype/matcher/dpkg/ubuntu_esm.go): `never` gives the archive's view, `always` adds the ESM
fixes.
"""

from __future__ import annotations

import json
import os
import time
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
            "findings_dir": str(tmp_path / "findings"), "targets": targets, "hosts": [],
            "pull": {}, "acknowledgements": acknowledgements}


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


# A host's inventory as fundament-package-inventory publishes it and the pull mirrors it.
def inventory(root: Path, stamped: float) -> None:
    for rel, text in (("etc/os-release", "ID=example\n"),
                      ("var/lib/dpkg/status", "Package: libexample1\n")):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
        os.utime(root / rel, (stamped, stamped))


def package(name: str, vuln_id: str, fix: dict) -> dict:
    return {"vulnerability": {"id": vuln_id, "severity": "High", "fix": fix},
            "relatedVulnerabilities": [{"id": vuln_id, "knownExploited": [{"cve": vuln_id}]}],
            "artifact": {"name": name, "version": "1.0-1", "type": "deb"}}


def db_status() -> Result:
    return Result(0, json.dumps({"built": "2026-11-26T03:00:00Z"}), "", False, True)


def host_settings(tmp_path: Path, names: list[str]) -> dict:
    given = settings(tmp_path, [], [])
    given["hosts"] = [{"name": n, "path": str(tmp_path / "inventories" / n),
                       "host": f"{n}.example.org", "port": 22, "user": "inventory-pull"}
                      for n in names]
    given["pull"] = {"key": "/root/.ssh/id_inventory_pull",
                     "known_hosts": "/root/.ssh/known_hosts_inventory_pull"}
    return given


def test_esm_only_fix_raises_no_alert(tmp_path):
    """Q2 a, no Ubuntu Pro: a fix only Grype's ESM channel carries is fix="esm", counted and
    listed, never a fixable_info row whatever its severity or KEV; a fix the archive carries
    alerts as before."""
    archive = package("libmain1", "CVE-2026-2000", {"state": "fixed", "versions": ["1.0-2"]})
    universe = {"never": package("libuniverse1", "CVE-2026-3000", {"state": "wont-fix"}),
                "always": package("libuniverse1", "CVE-2026-3000",
                                  {"state": "fixed", "versions": ["1.0-1+esm1"]})}

    def run(argv: list[str], timeout: float) -> Result:
        if argv[1:3] == ["db", "status"]:
            return db_status()
        config = json.loads(Path(argv[argv.index("--config") + 1]).read_text())
        channel = config["fix-channel"]["ubuntu-esm"]["apply"]
        doc = {"distro": {"name": "ubuntu", "version": "24.04"},
               "matches": [archive, universe[channel]], "ignoredMatches": []}
        return Result(0, json.dumps(doc), "", False, True)

    given = host_settings(tmp_path, ["web"])
    inventory(Path(given["hosts"][0]["path"]), 1764200000.0)
    found, failed = vulns.scan_all(given, TODAY, run)
    assert failed == []
    assert samples(found, vulns.OPEN, target="web", fix="esm", kind="deb")[0].value == 1
    assert samples(found, vulns.OPEN, target="web", fix="available")[0].value == 1
    assert [r.labels["vuln_id"] for r in samples(found, vulns.FIXABLE)] == ["CVE-2026-2000"]
    listed = (tmp_path / "findings" / "web.tsv").read_text().splitlines()
    assert "CVE-2026-3000\thigh\tlibuniverse1\t1.0-1\tesm\t1.0-1+esm1\tfalse" in listed


def test_stale_inventory_never_reads_as_clean(tmp_path):
    """A host's inventory time is when its collector last stamped the files, never when the
    scan read them: a pull that fails leaves the old tree, which reads as old. A host never
    pulled fails its scan: no counts, no inventory time, no findings list."""
    stamped = float(int(time.time()) - 3 * 86400)
    given = host_settings(tmp_path, ["stale", "never"])
    inventory(Path(given["hosts"][0]["path"]), stamped)
    pulls: list[list[str]] = []

    def run(argv: list[str], timeout: float) -> Result:
        if argv[0] == "/usr/bin/rsync":
            pulls.append(argv)
            return Result(255, "", "ssh: connect to host: Connection timed out", False, True)
        if argv[1:3] == ["db", "status"]:
            return db_status()
        doc = {"distro": {"name": "debian", "version": "13"}, "ignoredMatches": [],
               "matches": [package("libold1", "CVE-2026-4000", {"state": "not-fixed"})]}
        return Result(0, json.dumps(doc), "", False, True)

    assert vulns.pull_all(given, run) == ["stale", "never"]
    # Written beside and renamed, so a scan never reads half a file; the collector's own temp
    # files stay on the host.
    assert pulls and all("--inplace" not in argv and "--exclude=.fundament-*" in argv
                         for argv in pulls)
    found, failed = vulns.scan_all(given, TODAY, run)
    assert failed == ["never"]
    assert samples(found, vulns.INVENTORY, target="stale")[0].value == stamped
    assert samples(found, vulns.OPEN, target="stale", fix="none")[0].value == 1
    assert samples(found, vulns.SUCCESS, target="never")[0].value == 0
    for family in (vulns.OPEN, vulns.FIXABLE, vulns.INVENTORY):
        assert not samples(found, family, target="never"), family
    assert not (tmp_path / "findings" / "never.tsv").exists()


def test_a_missing_inventory_of_an_ephemeral_host_is_no_failure(tmp_path):
    """A host up only now and then that was never pulled is no target yet: no success line, no
    counts. One pulled long ago is scanned on what it has, its inventory time labelled with its
    presence, which the rule pack leaves out of the stale clause; an always-present host never
    pulled still fails."""
    stamped = float(int(time.time()) - 40 * 86400)
    given = host_settings(tmp_path, ["builder", "seat", "core"])
    for host, presence in zip(given["hosts"], ("ephemeral", "on-demand", "always"), strict=True):
        host["presence"] = presence
    inventory(Path(given["hosts"][1]["path"]), stamped)

    def run(argv: list[str], timeout: float) -> Result:
        if argv[1:3] == ["db", "status"]:
            return db_status()
        doc = {"distro": {"name": "debian", "version": "13"}, "ignoredMatches": [],
               "matches": [package("libold1", "CVE-2026-4000", {"state": "not-fixed"})]}
        return Result(0, json.dumps(doc), "", False, True)

    found, failed = vulns.scan_all(given, TODAY, run)
    assert failed == ["core"]
    for family in (vulns.SUCCESS, vulns.OPEN, vulns.INVENTORY):
        assert not samples(found, family, target="builder"), family
    assert samples(found, vulns.SUCCESS, target="seat")[0].value == 1
    (age,) = samples(found, vulns.INVENTORY, target="seat")
    assert (age.value, age.labels["presence"]) == (stamped, "on-demand")
    assert samples(found, vulns.SUCCESS, target="core")[0].value == 0


def test_the_pull_trusts_no_host_key_but_the_committed_half(tmp_path):
    """The pull's ssh, and its hop's, read no ssh_config and no global known hosts, and trust the
    job's own known_hosts under each model name. Through a parent it is a ProxyCommand with the
    job's own key, known_hosts and timeouts: ProxyJump would hand the hop neither."""
    given = host_settings(tmp_path, ["guest"])
    given["hosts"][0] |= {"host": "198.51.100.10",
                          "jump": {"name": "hv1", "host": "hv1.example.org", "port": 22,
                                   "user": "inventory-pull"}}
    pulls: list[list[str]] = []

    def run(argv: list[str], timeout: float) -> Result:
        pulls.append(argv)
        return Result(0, "", "", False, True)

    assert vulns.pull_all(given, run) == []
    (argv,) = pulls
    shell = argv[argv.index("-e") + 1]
    assert argv[-2] == "inventory-pull@198.51.100.10:/"
    assert shell.count("-i /root/.ssh/id_inventory_pull") == 2
    assert shell.count("UserKnownHostsFile=/root/.ssh/known_hosts_inventory_pull") == 2
    assert shell.count("-F none") == 2 and shell.count("GlobalKnownHostsFile=/dev/null") == 2
    assert shell.endswith('-W %h:%p inventory-pull@hv1.example.org"')
    # Strict, each hop under its model name: a re-created host at the same address is trusted
    # by its committed key and by nothing it presents first.
    assert shell.count("StrictHostKeyChecking=yes") == 2 and "accept-new" not in shell
    assert shell.count("HostKeyAlias=guest") == 1 and shell.count("HostKeyAlias=hv1") == 1
    assert '-o "ProxyCommand=/usr/bin/ssh -F none -i ' in shell
