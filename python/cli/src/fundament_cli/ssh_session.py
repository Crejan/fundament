"""`fundament ssh [--site DIR] HOST [-t] [-- CMD...]` and `fundament ssh-config [--site DIR]`.

`ssh` takes the operator to a model host as its login (root; a play target's own) with the
site's automation key, one session built from the converge's parts: the boundary and the
snapshot of the checked commit, the store (no refresh), the key piped into a short-lived
agent, a session directory under the state holding its own flock, a configuration from the
run's block writer that pins every host key and trusts none on first use, ssh as a child,
the teardown on every exit, and a record under the output directory. `--rekey HOST` accepts the
key one host with a committed half presents, for the session only, as the converge's does. A
pct guest is reached on its node: `pct enter <vmid>`, or `pct exec <vmid> -- CMD`. `fundament cp`
runs its copy in the same session (`session`, `Live`).

`ssh-config` prints what a session's configuration holds for every host, from the working
tree: it reads no store and writes nothing. An agent may run it; `ssh` is the operator's.

Exit: ssh's own code once it ran; else 2 refused (an agent session, usage, the boundary, a
host without a connection or a pinned key), 3 the automation key or a play target's slot is
missing, 4 the store is locked, denied or unreachable.
"""

from __future__ import annotations

import argparse
import json
import os
import pwd
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fundament_secrets.errors import OperatorStep, StoreDenied
from fundament_secrets.provider import AGENT_SESSION, agent_session
from fundament_secrets.site import add_site_option

from .converge import boundary, cli, release, report, snapshot, ssh, ways
from .converge.ansible_cfg import AGENT, SSH_CONFIG, tool_env
from .converge.errors import USAGE, Missing, Refused
from .converge.settings import (
    SESSIONS,
    SOCKET_ROOT,
    SessionLock,
    caller_home,
    load_run_settings,
    remove_run_dir,
    run_id,
    session_dir,
    session_sockets,
    stale_sessions,
)

# Signals that end a session: each raises into the teardown. While ssh runs, INT and QUIT
# are its own (`Live.run`).
ENDING = (signal.SIGHUP, signal.SIGTERM)
CHILDS = (signal.SIGINT, signal.SIGQUIT)
RECORD = "report.json"


def agent_refusal(verb: str) -> str | None:
    if agent_session():
        return (f"fundament {verb} is the operator's: it holds the site's automation key, "
                f"root on every host, and an agent session ({AGENT_SESSION}=1) never runs it; "
                "fundament ssh-config shows what a session pins")
    return None


@dataclass(frozen=True)
class Reach:
    """How a session reaches a host: the ssh host it connects to (itself, or a pct guest's
    node) and the guest's vmid."""
    host: str
    vmid: int | None = None


def reach(site, inv, host: str, site_dir: Path | None = None) -> Reach:
    """`host`'s way in, or Refused naming why there is none."""
    from fundament_model.inventory import PCT_CONNECTION, PCT_VMID

    if refusal := cli.part_host_refusal(site, host, site_dir):
        raise Refused(refusal)
    variables = inv.hosts.get(host)
    if variables is None:
        raise Refused(f"{host}: no host of the site's inventory (no such host, or a device)")
    if host in inv.unreachable:
        raise Refused(f"{host}: no connection derives for it (inventory.unreachable): "
                      f"{inv.unreachable[host]}")
    if site.hosts[host].parked:
        raise Refused(f"{host}: parked; a parked host has no connection")
    if site.hosts[host].planned:
        raise Refused(f"{host}: planned, not installed yet; it has no connection")
    if variables.get("ansible_connection") == PCT_CONNECTION:
        return Reach(variables["fundament_parent"], int(variables[PCT_VMID]))
    if not variables.get("ansible_host") or variables.get("ansible_connection"):
        raise Refused(f"{host}: no ssh connection derives for it")
    return Reach(host)


