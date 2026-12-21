"""`fundament converge [--site DIR] [--limit NAME]... [--tags T[,T]] [--check] [--diff] [--no-hubs]
[--rekey HOST]`

Runs the product's `converge.yml` against the site, always with --diff and the compact output
(`fundament.core.compact`), with a configuration and environment
the runner fixes (nothing from `ANSIBLE_*`, `ansible.cfg`, `~/.ansible` or `PYTHON*`), the
automation key in a run-scoped agent and a run-scoped `ssh_config`. Refuses a site or
product checkout that is not the operator's clean `main` (a guard, decision 40). No other
ansible-playbook argument passes: the caller cannot extend the configuration.

Exit: 0 ok; 1 a host failed or was unreachable, or a play or load error; 2 usage or
refused (the site's release pin among it, unless `fundament --other-release` asks); 3 the
automation key or a `stop` slot is missing; 4 the store or the site's run lock is locked,
denied or unreachable.
"""

from __future__ import annotations

import argparse
import os
import re
import select
import signal
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fundament_model.entities import PHASES
from fundament_model.inventory import PCT_CONNECTION
from fundament_model.profile_table import ANSIBLE_TAGS
from fundament_secrets.errors import OperatorStep, SettingsError
from fundament_secrets.site import add_site_option, public_rel, site_directory, split_part
from fundament_secrets.store import RESOLVED_ENV

from . import boundary, record_check, release, report
from .ansible_cfg import (
    COMPACT_OUTPUT,
    DEFAULT_OUTPUT,
    LOG,
    PLAY_REPORT,
    child_argv,
    child_env,
    write_config,
)
from .errors import (
    FAILED,
    MISSING,
    OK,
    UNAVAILABLE,
    ConvergeError,
    HostKeyRefused,
    Missing,
    Refused,
    Unavailable,
)
from .settings import (
    RunLock,
    holder,
    load_run_settings,
    path_refusal,
    remove_run_dir,
    run_dir,
    run_id,
    settings_file,
    stale_runs,
)

# Every signal a terminal or a supervisor sends to stop a run (Ctrl-C, Ctrl-\\, hangup,
# TERM): each raises into the teardown, so the agent and the run directory go with the run.
SIGNALS = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP, signal.SIGQUIT)
# A tag's shape, before the site loads: one word Ansible reads as a tag, never an option.
TAG = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:-]*")
# ansible-playbook gets this long to stop on TERM before it is killed.
CHILD_STOP_SEC = 10.0
# The fact that holds the run's open store until `run_verb` takes it; never part of a report.
STORE = "store"
# The refs the run read, by name, from the run directory until `run_verb` checks the record.
RESOLVED = "resolved"


class Interrupted(ConvergeError):
    code = FAILED


class _Parser(argparse.ArgumentParser):
    """Every way out of the parser is a refusal: no exit 0 without a report."""

    def error(self, message):
        raise Refused(f"usage: {message}")

    def exit(self, status=0, message=None):
        raise Refused(f"usage: {(message or '').strip() or f'parser exit {status}'}")


def parser() -> argparse.ArgumentParser:
    p = _Parser(prog="fundament converge", allow_abbrev=False, add_help=False,
                description="Converge a site from its model, hermetic. -h or --help, as "
                            "the only argument, prints this.")
    add_site_option(p, part=True)
    p.add_argument("--limit", action="append", default=[], metavar="NAME",
                   help="a model host or class; repeatable; adds their hubs")
    p.add_argument("--tags", metavar="T[,T]",
                   help="phases, profile row tags or role names to run")
    p.add_argument("--check", action="store_true", help="ansible check mode, with --diff")
    p.add_argument("--diff", action="store_true",
                   help="name the mode in the report; a converge always shows what changes")
    p.add_argument("--no-hubs", action="store_true", help="do not refresh the limit's hubs")
    p.add_argument("--rekey", metavar="HOST",
                   help="accept the key this one host presents, for this run only (a "
                        "reinstalled host; check its fingerprint out of band)")
    add_at_option(p)
    return p


AT_HELP = ("dial this cloud VM at this address and not in its tunnel (the provider's address "
           "at its first contact); repeatable")


def add_at_option(p: argparse.ArgumentParser, text: str = AT_HELP) -> None:
    p.add_argument("--at", metavar="HOST=ADDRESS", action="append", help=text)


