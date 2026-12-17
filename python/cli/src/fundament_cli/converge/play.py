"""`fundament play [--site DIR] <collection>.<playbook> [-e key=value]... [--check] [--diff]` and
`fundament play --list`.

Runs a lifecycle playbook of a product collection the way the converge runs `converge.yml`
(`cli.run_playbook`): the release's configuration, the site's snapshot, the store, the agent, the
same boundary and exit codes. One verb, no per-playbook wrapper. `-e` outranks every projected
variable, so a key the model or Ansible owns is refused and every value is data, never a template.
The hosts are the playbook's: unlike a converge's limit, a value it reads may be any pattern.
Every play gets `fundament_play`: the run's output directory (`output`), where a play's own
report goes, the provider slots its controller tasks read (`controller_refs`, from
`fundament_model.controller_refs`), the only ones the secret lookup renders on the controller,
and for a value naming a play target that site rows select, how its carrier runs
them (`site_roles`, `site_role_plan`), what `linux.site_roles` reads. The pack of a part
(`PACK`) gets `pack` too: what it sends, and its two ends (`pack_binding`). A play in
`OPERATOR_PLAYS` is refused in an agent session before the site loads, as `fundament ssh` is.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

import yaml

from fundament_secrets.provider import AGENT_SESSION, agent_session
from fundament_secrets.site import add_site_option, parts_of

from . import release
from .ansible_cfg import PLAY_VARS, SSH_CONFIG, playbook_argv
from .cli import (
    Context,
    Plan,
    _Parser,
    add_at_option,
    part_host_refusal,
    run_playbook,
    run_verb,
)
from .errors import OK, Refused
from .ways import parse_at

NAMESPACE = "fundament"
# Run only by `fundament converge`, which writes its run.yml and limit.
RESERVED = "core"
PLAYBOOK = re.compile(r"[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*")
KEY = re.compile(r"[a-z][a-z0-9_]*")
# The runner's own variable of a play: data the playbook reads, never an `-e` key.
PLAY_VAR = "fundament_play"
# The pack of a part of a site: the one play that reaches hosts of two loads. Its ends are
# named by these words in the run, which no model host is called.
PACK = "storage.pack_part"
SOURCE, TARGET = "pack_source", "pack_target"
# Plays that read a provider's management token, act on a person, issue, rotate or revoke a
# credential, or hold a second load's key: an agent session never runs them, `--check`
# included, as it never runs `fundament ssh`. The refusal stops a mistake; the boundary is
# that a sandboxed agent cannot read the store.
OPERATOR_PLAYS = {
    "identity.ca_intermediate": "it mints the online signer with the VPN CA's key from the store",
    "identity.ca_revoke": "it revokes a person's certificates at the signer",
    "identity.hbac_enforce": "it changes at once who may log in where, for every person",
    "identity.issue_certificate": "it issues a person's certificate with the directory's admin "
                                  "password",
    "identity.offboard": "it ends a person's access at the directory, the IdP, the signer and "
                         "the services",
    "identity.onboard": "it sets a person's first password from the store",
    "network.vpn_list": "it reads the signer's journal and a person's groups at their holder",
    "identity.person_status": "it reads a person's accounts at the store's providers and on "
                              "every host that holds something of them",
    "identity.recovery_window": "it opens or closes a person's recovery access",
    "identity.restore_directory": "it overwrites every account of the directory from a backup",
    "identity.rotate_certificate": "it revokes a person's certificates and reissues them",
    "network.mesh_inventory": "it reads the mesh account with its management token",
    "network.mesh_converge": "it writes the mesh account with its management token",
    "storage.nfs_crl": "it signs the site CA's list of revoked host certificates, for the NFS "
                       "servers and the approval broker, with the CA's key from the store, and "
                       "`fundament ca revoke --host` records the revocation first",
    "network.vpn_groups": "it reads a person's groups at their holder",
    "network.vpn_sign": "it has the signer sign a person's VPN request",
    "network.vpn_client_cert": "it signs a person's VPN certificate with the VPN CA's key",
    PACK: "its run holds the automation keys of a site and of its part at once",
}


def _delegates(node: Any) -> bool:
    """Whether a task anywhere in the tree runs on another host than its play's."""
    if isinstance(node, dict):
        return "delegate_to" in node or any(_delegates(v) for v in node.values())
    if isinstance(node, list):
        return any(_delegates(v) for v in node)
    return False


