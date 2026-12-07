#!/usr/bin/env python3
"""The external collections a release carries, installed by ansible-galaxy (`make
collections/vendor`, `make collections/lock`): the runner's only collection path is the
release's own root, so a controller gets from Galaxy nothing of its own.

    vendor_collections.py lock     resolve fundament.core's galaxy.yml into the lock
    vendor_collections.py install  put the lock's versions under collections/; no network
                                   when they are there already

An install goes into a staging tree under .cache/ and replaces the vendored collections only
when every collection of the lock installed there: a Galaxy failure through a proxy leaves the
old tree in place, and the converge keeps its collections.

The tarballs come from `ansible-galaxy collection download` into a cache all worktrees of the
repository share (`.cache/galaxy/<lock digest>` beside the git common directory), once per
lock; every worktree installs from there with `--offline`. Galaxy through a proxy is slow and
cuts downloads short, so a fresh worktree should not fetch the same tarballs again.

fundament.core's galaxy.yml is the one home of the ranges, read by ansible-galaxy; the lock
holds what they resolved to, transitive dependencies included. It is JSON, which
ansible-galaxy reads as YAML and this program reads without a parser of its own. Runs on
the dev environment's Python, for `-m ansible` and `fundament_cli`.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from fundament_cli.utf8 import utf8_env

ROOT = Path(__file__).resolve().parents[1]
COLLECTIONS = ROOT / "collections"
BASE = COLLECTIONS / "ansible_collections"
LOCK = COLLECTIONS / "requirements.lock.json"
PRODUCT = "fundament"


def shared_cache() -> Path:
    """`.cache/galaxy` of the main checkout: the git common directory is shared by every
    worktree. Outside a git checkout, this checkout's own `.cache/galaxy`."""
    done = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--path-format=absolute",
                           "--git-common-dir"], capture_output=True, text=True, check=False)
    home = Path(done.stdout.strip()).parent if done.returncode == 0 else ROOT
    return home / ".cache" / "galaxy"


SHARED = shared_cache()
# A proxy may cut a Galaxy response short, which ansible-galaxy does not retry itself.
ATTEMPTS = 20


def galaxy(*args: str) -> subprocess.CompletedProcess:
    env = utf8_env({**os.environ, "ANSIBLE_HOME": str(ROOT / ".cache" / "ansible-home")})
    done = subprocess.run([sys.executable, "-m", "ansible", "galaxy", "collection", *args],
                          cwd=ROOT, env=env, capture_output=True, text=True, check=False)
    # Ansible's refusals to start at all (locale, blocking I/O, Python's version).
    refused = [line for line in done.stderr.splitlines() if line.startswith("ERROR: Ansible ")]
    if done.returncode != 0 and refused:
        sys.exit(refused[0])
    return done


def last_lines(done: subprocess.CompletedProcess) -> str:
    return "\n".join(done.stderr.strip().splitlines()[-3:])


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
    sys.exit(f"ansible-galaxy collection {args[0]} failed {ATTEMPTS} times; it needs "
             f"galaxy.ansible.com and its download host:\n{last_lines(done)}")


def downloaded() -> Path:
    """The lock's tarballs and the requirements file ansible-galaxy writes beside them, in
    the shared cache; fetched into a temporary directory there and renamed in when complete,
    so a concurrent or failed fetch never leaves a partial set under the digest."""
    digest = hashlib.sha256(LOCK.read_bytes()).hexdigest()[:16]
    tarballs = SHARED / digest
    if (tarballs / "requirements.yml").is_file():
        return tarballs
    SHARED.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=SHARED) as tmp:
        fetch = Path(tmp) / "fetch"
        galaxy_retried("download", "--no-deps", "-r", str(LOCK), "-p", str(fetch), fresh=fetch)
        try:
            fetch.rename(tarballs)
        except OSError:  # a concurrent fetch got there first
            if not (tarballs / "requirements.yml").is_file():
                raise
    return tarballs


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


def swap(stage: Path) -> None:
    """The staged tree's entries replace the external ones under BASE; the old ones go aside
    first, so a move that fails leaves each entry either old or new, never removed."""
    with tempfile.TemporaryDirectory(dir=ROOT / ".cache") as tmp:
        for path in BASE.iterdir():
            if path.name != PRODUCT:
                path.rename(Path(tmp) / path.name)
        for path in stage.iterdir():
            path.rename(BASE / path.name)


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
        (ROOT / ".cache").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT / ".cache") as tmp:
            stage = Path(tmp) / "collections"
            try:
                tarballs = downloaded()
                # The tarballs by path: the requirements file beside them names them
                # relative to the directory ansible-galaxy runs in.
                # Once: no network takes part, so another attempt would fail the same way.
                done = galaxy("install", "--no-deps", "--offline", "-p", str(stage),
                              *sorted(str(t) for t in tarballs.glob("*.tar.gz")))
                if done.returncode != 0:
                    sys.exit(f"ansible-galaxy collection install failed:\n{last_lines(done)}")
            except SystemExit as failed:
                sys.exit(f"{failed}\nthe vendored collections are left as they were")
            staged = installed(stage)
            if staged != want:
                sys.exit(f"the staged collections are {staged}, the lock says {want}; the "
                         "vendored collections are left as they were")
            swap(stage / "ansible_collections")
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
