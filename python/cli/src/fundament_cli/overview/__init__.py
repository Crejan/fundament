"""`fundament overview [--site DIR] [--runs DIR] [--out FILE]`: one static HTML page that
says where a site stands, read only: its hosts with classes and services, which of them are
in sync by the converge reports this controller keeps (`fundament_cli.overview.runs`), what
`fundament check` lists, by host where a line names one, and its persons and groups.

Beside `fundament doc`, which describes the model alone and is the same for the same model:
this page is of one moment on one controller. It opens no secret store, contacts no host and
carries no script and nothing loaded from elsewhere. `--runs` reads another directory than
the output directory of the controller's converge settings. FILE defaults to
`.cache/overview.html` of the working directory. Exit 0 written, 2 the site does not load or
the page cannot be written. A source that is absent or cannot be read is said on the page.
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, PackageLoader, StrictUndefined

from fundament_model import ModelError, load_site, persons, providers
from fundament_model.entities import Site
from fundament_model.people import backend
from fundament_secrets.errors import SecretError, SettingsError
from fundament_secrets.site import add_site_option, parts_of, site_directory

from .. import acknowledged
from ..check import check
from ..converge import boundary, release
from ..converge.errors import OK, USAGE, ConvergeError
from ..converge.settings import load_run_settings
from ..doc.handbook import host_groups
from . import runs

DEFAULT_OUT = Path(".cache", "overview.html")
# The tiers no converge reaches (`handbook.host_groups`).
UNCONVERGED = ("play target", "not converged", "parked", "planned")
TIME = "%Y-%m-%d %H:%M UTC"


def age(then: datetime, now: datetime) -> str:
    minutes = max(int((now - then).total_seconds() // 60), 0)
    if minutes < 120:
        return f"{minutes} min ago"
    if minutes < 48 * 60:
        return f"{minutes // 60} h ago"
    return f"{minutes // (24 * 60)} days ago"


def run_reports(site: Site, site_dir: Path, folder: Path | None) -> runs.Reports:
    """The reports under `folder`, by default where the controller's settings put them."""
    if folder is None:
        outside = tuple(Path(p) for p in (boundary.toplevel(site_dir),
                                          release.product_checkout()) if p)
        try:
            folder = load_run_settings(site.info, site_dir, outside=outside,
                                       create=False).output
        except (ConvergeError, SecretError, OSError) as exc:
            return runs.Reports(problems=[
                f"this controller's converge settings do not say where the reports are: {exc}"])
    found = runs.read(folder, site.info.name)
    found.problems.insert(0, f"{len(found.runs)} converge report(s) read from {folder}")
    return found


def _run(run: runs.Run | None, host: str, shown: str | None, now: datetime
         ) -> dict[str, Any] | None:
    if run is None:
        return None
    return {"id": run.id, "when": run.when.strftime(TIME), "age": age(run.when, now),
            "commit": (run.commit or "unknown")[:12],
            "same": shown is not None and run.commit == shown, "exit": run.exit,
            "tags": run.tags, "counts": run.recap.get(host),
            "tasks": run.tasks.get(host, {})}


def host_rows(site: Site, found: runs.Reports, shown: str | None, now: datetime
              ) -> list[dict[str, Any]]:
    tiers = {h["name"]: g["tier"] for g in host_groups(site) for h in g["hosts"]}
    serves: dict[str, list[str]] = {}
    for name in sorted(site.services):
        for host in providers(site, name):
            serves.setdefault(host, []).append(name)
    rows = []
    for name in sorted(site.hosts):
        checked = runs.last(found.runs, name, check=True)
        ran = runs.last(found.runs, name, check=False)
        converged = tiers[name] not in UNCONVERGED
        rows.append({
            "name": name, "tier": tiers[name], "classes": sorted(site.hosts[name].classes),
            "services": serves.get(name, []),
            "state": runs.state(name, checked, ran, shown) if converged else None,
            "check": _run(checked, name, shown, now), "run": _run(ran, name, shown, now)})
    return rows


def named_host(line: str, site: Site) -> str | None:
    """The host a check line names at its start: `host <h>: ...`, `<h>: ...`, or a slot of
    the host's."""
    first = acknowledged.text(line).partition(": ")[0]
    if first.startswith("slot host/"):
        first = first.split("/")[1]
    first = first.removeprefix("host ")
    return first if first in site.hosts else None