def hops(inv, way: Reach) -> list[str]:
    """The ssh hosts a session connects to: its host (a pct guest's node) and its jumps, a
    spoke's gateway behind a guest's parent among them; unlike a run's contacts, never the
    node of a guest whose run state is the operator's."""
    out = [way.host]
    while (jump := (inv.hosts[out[-1]].get("fundament_jump") or {}).get("host")) \
            and jump not in out:
        out.append(jump)
    return out


def session_argv(ssh_path: str, config: Path, site: str, way: Reach, command: list[str],
                 tty: bool) -> list[str]:
    """ssh through the session's file to `<host>.<site>`. A pct guest's command runs on its
    node: `pct enter <vmid>` with a terminal, or `pct exec <vmid> -- CMD` (pct exec runs it
    without a shell). Every word of CMD is quoted for the remote shell, ssh joins its argv with
    spaces, so the host receives exactly the argv given."""
    remote = [shlex.quote(w) for w in command]
    if way.vmid is not None and command:
        remote = ["pct", "exec", str(way.vmid), "--", *remote]
    elif way.vmid is not None:
        remote, tty = ["pct", "enter", str(way.vmid)], True
    return [ssh_path, "-F", str(config), *(["-t"] if tty else []), f"{way.host}.{site}",
            *(["--", *remote] if remote else [])]


def unpinned_refusal(site_dir: Path, hosts: list[str]) -> str:
    return (f"no pinned host key for {', '.join(hosts)} (no public half, no slot value, "
            "nothing carried here); a session never trusts on first use: converge it once "
            f"(fundament converge --site {site_dir} --limit {hosts[0]}), or merge another "
            f"controller's carried file (fundament controller import-known-hosts --site "
            f"{site_dir}, adding the path of a copy of that file: known_hosts in its run state "
            "directory, by default under ~/.local/state/fundament/)")


@contextmanager
def timed(record: dict[str, Any], phase: str) -> Iterator[None]:
    """The phase's monotonic duration, in seconds, as `record["timing"][phase]`, set also when
    the phase raises: the record shows where a slow or refused session spent its time."""
    began = time.monotonic()
    try:
        yield
    finally:
        record.setdefault("timing", {})[phase] = round(time.monotonic() - began, 3)


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ignore(_signum, _frame) -> None:
    """A handler, not SIG_IGN: a child inherits SIG_IGN, and ssh keeps an ignored INT."""


@dataclass
class Live:
    """An open session: its configuration, its agent's environment, the way to the host."""
    site: str
    site_dir: Path  # the checkout, for messages
    config: Path
    tools: dict[str, str]
    env: dict[str, str]
    way: Reach
    record: dict[str, Any]

    def argv(self, command: list[str], tty: bool = False) -> list[str]:
        return session_argv(self.tools["ssh"], self.config, self.site, self.way, command, tty)

    def run(self, argv: list[str], **popen: Any) -> int:
        """A child under the session's agent; INT and QUIT are the child's while it runs, HUP
        and TERM stop it and end the session."""
        previous = {s: signal.signal(s, _ignore) for s in CHILDS}
        child = None
        try:
            child = subprocess.Popen(argv, env=self.env, **popen)
            return child.wait()
        finally:
            for s, handler in previous.items():
                signal.signal(s, handler)
            cli._stop(child)