def parse(argv: list[str]) -> argparse.Namespace:
    try:
        return parser().parse_args(argv)
    except SystemExit as exc:  # argparse's own exits, whatever the override misses
        raise Refused(f"usage: the parser exited ({exc.code})") from None


def _raise_on(signum, _frame):
    raise Interrupted(f"interrupted by {signal.Signals(signum).name}")


def check_tags(tags: str | None) -> None:
    """The shape of --tags, before anything loads."""
    if tags is not None and not all(TAG.fullmatch(t) for t in tags.split(",")):
        raise Refused(f"--tags {tags!r}: comma-separated phase, tag or role names only")


def tag_refusal(tags: str | None, roles) -> str | None:
    """Why --tags names something the run cannot select, or None: a tag is a phase, a
    profile row's tag or a role of the run (`apply` tags each role with all three);
    Ansible's special tags change what runs and are refused by name."""
    if tags is None:
        return None
    names = tags.split(",")
    special = [t for t in names if t in ANSIBLE_TAGS]
    if special:
        return (f"--tags {', '.join(special)}: Ansible's special tags "
                f"({', '.join(ANSIBLE_TAGS)}) change what runs; name phases, tags or roles")
    entries = [e for es in roles.values() for e in es]
    valid = set(PHASES) | {t for e in entries for t in e.tags} | {e.role for e in entries}
    unknown = [t for t in names if t not in valid]
    if unknown:
        return (f"--tags {', '.join(unknown)}: neither a phase ({', '.join(PHASES)}), a "
                "profile row's tag nor a role of this site")
    return None


def site_target(argument: str | None, part: bool = True) -> tuple[Path, str | None]:
    """The site checkout and the part of the site the argument names (`<site>/<part>`), None
    for the site itself: the argument resolved against the working directory, or the nearest
    site.yml at or above it; then the rules, on the site's resolved directory. A run takes
    one load, the site or one part; without `part`, a part's path is refused."""
    try:
        text = str(site_directory(argument, part=part))
    except SettingsError as exc:
        raise Refused(str(exc)) from None
    if problem := path_refusal(text):
        raise Refused(f"--site {problem}")
    if not os.path.isabs(text) or ".." in Path(text).parts:
        raise Refused(f"{text}: --site must be an absolute path without '..' (a relative "
                      "path follows the working directory)")
    site_dir, part = split_part(text.rstrip("/") or "/")
    if os.path.realpath(site_dir) != str(site_dir) or not site_dir.is_dir():
        raise Refused(f"{text}: --site must be an existing directory and its own real path, "
                      "or a part of one")
    return site_dir, part


def site_path(argument: str | None) -> Path:
    """The site checkout of a command that takes a site and no part of one."""
    return site_target(argument, part=False)[0]


def loaded_at(root: Path, part: str | None) -> Path:
    """What a loader takes for the site at `root` (a checkout's directory, a snapshot's), or
    for its part."""
    return root if part is None else root / part


def outputs_gone() -> list[str]:
    """The run's standard streams nobody reads any more (a pipe closed at its other end, a
    terminal that hung up). Ansible stops at its next line to one of them."""
    gone = []
    for fd, name in ((1, "stdout"), (2, "stderr")):
        poller = select.poll()
        try:
            poller.register(fd, select.POLLOUT)
            events = poller.poll(0)
        except (OSError, ValueError):  # no such stream: not a reader that went away
            continue
        if any(event & (select.POLLERR | select.POLLHUP) for _, event in events):
            gone.append(name)
    return gone


def say(text: str) -> None:
    """The report to stderr; where nobody reads it any more, the run's directory holds it. The
    stream is then pointed at the null device, else the flush at exit fails again."""
    try:
        sys.stderr.write(text)
        sys.stderr.flush()
    except OSError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stderr.fileno())


def _stop(child: subprocess.Popen | None) -> None:
    if child is None or child.poll() is not None:
        return
    child.terminate()
    try:
        child.wait(CHILD_STOP_SEC)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()


