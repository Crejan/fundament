"""The run's report (runner design note 8): `report.json`, `report.txt` and stderr, from
the runner's own facts and the play's `play.json`; the exit code."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from fundament_secrets.errors import OperatorStep

from . import record_check, ssh
from .errors import FAILED, OK

# Which key a host's connections accept, in the report's words.
ACCEPTED = {
    ssh.SLOT: "its imported slot value",
    ssh.HALF: "its public half",
    ssh.PRE_DELIVERY: "the line carried for it (its pre-delivery key; host-key delivery is "
                      "pending)",
    ssh.CARRIED: "the line carried for it from an earlier run",
    ssh.FIRST_USE: "first use",
    ssh.HASHED: "first use, or a hashed line of the carried file ssh enforces",
    ssh.UNPROBED: "its public half or carried line, strict (the probe saw no key)",
    ssh.MISMATCH: "none: it presents neither its public half nor its carried line; "
                  "refused before the play",
    ssh.REKEY: "the key it presented, for this run only (--rekey)",
}


# A site's text (a value in a refusal) must not drive the operator's terminal or forge a report
# line: within a line a newline is escaped too, and only `text` writes line ends.
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def _escaped(match: re.Match[str]) -> str:
    return f"\\x{ord(match.group(0)):02x}"


def escaped(line: str) -> str:
    """One output line with every control character escaped."""
    return _CONTROL.sub(_escaped, line)


def refusal(exc: Exception) -> list[str]:
    """The refusal's printed lines: an OperatorStep's, or a refusal that carries `lines`, the
    commands a line each."""
    first, *steps = exc.lines if isinstance(exc, OperatorStep) or hasattr(exc, "lines") \
        else (str(exc),)
    return [escaped(line) for line in (f"refused: {first}", *steps)]


def read_play(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def exit_code(play: dict[str, Any] | None, returncode: int) -> int:
    """Phase 0's code first (pre-flight 2, missing 3, store 4), else the play's."""
    if play is not None and isinstance(play.get("exit"), int):
        return play["exit"]
    return OK if returncode == 0 else FAILED


def text(report: dict[str, Any]) -> str:
    lines = [f"{report.get('verb', 'converge')} {report['site']} at "
             f"{report.get('commit') or '-'}: exit {report['exit']}"]
    lines.append("versions: " + ", ".join(f"{k} {v}" for k, v in report["versions"].items()))
    if report.get("executables"):
        lines.append("executables: " + ", ".join(
            f"{k} {v}" for k, v in report["executables"].items()))
    lines.append("targets: " + (", ".join(report["targets"]) or "none"))
    if report.get("check") or report.get("diff"):  # a pasted summary says what it did not do
        lines.append("mode: " + {(True, True): "check (diff)", (True, False): "check",
                                 (False, True): "diff"}[(bool(report.get("check")),
                                                         bool(report.get("diff")))])
    refresh = report.get("store_refresh")
    if isinstance(refresh, str):  # skipped by the setting
        lines.append(f"store refresh: {refresh}")
    elif refresh:
        lines += [f"store refresh: {t}: {line}" for t, line in sorted(refresh.items())]
    # A limit's hubs say they were added, why, and how to leave them out.
    for hub, entry in report.get("hubs", {}).items():
        lines.append(f"hub {hub}: {', '.join(entry['reasons'])} (for {', '.join(entry['for'])}); "
                     "added hub-only, --no-hubs leaves it out")
    for hub, entry in report.get("dropped", {}).items():
        lines.append(f"hub {hub} dropped: {', '.join(entry['reasons'])} (for "
                     f"{', '.join(entry['for'])}); not managed, its refresh is not this run's")
    for hub, entry in report.get("planned", {}).items():
        lines.append(f"hub {hub} dropped: {', '.join(entry['reasons'])} (for "
                     f"{', '.join(entry['for'])}); planned, not installed yet")
    for hub, entry in report.get("unreached", {}).items():
        lines.append(f"hub {hub} dropped: {', '.join(entry['reasons'])} (for "
                     f"{', '.join(entry['for'])}); no connection derives ({entry['why']})")
    play = report.get("play") or {}
    pre = play.get("preflight") or {}
    for line in pre.get("refusals", []):
        lines.append(f"refused: {line}")
    for line in report.get("refusals", []):
        lines.append(f"refused: {line}")
    lines += report.get("steps", [])
    for line in sorted(set(pre.get("warnings", []) + report.get("warnings", []))):
        lines.append(f"warning: {line}")
    gate = play.get("gate") or {}
    for ref, fields in sorted((gate.get("generated") or {}).items()):
        shown = ", ".join(f"{k} {v}" for k, v in sorted(fields.items()) if k != "public_key")
        lines.append(f"generated: {ref} ({shown})")
    for key in ("to_mint", "disabled", "missing"):
        if gate.get(key):
            lines.append(f"{key.replace('_', ' ')}: {', '.join(gate[key])}")
    lines += [f"way {line}" for line in report.get("ways", [])]
    for host, word in sorted((report.get("host_trust") or {}).items()):
        lines.append(f"host key accepted for {host}: {ACCEPTED.get(word, word)}")
    for probe in report.get("probes", []):
        lines.append(f"probe: {probe['line']}")
    if report.get("delivery_pending"):
        lines.append("host key delivery pending (the host presents another key than its slot's; "
                     "its converge installs the slot key): "
                     + ", ".join(report["delivery_pending"]))
    for contact in report.get("first_contacts", []):
        match = {True: "matches its public half", False: "DIFFERS from its public half",
                 None: "no public half to compare"}[contact["matches_public"]]
        lines.append(f"first contact: {contact['host']} {contact['fingerprint']} ({match}); "
                     "check it out of band")
    for scan in report.get("scans", []):
        lines.append(f"host key of {scan['host']}: {', '.join(scan['fingerprints']) or 'none'}"
                     f"; import it into {scan['ref']} with `fundament secret put` after an "
                     "out-of-band check")
    for path in report.get("public_files", []):
        lines.append(f"commit: {path} (the next run is refused until it is committed)")
    for host, recap in sorted(play.get("recap", {}).items()):
        lines.append(f"recap {host}: " + " ".join(f"{k}={v}" for k, v in sorted(recap.items())))
    lines += record_check.lines(report.get("record_check"))
    if report.get("log"):
        lines.append(f"log: {report['log']}")
    if report.get("first_use"):  # last, where an operator reads first
        lines.append("trusted on first use (no public half, nothing carried; check their "
                     "fingerprints out of band): " + ", ".join(report["first_use"]))
    # The end of the run: what it leaves on this controller alone, and what became of it.
    lines += [f"store unpushed: {line}" for line in report.get("store_unpushed", [])]
    lines += [f"store push: {line}" for line in report.get("store_push", [])]
    return "\n".join(escaped(line) for line in lines) + "\n"


def write(out: Path, report: dict[str, Any]) -> str:
    """Write report.json and report.txt into the run's output directory; the text back."""
    rendered = text(report)
    (out / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True,
                                                default=str) + "\n")
    (out / "report.txt").write_text(rendered)
    return rendered
