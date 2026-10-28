"""`fundament converge SITE_DIR [--limit NAME]... [--tags T[,T]] [--check] [--no-hubs]`

Runs the product's `converge.yml` against the site, with a configuration and environment
the runner fixes (nothing from `ANSIBLE_*`, `ansible.cfg`, `~/.ansible` or `PYTHON*`), the
automation key in a run-scoped agent and a run-scoped `ssh_config`. Refuses a site or
product checkout that is not the operator's clean `main` (a guard, decision 40). No other
ansible-playbook argument passes: the caller cannot extend the configuration.

Exit: 0 ok; 1 a host failed or was unreachable, or a play or load error; 2 usage or
refused; 3 the automation key or a `stop` slot is missing; 4 the store or the site's run
lock is locked, denied or unreachable.
"""

from __future__ import annotations

import argparse
import os
import re
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any

from . import boundary, release, report
from .ansible_cfg import LOG, PLAY_REPORT, child_argv, child_env, write_config
from .errors import FAILED, MISSING, UNAVAILABLE, ConvergeError, Missing, Refused
from .settings import (
    RunLock,
    load_run_settings,
    path_refusal,
    remove_run_dir,
    run_dir,
    run_id,
    stale_runs,
)

SIGNALS = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)
# A tag names a phase or a role (a collection role's dotted name); nothing else passes.
TAG = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:-]*")
# ansible-playbook gets this long to stop on TERM before it is killed.
CHILD_STOP_SEC = 10.0


class Interrupted(ConvergeError):
    code = FAILED


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refused(f"usage: {message}")


def parser() -> argparse.ArgumentParser:
    p = _Parser(prog="fundament converge", allow_abbrev=False,
                description="Converge a site from its model, hermetic.")
    p.add_argument("site_dir", metavar="SITE_DIR", help="absolute path of the site checkout")
    p.add_argument("--limit", action="append", default=[], metavar="NAME",
                   help="a model host or class; repeatable; adds their hubs")
    p.add_argument("--tags", metavar="T[,T]", help="phases or roles to run")
    p.add_argument("--check", action="store_true", help="ansible check mode")
    p.add_argument("--no-hubs", action="store_true", help="do not refresh the limit's hubs")
    return p


def _raise_on(signum, _frame):
    raise Interrupted(f"interrupted by {signal.Signals(signum).name}")


def check_tags(tags: str | None) -> None:
    if tags is not None and not all(TAG.fullmatch(t) for t in tags.split(",")):
        raise Refused(f"--tags {tags!r}: comma-separated phase or role names only")


def site_path(text: str) -> Path:
    if problem := path_refusal(text):
        raise Refused(f"SITE_DIR {problem}")
    if not os.path.isabs(text) or ".." in Path(text).parts:
        raise Refused(f"{text}: SITE_DIR must be an absolute path without '..' (a relative "
                      "path follows the working directory)")
    if os.path.realpath(text) != text.rstrip("/") or not os.path.isdir(text):
        raise Refused(f"{text}: SITE_DIR must be an existing directory and its own real path")
    return Path(text)


def _stop(child: subprocess.Popen | None) -> None:
    if child is None or child.poll() is not None:
        return
    child.terminate()
    try:
        child.wait(CHILD_STOP_SEC)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()


