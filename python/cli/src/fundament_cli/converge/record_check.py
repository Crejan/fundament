"""The run's check of its own record: no value the run read from the store is in what the run
wrote. Names, files and line numbers are reported, never a value."""

from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

# Where the run's store reads are logged, by name (`fundament_secrets.RESOLVED_ENV`).
RESOLVED_FILE = "resolved-refs"
# A short value is a common word in a log, and a line of a few characters is no secret's; the
# whole value is looked for from 8 characters, each of its lines from 16.
MIN_WHOLE = 8
MIN_LINE = 16
# The frame of a PEM or OpenSSH block is the same in every key, so a log naming it holds no key.
_FRAME = re.compile(rb"-----(BEGIN|END) [A-Z0-9 ]+-----")
# A certificate is public by its nature, and a CA's record holds one beside its key: a log that
# prints it leaks nothing, so its lines are not looked for.
_CERTIFICATE = re.compile(rb"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", re.S)


@dataclass(frozen=True)
class Hit:
    ref: str
    file: str
    line: int


def read_names(path: Path) -> list[str]:
    """The refs the run read, once each."""
    try:
        return sorted(set(path.read_text(encoding="utf-8").split()))
    except OSError:
        return []


def _stamp(text: str) -> bool:
    """A record's own dates (a CA's `made`, `handed`) are logged by design and are no secret."""
    try:
        datetime.fromisoformat(text)
    except ValueError:
        return False
    return True


def needles(raw: bytes) -> set[bytes]:
    """What of one stored value is looked for in a record: the whole value and its base64,
    each of its lines, and for a record (a JSON object) each string field, which is what a
    task prints."""
    pieces = [raw]
    try:
        value = json.loads(raw)
    except ValueError:
        value = None
    if isinstance(value, dict):
        pieces += [v.encode() for v in value.values() if isinstance(v, str) and not _stamp(v)]
    found: set[bytes] = set()
    whole = raw.strip()
    if len(whole) >= MIN_WHOLE:
        found |= {whole, base64.b64encode(whole)}
    for piece in pieces:
        found |= {line for line in (ln.strip() for ln in _CERTIFICATE.sub(b"", piece).splitlines())
                  if len(line) >= MIN_LINE and not _FRAME.fullmatch(line)}
    return found


def search(out: Path, wanted: dict[str, set[bytes]]) -> list[Hit]:
    """The first place of each ref in each file of the run's output directory."""
    hits = []
    for path in sorted(out.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        data = path.read_bytes()
        for ref, terms in sorted(wanted.items()):
            at = min((i for i in (data.find(t) for t in terms) if i >= 0), default=-1)
            if at >= 0:
                hits.append(Hit(ref, str(path.relative_to(out)), data.count(b"\n", 0, at) + 1))
    return hits


def private(out: Path) -> None:
    """The record of a run that holds a value: its owner alone reads it."""
    for path in (out, *out.rglob("*")):
        if not path.is_symlink():
            path.chmod(0o700 if path.is_dir() else 0o600)


def check(facts: dict[str, Any], store, names: list[str], out: Path) -> None:
    """`facts["record_check"]`: how many refs were looked for, and each hit's ref, file and
    line. A hit makes the run's files private and leaves the exit code alone."""
    result: dict[str, Any] = {"read": len(names), "searched": 0, "hits": [], "unreadable": {}}
    facts["record_check"] = result
    if store is None:
        result["unreadable"] = {"-": "the run did not open the store"} if names else {}
        return
    wanted: dict[str, set[bytes]] = {}
    for ref in names:
        try:
            wanted[ref] = needles(store.provider(ref).get(ref))
        except Exception as exc:  # a check that cannot run says so, with no value in it
            result["unreadable"][ref] = type(exc).__name__
    result["searched"] = sum(1 for terms in wanted.values() if terms)
    result["hits"] = [vars(h) for h in search(out, {r: t for r, t in wanted.items() if t})]
    if result["hits"]:
        private(out)
        result["private"] = True


def lines(result: dict[str, Any] | None) -> list[str]:
    """The report's words for `check`."""
    if not result:
        return []
    out = [f"record: {h['ref']} is in {h['file']} line {h['line']}" for h in result["hits"]]
    out += [f"record: not checked: {ref}: {why}"
            for ref, why in sorted(result["unreadable"].items())]
    if result.get("private"):
        out.append("record: the files of this run are set to mode 0600")
    elif not result["hits"] and not result["unreadable"]:
        short = result["read"] - result["searched"]
        out.append(f"record: {result['searched']} ref(s) the run read looked for in its "
                   "record, none found"
                   + (f" ({short} too short to look for)" if short else ""))
    return out