def role_refusals(site, roles, root: Path, snap: Path) -> list[str]:
    """Each tier role whose `run` does not resolve in the release, with the profiles naming
    it, and every problem of the site's own roles in the snapshot `snap`."""
    from fundament_model import site_role_problems, site_roles_root

    from . import targets

    sources = targets.site_role_sources(site, snap)
    out = []
    for role in sorted({e.role for es in roles.values() for e in es}):
        run = targets.SITE_ROLE if role in sources else role
        for problem in release.role_refusals([run], root):
            rows = sorted({r.profile for rows in site.catalogue.profiles.values()
                           for r in rows if r.role == role})
            shown = f"{role}: {problem}" if run != role else problem
            out.append(f"{shown} (profile {', '.join(rows) or '-'})")
    return out + site_role_problems(snap, site_roles_root(snap))


def shared_dirs(site_dir: Path, top: str) -> boundary.Shared:
    """What the site reads beside its directory, as `/`-terminated paths inside the checkout
    `top`: the roles directory it shares (`site.yml site_roles`). The boundary checks
    it with the site's and the snapshot carries it. A site.yml the model refuses answers
    nothing here: `load_site` names the problem."""
    from fundament_model import ModelError, site_roles_root
    from fundament_model.site_roles import COLLECTIONS

    def inside(path: Path, key: str) -> str:
        rel = os.path.relpath(path, top)
        if rel == ".." or rel.startswith(f"..{os.sep}"):
            raise Refused(f"{site_dir}: {key} {path} lies outside the checkout {top}")
        return rel + "/"

    try:
        root = site_roles_root(site_dir)
    except ModelError:
        return boundary.Shared()
    return boundary.Shared(() if root == site_dir / COLLECTIONS
                           else (inside(root, "site_roles"),))


def _seed(site, site_dir: Path, store, strict, keys, hosts, read=None
          ) -> tuple[list[str], dict, list]:
    """The seed lines of every key the site holds, the public halves by host, and the run's
    play targets whose slot is empty. `read` limits the slot reads to those hosts: a store
    read is a process of git or the keychain each, and a session connects to few."""
    from . import ssh

    lines, halves, empty = [], {}, []
    for host in sorted(strict if read is None else strict & read):
        ref = keys[host].ref  # every play target has its stop ssh-host-key slot
        if store.exists(ref):  # operator-imported public key lines
            lines += ssh.strict_lines(host, store.get(ref))
        elif host in hosts:
            empty.append((host, ref))
    for host, key in sorted(keys.items()):
        if key.public and host not in strict:
            halves[host] = ssh.half_lines(site_dir, host, key.ref)
            lines += halves[host]
    return lines, halves, empty


def contacted(inv, hosts) -> list[str]:
    """The run's hosts and every jump their ssh_config blocks hop through, transitively:
    each is a host whose key the run accepts. A `pct` guest is none: its node is. The
    node of a guest whose run state is the operator's is, since the run asks it first."""
    out, todo = [], list(hosts)
    while todo:
        host = todo.pop(0)
        if host in out:
            continue
        variables = inv.hosts.get(host, {})
        if variables.get("ansible_connection") == PCT_CONNECTION:
            todo.append(variables["fundament_parent"])
            continue
        out.append(host)
        if variables.get("fundament_operator_run"):
            todo.append(variables["fundament_operator_run"]["node"])
        jump = (variables.get("fundament_jump") or {}).get("host")
        if jump:
            todo.append(jump)
    return out


def probe_host(run: Path, tools, host: str, address: str, halves, known,
               rekey: bool = False) -> tuple[list[str], str | None, str]:
    """One host's probe, before any task: the fingerprints it presents, the trust word and its
    line (`ssh.accepted`). The host `rekey` names is pinned on the key it presents when that
    is neither its half nor a carried line, in this run's seed only: the one trust path of a
    converge's `--rekey` and a session's."""
    from . import ssh

    presented = ssh.scan_keys(run, tools, host, address) if rekey else None
    prints = ([ssh.fingerprint(k) for k in presented] if presented is not None
              else ssh.scan(run, tools, host, address))
    word, line = ssh.accepted(host, prints, halves, known.carried, rekey=rekey)
    if word == ssh.REKEY:
        known.pin(host, presented)
    return prints, word, line


