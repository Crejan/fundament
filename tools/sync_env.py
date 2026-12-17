#!/usr/bin/env python3
"""`uv sync` that leaves the workspace's own members installed at the version the tree states.

    sync_env.py [UV SYNC ARGS ...]

Every Makefile target that needs the environment syncs through this program. The members are
editable installs whose version is dynamic (hatch reads the root pyproject.toml), and uv
re-reads that metadata only when the member's own files change: a tree synced before a release
raised the version keeps installing `fundament_cli-<old>.dist-info`, and every run that
compares the installed release with the one a site pins refuses. A reused environment (the
nightly check's clone, a refinery or builder worktree across a bump, the operator's checkout)
meets this at the first check after the bump.

After the sync it asks uv what the editable members record and reinstalls those that differ
from the tree, only those: a reinstall costs about half a second a package, and an environment
that is current costs one query. A member that still differs afterwards is an error.

Stdlib only: it runs before any environment exists.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def uv(*args: str) -> str:
    # `uv sync` targets the project's .venv and ignores an activated one; `uv pip` would follow
    # it, and read another environment than the one just synced.
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    done = subprocess.run(["uv", *args], cwd=ROOT, env=env, stdout=subprocess.PIPE, text=True)
    if done.returncode:
        sys.exit(done.returncode)
    return done.stdout


def stale_members(version: str) -> list[str]:
    listed = json.loads(uv("pip", "list", "--editable", "--format", "json"))
    return sorted(p["name"] for p in listed if p["version"] != version)


def main(args: list[str]) -> int:
    uv_sync = ["sync", *args]
    sys.stdout.write(uv(*uv_sync))
    version = uv("version", "--short").strip()
    stale = stale_members(version)
    if stale:
        print(f"sync_env: reinstalling {', '.join(stale)}: installed at another version "
              f"than the tree's {version}", file=sys.stderr)
        uv(*uv_sync, *(f"--reinstall-package={name}" for name in stale))
        stale = stale_members(version)
    if stale:
        print(f"sync_env: still not at {version} after a reinstall: {', '.join(stale)}",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
