"""`fundament flows`: the site's `policy.lock` against the rule set the model gives now.

The lock is written whole; nothing else in the site is touched, nothing is committed."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fundament_model.entities import Site
from fundament_model.policy_lock import (
    LOCK_FILE,
    LockDiff,
    compare,
    lock_lines,
    lock_text,
    read_lock,
)

from .errors import LOCK_EXISTS, NO_LOCK, USAGE, IntakeError


@dataclass(frozen=True)
class Report:
    lock: bool  # the site has a lock
    diff: LockDiff

    def to_dict(self) -> dict[str, Any]:
        return {"lock": self.lock, "equal": self.diff.equal, "added": self.diff.added,
                "removed": self.diff.removed,
                "changed": [{"how": h, "old": o, "new": n} for h, o, n in self.diff.changed],
                "hosts": {h: dict(c) for h, c in self.diff.per_host().items()}}


def report(site: Site, site_dir: Path) -> Report:
    lock = read_lock(site_dir)
    return Report(lock is not None, compare(lock or [], lock_lines(site)))


def text(r: Report) -> str:
    if r.diff.equal and r.lock:
        return f"{LOCK_FILE}: equal to the model"
    out = [r.diff.diff.rstrip("\n")] if r.diff.diff else []
    out += [f"{host}: " + ", ".join(f"{n} {what}" for what, n in sorted(counts.items()))
            for host, counts in r.diff.per_host().items()]
    out.append(f"{LOCK_FILE}: {r.diff.summary()}" if r.lock
               else f"no {LOCK_FILE}; --baseline writes the first one")
    return "\n".join(out)


def write(site: Site, site_dir: Path, *, baseline: bool) -> Path:
    """The lock rewritten from the model: --baseline only where none exists, --apply only
    over one."""
    path = site_dir / LOCK_FILE
    if baseline and path.exists():
        raise IntakeError(LOCK_EXISTS, f"{LOCK_FILE} exists; --apply rewrites it")
    if not baseline and not path.exists():
        raise IntakeError(NO_LOCK, f"no {LOCK_FILE}; --baseline writes the first one")
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise IntakeError(USAGE, f"{LOCK_FILE} is not a regular file")
    scratch = path.with_name(f".{LOCK_FILE}.new")
    scratch.write_text(lock_text(site), encoding="utf-8")
    os.replace(scratch, path)
    return path
