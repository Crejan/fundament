"""The booking host syncs the role's lock; the tests run on the workspace's."""

import pathlib
import tomllib

ROOT = pathlib.Path(__file__).resolve().parents[2]
HOST_LOCK = ROOT / "collections/ansible_collections/fundament/cloud/roles/booking/files/env/uv.lock"


def _packages(lock):
    found = {}
    for package in tomllib.loads(lock.read_text())["package"]:
        found.setdefault(package["name"], []).append(package)
    return found


def _direct(package):
    return sorted(package["metadata"]["requires-dist"], key=lambda r: r["name"])


def test_booking_host_environment_equals_the_tested_one():
    tested, host = _packages(ROOT / "uv.lock"), _packages(HOST_LOCK)
    [environment] = host.pop("fundament-booking-env")
    [booking] = tested["fundament-booking"]
    remedy = "run `make booking/lock`"
    # The same direct pins and one version of every package give the same set.
    assert _direct(environment) == _direct(booking), (
        f"files/env/pyproject.toml pins what python/booking pins; then {remedy}")
    versions = {name: {p["version"] for p in entries} for name, entries in host.items()}
    expected = {name: {p["version"] for p in tested.get(name, [])} for name in host}
    assert versions == expected, remedy