def converge(args, facts: dict[str, Any]) -> int:
    """The run; `facts` collects what the report shows, also on a failure."""
    from fundament_model import ModelError, host_keys, load_site
    from fundament_model.entities import MANAGED
    from fundament_model.inventory import inventory
    from fundament_secrets import open_store

    from . import ssh, targets

    check_tags(args.tags)
    site_dir = site_path(args.site_dir)
    facts["site"] = str(site_dir)
    refusal = release.ansible_refusal()
    if refusal:
        raise Refused(refusal)
    product = release.product_checkout()
    for path, role in ((site_dir, "site"), (product, "product")):
        if path is not None and (refusal := boundary.checkout_refusal(path, role)):
            raise Refused(refusal)
    commit = boundary.head_commit(site_dir)
    facts["commit"] = commit
    try:
        site = load_site(site_dir)
    except ModelError as exc:
        facts["refusals"] = [f"model: {p}" for p in exc.problems]
        raise ConvergeError(f"{site_dir}: the model does not load ({len(exc.problems)} "
                            "problem(s))") from None
    facts["site"] = site.info.name
    inv = inventory(site)
    chosen = targets.targets(site, inv, args.limit, args.no_hubs)
    if not chosen.hosts:
        raise Refused("nothing to converge: no target")
    facts.update(targets=list(chosen.hosts), hubs=chosen.hubs, dropped=chosen.dropped)
    roles = targets.tier_roles(site, inv)
    plan = targets.tiers(inv, chosen)
    outside = tuple(Path(p) for p in (boundary.toplevel(site_dir), product) if p)
    settings = load_run_settings(site.info.name, outside=outside)
    tools = ssh.resolve_tools()
    facts["executables"] = {"python": sys.executable, **tools}
    with RunLock(settings.state):
        for stale in stale_runs(settings.state):
            ssh.clear_stale(stale, tools)
        rid = run_id()
        run = run_dir(settings.state, rid)
        out = settings.output / rid
        child: subprocess.Popen | None = None
        agent = ssh.Agent(run, tools)
        try:
            out.mkdir(mode=0o700)
            facts.update(run_id=rid, output=str(out), log=str(out / LOG))
            write_config(run, out, release.collection_root(), tools["ssh"])
            variables = targets.run_vars(site_dir, commit, rid, chosen, roles, plan)
            targets.write_run_files(run, site_dir, variables, chosen)
            store = open_store(site_dir)
            managed = inv.groups.get(MANAGED, ())
            strict = ssh.play_targets(site, managed)
            keys = host_keys(site)
            lines, empty = [], []
            for host in sorted(strict & set(chosen.hosts)):
                ref = keys[host].ref  # every play target has its stop ssh-host-key slot
                if store.exists(ref):  # operator-imported public key lines
                    lines += ssh.strict_lines(host, store.get(ref))
                else:
                    empty.append((host, ref))
            (run / ssh.SSH_CONFIG).write_text(
                ssh.ssh_config(run, inv, site_dir, tools["ssh"], strict))
            known = ssh.KnownHosts(run, settings.state)
            known.prepare(lines)
            agent.start()
            agent.add(store.get(ssh.AUTOMATION_KEY), settings.agent_key_lifetime)
            agent.verify(site_dir)
            if empty:  # after the agent: a jump's hop authenticates through it
                facts["scans"] = [
                    {"host": h, "ref": ref, "fingerprints": ssh.scan(
                        run, tools, h, inv.hosts[h].get("ansible_host", h))}
                    for h, ref in empty]
                raise Missing("play target host key(s) not imported: "
                              + ", ".join(h for h, _ in empty))
            child = subprocess.Popen(child_argv(run, check=args.check, tags=args.tags),
                                     env=child_env(os.environ, run), cwd=run)
            returncode = child.wait()
            facts["first_contacts"] = [vars(c) for c in known.merge_back(
                set(site.hosts), keys, site_dir)]
            play = report.read_play(out / PLAY_REPORT)
            facts["play"] = play
            generated = sorted(((play or {}).get("gate") or {}).get("generated") or {})
            facts["public_files"] = [f"public/{ref}.pub" for ref in generated
                                     if (site_dir / "public" / f"{ref}.pub").is_file()]
            return report.exit_code(play, returncode)
        finally:
            # A second Ctrl-C or TERM must not cut the teardown short: the agent holds the
            # key and the run directory the configuration until both are gone.
            for s in SIGNALS:
                signal.signal(s, signal.SIG_IGN)
            _stop(child)
            agent.stop()
            remove_run_dir(run)


def _code(exc: Exception) -> int:
    from fundament_secrets import SecretMissing, StoreDenied, StoreLocked, StoreUnreachable

    if isinstance(exc, ConvergeError):
        return exc.code
    if isinstance(exc, SecretMissing):
        return MISSING
    if isinstance(exc, StoreLocked | StoreDenied | StoreUnreachable):
        return UNAVAILABLE
    return FAILED


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv and argv[0] in ("-h", "--help"):
        parser().print_help()
        return 0
    facts: dict[str, Any] = {"site": "-", "versions": release.versions(), "targets": []}
    previous = {s: signal.signal(s, _raise_on) for s in SIGNALS}
    try:
        try:
            args = parser().parse_args(argv)
            code = converge(args, facts)
        except Exception as exc:  # every failure is a report line and a code, never a trace
            from fundament_secrets import SecretError

            code = _code(exc)
            known = isinstance(exc, ConvergeError | SecretError | OSError)
            facts.setdefault("refusals", []).append(
                str(exc) if known else f"error: {type(exc).__name__}: {exc}")
    finally:
        for s, handler in previous.items():
            signal.signal(s, handler)
    facts["exit"] = code
    out = Path(facts["output"]) if facts.get("output") else None
    text = report.write(out, facts) if out is not None and out.is_dir() else report.text(facts)
    sys.stderr.write(text)
    return code