@contextmanager
def session(site_text: str | None, host: str, record: dict[str, Any],
            at: Mapping[str, str] | None = None, rekey: str | None = None) -> Iterator[Live]:
    """The converge's steps up to its agent, for one host: the boundary, the snapshot, the
    model, the store, the host keys, the session's directory, agent, way (`ways.choose`) and
    configuration; the teardown on every exit. The host `rekey` names is pinned on the key it
    presents, in the session's seed only (`accept_rekey`)."""
    from fundament_model import ModelError, host_keys, load_site, load_site_info
    from fundament_model.entities import MANAGED
    from fundament_model.inventory import inventory
    from fundament_model.secret_site import view
    from fundament_secrets import open_store

    def loaded(load: Callable[[Path], Any], directory: Path) -> Any:
        try:
            return load(directory)
        except ModelError as exc:
            raise Refused(f"{site_dir}: the model does not load: "
                          + "; ".join(exc.problems)) from None

    began = time.monotonic()
    site_dir, part = cli.site_target(site_text)
    where = cli.loaded_at(site_dir, part)  # the site or the part, as the operator names it
    record["site"] = str(where)
    with timed(record, "boundary"):
        product = release.product_checkout()
        top, prefix = boundary.toplevel(site_dir), boundary.prefix(site_dir)
        if top is None or prefix is None:
            raise Refused(f"{site_dir}: git cannot name its checkout or its path in it")
        shared = cli.shared_dirs(site_dir, top)
        commit = boundary.checked_commit(site_dir, "site", shared=shared)
        record["commit"] = commit
        if product is not None and (refusal := boundary.checkout_refusal(product, "product")):
            raise Refused(refusal)
    with timed(record, "settings"):
        outside = tuple(Path(p) for p in (top, product) if p)
        info = loaded(load_site_info, where)
        if refusal := release.pin_refusal(info.release):
            raise Refused(refusal)
        if warning := release.pin_warning(info.release):
            record.setdefault("warnings", []).append(warning)
            print(f"warning: {warning}", file=sys.stderr, flush=True)
        settings = load_run_settings(info, site_dir, outside=outside)
        tools = ssh.resolve_tools()
    sid = run_id()
    out: Path | None = None
    with ExitStack() as held:
        with timed(record, "sweep"):
            (settings.state / SESSIONS).mkdir(mode=0o700, exist_ok=True)
            with SessionLock(settings.state / SESSIONS / "lock"):
                for stale in stale_sessions(settings.state):
                    ssh.clear_stale(stale, tools)
                path = session_dir(settings.state, sid)
                held.enter_context(SessionLock(path / "lock"))
        agent = ssh.Agent(path, tools)
        try:
            with timed(record, "snapshot"):
                snap = cli.loaded_at(snapshot.export_site(
                    top, prefix, shared, commit, path / snapshot.SNAPSHOT_DIR, site_dir.name),
                    part)
            with timed(record, "load"):
                site = loaded(load_site, snap)
                cli.same_site(site.info, info)
            with timed(record, "inventory"):
                inv = inventory(site)
                way = reach(site, inv, host, site_dir)
                contacted = hops(inv, way)
                record["via"] = way.host if way.host != host else (contacted[1:] or [None])[0]
                keys = host_keys(site)
                strict = ssh.play_targets(site, inv.groups.get(MANAGED, ()))
            with timed(record, "store_open"):
                # The model is loaded already: the store's view derives from it, not from a
                # second load of the snapshot.
                store = open_store(snap, public_root=site_dir / "public", view=view(site, snap),
                                   checkout=site_dir)
            with timed(record, "host_keys"):
                seed, halves, empty = cli._seed(site, snap, store, strict, keys, contacted,
                                                read=frozenset(contacted))
            if empty:
                raise Missing("play target host key(s) not imported: " + ", ".join(
                    f"{h} ({ref}; after an out-of-band check, fundament secret put --site "
                    f"{where} {ref}, adding --from-file and a file with the host's public key "
                    "lines)" for h, ref in empty))
            with timed(record, "known_hosts"):
                known = ssh.KnownHosts(path, settings.state)
                known.prepare(seed, set(site.hosts))
                modes = ssh.session_modes(inv, strict, halves, known.carried)
                if unpinned := [h for h in contacted if h not in modes]:
                    raise Refused(unpinned_refusal(where, unpinned))
                sockets = session_sockets(path)
                config = path / SSH_CONFIG
            with timed(record, "agent_start"):
                agent.start()
            with timed(record, "key_load"):
                agent.add(store.get(ssh.AUTOMATION_KEY), settings.agent_key_lifetime)
            # The key is in the agent; a session that stays for hours keeps no store open.
            store.release()
            with timed(record, "agent_verify"):
                agent.verify(snap)
            with timed(record, "ways"):
                prints = ssh.known_prints(halves, known.carried)
                if rekey is not None:
                    prints.pop(rekey, None)  # a new key: its way is any that answers
                inv, _, taken = ways.choose(
                    inv, contacted, known=prints,
                    at=at or {}, probe=ways.prober(path, tools, snap, modes))
                record["ways"] = [w.line for w in taken]
                for line in (w.line for w in taken if not w.tunnel):
                    print(report.escaped(f"way {line}"), file=sys.stderr)
                contacted = hops(inv, way)  # a spoke's way may add its gateway
                record["via"] = way.host if way.host != host else (contacted[1:] or [None])[0]
                if unpinned := [h for h in contacted if h not in modes]:
                    raise Refused(unpinned_refusal(where, unpinned))
                config.write_text(ssh.session_config(path, inv, snap, site.info.name,
                                                     tools["ssh"], modes, sockets / AGENT))
            if rekey is not None:
                with timed(record, "rekey"):
                    record["rekey"] = accept_rekey(rekey, path, tools, inv, contacted, halves,
                                                   known)
            out = settings.output / sid
            out.mkdir(mode=0o700)
            public = ssh.half_path(snap, ssh.AUTOMATION_KEY).read_text()
            record.update(site=site.info.name, id=sid, start=_now(),
                          key=ssh.fingerprint(ssh.key_of(public)), output=str(out))
            record["timing"]["before_connect"] = round(time.monotonic() - began, 3)
            write_record(out, record)
            yield Live(site.info.name, where, config, tools,
                       tool_env(os.environ, sockets / AGENT), way, record)
        except BaseException as exc:
            record.setdefault("exit", cli._code(exc) if isinstance(exc, Exception) else 1)
            raise
        finally:
            for s in (*ENDING, *CHILDS):  # a second signal must not cut the teardown short
                signal.signal(s, signal.SIG_IGN)
            with timed(record, "teardown"):
                agent.stop()
                remove_run_dir(path)
            if out is not None:
                record["end"] = _now()
                write_record(out, record)


