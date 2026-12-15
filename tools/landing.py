"""The landing set: run the tests a change needs, say which slow groups it left out.

`make check/landing` runs this. The selection is data in tools/landing.toml: a change that
touches the selection, a helper every test shares or the build runs the whole suite, any other
change runs everything but the slow groups whose area it did not touch (a file no test reads, the
`inert` list, touches none). `make check` runs
everything and never reads the file. Standard library only, as the other tools.
"""

from __future__ import annotations

import argparse
import fnmatch
import os
import subprocess
import sys
import time
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RULES = Path(__file__).with_name("landing.toml")
SLOWEST = 10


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


def plan(rules: dict, changed: list[str]) -> tuple[bool, list[str], list[str]]:
    """Whether everything runs, the files to leave out, and the lines that say why."""
    full, joined, left = select(rules, changed)
    if full:
        return True, [], [f"landing: full check ({full} changed)"]
    lines = [f"landing: ran {name} ({path} changed)" for name, path in joined.items()]
    if left:
        lines.append(f"landing: left to the full check: {', '.join(left)}")
    skipped = [path for name in left for path in rules["groups"][name]["tests"]]
    return False, skipped, lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="origin/agent/main",
                        help="the commit the change is checked against")
    parser.add_argument("--paths", nargs="*",
                        help="the changed paths, instead of what git says against --base")
    parser.add_argument("--plan", action="store_true", help="print the plan, run nothing")
    args = parser.parse_args(argv)
    rules = tomllib.loads(RULES.read_text())

    try:
        changed = args.paths if args.paths is not None else changed_paths(args.base)
        everything, skipped, lines = plan(rules, changed)
    except RuntimeError as refusal:
        # Never a narrower run than the change may need.
        everything, skipped = True, []
        lines = [f"landing: full check (the change cannot be read: {refusal})"]
    print("\n".join(lines), flush=True)
    if args.plan:
        return 0

    command = [sys.executable, "-m", "pytest", "-rs", f"--durations={SLOWEST}",
               *(f"--ignore={path}" for path in skipped)]
    load = os.getloadavg()[0]
    started = time.monotonic()
    code = subprocess.run(command, cwd=ROOT, check=False).returncode
    seconds = time.monotonic() - started
    budget = rules["budget_seconds"]
    scope = "full check, no budget" if everything else f"landing set, budget {budget} s"
    over = " OVER" if not everything and seconds > budget else ""
    print(f"landing: wall time {seconds:.1f} s ({scope}){over}; load {load:.1f} at the start, "
          f"{os.cpu_count()} cpus", flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
