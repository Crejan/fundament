#!/usr/bin/env python3
"""The external collections a release carries, installed by ansible-galaxy (`make
collections/vendor`, `make collections/lock`): the runner's only collection path is the
release's own root, so a controller gets from Galaxy nothing of its own.

    vendor_collections.py lock     resolve fundament.core's galaxy.yml into the lock
    vendor_collections.py install  put the lock's versions under collections/; no network
                                   when they are there already

fundament.core's galaxy.yml is the one home of the ranges, read by ansible-galaxy; the lock
holds what they resolved to, transitive dependencies included. It is JSON, which
ansible-galaxy reads as YAML and this program reads without a parser of its own. Runs on
the dev environment's Python, for `-m ansible`.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COLLECTIONS = ROOT / "collections"
BASE = COLLECTIONS / "ansible_collections"
LOCK = COLLECTIONS / "requirements.lock.json"
PRODUCT = "fundament"
# A proxy may cut a Galaxy response short, which ansible-galaxy does not retry itself.
ATTEMPTS = 20


def galaxy(*args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "ANSIBLE_HOME": str(ROOT / ".cache" / "ansible-home")}
    return subprocess.run([sys.executable, "-m", "ansible", "galaxy", "collection", *args],
                          cwd=ROOT, env=env, capture_output=True, text=True, check=False)


def galaxy_retried(*args: str, fresh: Path | None = None) -> None:
    """`fresh`: emptied before each attempt. A failed install of a collection leaves it behind
    without its dependencies, and the next attempt calls that nothing to do, exit 0."""
    for attempt in range(1, ATTEMPTS + 1):
        if fresh is not None:
            shutil.rmtree(fresh, ignore_errors=True)
        done = galaxy(*args)
        if done.returncode == 0:
            return
        print(f"ansible-galaxy failed, attempt {attempt} of {ATTEMPTS}", file=sys.stderr)
    tail = "\n".join(done.stderr.strip().splitlines()[-3:])
    sys.exit(f"ansible-galaxy collection {args[0]} failed {ATTEMPTS} times; it needs "
             f"galaxy.ansible.com and its download host:\n{tail}")


def installed(path: Path) -> dict[str, str]:
    """name -> version of the external collections under `path`, from ansible-galaxy."""
    done = galaxy("list", "-p", str(path), "--format", "json")
    if done.returncode != 0:  # it exits non-zero on a path without any collection
        return {}
    found: dict[str, str] = {}
    for rows in json.loads(done.stdout or "{}").values():
        found.update({n: r["version"] for n, r in rows.items()
                      if not n.startswith(f"{PRODUCT}.")})
    return found


def clear() -> None:
    for path in BASE.iterdir():
        if path.name != PRODUCT:
            shutil.rmtree(path) if path.is_dir() else path.unlink()


def lock() -> int:
    (ROOT / ".cache").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / ".cache") as tmp:
        tree = Path(tmp) / "tree"
        galaxy_retried("install", str(BASE / PRODUCT / "core"), "-p", str(tree), fresh=tree)
        found = installed(tree)
    rows = [{"name": n, "version": v} for n, v in sorted(found.items())]
    LOCK.write_text(json.dumps({"collections": rows}, indent=2) + "\n", encoding="utf-8")
    print("\n".join(f"locked {n} {v}" for n, v in sorted(found.items())))
    return install()


def install() -> int:
    want = {r["name"]: r["version"] for r in json.loads(LOCK.read_text())["collections"]}
    if installed(COLLECTIONS) != want:
        clear()
        galaxy_retried("install", "--no-deps", "-r", str(LOCK), "-p", str(COLLECTIONS))
    have = installed(COLLECTIONS)
    if have != want:
        sys.exit(f"the release's collections are {have}, the lock says {want}")
    print("\n".join(f"vendored {n} {v}" for n, v in sorted(have.items())))
    return 0


def main(argv: list[str]) -> int:
    verbs = {"lock": lock, "install": install}
    if len(argv) != 1 or argv[0] not in verbs:
        sys.exit("usage: vendor_collections.py lock|install")
    return verbs[argv[0]]()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