def accept_rekey(rekey: str, run: Path, tools: dict[str, str], inv, contacted: list[str],
                 halves: Mapping[str, list[str]], known: ssh.KnownHosts) -> dict[str, Any]:
    """The converge's probe of the host `rekey` names (`cli.probe_host`), its lines on stderr
    before the command runs. The key it presents, when that is neither its half nor a carried
    line, is pinned in the session's seed, which goes with the session: nothing is carried,
    committed or stored."""
    reachable = ssh.ssh_hosts(inv)
    if rekey not in contacted or rekey not in reachable or not halves.get(rekey):
        raise Refused(f"--rekey {rekey}: not a host this session connects to with a committed "
                      "public half (the host named, or the node or gateway its way goes "
                      "through)")
    prints, word, line = cli.probe_host(run, tools, rekey, reachable[rekey]["ansible_host"],
                                        halves, known, rekey=True)
    print(report.escaped(f"probe: {line}"), file=sys.stderr, flush=True)
    print(report.escaped(f"host key accepted for {rekey}: {report.ACCEPTED[word]}"),
          file=sys.stderr, flush=True)
    return {"host": rekey, "fingerprints": prints, "accepted": word, "line": line}


def write_record(out: Path, record: dict[str, Any]) -> None:
    """The session's record: who, from where, to which host, with which key, when, and how
    it ended; never a command's text or a file's content."""
    (out / RECORD).write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")


def base_record(verb: str) -> dict[str, Any]:
    return {"verb": verb, "user": pwd.getpwuid(os.getuid()).pw_name,
            "controller": socket.gethostname(), "versions": release.versions()}


