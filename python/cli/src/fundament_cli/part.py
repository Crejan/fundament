"""`fundament part build --site SITE_DIR/PART`: one re-runnable command that builds a part of a site
at home.

It orders converges and plays the product has, each a run of the part alone (`SITE_DIR/PART`
is its `--site`, so the load and the store's view are the part's), as a first install
orders them: the node, which creates its guests; each router VM by its build play; each
restored copy of the directory; the twins. It keeps no record of a run: a converge and a play
are idempotent and ask their hosts, so a second build runs them again and they change nothing
that is done. It stops at the first run that fails, with that run's status, and names what a
human does where a run fails by design: an image the node does not fetch, a restored copy
without a realm. A step the build does not do (the content of a share the part serves, which
the pack sends where the share names a dataset) is a human's act: the build stops there, says
what is to be done, and a second build goes on from it. Only such an act is kept, in the
part's run state (`<state>/build.json`, by the part's key), since no host can be asked; a
record that cannot be read says so and no act
counts as done. Before its first step the build stops while a host key of the part is pending
(`inventory.host_key_findings`), naming the hosts.

Exit: 0 built; a failed run's own status; 2 usage, a site's path, a part that does not load;
3 a human's act is due, or a host key is pending.

`fundament part pack --site SITE_DIR/PART`, the second verb, sends the part what it travels with
before departure: `fundament_cli.pack`.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fundament_model import ModelError, load_site
from fundament_model.homes import holds_homes
from fundament_secrets.errors import StoreDenied
from fundament_secrets.site import add_site_option, parts_of

from . import pack
from .converge import boundary, release, report
from .converge.cli import site_target
from .converge.errors import FAILED, MISSING, OK, UNAVAILABLE, USAGE, ConvergeError, Refused
from .converge.settings import load_run_settings

# The acts a build showed, in the part's run state.
RECORD = "build.json"
BOOTSTRAP = "fundament.network.opnsense_bootstrap"
APPLIANCE = "fundament.network.opnsense_converge"


@dataclass(frozen=True)
class Run:
    """A converge or a play of the product, as its own command takes it; `stop`: what a human
    does where it fails by design."""
    command: str
    args: tuple[str, ...]
    stop: tuple[str, ...] = ()

    def __str__(self) -> str:
        return shlex.join(("fundament", self.command, *self.args))


@dataclass(frozen=True)
class Act:
    """A step nothing in the product does: a human's, kept as shown since no host can be
    asked whether it is done."""
    key: str
    lines: tuple[str, ...]


def run(command: str, args: Sequence[str]) -> int:
    """One run, by the command an operator would type; its report is its own."""
    from .converge import cli, play

    return {"converge": cli.main, "play": play.main}[command](list(args))


def _converge(where: str, hosts: Sequence[str], stop: tuple[str, ...] = ()) -> Run:
    # No hubs: the build converges every host it builds in full, in order, and a hub of a
    # limited run may not exist yet.
    limits = [word for host in hosts for word in ("--limit", host)]
    return Run("converge", ("--site", where, *limits, "--no-hubs"), stop)


def plan(site: Any, where: str) -> tuple[list[Run | Act], list[str]]:
    """The build's steps in order, and what it leaves to a hand, from the part's load."""
    from fundament_model.guests import image_of
    from fundament_model.people import converged, directory_services
    from fundament_model.profile_table import role_list
    from fundament_model.query import providers

    part, hosts = site.part, site.hosts
    managed = [h for h in sorted(hosts) if converged(site, h) and not hosts[h].parked]
    waiting: dict[str, list[str]] = {}
    for name in sorted(hosts):
        place = hosts[name].placement
        if place is None or place.parent != part.node or hosts[name].kind == "container":
            continue
        image = image_of(site, hosts[name])
        if image is not None and "://" not in image.source:
            waiting.setdefault(f"image {image.name} ({image.source})", []).append(name)
    steps: list[Run | Act] = [_converge(where, [part.node], tuple(
        f"{image}: {part.node} fetches no path and no volume, so it is to lie there before "
        f"its converge creates {', '.join(guests)}" for image, guests in waiting.items()))]
    left = []
    for name in sorted(hosts):
        roles = {entry.role for entry in role_list(site, name)}
        firewall = ("-e", f"fundament_firewall={name}")
        if BOOTSTRAP in roles:
            steps.append(Run("play", ("--site", where, "network.opnsense_build", *firewall)))
        elif APPLIANCE in roles:
            left.append(f"appliance {name}, no router VM: `fundament play --site {where} "
                        f"network.opnsense_converge {' '.join(firewall)}`, --check first")
    copies = sorted({host for service in directory_services(site)
                     if site.services[service].params.get("restored_copy")
                     for host in providers(site, service) if host in managed})
    steps += [_converge(where, [name], (
        f"{name} is a restored copy of the realm: its converge fails while it holds no realm, "
        f"and the failed task names its backup directory. "
        f"`fundament part pack --site {where}` sends the newest full archive of the "
        f"directory of site {part.site} there, its .versions file with it, and prints the "
        "restore command with the archive's name: run that, then",
        f"  (where no dataset holds that directory, put the archive there by hand and run "
        f"`fundament play --site {where} identity.restore_directory -e host={name}`, adding "
        "-e archive= and the archive's file name there, which starts ipa-full-)"))
        for name in copies]
    for name in part.shares:
        share = site.storage.shares[name]
        if holds_homes(site, share):
            continue  # its content is the part's `homes`, which the pack sends
        steps.append(Act(f"share/{name}", (
            f"share {name}: `fundament part pack --site {where}` sends its dataset {share.dataset} "
            f"from site {part.site}, before the twins are converged."
            if share.dataset else
            f"share {name}: no play of the product brings its content from site {part.site}. "
            f"By hand: what {', '.join(providers(site, share.service))} serves under "
            f"{share.export}, before the twins are converged.",)))
    twins = sorted(h for h in part.twins if h in managed and h not in copies)
    if twins:
        steps.append(_converge(where, twins))
    built = {part.node, *copies, *twins}
    left += [f"{name}, the part's own: once it is installed, `fundament converge --site {where} "
             f"--limit {name}`" for name in managed if name not in built]
    return steps, left


def _say(line: str) -> None:
    print(report.escaped(line), file=sys.stderr, flush=True)


def _record(site: Any, site_dir: Path) -> Path:
    """The record's path in the part's run state: where the part's converge settings place
    it, by the part's key, never in a checkout."""
    outside = tuple(Path(p) for p in (boundary.toplevel(site_dir), release.product_checkout())
                    if p)
    return load_run_settings(site.info, site_dir, outside=outside).state / RECORD