def _probe(run: Path, tools, inv, hosts, modes, halves, known, facts,
           rekey: str | None = None) -> list[str]:
    """Each contacted host with a public half or a carried line, probed before any task
    (key exchange only, the scan file never trusted): which key it presents decides its
    trust word; a key that is neither its half nor the line carried for its alias names
    it in the returned list, so a changed key stops the run before the play. The host
    `rekey` names is pinned on the key it presents, in this run's seed only."""
    from . import ssh

    reachable = ssh.ssh_hosts(inv)
    refused, facts["probes"] = [], []
    for host in hosts:
        if modes.get(host) != ssh.HALF and facts["host_trust"].get(host) != ssh.CARRIED:
            continue
        if host not in reachable:  # no ssh: nothing to probe, the pre-flight decides
            facts["host_trust"][host] = ssh.UNPROBED
            continue
        prints, word, line = probe_host(run, tools, host, reachable[host]["ansible_host"],
                                        halves, known, host == rekey)
        facts["probes"].append({"host": host, "fingerprints": prints,
                                "accepted": word or "none", "line": line})
        facts["host_trust"][host] = word or ssh.MISMATCH
        if word is None:
            refused.append(line)
    return refused


def part_host_refusal(site, name: str, site_dir: Path | None = None) -> str | None:
    """Why `name` is no host of this run though the site's directory holds its file: it is
    a part's own, and a run takes the site or one part, never both."""
    part = site.part_hosts.get(name)
    if part is None:
        return None
    return (f"{name}: a host of part {part}, not of site {site.info.name}; a run takes the "
            f"site or one part, never both: name the part, --site {site_dir or 'SITE'}/{part}")


def same_site(read, checked) -> None:
    """The snapshot's site is the one whose key and pin decided what the run uses, read from
    the worktree: before the snapshot there is no directory to write one to."""
    if (read.key, read.release) != (checked.key, checked.release):
        raise Refused(f"site.yml changed under the run: {checked.key} at release "
                      f"{checked.release} when it began, {read.key} at {read.release} in the "
                      "commit; run it again")


def refresh_store(store, key: str, facts: dict[str, Any]) -> None:
    """The store's clones brought to their remotes' tips before anything of the run reads
    the store: the host-key slots, the automation key and the gate in the child (G5). A
    remote out of reach, a clone that diverged from it, or a ref it would bring unencrypted,
    refuses the run with exit 4; a clone only ahead passes, and a store without a remote of
    its own is left as it is."""
    from fundament_secrets import StoreUnreachable, TransactionConflict
    from fundament_secrets.errors import SecretPlanted

    try:
        facts["store_refresh"] = store.refresh()
    except StoreUnreachable as exc:
        raise Unavailable(
            f"store refresh: {exc}; the run is refused before the secret gate, which would "
            "read a clone that may lag its remote. A controller that works alone offline sets "
            f"store_refresh = false in {settings_file(key)}") from None
    except (TransactionConflict, SecretPlanted) as exc:
        raise Unavailable(f"store refresh: {exc}") from None


@dataclass(frozen=True)
class Context:
    """What a verb plans a run from."""
    site: Any
    inv: Any
    site_dir: Path
    snapshot: Path
    commit: str
    run_id: str
    run: Path
    root: Path  # the release's collections
    as_of: str = ""  # the commit's time (`boundary.commit_time`), the bindings' `Site.as_of`
    output: Path | None = None  # the run's output directory, made before the play


@dataclass(frozen=True)
class Plan:
    """What differs between the verbs: the hosts whose empty host-key slot stops the run, those
    whose key is decided and probed before the play, the run files, the child's command, the
    host whose presented key this run accepts (`--rekey`), for the pack of a part its two
    ends (`ssh.End`): the one run whose agent holds the automation key of a second load, and
    the child's console output."""
    hosts: Sequence[str]
    probed: Sequence[str]
    write: Callable[[Path], None]
    argv: Callable[[Path], list[str]]
    rekey: str | None = None
    ends: Sequence[Any] = ()
    output: str = DEFAULT_OUTPUT
    at: Mapping[str, str] = field(default_factory=dict)  # `--at`, host -> address
    # Hosts whose way is decided though the run names none of them (a gateway, the signer),
    # where a key of theirs is known: never a first contact.
    unnamed: Sequence[str] = ()


