"""The landing set: run the tests a change needs, say which slow groups it left out.

`make check/landing` runs this. The selection is data in tools/landing.toml: a change that
touches the selection, a helper every test shares or the build runs the whole suite, any other
change runs everything but the slow groups whose area it did not touch (a file no test reads, the
`inert` list, touches none). `make check` runs
everything and never reads the file. After the wall time the run prints where its time went (the
seconds before the first test, the slowest files, the slow groups that ran). Standard library
only, as the other tools.
"""

from __future__ import annotations

import argparse
import fnmatch
import os
import subprocess
import sys
import tempfile
import time
import tomllib
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RULES = Path(__file__).with_name("landing.toml")
SLOWEST = 10
SLOWEST_FILES = 5


def matches(path: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)


def select(rules: dict, changed: list[str]) -> tuple[str | None, dict[str, str], list[str]]:
    """The path that makes it a full run (or None), the path that joined each slow group, and
    the groups left to the full check."""
    full = next((path for path in changed if matches(path, rules["full"])), None)
    changed = [path for path in changed if not matches(path, rules["inert"])]
    joined: dict[str, str] = {}
    for name, group in rules["groups"].items():
        hit = next((path for path in changed
                    if matches(path, group["areas"]) or path in group["tests"]), None)
        if hit:
            joined[name] = hit
    return full, joined, [name for name in rules["groups"] if name not in joined]


def git(*args: str) -> str:
    done = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True,
                          check=False)
    if done.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {done.stderr.strip()}")
    return done.stdout


def changed_paths(base: str) -> list[str]:
    """What differs from where the branch left `base`: commits, staged and unstaged edits,
    and files git does not track yet."""
    start = git("merge-base", base, "HEAD").strip()
    tracked = git("diff", "--name-only", start).splitlines()
    new = git("ls-files", "--others", "--exclude-standard").splitlines()
    return sorted(set(tracked) | set(new))


def plan(rules: dict, changed: list[str]) -> tuple[bool, list[str], list[str], list[str]]:
    """Whether everything runs, the files to leave out, the lines that say why, and the slow
    groups that run."""
    full, joined, left = select(rules, changed)
    if full:
        return True, [], [f"landing: full check ({full} changed)"], list(rules["groups"])
    lines = [f"landing: ran {name} ({path} changed)" for name, path in joined.items()]
    if left:
        lines.append(f"landing: left to the full check: {', '.join(left)}")
    skipped = [path for name in left for path in rules["groups"][name]["tests"]]
    return False, skipped, lines, list(joined)


def seconds_per_file(report: Path) -> dict[str, float]:
    """The seconds each test file took in a finished run: the sum of its tests' own durations."""
    per_file: dict[str, float] = defaultdict(float)
    for case in ET.parse(report).getroot().iter("testcase"):
        per_file[case.get("file", case.get("classname", "?"))] += float(case.get("time", 0))
    return per_file


def first_test(mark: Path, launched: float) -> tuple[float, int] | None:
    """The seconds from the launch to the first test's start, and the workers the run had: the
    mark tests/conftest.py writes when the first test starts (none when no test ran)."""
    try:
        started, workers = mark.read_text().split()
    except (OSError, ValueError):
        return None
    return float(started) - launched, int(workers)


def slowest_line(rules: dict, per_file: dict[str, float], ran: list[str],
                 before: tuple[float, int] | None = None) -> str:
    """Where the time went: the seconds before the first test, the slowest files and what each
    slow group that ran cost. The sums are over the workers, so they exceed the wall time of a
    parallel run by about the number of workers."""
    top = sorted(per_file.items(), key=lambda item: -item[1])[:SLOWEST_FILES]
    text = ", ".join(f"{path} {seconds:.1f} s" for path, seconds in top)
    groups = ", ".join(
        f"{name} {sum(per_file.get(path, 0.0) for path in rules['groups'][name]['tests']):.1f} s"
        for name in ran)
    joined = f"; groups that ran: {groups}" if groups else ""
    start = (f"first test after {before[0]:.1f} s of wall time on {before[1]} workers; "
             if before else "")
    return (f"landing: {start}slowest {text}{joined} (sums of the tests' own durations, "
            f"not wall time)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="origin/agent/main",
                        help="the commit the change is checked against")
    parser.add_argument("--paths", nargs="*",
                        help="the changed paths, instead of what git says against --base")
    parser.add_argument("--plan", action="store_true", help="print the plan, run nothing")
    parser.add_argument("--slowest-of", type=Path, metavar="JUNIT_XML",
                        help="print the slowest line of a finished run's report, run nothing")
    parser.add_argument("--before-first-test", nargs=2, type=float, metavar=("SECONDS", "WORKERS"),
                        help="with --slowest-of: the seconds before the first test and the "
                             "workers of that run")
    args = parser.parse_args(argv)
    rules = tomllib.loads(RULES.read_text())

    try:
        changed = args.paths if args.paths is not None else changed_paths(args.base)
        everything, skipped, lines, ran = plan(rules, changed)
    except RuntimeError as refusal:
        # Never a narrower run than the change may need.
        everything, skipped, ran = True, [], list(rules["groups"])
        lines = [f"landing: full check (the change cannot be read: {refusal})"]
    if args.slowest_of:
        before = (args.before_first_test[0], int(args.before_first_test[1])) \
            if args.before_first_test else None
        print(slowest_line(rules, seconds_per_file(args.slowest_of), ran, before))
        return 0
    print("\n".join(lines), flush=True)
    if args.plan:
        return 0

    with tempfile.TemporaryDirectory(prefix="landing-") as scratch:
        report = Path(scratch) / "report.xml"
        mark = Path(scratch) / "first-test"
        command = [sys.executable, "-m", "pytest", "-rs", f"--durations={SLOWEST}",
                   f"--junitxml={report}", "-o", "junit_family=xunit1",
                   *(f"--ignore={path}" for path in skipped)]
        load = os.getloadavg()[0]
        launched = time.time()
        started = time.monotonic()
        env = {**os.environ, "LANDING_FIRST_TEST": str(mark)}
        code = subprocess.run(command, cwd=ROOT, env=env, check=False).returncode
        seconds = time.monotonic() - started
        slowest = (slowest_line(rules, seconds_per_file(report), ran,
                                first_test(mark, launched)) if report.exists()
                   else "landing: slowest unknown (the run left no report)")
    budget = rules["budget_seconds"]
    scope = "full check, no budget" if everything else f"landing set, budget {budget} s"
    over = " OVER" if not everything and seconds > budget else ""
    print(f"landing: wall time {seconds:.1f} s ({scope}){over}; load {load:.1f} at the start, "
          f"{os.cpu_count()} cpus", flush=True)
    print(slowest, flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
