"""The pending-update collector: four gauges per host, one program for both families.

Cache-only and lock-free: it runs on the collector schedule beside the updater and must
neither take the package lock nor refresh metadata (updates trap 8). A value it cannot
determine is -1, never 0, so a parse miss never reads as "no updates" (trap 7).
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

from ..files import atomic_write
from ..metrics import Metric, metric, render_metrics
from ..process import Result, run, which

UNKNOWN = -1
PENDING = "fundament_updates_pending"
SECURITY = "fundament_security_updates_pending"
REBOOT = "fundament_reboot_required"
LAST = "fundament_last_package_transaction_timestamp"
TIMEOUT_SEC = 120.0
# Ubuntu's notifier: the last line of its output is exactly `<updates>;<security>`.
APT_CHECK = "/usr/lib/update-notifier/apt-check"
_APT_CHECK_LINE = re.compile(r"(?P<all>[0-9]+);(?P<security>[0-9]+)")
# `Inst <pkg> [<old>] (<new> <origin>[, <origin>...] [<arch>])`: security is read in the
# origin field only, never in a package name.
_INST = re.compile(r"Inst (?P<pkg>\S+)(?: \[[^\]]*\])? \((?P<version>\S+) "
                   r"(?P<origins>[^\[\)]*?)(?: \[[^\]]*\])?\).*")
_DNF_ROW = re.compile(r"(?P<pkg>\S+\.\S+)\s+(?P<version>\S+)\s+(?P<repo>\S+)")
REBOOT_FLAG = "/var/run/reboot-required"
APT_STAMPS = ("/var/lib/apt/periodic/upgrade-stamp",
              "/var/log/unattended-upgrades/unattended-upgrades.log")
DNF_LOG = "/var/log/dnf.rpm.log"
FAMILY_MARKS = {"apt": "/usr/bin/dpkg", "dnf": "/usr/bin/rpm"}

Runner = Callable[[list[str]], Result]


def _run(argv: list[str]) -> Result:
    return run(argv, timeout=TIMEOUT_SEC)


def parse_apt_check(result: Result) -> tuple[int, int]:
    """(pending, security) from apt-check, which writes its answer to stderr."""
    if not result.ok:
        return UNKNOWN, UNKNOWN
    lines = [ln.strip() for ln in (result.stdout + "\n" + result.stderr).splitlines()
             if ln.strip()]
    found = _APT_CHECK_LINE.fullmatch(lines[-1]) if lines else None
    if found is None:
        return UNKNOWN, UNKNOWN
    return int(found["all"]), int(found["security"])


def parse_apt_simulation(result: Result) -> tuple[int, int]:
    """(pending, security) from a simulated dist-upgrade's `Inst` lines."""
    if not result.ok:
        return UNKNOWN, UNKNOWN
    pending = security = 0
    for line in result.stdout.splitlines():
        if not line.startswith("Inst "):
            continue
        found = _INST.fullmatch(line.rstrip())
        if found is None:
            return UNKNOWN, UNKNOWN  # a line of a shape we do not know: cannot tell
        pending += 1
        if "security" in found["origins"].lower():
            security += 1
    return pending, security


def parse_dnf(result: Result) -> int:
    """Updates `dnf check-update` lists: rc 0 none, rc 100 some, anything else unknown;
    the obsoletes section that follows the list is not counted."""
    if not result.started or result.timed_out or result.returncode not in (0, 100):
        return UNKNOWN
    if result.returncode == 0:
        return 0
    count = 0
    for line in result.stdout.splitlines():
        text = line.strip()
        if text.startswith("Obsoleting"):
            break
        if _DNF_ROW.fullmatch(text):
            count += 1
    return count if count else UNKNOWN  # rc 100 with nothing parsed: a shape we missed


def _sort(versions: list[str]) -> Result:
    return run(["linux-version", "sort"], input="".join(f"{v}\n" for v in versions),
               timeout=TIMEOUT_SEC)