def run_playbook(site_text: str, facts: dict[str, Any],
                 plan_of: Callable[[Context], Plan]) -> int:
    """One run of a playbook of the release against a site: the boundary, the lock, the run
    directory, the snapshot, the model, the agent, the host keys, the report and the teardown,
    the same for every verb; `facts` collects what the report shows, also on a failure."""
    from fundament_model import ModelError, host_keys, load_site, load_site_info
    from fundament_model.entities import MANAGED
    from fundament_model.inventory import inventory
    from fundament_secrets import open_store

    from . import snapshot, ssh, targets, ways

    def loaded(load: Callable[[Path], Any], directory: Path) -> Any:
        try:
            return load(directory)
        except ModelError as exc:
            facts["refusals"] = [f"model: {p}" for p in exc.problems]
            raise ConvergeError(f"{site_dir}: the model does not load "
                                f"({len(exc.problems)} problem(s))") from None

    site_dir, part = site_target(site_text)
    facts["site"] = str(loaded_at(site_dir, part))
    refusal = release.ansible_refusal()
    if refusal:
        raise Refused(refusal)
    product = release.product_checkout()
    top, prefix = boundary.toplevel(site_dir), boundary.prefix(site_dir)
    if top is None or prefix is None:
        raise Refused(f"{site_dir}: git cannot name its checkout or its path in it")
    shared = shared_dirs(site_dir, top)
    # The commit every reader of the run reads (decision 46, ruling 4): pinned by the check.
    commit = boundary.checked_commit(site_dir, "site", shared=shared)
    facts["commit"] = commit
    as_of = boundary.commit_time(site_dir, commit)
    if product is not None and (refusal := boundary.checkout_refusal(product, "product")):
        raise Refused(refusal)
    outside = tuple(Path(p) for p in (top, product) if p)
    info = loaded(load_site_info, loaded_at(site_dir, part))
    if refusal := release.pin_refusal(info.release):
        raise Refused(refusal)
    if warning := release.pin_warning(info.release):
        facts.setdefault("warnings", []).append(warning)
        say(f"warning: {warning}\n")
    settings = load_run_settings(info, site_dir, outside=outside)
    if not settings.store_refresh:
        facts["store_refresh"] = (f"skipped: store_refresh = false in {settings.file}; the "
                                  "store's clone is read as it is")
    tools = ssh.resolve_tools()
    facts["executables"] = {"python": sys.executable, **tools}
    rid = run_id()
    verb = " ".join(filter(None, (facts.get("verb"), facts.get("playbook"))))
    line = holder(verb or "run", rid)
    # A child that outlived its killed runner holds the lock: refused here, before
    # clear_stale could take its run directory and empty its agent.
    with RunLock(settings.state, line) as lock:
        for stale in stale_runs(settings.state):
            ssh.clear_stale(stale, tools)
        run = run_dir(settings.state, rid)
        out = settings.output / rid
        # Every store read of this process and of Ansible's workers names its ref in this file.
        os.environ[RESOLVED_ENV] = str(run / record_check.RESOLVED_FILE)
        child: subprocess.Popen | None = None
        agent = ssh.Agent(run, tools)
        known: ssh.KnownHosts | None = None  # set once prepared: merge_back runs then
        merge_failed = False
        generated: dict[str, dict] = {}
        try:
            # The site's snapshot holds its parts' files; a part's run loads the part from it.
            snap = loaded_at(snapshot.export_site(top, prefix, shared, commit,
                                                  run / snapshot.SNAPSHOT_DIR, site_dir.name),
                             part)
            site = loaded(load_site, snap)
            facts["site"] = site.info.name if part is None else f"{site.info.part_of}/{part}"
            same_site(site.info, info)
            inv = inventory(site)
            root = release.collection_root()
            if problems := release.dependency_refusals(root):
                facts.setdefault("refusals", []).extend(problems)
                raise Refused(f"{len(problems)} collection(s) missing from the release; "
                              "nothing ran")
            if problems := release.kit_refusals(root):
                facts.setdefault("refusals", []).extend(problems)
                raise Refused("the release lacks the host kit; nothing ran")
            plan = plan_of(Context(site, inv, site_dir, snap, commit, rid, run, root, as_of, out))
            keys = host_keys(site)
            out.mkdir(mode=0o700)
            facts.update(run_id=rid, output=str(out), log=str(out / LOG))
            if warning:
                (out / LOG).write_text(f"warning: {warning}\n", encoding="utf-8")
            write_config(run, out, root, tools["ssh"], plan.output)
            plan.write(run)
            # The view from the snapshot; public halves the gate writes go to the checkout.
            store = open_store(snap, public_root=site_dir / "public", checkout=site_dir)
            facts[STORE] = store  # for the end-of-run check, which outlives this run's failure
            if settings.store_refresh:
                refresh_store(store, info.key, facts)
            strict = ssh.play_targets(site, inv.groups.get(MANAGED, ()))
            seed, halves, empty = _seed(site, snap, store, strict, keys, plan.hosts)
            prepared = ssh.KnownHosts(run, settings.state)
            prepared.prepare(seed, set(site.hosts))
            known = prepared
            modes, words = ssh.trust(keys, strict, halves, known.carried, known.hashed)
            (run / ssh.SSH_CONFIG).write_text(
                ssh.ssh_config(run, inv, snap, tools["ssh"], modes, plan.ends))
            ssh.pin_ends(run, plan.ends)
            agent.start()
            agent.add(store.get(ssh.AUTOMATION_KEY), settings.agent_key_lifetime)
            # A pack alone: the other load's key, read through that load's view of the store.
            others = sorted({end.load for end in plan.ends} - {snap})
            for load in others:
                other = open_store(load, public_root=site_dir / "public", checkout=site_dir)
                agent.add(other.get(ssh.AUTOMATION_KEY), settings.agent_key_lifetime)
            agent.verify(snap, *others)
            # Scans and probes after the agent: a jump's hop authenticates through it.
            prints = ssh.known_prints(halves, known.carried)
            if plan.rekey is not None:
                prints.pop(plan.rekey, None)  # a new key: its way is any that answers
            dialled = [*contacted(inv, plan.probed),
                       *(h for h in plan.unnamed if prints.get(h))]
            # Else `choose` calls such a host no host of the run, which hides the reason.
            if unkeyed := sorted(set(plan.at) & set(plan.unnamed) - set(dialled)):
                raise Refused(f"--at {unkeyed[0]}: no key of it is known here, and a play makes "
                              "no first contact: converge it first, with the same --at")
            inv, chosen, taken = ways.choose(
                inv, dialled, known=prints, at=plan.at,
                probe=ways.prober(run, tools, snap, modes, plan.ends))
            facts["ways"] = [w.line for w in taken]
            targets.add_ways(run, chosen)
            (run / ssh.SSH_CONFIG).write_text(
                ssh.ssh_config(run, inv, snap, tools["ssh"], modes, plan.ends))
            reach = contacted(inv, plan.probed)  # a spoke's way may add its gateway
            if plan.rekey is not None and not (plan.rekey in reach and halves.get(plan.rekey)):
                raise Refused(f"--rekey {plan.rekey}: not a host this run connects to with a "
                              "committed public half; a host without one is trusted on first "
                              "use once its carried line is removed (`ssh-keygen -R`)")
            facts["host_trust"] = {h: words[h] for h in reach if h in words}
            facts["first_use"] = [h for h, w in facts["host_trust"].items()
                                  if w == ssh.FIRST_USE]
            if empty:
                facts["scans"] = [
                    {"host": h, "ref": ref, "fingerprints": ssh.scan(
                        run, tools, h, inv.hosts[h]["ansible_host"])
                        if inv.hosts[h].get("ansible_host") else []}
                    for h, ref in empty]
                raise Missing("play target host key(s) not imported: "
                              + ", ".join(h for h, _ in empty))
            refused = _probe(run, tools, inv, reach, modes, halves, known, facts, plan.rekey)
            facts["delivery_pending"] = [p["host"] for p in facts["probes"]
                                         if p["accepted"] in (ssh.PRE_DELIVERY, ssh.REKEY)]
            if refused:
                raise HostKeyRefused(
                    "host key(s) refused before the play (exit 3): " + "; ".join(refused))
            # The lock's descriptor goes along: a runner killed alone leaves the lock with
            # its child (RunLock).
            child = subprocess.Popen(plan.argv(run), env=child_env(os.environ, run), cwd=run,
                                     pass_fds=lock.fds)
            lock.write(f"{line}, ansible-playbook pid {child.pid}")
            returncode = child.wait()
            if returncode != 0 and (gone := outputs_gone()):
                facts.setdefault("warnings", []).append(
                    f"nobody reads {' and '.join(gone)} any more: ansible stops at its next "
                    "line to it, so a run that ended after that point was cut short and its "
                    "hosts may be half changed; the log holds the whole record, run it again "
                    "to finish")
            play = report.read_play(out / PLAY_REPORT)
            facts["play"] = play
            generated = ((play or {}).get("gate") or {}).get("generated") or {}
            # A report of what the gate wrote into the checkout, never a read of site data.
            facts["public_files"] = [f"{public_rel(part)}/{ref}.pub" for ref in sorted(generated)
                                     if (site_dir / public_rel(part) / f"{ref}.pub").is_file()]
            code = report.exit_code(play, returncode)
        finally:
            # A second Ctrl-C or TERM must not cut the teardown short: the agent holds the
            # key and the run directory the configuration until both are gone.
            for s in SIGNALS:
                signal.signal(s, signal.SIG_IGN)
            _stop(child)
            if known is not None:  # first-contact evidence survives every exit path
                # Only a probe's evidence drops a carried line, never the word planned for it.
                drop = frozenset(p["host"] for p in facts.get("probes", [])
                                 if p["accepted"] in (ssh.HALF, ssh.REKEY))
                try:
                    facts["first_contacts"] = [vars(c) for c in known.merge_back(
                        set(site.hosts), keys, snap, generated, drop)]
                except Exception as exc:  # reported; never replaces the run's own error
                    merge_failed = True
                    facts.setdefault("refusals", []).append(
                        f"known_hosts merge-back failed, first-contact evidence of this run "
                        f"is lost: {type(exc).__name__}: {exc}")
            agent.stop()
            facts[RESOLVED] = record_check.read_names(run / record_check.RESOLVED_FILE)
            os.environ.pop(RESOLVED_ENV, None)
            remove_run_dir(run)
    # Reached only without an exception: a lost merge turns an ok run into a failed one.
    return FAILED if merge_failed and code == OK else code


