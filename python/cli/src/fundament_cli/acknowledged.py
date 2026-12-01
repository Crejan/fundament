"""`acknowledged.yml`: the site's tracked record of the `fundament check` lines an
administrator has read and accepted, each with its reason. It silences nothing: the check
prints an acknowledged line apart from the new ones and still exits 1; the load, the converge
and the pre-flight never read the file. An entry matches the exact text of a line after its
prefix, so a line a release rewords is news again. The definition:
`doc/model/findings.md#acknowledged-findings`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

from fundament_model import ModelError
from fundament_model.loader import ACKNOWLEDGED_FILE
from fundament_model.yamlio import read_yaml
from fundament_secrets.site import parts_of

FILE = ACKNOWLEDGED_FILE
# `part`: the entry is a finding of that part of the site, which has no file of its own.
KEYS = ("finding", "reason", "since", "part")
STALE = f"{FILE}: no such finding any more: "


@dataclass(frozen=True)
class Review:
    """The check's lines split: `new` as the check prints them, an entry that matches no line
    last; `acknowledged` (line, reason) in the check's order."""
    new: list[str]
    acknowledged: list[tuple[str, str]]


def text(line: str) -> str:
    """What an entry's `finding` holds: the line after its prefix."""
    return line.partition(": ")[2]


def entries(site_dir: Path, part: str | None = None) -> dict[str, str]:
    """finding -> reason of the site's entries, or of those that name `part`; none where the
    site has no file. A malformed file raises ModelError naming every problem: the check
    refuses it."""
    path = site_dir / FILE
    if not path.is_file():
        return {}
    data = read_yaml(path)
    if data is None:
        return {}
    if not isinstance(data, list):
        raise ModelError([f"{FILE}: a list of entries (finding, reason, since), not a "
                          f"{type(data).__name__}"])
    problems: list[str] = []
    out: dict[str, str] = {}
    seen: set[tuple[str | None, str]] = set()
    known = parts_of(site_dir)
    for number, entry in enumerate(data, 1):
        where = f"{FILE} entry {number}"
        if not isinstance(entry, dict):
            problems.append(f"{where}: a mapping with finding and reason")
            continue
        if extra := sorted(str(k) for k in entry if k not in KEYS):
            problems.append(f"{where}: unknown key(s) {', '.join(extra)} ({', '.join(KEYS)})")
        finding, reason = entry.get("finding"), entry.get("reason")
        if not isinstance(finding, str) or not finding.strip():
            problems.append(f"{where}: no finding: the line's text as `fundament check` "
                            "prints it, after its prefix")
            finding = None
        if not isinstance(reason, str) or not reason.strip():
            problems.append(f"{where}: no reason: say why the finding is accepted")
        if "since" in entry and not isinstance(entry["since"], date):
            problems.append(f"{where}: since is a date (YYYY-MM-DD)")
        of = entry.get("part")
        if of is not None and of not in known:
            problems.append(f"{where}: part {of!r} is no part of the site")
        if finding is None:
            continue
        if (of, finding) in seen:
            problems.append(f"{where}: finding written twice: {finding}")
        seen.add((of, finding))
        if of == part:
            # one line per finding in the check's output: a folded reason is one paragraph
            out[finding] = " ".join(reason.split()) if isinstance(reason, str) else ""
    if problems:
        raise ModelError(problems)
    return out


def review(lines: list[str], acknowledged: dict[str, str]) -> Review:
    new, done, seen = [], [], set()
    for line in lines:
        if (reason := acknowledged.get(text(line))) is not None:
            done.append((line, reason))
            seen.add(text(line))
        else:
            new.append(line)
    new += [f"{STALE}{finding}" for finding in acknowledged if finding not in seen]
    return Review(new, done)


def printed(line: str, reason: str) -> str:
    return f"acknowledged: {line} (reason: {reason})"


def template(new: list[str], part: str | None = None) -> str:
    """The new lines as entries with an empty reason, which the check refuses until each
    is filled in; a part's name it. An entry that matches nothing is no line to acknowledge."""
    rows = [{"finding": text(line), "reason": "", "since": date.today(),
             **({"part": part} if part else {})}
            for line in new if not line.startswith(STALE)]
    return yaml.safe_dump(rows, sort_keys=False, allow_unicode=True, width=1 << 16) \
        if rows else ""