def reaches_no_host(root: Path, playbook: str) -> bool:
    """Whether the playbook speaks to no host of the site: every play of its file runs on
    `localhost` and none of its tasks delegates. Read from the file, never declared by a play,
    so a play cannot ask for the exemption: it has it by what it says it runs on. Roles a play
    includes are not read, so a delegation in one of them still connects, and then over the
    run's ssh_config, which pins a host's key at connect time (a changed key is refused there);
    what such a play loses is only the refusal before the play."""
    collection, name = playbook.split(".")
    path = root / "ansible_collections" / NAMESPACE / collection / "playbooks" / f"{name}.yml"
    plays = yaml.safe_load(path.read_text(encoding="utf-8"))
    return isinstance(plays, list) and bool(plays) and all(
        isinstance(p, dict) and p.get("hosts") == "localhost" and not _delegates(p)
        for p in plays)


def agent_refusal(playbook: str) -> str | None:
    if playbook in OPERATOR_PLAYS and agent_session():
        return (f"fundament play {playbook} is the operator's: {OPERATOR_PLAYS[playbook]}, and "
                f"an agent session ({AGENT_SESSION}=1) never runs it")
    return None


def parser() -> argparse.ArgumentParser:
    p = _Parser(prog="fundament play", allow_abbrev=False, add_help=False,
                description="Run a lifecycle playbook of a product collection against a site. "
                            "-h or --help, as the only argument, prints this.")
    add_site_option(p, part=True)
    p.add_argument("playbook", metavar="COLLECTION.PLAYBOOK", help="see fundament play --list")
    p.add_argument("-e", action="append", default=[], metavar="KEY=VALUE", dest="extra",
                   help="a variable the playbook reads; repeatable")
    p.add_argument("--check", action="store_true", help="ansible check mode, with --diff")
    p.add_argument("--diff", action="store_true",
                   help="show what templates, copies and line edits change")
    add_at_option(p)
    return p


def arguments(site: Path, playbook: str, extra: list[str], check: bool,
              at: list[str] | None = None) -> argparse.Namespace:
    """What `play` takes from a command of its own (`person`, `ca list`): through the parser,
    so no option of the verb is missing."""
    return parser().parse_args(["--site", str(site), playbook,
                                *(word for pair in extra for word in ("-e", pair)),
                                *(word for pair in at or [] for word in ("--at", pair)),
                                *(["--check"] if check else [])])


def playbooks(root: Path) -> dict[str, str]:
    """`<collection>.<playbook>` -> the file's first comment line, for every playbook the
    release's own collections carry but the converge."""
    out = {}
    for path in sorted((root / "ansible_collections" / NAMESPACE).glob("*/playbooks/*.yml")):
        collection = path.parents[1].name
        if collection != RESERVED:
            first = next((line for line in path.read_text(encoding="utf-8").splitlines()
                          if line.startswith("# ")), "# ")
            out[f"{collection}.{path.stem}"] = first[2:]
    return out


def extra_vars(pairs: list[str]) -> dict[str, str]:
    """The shape of `-e`, before anything loads; Ansible's own names are refused here too."""
    from ansible.vars.reserved import is_reserved_name

    from fundament_model.rolespecs import MAGIC

    out: dict[str, str] = {}
    for pair in pairs:
        key, sep, value = pair.partition("=")
        if not sep or not KEY.fullmatch(key):
            raise Refused(f"-e {pair!r}: key=value, the key a lower-case variable name")
        if key.startswith("ansible_") or key in MAGIC or is_reserved_name(key):
            raise Refused(f"-e {key}: Ansible's own variable; a run's connection is the model's")
        if key == PLAY_VAR:
            raise Refused(f"-e {key}: the runner's own variable")
        out[key] = value
    return out