def converge(args, facts: dict[str, Any]) -> int:
    """The converge's plan: the targets and their hubs, the role orders, the slots."""
    from fundament_model import awaited_slots, converge_waves, run_slots

    from . import targets
    from .ways import parse_at

    check_tags(args.tags)
    at = parse_at(args.at)
    if args.rekey is not None:
        from .ssh import alias_word

        alias_word(args.rekey, "--rekey")
    facts["check"] = args.check
    facts["diff"] = args.check or args.diff
    facts["tags"] = args.tags  # a narrowed run says nothing about the rest of a host

    def plan_of(ctx: Context) -> Plan:
        chosen = targets.targets(ctx.site, ctx.inv, args.limit, args.no_hubs, ctx.site_dir)
        if not chosen.hosts:
            raise Refused("nothing to converge: no target")
        facts.update(targets=list(chosen.hosts), hubs=chosen.hubs, dropped=chosen.dropped,
                     unreached=chosen.unreached, planned=chosen.planned)
        roles = targets.tier_roles(ctx.site, ctx.inv)
        if problems := role_refusals(ctx.site, roles, ctx.root, ctx.snapshot):
            facts.setdefault("refusals", []).extend(problems)
            raise Refused(f"{len(problems)} problem(s) with the site's roles: a role that "
                          "does not resolve in the release's collections or a site role "
                          "the checks refuse; nothing ran")
        if refusal := tag_refusal(args.tags, roles):
            raise Refused(refusal)
        run_hosts = (*chosen.hosts, *chosen.hub_only)
        slots = run_slots(ctx.site, chosen.hosts, chosen.hub_only)
        awaited = awaited_slots(ctx.site, chosen.hosts)
        waves = targets.waves(converge_waves(ctx.site)[0], run_hosts)
        tiers = targets.tiers(ctx.inv, chosen)

        def write(run: Path) -> None:
            variables = targets.run_vars(
                ctx.snapshot, ctx.site_dir, ctx.commit, ctx.run_id, chosen, roles, tiers, slots,
                awaited, waves,
                targets.site_role_sources(ctx.site, ctx.snapshot), run / targets.SITE_PARAMS)
            targets.write_run_files(run, ctx.snapshot, variables, chosen, as_of=ctx.as_of)
            targets.write_site_params(run, ctx.site, chosen.hosts)

        return Plan(chosen.hosts, run_hosts, write,
                    lambda run: child_argv(run, check=args.check, tags=args.tags),
                    args.rekey, output=COMPACT_OUTPUT, at=at)

    return run_playbook(args.site, facts, plan_of)


