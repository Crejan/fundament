"""`fundament check [SITE_DIR] [--roles-out FILE]`: what a site runs before it commits.

One command over what the site Makefiles glued together: the load, every model problem at
once (exit 2, one `model:` line each on stderr); then, one line each on stdout, the load's
findings (what loads but a converge refuses, `finding:`; and a `policy.lock` that is missing
or differs from the model's rule set, which no converge refuses), the problems of the site's own
roles (the tree and surface check the converge runs, over `<site>/collections` or the shared
`site_roles` directory, `role:`), the release pin (`release:`) and the site's hand-written
pages against their fixed layout (`layout:`, `fundament_cli.layout`). A line the site's
`acknowledged.yml` names prints as `acknowledged:` with its reason, before the new ones, and an
entry no line matches is a new line (`fundament_cli.acknowledged`). An entry of
`vulnerabilities.yml` past its `until` is a `finding:` line: the check reads the clock, the
load never does. A site with parts (`parts/<part>.yml`) is answered for itself and then for
each part: the load's findings, the part's lock and whether the part is fresh (what its pack
sent, read from this controller's run state: `fundament_cli.pack.stale`), each line behind
`part <name>: `, each load with its own closing line, the exit status the worst; a part's
path (`SITE/<part>`) answers for that part alone. A part's lines are acknowledged in the
site's file, by an entry that names the part. The first line on stderr
names the release and the commit it was built from, as `fundament --version` does. Exit 0
with no line, 1 with any, acknowledged or not, 2 refused. `--roles-out` writes the site's role
catalogue, as `fundament-catalogue-roles --site --out` does, when the roles pass.
`--acknowledge-template` prints the new lines as entries of `acknowledged.yml` with an empty
reason instead; `--makefile-template` prints the release's site Makefile and reads no site.

No boundary here: this is the working tree's check, the converge checks the commit. The
site is the argument resolved against the working directory, or the nearest `site.yml` at or
above it (`fundament_secrets.site.site_directory`).
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from fundament_model import ModelError, load_site, site_roles_root
from fundament_model.policy_lock import lock_finding, proposed_finding
from fundament_model.rolespecs import collect, render
from fundament_model.site_roles import tree_problems
from fundament_model.vulns import expired_lines
from fundament_secrets.errors import SettingsError
from fundament_secrets.site import parts_of, site_directory, split_part

from . import acknowledged, layout, pack
from .converge import release
from .converge.errors import FAILED, OK, USAGE


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fundament check", description=__doc__.splitlines()[0],
                                allow_abbrev=False)
    p.add_argument("site_dir", metavar="SITE_DIR", nargs="?",
                   help="the site directory (default: the nearest site.yml at or above .)")
    p.add_argument("--roles-out", metavar="FILE", type=Path,
                   help="write the site roles' catalogue here when they pass")
    p.add_argument("--acknowledge-template", action="store_true",
                   help=f"print the new lines as {acknowledged.FILE} entries with an empty "
                        "reason, to fill in; writes no file")
    p.add_argument(layout.TEMPLATE_OPTION, action="store_true",
                   help="print the release's site Makefile, which every site carries "
                        "unchanged; reads no site")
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
    """(refusals, findings) of the site, or of the part `site_dir` names (`<site>/<part>`): a
    refusal stops the check, a finding is listed. A part's are its load's and its lock's; the
    roles, the release pin and the pages are its site's."""
    site_dir, part = split_part(site_dir)
    if not site_dir.is_dir():
        return [f"{site_dir}: no such directory"], []
    try:
        site = load_site(site_dir if part is None else site_dir / part)
    except ModelError as exc:
        return [f"model: {p}" for p in exc.problems], []
    findings = [f"finding: {f}" for f in site.findings]
    findings += [f"finding: {line}" for line in expired_lines(site, date.today())]
    if lock := lock_finding(site, site_dir):
        findings.append(f"finding: {lock}")
    if proposal := proposed_finding(site, site_dir):
        findings.append(f"finding: {proposal}")
    if part is not None:
        findings += [f"finding: {line}" for line in pack.stale(site, site_dir)]
        return [], findings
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
    if args.makefile_template:
        print(layout.MAKEFILE_TEMPLATE.read_text(encoding="utf-8"), end="")
        return OK
    print(release.identity(), file=sys.stderr)
    try:
        site_dir, part = split_part(site_directory(args.site_dir, part=True).resolve())
    except SettingsError as exc:
        print(str(exc), file=sys.stderr)
        print("check -: refused (1 problem(s))", file=sys.stderr, flush=True)
        return USAGE
    if part is not None:
        return _answer(site_dir, part, args, named=False)
    status = _answer(site_dir, None, args, named=True)
    if status == USAGE:  # a part loads its site first: it would refuse on the same lines
        return status
    return max([status, *(_answer(site_dir, name, args, named=True)
                          for name in parts_of(site_dir))])


def _answer(site_dir: Path, part: str | None, args: argparse.Namespace, named: bool) -> int:
    """One load's lines and its closing line; `named`: a part's lines say which part."""
    where = site_dir if part is None else site_dir / part
    refusals, findings = check(where, args.roles_out if part is None else None)
    found = acknowledged.Review(findings, [])
    if not refusals:
        try:
            found = acknowledged.review(findings, acknowledged.entries(site_dir, part))
        except ModelError as exc:
            refusals, found = list(exc.problems), acknowledged.Review([], [])
    head = f"part {part}: " if part is not None and named else ""
    for line in refusals:
        print(f"{head}{line}", file=sys.stderr)
    if args.acknowledge_template:
        print(acknowledged.template(found.new, part), end="")
    else:
        for line, reason in found.acknowledged:
            print(head + acknowledged.printed(line, reason))
        for line in found.new:
            print(f"{head}{line}")
    if refusals:
        outcome = f"refused ({len(refusals)} problem(s))"
    elif found.acknowledged:
        outcome = f"{len(found.new)} new, {len(found.acknowledged)} acknowledged"
    else:
        outcome = f"{len(found.new)} finding(s)" if found.new else "ok"
    name = site_dir.name if part is None else f"{site_dir.name}/{part}"
    print(f"check {name}: {outcome}", file=sys.stderr, flush=True)
    return USAGE if refusals else FAILED if found.new or found.acknowledged else OK