def newer_kernel(running: str, boot: Path,
                 sort: Callable[[list[str]], Result] = _sort) -> bool | None:
    """Whether the newest installed kernel under `boot` is not the running one, ordered by
    `linux-version sort` (linux-base, which every kernel package depends on); a host
    without kernels of its own (a container) has none newer (updates trap 21); None when
    the order cannot be told."""
    installed = [p.name.removeprefix("vmlinuz-") for p in boot.glob("vmlinuz-*")]
    if not installed:
        return False
    result = sort(installed)
    ordered = result.stdout.split() if result.ok else []
    if sorted(ordered) != sorted(installed):
        print("cannot order the installed kernels: linux-version sort "
              f"{'is missing (install linux-base)' if not result.started else 'failed'}",
              file=sys.stderr)
        return None
    return ordered[-1] != running


def _mtime(paths: tuple[str, ...]) -> float:
    for path in paths:
        try:
            return os.stat(path).st_mtime
        except OSError:
            continue
    return UNKNOWN


def collect_apt(runner: Runner = _run, *, apt_check: str = APT_CHECK, apt_get: str = "apt-get",
                reboot_flag: str = REBOOT_FLAG, boot: Path = Path("/boot"),
                running: str | None = None, stamps: tuple[str, ...] = APT_STAMPS,
                ) -> dict[str, float]:
    if os.access(apt_check, os.X_OK):
        pending, security = parse_apt_check(runner([apt_check]))
    else:
        pending, security = parse_apt_simulation(runner(
            [apt_get, "-s", "-o", "Debug::NoLocking=true", "-o", "APT::Get::Show-Versions=0",
             "dist-upgrade"]))
    newer = os.path.exists(reboot_flag) or newer_kernel(running or os.uname().release, boot)
    reboot = UNKNOWN if newer is None else int(newer)
    return {PENDING: pending, SECURITY: security, REBOOT: reboot, LAST: _mtime(stamps)}


def collect_dnf(runner: Runner = _run, *, dnf: str = "dnf",
                needs_restarting: str = "needs-restarting", log: str = DNF_LOG,
                ) -> dict[str, float]:
    pending = parse_dnf(runner([dnf, "-q", "-C", "check-update"]))
    security = parse_dnf(runner([dnf, "-q", "-C", "--security", "check-update"]))
    if pending == 0 and security == UNKNOWN:
        security = 0  # nothing pending at all: none of it is security
    result = runner([needs_restarting, "-r"])
    reboot = UNKNOWN
    if result.started and not result.timed_out and result.returncode in (0, 1):
        reboot = result.returncode
    return {PENDING: pending, SECURITY: security, REBOOT: reboot, LAST: _mtime((log,))}


HELP = {
    PENDING: "Package updates pending; -1 when it could not be determined.",
    SECURITY: "Security updates pending; -1 when it could not be determined.",
    REBOOT: "1 when a reboot is required, 0 when not, -1 when it could not be determined.",
    LAST: "Unix time of the last package transaction; -1 when unknown.",
}


def metrics(values: Mapping[str, float]) -> list[Metric]:
    return [metric(name, HELP[name], values[name]) for name in (PENDING, SECURITY, REBOOT, LAST)]


def write(path: str, values: Mapping[str, float]) -> bool:
    """Write the gauges when their text differs; True when written."""
    text = render_metrics(metrics(values))
    try:
        if Path(path).read_text(encoding="utf-8") == text:
            return False
    except OSError:
        pass
    atomic_write(path, text, mode=0o644)
    return True


def detect_family(marks: Mapping[str, str] = FAMILY_MARKS) -> str | None:
    found = [family for family, mark in marks.items() if os.path.exists(mark)]
    return found[0] if len(found) == 1 else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fundament-updates-collect", description=__doc__)
    parser.add_argument("--family", choices=sorted(FAMILY_MARKS),
                        help="the package manager; detected from dpkg and rpm when absent")
    parser.add_argument("--out", required=True, help="the textfile to write")
    args = parser.parse_args(argv)
    family = args.family or detect_family()
    if family is None:
        marks = ", ".join(FAMILY_MARKS.values())
        print(f"cannot tell the package family: exactly one of {marks} must exist; "
              "name it with --family", file=sys.stderr)
        return 2
    if family == "apt":
        values = collect_apt(apt_get=which("apt-get") or "apt-get")
    else:
        values = collect_dnf(dnf=which("dnf") or "dnf",
                             needs_restarting=which("needs-restarting") or "needs-restarting")
    verdict = "wrote" if write(args.out, values) else "unchanged"
    print(f"{verdict} pending={values[PENDING]:g} security={values[SECURITY]:g} "
          f"reboot={values[REBOOT]:g}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