def _code(exc: Exception) -> int:
    from fundament_secrets import SecretMissing, StoreDenied, StoreLocked, StoreUnreachable

    if isinstance(exc, ConvergeError):
        return exc.code
    if isinstance(exc, SecretMissing):
        return MISSING
    if isinstance(exc, StoreLocked | StoreDenied | StoreUnreachable):
        return UNAVAILABLE
    return FAILED


def unpushed_writes(store, facts: dict[str, Any]) -> dict[str, int]:
    """The end-of-run check: the commits of the store's clones their remotes lack, named in
    the report, and how many each provider holds. A write that stays on one controller is
    read by no other, so every run says it, whatever its own outcome."""
    try:
        found = store.unpushed()
    except Exception as exc:  # a check that cannot run says so, and never the run's failure
        facts["store_unpushed"] = [f"cannot be checked: {exc}"]
        return {}
    for type_, held in found.items():
        facts.setdefault("store_unpushed", []).extend([
            f"{type_}: the clone {held.copy} holds {len(held.commits)} commit(s) its remote "
            f"{held.remote} lacks:", *(f"{type_}:   {line}" for line in held.commits)])
    return {type_: len(held.commits) for type_, held in found.items()}


def push_answer(store, type_: str, count: int, ask: bool) -> str:
    """What became of `type_`'s unpushed commits: pushed where the person at the terminal
    says so, else left, with why."""
    left = "not pushed; the next store write pushes them"
    if not (ask and sys.stdin.isatty() and sys.stderr.isatty()):
        return f"{type_}: not pushed (no terminal to ask); the next store write pushes them"
    sys.stderr.write(f"{type_}: push the {count} commit(s) now? [y/N] ")
    sys.stderr.flush()
    try:
        answer = sys.stdin.readline()
    except KeyboardInterrupt:
        answer = ""
    if not answer.endswith("\n"):  # EOF or Ctrl-C leaves the prompt's line open
        sys.stderr.write("\n")
    if answer.strip().lower() not in ("y", "yes"):
        return f"{type_}: {left}"
    try:
        return f"{type_}: pushed {store.push(type_)} commit(s)"
    except Exception as exc:
        return f"{type_}: not pushed: {exc}; the commits stay in the clone"


