"""The distribution: no runtime dependency, the entry point, and a reproducible wheel."""

from __future__ import annotations

import os
import shutil
import subprocess
import tomllib
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HOST = ROOT / "python" / "host"


def _uv_env() -> dict[str, str]:
    env = dict(os.environ)
    env.setdefault("UV_CACHE_DIR", str(ROOT / ".cache" / "uv"))
    return env


def _build(out: Path) -> Path:
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv is not on PATH")
    # Without isolation the backend is the dev environment's hatchling, pinned by the lock.
    subprocess.run([uv, "build", "--wheel", "--no-build-isolation", "--out-dir", str(out),
                    str(HOST)], check=True, capture_output=True, env=_uv_env(), cwd=ROOT)
    wheels = list(out.glob("*.whl"))
    assert len(wheels) == 1, wheels
    return wheels[0]


@pytest.fixture(scope="module")
def wheel(tmp_path_factory) -> Path:
    return _build(tmp_path_factory.mktemp("wheel"))


def test_pyproject_contract():
    project = tomllib.loads((HOST / "pyproject.toml").read_text())["project"]
    assert project["name"] == "fundament-host"
    assert project["dependencies"] == []
    assert project["requires-python"] == ">=3.12"
    assert project["scripts"] == {
        "fundament-host-selftest": "fundament_host.selftest:main",
        "fundament-updates-collect": "fundament_host.updates.collect:main",
        "fundament-restart-pass": "fundament_host.updates.restart:main",
        "fundament-disk-unseal": "fundament_host.disks:main",
        "fundament-krb-sync": "fundament_host.identity.sync:main",
        "fundament-approval-directory": "fundament_host.approval_directory:main",
        "fundament-approval-directory-age": "fundament_host.approval_directory:age_main",
        "fundament-job-metric": "fundament_host.jobmetric:main",
        "fundament-vuln-scan": "fundament_host.vulns:main",
        "fundament-package-inventory": "fundament_host.package_inventory:main",
        "fundament-backup": "fundament_host.backup_engines.cli:main",
        "fundament-nfsd-exporter": "fundament_host.nfsd:main",
        "fundament-listener-check": "fundament_host.listeners:main",
        "fundament-scratch-quota": "fundament_host.scratch:quota_main",
        "fundament-scratch-exporter": "fundament_host.scratch:exporter_main",
        "fundament-dns-zone-sync": "fundament_host.dns_zone.sync:main",
        "fundament-dns-source-static": "fundament_host.dns_zone.static:main",
        "fundament-dns-source-verda": "fundament_host.dns_zone.verda:main",
        "fundament-cert-receive": "fundament_host.cert_receive:main",
        "fundament-anchor-sync": "fundament_host.anchor:sync_main",
        "fundament-anchor-apply": "fundament_host.anchor:apply_main",
        "fundament-cert-expiry": "fundament_host.certs:expiry_main",
        "fundament-ca-revoke": "fundament_host.certs:revoke_main",
        "fundament-ca-sign": "fundament_host.certs:sign_main",
        "fundament-ikev2-crl": "fundament_host.ikev2_crl:main",
        "fundament-wg-reresolve": "fundament_host.wg_reresolve:main",
        "fundament-nic-tune": "fundament_host.nictune:main",
        "fundament-seat-command": "fundament_host.seat_command:main",
        "fundament-place-dcv": "fundament_host.place_dcv:main",
        "fundament-ptp-offset": "fundament_host.ptpprobe:main"}


def test_wheel_has_no_requires_dist(wheel):
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    assert wheel.name == f"fundament_host-{version}-py3-none-any.whl"
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        metadata = archive.read(f"fundament_host-{version}.dist-info/METADATA").decode()
    assert "Requires-Dist:" not in metadata
    assert "Requires-Python: >=3.12" in metadata
    assert "fundament_host/updates/collect.py" in names
    assert not any(".venv" in name or "__pycache__" in name for name in names)


def test_wheel_is_reproducible(wheel, tmp_path):
    again = _build(tmp_path / "again")
    assert again.read_bytes() == wheel.read_bytes()