def run_session_verb(verb: str, body: Callable[[dict[str, Any]], int]) -> int:
    """`body` under the session's signals: a refusal is one stderr line and a code; once the
    session ran, the last line names the host, the exit and the record."""
    if refusal := agent_refusal(verb):
        print(report.escaped(f"refused: {refusal}"), file=sys.stderr)
        return USAGE
    record = base_record(verb)
    previous = {s: signal.signal(s, cli._raise_on) for s in (*ENDING, *CHILDS)}
    try:
        try:
            code = body(record)
        except Exception as exc:
            from fundament_secrets import SecretError

            code = cli._code(exc)
            known = isinstance(exc, cli.ConvergeError | SecretError | OSError)
            for line in report.refusal(exc) if known else [
                    report.escaped(f"error: {type(exc).__name__}: {exc}")]:
                print(line, file=sys.stderr)
    finally:
        for s, handler in previous.items():
            signal.signal(s, handler)
    if record.get("output"):
        print(report.escaped(f"fundament {verb}: {record.get('host')} exit {code}; record "
                             f"{record['output']}/{RECORD}"), file=sys.stderr)
    return code


# -- fundament ssh --------------------------------------------------------------------------


def ssh_parser() -> argparse.ArgumentParser:
    p = cli._Parser(prog="fundament ssh", allow_abbrev=False, add_help=False,
                    usage="fundament ssh [--site DIR] [-t] [--at HOST=ADDRESS] [--rekey HOST] HOST "
                          "[-- CMD...]",
                    description="A shell or a command on a model host as root, with the site's "
                                "automation key in a session agent. -h or --help, as the "
                                "only argument, prints this.")
    add_site_option(p, part=True)
    p.add_argument("host", metavar="HOST", help="a model host; a pct guest runs on its node")
    p.add_argument("-t", action="store_true", dest="tty",
                   help="a terminal for CMD (a shell and pct enter always take one)")
    cli.add_at_option(p)
    p.add_argument("--rekey", metavar="HOST",
                   help="accept the key this one host presents, for this session only (a "
                        "host whose slot key is not installed yet; check its fingerprint out "
                        "of band)")
    return p


def split(argv: list[str]) -> tuple[list[str], list[str]]:
    """The words before the first `--`, and the command after it."""
    if "--" in argv:
        at = argv.index("--")
        return argv[:at], argv[at + 1:]
    return argv, []


def parse(p: argparse.ArgumentParser, argv: list[str]) -> argparse.Namespace:
    try:
        return p.parse_args(argv)
    except SystemExit as exc:  # argparse's own exits, whatever the override misses
        raise Refused(f"usage: the parser exited ({exc.code})") from None


def ssh_command(args: argparse.Namespace, command: list[str], record: dict[str, Any]) -> int:
    host = ssh.alias_word(args.host, "HOST")
    record["host"] = host
    rekey = None if args.rekey is None else ssh.alias_word(args.rekey, "--rekey")
    with session(args.site, host, record, ways.parse_at(args.at), rekey) as live:
        with timed(record, "ssh"):
            code = live.run(live.argv(command, args.tty))
        record["exit"] = code
        return code


def ssh_main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv in (["-h"], ["--help"]):
        ssh_parser().print_help()
        return 0
    words, command = split(argv)
    return run_session_verb("ssh", lambda record: ssh_command(
        parse(ssh_parser(), words), command, record))


# -- fundament ssh-config -------------------------------------------------------------------


