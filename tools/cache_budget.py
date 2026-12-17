#!/usr/bin/env python3
"""Keep the checkout's .cache/ from growing run after run, and stop a check before the disk fills.

    cache_budget.py start [--root DIR]   print the cache's size and the free space, refuse under
                                         the floor
    cache_budget.py end   [--root DIR]   drop what the run cached of the product's own wheels,
                                         prune uv
    cache_budget.py clean [--root DIR]   `end`, and the docs build trees (make cache/clean)

`make check` and `make check/landing` run `start` before the first test and `end` after the run,
also a red one. What grew without bound was uv's archive: every install of a built wheel from a
path that differs per run (a copied dist/ under a temporary directory) leaves an unpacked copy
(the CLI wheel carries every collection: 72 MB) that a url-keyed pointer keeps reachable, so
`uv cache prune` alone never frees it. The product's own packages are the only wheels built
here, so `uv cache clean` of those names drops every pointer and `uv cache prune` then frees what
nothing reaches. What the registry fetched stays: it is the cache that is meant to last.

The cache is one per checkout, not one shared place: `uv cache prune` and `clean` take uv's
exclusive cache lock and wait for every running uv command (measured: a prune started during
a 12 s `uv run` waited the 9 s that were left), and `uv run pytest` holds it for the whole
run, so a prune of a shared cache would stall every other session's check.

Stdlib only: it runs before any environment exists.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

GIB = 1024**3
# A landing needs a few GB of scratch; the floor leaves room for the other sessions' runs.
FLOOR = 15 * GIB


def size_of(path: Path) -> int:
    """Bytes on disk, a file linked twice counted once: `du` knows both."""
    if not path.exists():
        return 0
    done = subprocess.run(["du", "-sk", str(path)], capture_output=True, text=True)
    return int(done.stdout.split()[0]) * 1024 if done.stdout.split() else 0


def gib(size: int) -> str:
    return f"{size / GIB:.1f} GiB"


def product_packages(root: Path) -> list[str]:
    """The names of the workspace's members: every wheel the product builds."""
    return sorted(tomllib.loads(path.read_text())["project"]["name"]
                  for path in root.glob("python/*/pyproject.toml"))


def uv(root: Path, *args: str) -> bool:
    if shutil.which("uv") is None:
        print("cache_budget: uv is not on PATH, the cache was not pruned", file=sys.stderr)
        return False
    env = {**os.environ}
    env.setdefault("UV_CACHE_DIR", str(root / ".cache" / "uv"))
    done = subprocess.run(["uv", "cache", *args, "--quiet"], env=env, cwd=root)
    if done.returncode:
        print(f"cache_budget: `uv cache {args[0]}` failed ({done.returncode}), the cache was not "
              "pruned", file=sys.stderr)
    return done.returncode == 0


def start(root: Path) -> int:
    cache = root / ".cache"
    free = shutil.disk_usage(root).free
    print(f"cache_budget: {cache} holds {gib(size_of(cache))}; {gib(free)} free on its "
          f"filesystem (floor {gib(FLOOR)})", flush=True)
    if free < FLOOR:
        print(f"cache_budget: refused, {gib(free)} free is under the floor of {gib(FLOOR)}; "
              f"clean {cache} with `make cache/clean` in {root}", file=sys.stderr)
        return 1
    return 0


def end(root: Path) -> int:
    ok = uv(root, "clean", *product_packages(root))
    return 0 if uv(root, "prune") and ok else 1


def clean(root: Path) -> int:
    shutil.rmtree(root / ".cache" / "docs-build", ignore_errors=True)
    return end(root)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("action", choices=["start", "end", "clean"])
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args(argv)
    return {"start": start, "end": end, "clean": clean}[args.action](args.root)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