def _shown(path: Path) -> set[str]:
    """The acts a build showed. A record that cannot be read says so and counts none."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, list) or not all(isinstance(key, str) for key in data):
            raise ValueError("not a list of acts")
    except FileNotFoundError:
        return set()
    except (OSError, ValueError) as exc:
        _say(f"{path}: the build's record cannot be read ({exc}); no act counts as done")
        return set()
    return set(data)


def _keep(path: Path, shown: set[str]) -> None:
    tmp = path.with_name(f"{path.name}.tmp")
    tmp.write_text(json.dumps(sorted(shown)) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def build(site_dir: Path, part: str) -> int:
    from fundament_model.inventory import host_key_findings

    where, head = str(site_dir / part), f"part {site_dir.name}/{part} build"
    again = f"then run it again: fundament part build --site {where}"
    try:
        site = load_site(site_dir / part)
    except ModelError as exc:
        for problem in exc.problems:
            _say(f"model: {problem}")
        return USAGE
    if pending := host_key_findings(site):
        _say(f"{head}: stopped before its first step, the host key of {', '.join(pending)} "
             "is pending")
        for line in pending.values():
            _say(f"  {line}")
        _say(again)
        return MISSING
    steps, left = plan(site, where)
    acts = {step.key for step in steps if isinstance(step, Act)}
    record = _record(site, site_dir) if acts else None
    shown = _shown(record) & acts if record is not None else set()
    for number, step in enumerate(steps, 1):
        at = f"{head}: step {number} of {len(steps)}"
        if isinstance(step, Act):
            if step.key in shown:
                continue
            _say(f"{at}: stopped, a human's act")
            for line in step.lines:
                _say(f"  {line}")
            _keep(record, shown | {step.key})
            _say(f"{again}; it takes the act as done and goes on from here")
            return MISSING
        _say(f"{at}: {step}")
        code = run(step.command, step.args)
        if code != OK:
            _say(f"{at}: stopped, exit {code} of {step}; its report is above")
            for line in step.stop:
                _say(f"  {line}")
            _say(again)
            return code
    _say(f"{head}: built")
    for key in sorted(shown):
        _say(f"  taken as done by hand: {key} ({record})")
    for line in left:
        _say(f"  left to a hand: {line}")
    return OK


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fundament part", description=__doc__.splitlines()[0],
                                allow_abbrev=False)
    verbs = p.add_subparsers(dest="verb", required=True)
    verbs.add_parser("build", help="the part's converges and plays in order, stopping where "
                     "a human must act; run again, it goes on")
    packing = verbs.add_parser("pack", help="before departure: the site's newest directory "
                               "archive, the homes and the shares the part names, sent to "
                               "the part and never back")
    packing.add_argument("--overwrite", action="append", default=[], metavar="NAME",
                         help="home/<login> or share/<name>: send it though the part wrote "
                              "to its copy since it was last sent; repeatable")
    packing.add_argument("--check", action="store_true",
                         help="ask both ends everything a pack asks and refuse what it "
                              "would refuse; send nothing")
    add_site_option(p, *verbs.choices.values(), part=True)
    return p


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        args = parser().parse_args(argv)
    except SystemExit as exc:
        return OK if exc.code == 0 else USAGE
    try:
        site_dir, part = site_target(args.site)
        if part is None:
            commands = ", ".join(f"fundament part {args.verb} --site {site_dir}/{name}"
                                 for name in parts_of(site_dir))
            raise Refused(f"{site_dir} is a site, and this command takes a part of one: "
                          f"{commands or 'it has none (no file under parts/)'}")
        if args.verb == "pack":
            return pack.pack(site_dir, part, args.overwrite, args.check, run)
        return build(site_dir, part)
    except (ConvergeError, StoreDenied, OSError) as exc:
        for text in report.refusal(exc):
            print(text, file=sys.stderr)
        return (exc.code if isinstance(exc, ConvergeError) else
                UNAVAILABLE if isinstance(exc, StoreDenied) else FAILED)
