"""`fundament check [SITE_DIR] [--roles-out FILE]`: what a site runs before it commits.

One command over what the site Makefiles glued together: the load, every model problem at
once (exit 2, one `model:` line each on stderr); then, one line each on stdout, the load's
findings (what loads but a converge refuses, `finding:`; and a `policy.lock` that is missing
or differs from the model's rule set, which no converge refuses), the problems of the site's own
roles (the tree and surface check the converge runs, over `<site>/collections` or the shared
`site_roles` directory, `role:`), the release pin (`release:`) and the site's hand-written
pages against their fixed layout (`layout:`, `fundament_cli.layout`). Exit 0 with no finding, 1
with findings, 2 refused. `--roles-out` writes the site's role catalogue, as
`fundament-catalogue-roles --site --out` does, when the roles pass.

No boundary here: this is the working tree's check, the converge checks the commit. The
site is the argument resolved against the working directory, or the nearest `site.yml` at or
above it (`fundament_secrets.site.site_directory`).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from fundament_model import ModelError, load_site, site_roles_root
from fundament_model.policy_lock import lock_finding, proposed_finding
from fundament_model.rolespecs import collect, render
from fundament_model.site_roles import tree_problems
from fundament_secrets.errors import SettingsError
from fundament_secrets.site import site_directory

from . import layout
from .converge import release
from .converge.errors import FAILED, OK, USAGE


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fundament check", description=__doc__.splitlines()[0],
                                allow_abbrev=False)
    p.add_argument("site_dir", metavar="SITE_DIR", nargs="?",
                   help="the site directory (default: the nearest site.yml at or above .)")
    p.add_argument("--roles-out", metavar="FILE", type=Path,
                   help="write the site roles' catalogue here when they pass")
    return p


def role_problems(site_dir: Path, roles_out: Path | None) -> list[str]:
    """The problems of the site's roles directory: the tree check, then the declarations and
    the surface check; a site without a roles directory has none. The catalogue goes to
    `roles_out` when nothing is wrong."""
    root = site_roles_root(site_dir)
    if not root.exists():
        return []
    if problems := tree_problems(root):
        return problems
    try:
        roles = collect(root, skip_vendored=False)
    except ModelError as exc:
        return list(exc.problems)
    if roles_out is not None:
        roles_out.parent.mkdir(parents=True, exist_ok=True)
        roles_out.write_text(render(roles))
    return []


def check(site_dir: Path, roles_out: Path | None) -> tuple[list[str], list[str]]:
    """(refusals, findings) of the site: a refusal stops the check, a finding is listed."""
    if not site_dir.is_dir():
        return [f"{site_dir}: no such directory"], []
    try:
        site = load_site(site_dir)
    except ModelError as exc:
        return [f"model: {p}" for p in exc.problems], []
    findings = [f"finding: {f}" for f in site.findings]
    if lock := lock_finding(site, site_dir):
        findings.append(f"finding: {lock}")
    if proposal := proposed_finding(site, site_dir):
        findings.append(f"finding: {proposal}")
    try:
        findings += [f"role: {p}" for p in role_problems(site_dir, roles_out)]
    except ModelError as exc:  # the roles directory itself (site_roles) is refused
        findings += [f"role: {p}" for p in exc.problems]
    if refusal := release.pin_refusal(site.info.release):
        findings.append(f"release: {refusal}")
    findings += [f"layout: {p}" for p in layout.problems(site, site_dir)]
    return [], findings


def main(argv: list[str] | None = None) -> int:
    try:
        args = parser().parse_args(sys.argv[1:] if argv is None else list(argv))
    except SystemExit as exc:
        return OK if exc.code == 0 else USAGE
    try:
        site_dir = site_directory(args.site_dir).resolve()
    except SettingsError as exc:
        site_dir, refusals, findings = None, [str(exc)], []
    else:
        refusals, findings = check(site_dir, args.roles_out)
    for line in refusals:
        print(line, file=sys.stderr)
    for line in findings:
        print(line)
    if refusals:
        outcome = f"refused ({len(refusals)} problem(s))"
    else:
        outcome = f"{len(findings)} finding(s)" if findings else "ok"
    print(f"check {site_dir.name if site_dir else '-'}: {outcome}", file=sys.stderr, flush=True)
    return USAGE if refusals else FAILED if findings else OK