def run_verb(body: Callable[[dict[str, Any]], int], verb: str = "converge",
             ask: bool = True) -> int:
    """`body` under the signals, and its report: every failure is a report line and a code,
    never a trace. A run that opened the store ends with the check for unpushed commits,
    which asks to push them at a terminal unless `ask` is off; the code stays the run's."""
    facts: dict[str, Any] = {"verb": verb, "site": "-", "versions": release.versions(),
                             "targets": []}
    previous = {s: signal.signal(s, _raise_on) for s in SIGNALS}
    try:
        try:
            code = body(facts)
        except Exception as exc:
            from fundament_secrets import SecretError

            code = _code(exc)
            known = isinstance(exc, ConvergeError | SecretError | OSError)
            if isinstance(exc, OperatorStep):
                text, *facts["steps"] = exc.lines
            else:
                text = str(exc) if known else f"error: {type(exc).__name__}: {exc}"
            facts.setdefault("refusals", []).append(text)
    finally:
        for s, handler in previous.items():
            signal.signal(s, handler)
    facts["exit"] = code
    store = facts.pop(STORE, None)
    resolved = facts.pop(RESOLVED, [])
    unpushed = unpushed_writes(store, facts) if store is not None else {}
    out = Path(facts["output"]) if facts.get("output") else None

    def written() -> str:
        return report.write(out, facts) if out is not None and out.is_dir() else report.text(facts)

    if out is not None and out.is_dir():
        written()  # the record holds its report too, which the check reads
        try:
            record_check.check(facts, store, resolved, out)
        except Exception as exc:  # a check that cannot run says so, and never the run's failure
            facts["record_check"] = {"read": len(resolved), "searched": 0, "hits": [],
                                     "unreadable": {"-": type(exc).__name__}}
    say(written())
    for type_, count in unpushed.items():
        line = push_answer(store, type_, count, ask)
        facts.setdefault("store_push", []).append(line)
        say(report.escaped(f"store push: {line}") + "\n")
        written()  # the kept report says what became of them
    return code


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv and argv[0] in ("-h", "--help"):
        parser().print_help()
        return 0
    return run_verb(lambda facts: converge(parse(argv), facts))