def config_lines(site_dir: Path) -> list[str]:
    """What a session's configuration holds for every host of the working tree: the pinned
    keys, then the blocks; play targets pinned from the store at the session."""
    from fundament_model import ModelError, host_keys, load_site
    from fundament_model.entities import MANAGED
    from fundament_model.inventory import inventory

    try:
        site = load_site(site_dir)
    except ModelError as exc:
        raise Refused(f"{site_dir}: the model does not load: " + "; ".join(exc.problems)) \
            from None
    inv = inventory(site)
    name = site.info.name
    keys = host_keys(site)
    strict = ssh.play_targets(site, inv.groups.get(MANAGED, ()))
    notes: list[str] = []
    halves = {}
    for host, key in sorted(keys.items()):
        if key.public and host not in strict:
            try:
                halves[host] = ssh.half_lines(site_dir, host, key.ref)
            except Refused as exc:
                notes.append(f"#   {host}: {exc}")
    top = boundary.toplevel(site_dir)
    product = release.product_checkout()
    try:
        settings = load_run_settings(site.info, site_dir, create=False,
                                     outside=tuple(Path(p) for p in (top, product) if p))
        state = settings.state
        carried, _hashed = ssh.carried_lines(ssh.carried_text(state), set(site.hosts))
        where = f"the lines carried in {state / ssh.KNOWN_HOSTS}"
    except (cli.ConvergeError, StoreDenied, OSError) as exc:
        state, carried = Path("<state>"), {}
        why = (f"the run state lies under the bare site name: fundament controller check --site "
               f"{site_dir}") if isinstance(exc, OperatorStep) else exc
        where = f"no carried file ({why})"
    modes = ssh.session_modes(inv, strict, halves, carried)
    session = state / SESSIONS / "s-<id>"
    try:
        agent = caller_home().joinpath(*SOCKET_ROOT, "<id>", AGENT)
    except Exception:  # StoreDenied: a $HOME other than the passwd home; a placeholder then
        agent = Path("<socket dir>") / AGENT
    lines = [f"# fundament ssh-config {name}: what a `fundament ssh` session pins, from the "
             f"working tree and {where}; no store is read, nothing is written.",
             "# Connections through it need a `fundament ssh` or `fundament cp` session: the "
             "key is in the session's agent only while the session runs.",
             "#", "# pinned host keys"]
    for host, mode in sorted(modes.items()):
        if mode == ssh.SLOT:
            lines.append(f"#   {host}.{name}: pinned from the store at the session "
                         f"({keys[host].ref}, a play target's slot)")
            continue
        source = halves.get(host) or carried.get(host, [])
        what = "its committed public half" if halves.get(host) else "carried here"
        lines += [f"#   {host}.{name}: {line} ({what})" for line in source]
        if halves.get(host) and carried.get(host):
            lines += [f"#   {host}.{name}: {line} (carried here, until its converge installs "
                      "the slot key)" for line in carried[host]]
    lines.append("# not reached by a session of its own")
    first_use = []
    for host in sorted(inv.hosts):
        try:
            way = reach(site, inv, host)
        except Refused as exc:
            lines.append(f"#   {exc}")
            continue
        missing = [h for h in hops(inv, way) if h not in modes and h != host]
        through = f"; refused while {', '.join(missing)} has no pinned key" if missing else ""
        if way.vmid is not None:
            lines.append(f"#   {host}: a pct guest: fundament ssh {host} runs pct enter "
                         f"{way.vmid} on {way.host}.{name}{through}")
        elif host not in modes:
            first_use.append(host)
        elif missing:
            lines.append(f"#   {host}: its block is written{through}")
    if first_use:
        lines.append(f"#   {', '.join(first_use)}: " + unpinned_refusal(site_dir, first_use))
    lines += [f"# {h}.{name}: dialled at its tunnel address below; a session takes another way "
              f"where that does not answer ({', '.join(other)})"
              for h, v in sorted(inv.hosts.items()) if ways.dialled(v)
              if (other := [*([f"through {v['fundament_behind']['host']}"]
                              if "fundament_behind" in v else []),
                            *([v["fundament_public"]] if v.get("fundament_public") else []),
                            *(["--at"] if "fundament_public" in v else [])])]
    lines += notes
    ssh_path = shutil.which("ssh") or "ssh"
    text = ssh.session_config(session, inv, site_dir, name, ssh_path, modes, agent)
    return lines + ["", *text.splitlines()]


def config_main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    p = argparse.ArgumentParser(prog="fundament ssh-config", allow_abbrev=False,
                                description="What a fundament ssh session's configuration "
                                            "pins for every host; read-only, no store.")
    add_site_option(p)
    try:
        args = p.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code == 0 else USAGE
    try:
        lines = config_lines(cli.site_path(args.site))
    except (Refused, OSError) as exc:
        print(report.escaped(f"refused: {exc}"), file=sys.stderr)
        return USAGE
    for line in lines:
        print(report.escaped(line))
    return 0
