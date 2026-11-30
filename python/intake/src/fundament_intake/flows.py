"""`fundament flows`: the site's `policy.lock` against the rule set the model gives now, and
`policy.proposed.yml`, the rows that would admit what a kind in check or manual leaves
unapplied.

The lock and the proposed file are written whole; `--accept` moves proposed rows into
policy.yml; nothing is committed."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ruamel.yaml.comments import CommentedMap

from fundament_cli import yamledit
from fundament_model import ModelError, load_site
from fundament_model.derived import implicit_flows, proposed
from fundament_model.entities import Site
from fundament_model.holders import NARROWS, WIDENS, Held, held_rows
from fundament_model.policy_lock import (
    LOCK_FILE,
    LockDiff,
    compare,
    lock_lines,
    lock_text,
    read_lock,
)
from fundament_model.relations import PROPOSED_FILE, ROW_PREFIX, Proposal

from .errors import LOCK_EXISTS, MODEL, NO_LOCK, NOT_PROPOSED, UNCOMMITTED, USAGE, IntakeError

POLICY_FILE = "policy.yml"
PROPOSED_HEADER = (f"# {PROPOSED_FILE}: rows that would admit what a kind in check or manual "
                   "leaves unapplied.\n# Never loaded; `fundament flows --accept NAME` moves "
                   f"a row into {POLICY_FILE}.\n")


@dataclass(frozen=True)
class Report:
    lock: bool  # the site has a lock
    diff: LockDiff
    proposals: tuple[Proposal, ...]
    proposed_file: str | None  # the file's text, None where the site has none
    proposed_text: str | None  # what the model proposes, None for nothing
    # Declared rows that hold implicit flows: information, never part of the exit code.
    held: tuple[Held, ...] = ()

    @property
    def proposed_current(self) -> bool:
        return self.proposed_file == self.proposed_text

    def to_dict(self) -> dict[str, Any]:
        return {"lock": self.lock, "equal": self.diff.equal, "added": self.diff.added,
                "removed": self.diff.removed,
                "changed": [{"how": h, "old": o, "new": n} for h, o, n in self.diff.changed],
                "hosts": {h: dict(c) for h, c in self.diff.per_host().items()},
                "proposed": [{"name": p.name, "implicit": p.flow.name, "kind": p.flow.origin,
                              "row": p.text, "wider": list(p.wider)} for p in self.proposals],
                "proposed_current": self.proposed_current,
                "held": [{"row": h.row, "implicit": [{"name": n, "kind": k} for n, k in h.held],
                          "less": h.places(NARROWS), "more": h.places(WIDENS)}
                         for h in self.held]}


def proposed_text(proposals: tuple[Proposal, ...]) -> str | None:
    """policy.proposed.yml: one row per implicit flow not applied, by name, each under a
    comment naming the flow and its kind."""
    if not proposals:
        return None
    rows = "".join(f"  # {p.comment}\n  {p.text}\n" for p in proposals)
    return f"{PROPOSED_HEADER}flows:\n{rows}"


def _read(path: Path) -> str | None:
    return path.read_text(encoding="utf-8") if path.is_file() else None


def report(site: Site, site_dir: Path) -> Report:
    lock = read_lock(site_dir)
    proposals = tuple(proposed(site))
    return Report(lock is not None, compare(lock or [], lock_lines(site)), proposals,
                  _read(site_dir / PROPOSED_FILE), proposed_text(proposals),
                  tuple(held_rows(site)))


def text(r: Report) -> str:
    out = [f"# {p.comment}\n{p.text}" for p in r.proposals]
    out += [f"held: {h.text}" for h in r.held]
    if r.diff.equal and r.lock:
        out.append(f"{LOCK_FILE}: equal to the model")
    else:
        out += [r.diff.diff.rstrip("\n")] if r.diff.diff else []
        out += [f"{host}: " + ", ".join(f"{n} {what}" for what, n in sorted(counts.items()))
                for host, counts in r.diff.per_host().items()]
        out.append(f"{LOCK_FILE}: {r.diff.summary()}" if r.lock
                   else f"no {LOCK_FILE}; --baseline writes the first one")
    if r.proposals:
        out.append(f"{PROPOSED_FILE}: {len(r.proposals)} rows"
                   + ("" if r.proposed_current else "; --apply writes them"))
    elif r.proposed_file is not None:
        out.append(f"{PROPOSED_FILE}: the model proposes nothing; --prune removes it")
    return "\n".join(out)


def _replace(path: Path, content: str) -> None:
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise IntakeError(USAGE, f"{path.name} is not a regular file")
    scratch = path.with_name(f".{path.name}.new")
    scratch.write_text(content, encoding="utf-8")
    os.replace(scratch, path)


def write(site: Site, site_dir: Path, *, baseline: bool) -> list[str]:
    """The lock rewritten from the model (--baseline only where none exists, --apply only
    over one) and the proposed file where the model proposes rows. A proposed file the
    model no longer fills stays until --prune."""
    path = site_dir / LOCK_FILE
    if baseline and path.exists():
        raise IntakeError(LOCK_EXISTS, f"{LOCK_FILE} exists; --apply rewrites it")
    if not baseline and not path.exists():
        raise IntakeError(NO_LOCK, f"no {LOCK_FILE}; --baseline writes the first one")
    _replace(path, lock_text(site))
    written = [LOCK_FILE]
    rows = proposed_text(tuple(proposed(site)))
    if rows is not None:
        _replace(site_dir / PROPOSED_FILE, rows)
        written.append(PROPOSED_FILE)
    return written


def prune(site: Site, site_dir: Path) -> list[str]:
    """policy.proposed.yml removed; refused while the model proposes rows (--apply rewrites
    it then)."""
    if proposed(site):
        raise IntakeError(USAGE, f"the model proposes rows; --apply rewrites {PROPOSED_FILE}")
    path = site_dir / PROPOSED_FILE
    if not path.is_file():
        return []
    path.unlink()
    return [PROPOSED_FILE]


def _committed(site_dir: Path) -> None:
    """policy.yml has no uncommitted change, so `git diff` afterwards shows the accepted rows
    alone."""
    try:
        proc = subprocess.run(["git", "-C", str(site_dir), "status", "--porcelain", "--",
                               POLICY_FILE], capture_output=True, text=True, check=False)
    except OSError as exc:
        raise IntakeError(USAGE, f"git: {exc}") from None
    if proc.returncode != 0:
        raise IntakeError(UNCOMMITTED, f"{POLICY_FILE} is not in a git work tree; --accept "
                          "edits a "
                          "committed file only", (proc.stderr.strip(),))
    if proc.stdout.strip():
        raise IntakeError(UNCOMMITTED, f"{POLICY_FILE} has uncommitted changes; commit or "
                          "revert "
                          "them first")


def _chosen(site: Site, names: list[str]) -> list[Proposal]:
    by_name = {p.name: p for p in proposed(site)}
    applied = {i.flow.name: i for i in implicit_flows(site)}
    declared = {f.name for f in site.flows}
    out = []
    for name in dict.fromkeys(names):
        if name in declared:
            raise IntakeError(NOT_PROPOSED, f"{name} is in {POLICY_FILE} already")
        if name in by_name:
            out.append(by_name[name])
            continue
        implicit = applied.get(name.removeprefix(ROW_PREFIX))
        if implicit is not None and implicit.mode == "auto":
            raise IntakeError(NOT_PROPOSED, f"{name}: kind {implicit.flow.origin} is auto, "
                              "implicit "
                              f"{implicit.flow.name} is {implicit.state}; nothing to accept")
        raise IntakeError(NOT_PROPOSED, f"no proposed row {name}",
                          tuple(f"proposed: {p}" for p in by_name) or ("nothing is proposed",))
    return out


def accept(site: Site, site_dir: Path, names: list[str]) -> list[Proposal]:
    """The named proposed rows appended to policy.yml's flows, each under its comment, the
    file's own comments and order kept; refused where the site would not load with them.
    The proposed file is rewritten from the result, removed where nothing is left."""
    chosen = _chosen(site, names)
    _committed(site_dir)
    path = site_dir / POLICY_FILE
    old = _read(path)
    if old is None:
        raise IntakeError(USAGE, f"no {POLICY_FILE}")
    data = yamledit.load(old) or CommentedMap()
    if data.get("flows") is None:
        data["flows"] = CommentedMap()
    flows = data["flows"]
    for p in chosen:
        flows[p.name] = yamledit.load(p.text)[p.name]
        flows.yaml_set_comment_before_after_key(p.name, before=p.comment, indent=2)
    _replace(path, yamledit.dump(data))
    try:
        after = load_site(site_dir)
    except ModelError as exc:
        _replace(path, old)
        raise IntakeError(MODEL, f"the site does not load with the accepted rows; "
                          f"{POLICY_FILE} is unchanged", tuple(exc.problems)) from None
    rows = proposed_text(tuple(proposed(after)))
    target = site_dir / PROPOSED_FILE
    if rows is not None:
        _replace(target, rows)
    elif target.is_file():
        target.unlink()
    return chosen