def _projected(extra: dict[str, str], inv: Any) -> list[str]:
    """The keys the projection writes on a host: `-e` would rewrite the model."""
    owned = {key for variables in inv.hosts.values() for key in variables}
    return sorted(set(extra) & owned)


def site_role_plan(ctx: Context, named: tuple[str, ...]) -> dict[str, dict[str, Any]]:
    """Each named play target that site rows select -> how its carrier runs them: the
    carrier, the target's reach (`profile_table.site_role_reach`, its words checked as the
    run's ssh configuration checks them) and its rows in converge order. The site roles' tree
    check runs first, as for a converge; a carrier whose key's public half the site lacks
    refuses."""
    from fundament_model import site_role_problems, site_roles_root
    from fundament_model.inventory import carrier_key_findings
    from fundament_model.profile_table import carried_targets, site_role_list, site_role_reach

    from . import ssh, targets

    site = ctx.site
    chosen = [h for h in named if site.hosts[h].reach
              and h in carried_targets(site, site.hosts[h].reach)]
    if not chosen:
        return {}
    if problems := site_role_problems(ctx.snapshot, site_roles_root(ctx.snapshot)):
        raise Refused("the site's roles: " + "; ".join(problems))
    missing = carrier_key_findings(site)
    sources = targets.site_role_sources(site, ctx.snapshot)
    out = {}
    for host in chosen:
        reach = site_role_reach(site, host)
        if reach["carrier"] in missing:
            raise Refused(missing[reach["carrier"]])
        ssh.alias_word(reach["host"], "play target")
        ssh.address_word(reach["address"], f"{host}'s address from its carrier")
        ssh.config_word(reach["user"], f"{host}'s login")
        out[host] = {"carrier": reach["carrier"], "target": reach,
                     "rows": [{"role": e.role, "source": sources[e.role]}
                              for e in site_role_list(site, host)]}
    return out


def pack_binding(ctx: Context) -> tuple[tuple[Any, ...], dict[str, Any]]:
    """What the pack's play reads (`fundament_play.pack`) and the two hosts its run reaches
    beside the inventory (`ssh.End`), from the part's load and its site's, both of the
    snapshot: the site's host that is read and the part's that is written, each at the address
    its own load connects to, pinned on the host key its own load commits, admitted by its
    own load's automation key. The run calls them SOURCE and TARGET. No name of either load
    connects anything: a twin carries its original's name."""
    from fundament_model import ModelError, load_site
    from fundament_model import pack as model

    from . import ssh

    part = ctx.site.part
    if part is None:
        commands = ", ".join(f"fundament part pack --site {ctx.site_dir}/{name}"
                             for name in parts_of(ctx.site_dir))
        raise Refused(f"{PACK} packs a part of a site, started by: "
                      f"{commands or 'fundament part pack, and this site has no part'}")
    home = ctx.snapshot.parent  # the site's directory in the snapshot, beside the part's path
    try:
        plan = model.plan(ctx.site, load_site(home))
    except ModelError as exc:
        raise Refused("; ".join(exc.problems)) from None
    binding = model.inputs(plan)
    binding["source"]["name"], binding["target"]["name"] = SOURCE, TARGET
    binding["again"] = f"fundament part pack --site {ctx.site_dir}/{part.name}"
    ends = (ssh.End(SOURCE, plan.source.address, plan.source.user, plan.source.key, home),
            ssh.End(TARGET, plan.target.address, plan.target.user, plan.target.key,
                    ctx.snapshot))
    return ends, binding


def unnamed_hosts(site: Any, inv: Any) -> tuple[str, ...]:
    """The hosts a play reaches without being told their names: a gateway for a revocation or
    a leaver, the online signer, the directory's servers. Their way is chosen like a named
    host's, so that a signer on a cloud spoke is reached through the gateway while the
    responder is down."""
    from fundament_model.bindings import ikev2_responder
    from fundament_model.ca import signer
    from fundament_model.people import backend, realm

    found = {h for h, v in inv.hosts.items()
             if "fundament_public" in v and ikev2_responder(site, h)}
    if (online := signer(site)) is not None:
        found.add(online.host)
    if backend(site) == "directory":
        found.update(realm(site).servers)
    return tuple(sorted(found & set(inv.hosts)))