def findings(site: Site, found: acknowledged.Review) -> list[dict[str, Any]]:
    """The check's lines by the host they name, the site's own last."""
    groups: dict[str | None, list[dict[str, str]]] = {}
    for line, reason in [*((line, "") for line in found.new), *found.acknowledged]:
        groups.setdefault(named_host(line, site), []).append({"line": line, "reason": reason})
    return [{"host": host, "lines": groups[host]}
            for host in sorted(groups, key=lambda h: (h is None, h or ""))]


def people(site: Site) -> dict[str, Any]:
    """Persons and groups as the model holds them. Memberships are the model's only on a
    site without a directory; keys, addresses and slots stay out."""
    held = backend(site) == "local"
    rows = persons(site, enabled=False)
    return {
        "held": held,
        "persons": [{"login": p.login, "name": p.display, "enabled": p.enabled,
                     "left": p.left or "", "root": p.root, "login_method": p.login_method,
                     "profile": p.profile or site.people.default_profile or "",
                     "groups": sorted(p.groups or ())}
                    for p in sorted(rows, key=lambda p: p.login)],
        "groups": [{"name": g.name, "tier": g.tier, "description": g.description,
                    "members": sorted(p.login for p in rows
                                      if p.enabled and g.name in (p.groups or ()))}
                   for g in sorted(site.identity.groups.values(), key=lambda g: g.name)]}


def page(site: Site, site_dir: Path, found: runs.Reports, lines: acknowledged.Review,
         commit: tuple[str | None, str | None], now: datetime) -> str:
    head, why_not = commit
    shown = None if why_not else head
    hosts = host_rows(site, found, shown, now)
    words = [h["state"].word for h in hosts if h["state"]]
    by_host = findings(site, lines)
    env = Environment(loader=PackageLoader("fundament_cli.overview", "templates"),
                      undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True,
                      autoescape=True)
    return env.get_template("overview.html.j2").render(
        site=site.info.name, written=now.strftime(TIME), release=release.identity(),
        head=(head or "")[:12], why_not=why_not or "", reports=found.problems,
        summary=[(w, words.count(w)) for w in runs.STATES if w in words],
        unconverged=len(hosts) - len(words), hosts=hosts, findings=by_host,
        counts={g["host"]: len(g["lines"]) for g in by_host if g["host"]},
        new=len(lines.new), acknowledged=len(lines.acknowledged),
        parts=parts_of(site_dir), **people(site))


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fundament overview", allow_abbrev=False,
                                description=__doc__.split("\n\n")[0].replace("\n", " "))
    add_site_option(p)
    p.add_argument("--runs", metavar="DIR", type=Path,
                   help="the directory of run reports (default: the converge settings' output)")
    p.add_argument("--out", metavar="FILE", type=Path, default=DEFAULT_OUT,
                   help=f"the page (default: {DEFAULT_OUT})")
    return p


def main(argv: list[str] | None = None) -> int:
    try:
        args = parser().parse_args(sys.argv[1:] if argv is None else list(argv))
    except SystemExit as exc:
        return OK if exc.code == 0 else USAGE
    try:
        site_dir = site_directory(args.site).resolve()
        site = load_site(site_dir)
        refusals, lines = check(site_dir, None)
        if refusals:
            raise ModelError([r.removeprefix("model: ") for r in refusals])
        reviewed = acknowledged.review(lines, acknowledged.entries(site_dir))
    except (SettingsError, ModelError) as exc:
        for line in getattr(exc, "problems", None) or [str(exc)]:
            print(f"model: {line}", file=sys.stderr)
        return USAGE
    found = run_reports(site, site_dir, args.runs.resolve() if args.runs else None)
    text = page(site, site_dir, found, reviewed, boundary.worktree_commit(site_dir),
                datetime.now(UTC))
    out = args.out.resolve()
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    except OSError as exc:
        print(f"overview: cannot write {out}: {exc}", file=sys.stderr)
        return USAGE
    for line in found.problems:
        print(f"overview: {line}", file=sys.stderr)
    print(f"overview {site.info.name}: {out}", file=sys.stderr)
    return OK
