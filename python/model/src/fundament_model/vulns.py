"""Vulnerabilities: the product pins the scanner fetches, the hosts whose package inventory it
pulls, the site's acknowledgements (vulnerabilities.yml) and the rows the scanner's binding
hands it.

A pin is read from the resolved params of its role on every host that runs it, so a level
that sets one is what the scanner fetches. The load reads no clock: `fundament check` names
an acknowledgement past its `until` (`expired_lines`), and the scanner drops it on every run.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import urlsplit

from .entities import Site, VulnerabilityAck

FILE = "vulnerabilities.yml"
# An advisory id as a scanner reports it: CVE-2024-1234, GHSA-xxxx-xxxx-xxxx, USN-7000-1.
ADVISORY = re.compile(r"[A-Za-z][A-Za-z0-9]*-[A-Za-z0-9][A-Za-z0-9._:-]*")
# The scanner host's architecture: the prometheus role, beside which it runs, refuses others.
_TRIPLE = "x86_64-unknown-linux-gnu"
_ARCH = "amd64"
# What a host's kernel_hold acknowledges: the fixable findings of its kernel packages. Grype
# takes a package name holding regex characters as a regex anchored at both ends.
KERNEL_PACKAGES = "(linux-image|linux-headers|linux-modules|proxmox-kernel)-.*"
# The read-only account (class managed) the scanner pulls a host's package inventory with,
# and the role that publishes the inventory where the account serves it.
INVENTORY_ACCOUNT = "inventory-pull"
INVENTORY_ROLE = "fundament.observability.package_inventory"
SCAN_ROLE = "fundament.observability.vuln_scan"
# The archive forms the scanner role takes: release_archive's, and the two other pins'.
FORMS = {".tar.gz": "tar.gz", ".bz2": "bz2", ".deb": "deb"}
_SHA256 = re.compile(r"[0-9a-f]{64}")

Value = Callable[[str], Any]  # a resolved option of the pin's role on a host, by name


@dataclass(frozen=True)
class Pin:
    role: str
    members: tuple[str, ...]  # what the unpacked archive must hold (release_archive)
    read: Callable[[Value], tuple[str, str, str]]  # (version, url, sha256)


def _record(option: str) -> Callable[[Value], tuple[str, str, str]]:
    def read(value: Value) -> tuple[str, str, str]:
        pin = value(option)
        return str(pin["version"]), pin["url"], pin["sha256"]
    return read


def _uv(value: Value) -> tuple[str, str, str]:
    version = str(value("host_kit_uv_version"))
    base = value("host_kit_uv_mirror") or value("host_kit_uv_upstream")
    return (version, f"{base}/{version}/uv-{_TRIPLE}.tar.gz",
            value("host_kit_uv_sha256").get(_TRIPLE, ""))


# The URLs below are built as the roles' own tasks build them.
def _keycloak(value: Value) -> tuple[str, str, str]:
    v = str(value("keycloak_version"))
    return (v, f"https://github.com/keycloak/keycloak/releases/download/{v}/keycloak-{v}.tar.gz",
            value("keycloak_sha256"))


def _oauth2_proxy(value: Value) -> tuple[str, str, str]:
    v = str(value("docs_portal_oauth2_version"))
    return (v, "https://github.com/oauth2-proxy/oauth2-proxy/releases/download/"
               f"v{v}/oauth2-proxy-v{v}.linux-{_ARCH}.tar.gz", value("docs_portal_oauth2_sha256"))


def _restic(value: Value) -> tuple[str, str, str]:
    v = str(value("backup_restic_version"))
    return (v, f"https://github.com/restic/restic/releases/download/v{v}/restic_{v}_linux_{_ARCH}.bz2",
            value("backup_restic_sha256").get(_ARCH, ""))


# Artifact -> its pin: what a vulnerabilities.yml target names besides a host.
PINS: dict[str, Pin] = {
    "prometheus": Pin("fundament.observability.prometheus", ("prometheus",),
                      _record("prometheus_release")),
    "alertmanager": Pin("fundament.observability.alertmanager", ("alertmanager",),
                        _record("alertmanager_release")),
    "node_exporter": Pin("fundament.observability.node_exporter", ("node_exporter",),
                         _record("node_exporter_release")),
    "nvidia_gpu_exporter": Pin("fundament.observability.nvidia_gpu_exporter", (),
                               _record("nvidia_gpu_exporter_release")),
    "uv": Pin("fundament.linux.host_kit", ("uv",), _uv),
    "keycloak": Pin("fundament.identity.keycloak", ("bin/kc.sh",), _keycloak),
    "oauth2-proxy": Pin("fundament.edge.docs_portal", ("oauth2-proxy",), _oauth2_proxy),
    "restic": Pin("fundament.storage.backup", (), _restic),
}


def _reader(values: dict[str, Any], role: str) -> Value:
    return lambda option: values[f"{role}.{option}"].value


def pin_problem(url: str, sha256: str) -> str | None:
    if not url.startswith("https://") or not any(url.endswith(s) for s in FORMS):
        return f"{url} is no https URL of a {', '.join(FORMS)} archive"
    if not _SHA256.fullmatch(sha256):
        return f"{sha256!r} is no sha256 of 64 hex digits"
    return None


def active_pins(site: Site) -> list[dict[str, Any]]:
    """Every distinct pin of a role some host runs, in table then host order: {target,
    artifact, version, url, sha256, form, archive, unpacked, members, hosts, problem}. The
    target is the artifact's name, or with its version (and digest) where hosts run two pins
    of it; `archive` is the URL's file name, `unpacked` that name less its form's suffix."""
    from .profile_table import level_values, role_list  # profile_table imports us via bindings

    found: dict[tuple[str, str], dict[str, Any]] = {}
    for name, pin in PINS.items():
        for host in sorted(site.hosts):
            if pin.role not in {e.role for e in role_list(site, host)}:
                continue
            version, url, sha256 = pin.read(_reader(level_values(site, host)[0], pin.role))
            archive = PurePosixPath(urlsplit(url).path).name
            suffix = next((s for s in FORMS if archive.endswith(s)), "")
            row = found.setdefault((name, sha256), {
                "artifact": name, "version": version, "url": url, "sha256": sha256,
                "form": FORMS.get(suffix, ""), "archive": archive,
                "unpacked": archive.removesuffix(suffix) if suffix else archive,
                "members": list(pin.members), "hosts": [],
                "problem": pin_problem(url, sha256)})
            row["hosts"].append(host)
    rows = list(found.values())
    for row in rows:
        same = [r for r in rows if r["artifact"] == row["artifact"]]
        row["target"] = row["artifact"] if len(same) == 1 else f"{row['artifact']}-{row['version']}"
        if sum(r["version"] == row["version"] for r in same) > 1:
            row["target"] += f"-{row['sha256'][:12]}"
    return rows


def inventory_hosts(site: Site) -> list[str]:
    """The hosts whose package inventory the scanner pulls: every unparked host that carries
    the inventory account, so none at a site without a metrics server (no caller)."""
    from .people import account_hosts, command_blocks

    return sorted({h for entry, block in command_blocks(site) for name, acct in block.items()
                   if name == INVENTORY_ACCOUNT for h in account_hosts(site, entry, acct)
                   if not site.hosts[h].parked})


def findings_files(site: Site, host: str) -> list[tuple[str, str]]:
    """Where each scanner lists the host's findings, (scanner, file): the scanner's
    `vuln_scan_findings_dir`, one `<host>.tsv`. None for a host whose inventory no scanner
    pulls. The controller holds no findings: the generated host page names this file."""
    from .bindings import providers_of
    from .profile_table import level_values

    if host not in inventory_hosts(site):
        return []
    out = []
    for scanner in providers_of(site, "prometheus"):
        found = level_values(site, scanner)[0].get(f"{SCAN_ROLE}.vuln_scan_findings_dir")
        if found is not None:
            out.append((scanner, f"{found.value}/{host}.tsv"))
    return out


def _paragraph(text: str) -> str:
    """A reason on one line: no bound string spans a line."""
    return " ".join(text.split())


def acknowledgement_rows(site: Site) -> list[dict[str, Any]]:
    """The scanner's ignore rules: each vulnerabilities.yml entry with its `until`, which the
    scanner compares with its own clock, and per host with a kernel_hold the fixable findings
    of its kernel packages, for as long as the model holds the kernel."""
    rows = [{"id": a.id, "targets": list(a.targets), "package": a.package or "",
             "fix_state": "", "reason": _paragraph(a.reason), "until": a.until.isoformat()}
            for a in site.vulnerabilities]
    for host in sorted(site.hosts):
        hold = site.hosts[host].kernel_hold
        if hold is not None:
            rows.append({"id": "", "targets": [host], "package": KERNEL_PACKAGES,
                         "fix_state": "fixed",
                         "reason": _paragraph(f"kernel_hold {hold['series']}: {hold['reason']}"),
                         "until": ""})
    return rows


def _named(a: VulnerabilityAck) -> str:
    return a.id + (f" for {', '.join(a.targets)}" if a.targets else "")


def expired_lines(site: Site, today: date) -> list[str]:
    """`vulnerabilities.yml: <id> expired on <until>` for each entry past its last day: the
    scanner counts its findings as open again."""
    return [f"{FILE}: {_named(a)} expired on {a.until.isoformat()}"
            for a in site.vulnerabilities if a.until < today]


def active(site: Site, today: date) -> list[VulnerabilityAck]:
    """The entries that hold today, in file order."""
    return [a for a in site.vulnerabilities if a.until >= today]