def play(args: argparse.Namespace, facts: dict[str, Any]) -> int:
    from .ssh import KNOWN_HOSTS, SEED_HOSTS, resolve_tools
    from .targets import SITE_PARAMS, params_yaml, write_connection, write_site_params, write_source

    if not PLAYBOOK.fullmatch(args.playbook):
        raise Refused(f"{args.playbook!r}: <collection>.<playbook>, see fundament play --list")
    if refusal := agent_refusal(args.playbook):
        raise Refused(refusal)
    known = playbooks(release.collection_root())
    if args.playbook not in known:
        raise Refused(f"{args.playbook}: no playbook of the release; see fundament play --list")
    extra = extra_vars(args.extra)
    at = parse_at(args.at)
    facts["playbook"] = args.playbook
    facts["check"] = args.check
    facts["diff"] = args.check or args.diff

    def plan_of(ctx: Context) -> Plan:
        if owned := _projected(extra, ctx.inv):
            raise Refused(f"-e {', '.join(owned)}: the model's; it would outrank the projection")
        # What a run probes first: the hosts a value names. The rest stay under ssh_config's
        # strict blocks and fail at their first task.
        for key, value in extra.items():
            if refusal := part_host_refusal(ctx.site, value, ctx.site_dir):
                raise Refused(f"-e {key}={refusal}")
        # A play that reaches no host dials none: a host its values name is data (the provider's
        # name for an instance, the zone's names), and its key is of no concern to the play. A
        # play that reaches any keeps the probe of every host it names and of the ones it
        # reaches unnamed.
        alone = reaches_no_host(ctx.root, args.playbook)
        named = () if alone else tuple(dict.fromkeys(
            v for v in extra.values() if v in ctx.inv.hosts))
        facts["targets"] = list(named)
        carried = site_role_plan(ctx, named)
        ends, pack = pack_binding(ctx) if args.playbook == PACK else ((), None)

        def write(run: Path) -> None:
            from fundament_model import controller_refs

            variables: dict[str, Any] = dict(extra)
            # The output directory: where a play's own report goes, never the site. The
            # provider slots the play's controller tasks read, the only ones the secret lookup
            # renders on the controller. The site directory the snapshot was taken from, whose
            # repository the store opens for.
            # The run's copy of the carried file: what a play writes there, the run's end merges
            # back under the lock the run holds. `run` is the run's private directory.
            runner: dict[str, Any] = {
                "checkout": str(ctx.site_dir), "site_roles": carried,
                "run": str(run), "carried_hosts": str(run / KNOWN_HOSTS),
                "controller_refs": sorted(controller_refs(ctx.site).get(args.playbook, ()))}
            if ctx.output is not None:
                runner["output"] = str(ctx.output)
            if carried:
                write_site_params(run, ctx.site, carried)
                for host, entry in carried.items():
                    # The seed the runner wrote from the targets' host-key slots.
                    entry["target"] |= {
                        "known_hosts": str(run / SEED_HOSTS),
                        "connection": str(write_connection(run, ctx.site, host))}
                runner["site_params"] = str(run / SITE_PARAMS)
            if pack is not None:
                # What a stream runs under on the controller: the run's ssh and its file.
                runner["pack"] = pack | {
                    "ssh": [resolve_tools()["ssh"], "-F", str(run / SSH_CONFIG)]}
            variables[PLAY_VAR] = runner
            (run / PLAY_VARS).write_text(params_yaml(variables))
            write_source(run, ctx.snapshot, ctx.as_of)

        return Plan(named, named, write, lambda run: playbook_argv(
            run, f"{NAMESPACE}.{args.playbook}", check=args.check, diff=args.diff), ends=ends,
            at=at, unnamed=() if alone else unnamed_hosts(ctx.site, ctx.inv))

    return run_playbook(args.site, facts, plan_of)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv and argv[0] in ("-h", "--help"):
        parser().print_help()
        return OK
    if argv == ["--list"]:
        for name, line in playbooks(release.collection_root()).items():
            print(f"{name}  {line}")
        return OK
    return run_verb(lambda facts: play(parser().parse_args(argv), facts), "play")
