"""The restart pass after every unattended transaction (`programs.md` 3.2).

Asks what still runs on replaced binaries (`needs-restarting -s` on dnf, needrestart's
batch mode on apt), skips excluded and inactive units, restarts the configured stack as
one through its own command and every other unit singly. A security erratum can break a
running service without stopping it (updates trap 1); restarting dbus, systemd's units or
auditd takes the host with it (trap 2). Exit 1 when any restart failed, or when the
source answered nothing it could parse: the unit's failure is the alert.
"""

from __future__ import annotations

import argparse
import fnmatch
import logging
import re
import sys
from collections.abc import Mapping
from typing import Any

from ..log import journal
from ..process import Result, run
from ..settings import SettingsError, load_settings

SCHEMA: dict[str, Any] = {
    "source": str,  # needs-restarting or needrestart
    "exclude": (list, []),  # fnmatch patterns never restarted, added to EXCLUDE_FLOOR
    "stack": (list, []),  # fnmatch patterns restarted as one through stack_command
    "stack_command": (list, []),  # argv, its first word absolute
    "stack_timeout_sec": (int, 300),
    "unit_timeout_sec": (int, 90),
}
SOURCES = ("needs-restarting", "needrestart")
# Never restarted, whatever the settings say: dbus, systemd's units and auditd take the
# host with them (updates trap 2); the updaters and the pass would restart themselves; a stop
# of lxcfs unmounts the /proc and /sys views that running containers bind, where its package
# reloads it. The role writes the same floor; this one holds a settings file without it.
EXCLUDE_FLOOR = ("dbus*", "systemd-*", "auditd*", "unattended-upgrades*", "apt-daily*",
                 "dnf-automatic*", "fundament-restart-pass*", "lxcfs*")
QUERY_TIMEOUT_SEC = 300.0
# A unit token anywhere on a line: both output forms of needs-restarting carry one, a
# header carries none.
_UNIT = re.compile(r"[A-Za-z0-9@:._\\-]+\.service")
_NEEDRESTART = re.compile(r"NEEDRESTART-SVC: (?P<unit>[A-Za-z0-9@:._\\-]+\.service)")

_log = logging.getLogger("fundament-restart-pass")


class Pass:
    """The binaries one pass runs; main binds them over the system path."""

    def __init__(self, binaries: Mapping[str, str] | None = None) -> None:
        self.binaries = {"systemctl": "systemctl", "needs-restarting": "needs-restarting",
                         "needrestart": "needrestart", **(binaries or {})}

    def run(self, argv: list[str], timeout: float) -> Result:
        return run([self.binaries.get(argv[0], argv[0]), *argv[1:]], timeout=timeout)


def check_settings(settings: Mapping[str, Any]) -> list[str]:
    problems = []
    if settings["source"] not in SOURCES:
        problems.append(f"source {settings['source']!r} is not one of {', '.join(SOURCES)}")
    for key in ("exclude", "stack", "stack_command"):
        if not all(isinstance(v, str) and v for v in settings[key]):
            problems.append(f"{key}: a list of non-empty strings")
    command = settings["stack_command"]
    if settings["stack"] and not command:
        problems.append("stack patterns without a stack_command")
    if command and not str(command[0]).startswith("/"):
        problems.append(f"stack_command {command[0]!r}: the program is an absolute path")
    for key in ("stack_timeout_sec", "unit_timeout_sec"):
        if settings[key] <= 0:
            problems.append(f"{key}: positive seconds")
    return problems


def units_needing_restart(result: Result, source: str) -> list[str] | None:
    """The units the source names, deduplicated in order; None when it answered nothing
    parseable and failed (cannot tell). Its exit code alone is no signal: non-zero has
    meant "something needs restarting"."""
    if not result.started or result.timed_out:
        return None
    found: list[str] = []
    for line in result.stdout.splitlines():
        if source == "needrestart":
            hit = _NEEDRESTART.fullmatch(line.strip())
            names = [hit["unit"]] if hit else []
        else:
            names = _UNIT.findall(line)
        found += [n for n in names if n not in found]
    if not found and result.returncode != 0:
        return None
    return found


def _matches(unit: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(unit, p) for p in patterns)


def restart(settings: Mapping[str, Any], runner: Pass) -> int:
    source = settings["source"]
    query = ["needs-restarting", "-s"] if source == "needs-restarting" else [
        "needrestart", "-b", "-r", "l"]
    units = units_needing_restart(runner.run(query, QUERY_TIMEOUT_SEC), source)
    if units is None:
        _log.error("%s answered nothing parseable; cannot tell what needs a restart",
                   source)
        return 1
    stack: list[str] = []
    single: list[str] = []
    for unit in units:
        if _matches(unit, [*EXCLUDE_FLOOR, *settings["exclude"]]):
            _log.info("%s: excluded, not restarted", unit)
            continue
        if not runner.run(["systemctl", "is-active", "--quiet", unit],
                          settings["unit_timeout_sec"]).ok:
            _log.info("%s: not active, not started", unit)  # restart would start it
            continue
        (stack if _matches(unit, settings["stack"]) else single).append(unit)
    failed = 0
    if stack:
        result = runner.run(list(settings["stack_command"]), settings["stack_timeout_sec"])
        if result.ok:
            _log.info("stack restarted as one for %s", ", ".join(stack))
        else:
            failed += 1
            _log.error("stack restart for %s failed (exit %s%s)", ", ".join(stack),
                       result.returncode, ", timed out" if result.timed_out else "")
    for unit in single:
        result = runner.run(["systemctl", "restart", unit], settings["unit_timeout_sec"])
        if result.ok:
            _log.info("%s: restarted, it ran on replaced binaries", unit)
        else:
            failed += 1
            _log.error("%s: restart failed (exit %s%s)", unit, result.returncode,
                       ", timed out" if result.timed_out else "")
    if not units:
        _log.info("nothing runs on replaced binaries")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fundament-restart-pass", description=__doc__)
    parser.add_argument("--settings", required=True, help="the JSON settings file")
    args = parser.parse_args(argv)
    journal("fundament-restart-pass")
    try:
        settings = load_settings(args.settings, SCHEMA)
    except SettingsError as exc:
        _log.error("%s", exc)
        return 1
    if problems := check_settings(settings):
        for problem in problems:
            _log.error("%s: %s", args.settings, problem)
        return 1
    return restart(settings, Pass())


if __name__ == "__main__":
    sys.exit(main())
