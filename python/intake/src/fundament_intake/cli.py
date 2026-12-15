"""`fundament names|discover|adopt|flows|boot`: thin layers over the library. Every command takes
--site (default: the nearest site.yml at or above .) and --json: progress events and the
result as JSON lines on stdout, an error as `{"error": <code>, ...}`. Nothing prompts: a
model write is shown as a plan and applied with --apply.

Exit codes: 0 done, 1 refused or failed (the error's code says why), 2 usage or a site that
does not load.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fundament_model import ModelError, load_site
from fundament_secrets.errors import SettingsError
from fundament_secrets.site import add_site_option, parts_of, site_directory, split_part

from . import adopt as adoption
from . import boot as booting
from . import departed as leaving
from . import discover as discovery
from . import flows as lock
from . import names as pools
from .errors import MODEL, STORE, USAGE, IntakeError
from .events import Event
from .plan import Plan, apply_plan

OK, FAILED, BAD = 0, 1, 2


class Output:
    def __init__(self, as_json: bool) -> None:
        self.json = as_json

    def event(self, event: Event) -> None:
        if self.json:
            print(json.dumps(event.to_dict(), default=str), flush=True)
        else:
            print(event.message, file=sys.stderr, flush=True)

    def result(self, data: dict[str, Any], text: str) -> None:
        if self.json:
            print(json.dumps({"result": data}, default=str), flush=True)
        elif text:
            print(text)

    def error(self, exc: IntakeError) -> int:
        if self.json:
            print(json.dumps(exc.to_dict()), flush=True)
        else:
            print(f"[{exc.code}] {exc.message}", file=sys.stderr)
            for note in exc.notes:
                print(f"  {note}", file=sys.stderr)
        return BAD if exc.code in (MODEL, USAGE) else FAILED


def _base(prog: str, doc: str, verbs: bool = False) -> argparse.ArgumentParser:
    """With `verbs`, the caller adds `--site` once its sub-verbs exist."""
    p = argparse.ArgumentParser(prog=f"fundament {prog}", description=doc, allow_abbrev=False)
    if not verbs:
        add_site_option(p)
    p.add_argument("--json", action="store_true", help="events and the result as JSON lines")
    return p


def _site(arg: str | None, part: bool = False) -> tuple[Path, Any]:
    """The site's directory and the load the argument names; with `part`, a part's path
    (`<site>/<part>`) gives the directory of its site and the part's load, and is refused
    without."""
    named = None
    try:
        path = site_directory(arg, part=part).resolve()
        site_dir, named = split_part(path)
        return site_dir, load_site(path)
    except SettingsError as exc:
        raise IntakeError(USAGE, str(exc)) from None
    except ModelError as exc:
        what = "the site" if named is None else f"part {named}"
        raise IntakeError(MODEL, f"{what} does not load", tuple(exc.problems)) from None


def _run(prog: str, parser: argparse.ArgumentParser, argv: list[str] | None,
         body: Callable[[argparse.Namespace, Output], int]) -> int:
    try:
        args = parser.parse_args(sys.argv[1:] if argv is None else list(argv))
    except SystemExit as exc:
        return OK if exc.code == 0 else BAD
    out = Output(args.json)
    try:
        return body(args, out)
    except IntakeError as exc:
        return out.error(exc)


def _plan_text(plan: Plan) -> str:
    lines = [plan.summary, plan.diff().rstrip("\n")]
    lines += [f"secret {s.ref}: {s.what}" for s in plan.secrets]
    if plan.next_steps:
        lines.append("next:")
        lines += [f"  {n}. {step}" for n, step in enumerate(plan.next_steps, 1)]
    return "\n".join(line for line in lines if line)


def _apply(plan: Plan, out: Output, apply: bool) -> int:
    if not apply:
        out.result({"applied": False, "plan": plan.to_dict()},
                   _plan_text(plan) + "\ndry run: --apply writes it")
        return OK
    try:
        done = apply_plan(plan)
    except IntakeError:
        raise
    except Exception as exc:  # noqa: BLE001 - the store's own errors
        raise IntakeError(STORE, f"{type(exc).__name__}: {exc}") from None
    out.result({"applied": True, "written": done, "plan": plan.to_dict()},
               _plan_text(plan) + "\nwritten: " + ", ".join(done))
    return OK


# --- names ------------------------------------------------------------------------------

def _names_text(r: pools.NamesReport) -> str:
    out = []
    for p in r.pools:
        out.append(f"== {p.pool}{' (default)' if p.pool == r.default else ''}: "
                   f"{len(p.in_use)} in use, {len(p.free)} free")
        out.append("  in use:  " + " ".join(p.in_use))
        if p.parked:
            out.append("  parked:  " + " ".join(p.parked))
        out += [f"  retired: {n} ({r.retired[n]})" for n in p.retired]
        out.append("  free:    " + " ".join(p.free))
    out.append("== outside every pool")
    out.append("  in use:  " + " ".join(r.outside_in_use))
    if r.outside_parked:
        out.append("  parked:  " + " ".join(r.outside_parked))
    out += [f"  retired: {n} ({r.retired[n]})" for n in r.outside_retired]
    out += [f"  warning: {w}" for w in r.warnings]
    return "\n".join(out)


def names_main(argv: list[str] | None = None) -> int:
    p = _base("names", "The site's name pools: in use, parked, retired, free.", verbs=True)
    sub = p.add_subparsers(dest="verb")
    sub.add_parser("show", help="per pool: in use, parked, retired, free (the default)")
    nxt = sub.add_parser("next", help="the first free name")
    nxt.add_argument("--pool", help="the pool (default: names.yml's default, else the first)")
    chk = sub.add_parser("check", help="exit 1 unless NAME is free")
    chk.add_argument("name")
    park = sub.add_parser("park", help="mark a host parked: kept, never converged, not free")
    park.add_argument("host")
    park.add_argument("--apply", action="store_true")
    ret = sub.add_parser("retire", help="retire a name, with where the machine went")
    ret.add_argument("name")
    ret.add_argument("--went-to", required=True, help="where the machine went")
    ret.add_argument("--apply", action="store_true")
    dep = sub.add_parser("departed", help="what a host that left the model still has on other "
                         "hosts and what removes it: a plan, nothing is changed")
    dep.add_argument("name")
    dep.add_argument("--from", dest="rev", default="HEAD",
                     help="the revision of the site's repository the host is read from: the "
                     "one just before its removal (default %(default)s)")
    add_site_option(p, *sub.choices.values())

    def body(args: argparse.Namespace, out: Output) -> int:
        site_dir, site = _site(args.site)
        verb = args.verb or "show"
        if verb == "show":
            r = pools.report(site)
            out.result(r.to_dict(), _names_text(r))
        elif verb == "next":
            name = pools.next_name(site, args.pool)
            out.result({"name": name}, name)
        elif verb == "check":
            reason = pools.check(site, args.name)
            out.result({"name": args.name, "free": reason is None, "reason": reason},
                       reason or f"{args.name} is free")
            return FAILED if reason else OK
        elif verb == "departed":
            d = leaving.plan(site_dir, site, args.name, args.rev)
            out.result(d.to_dict(), leaving.text(d))
        elif verb == "park":
            return _apply(pools.plan_park(site_dir, site, args.host), out, args.apply)
        else:
            return _apply(pools.plan_retire(site_dir, site, args.name, args.went_to), out,
                          args.apply)
        return OK

    return _run("names", p, argv, body)


# --- discover ---------------------------------------------------------------------------

def _dur(seconds: int) -> str:
    if abs(seconds) >= 86400:
        return f"{seconds // 86400}d{seconds % 86400 // 3600}h"
    if abs(seconds) >= 3600:
        return f"{seconds // 3600}h{seconds % 3600 // 60}m"
    return f"{seconds // 60}m"


def _table(rows: list[discovery.LeaseRow], cols: list[str]) -> str:
    def cell(r: discovery.LeaseRow, c: str) -> str:
        if c == "age":
            return _dur(r.age_s)
        if c == "expires":
            return _dur(r.expires_in_s)
        if c == "mac" and r.random_mac:
            return f"{r.mac} (random)"
        value = getattr(r, c)
        return "" if value is None else str(value)

    body = [[cell(r, c) for c in cols] for r in rows]
    widths = [max([len(c)] + [len(b[i]) for b in body]) for i, c in enumerate(cols)]
    lines = ["  ".join(c.upper().ljust(w) for c, w in zip(cols, widths, strict=True)).rstrip()]
    lines += ["  ".join(v.ljust(w) for v, w in zip(b, widths, strict=True)).rstrip()
              for b in body]
    return "\n".join(lines)


def discover_main(argv: list[str] | None = None) -> int:
    p = _base("discover", "Live leases nobody reserved, on the segments a new machine lands on.")
    p.add_argument("--via", help="the SSH destination of the DHCP provider (default: its name "
                   "in the model)")
    p.add_argument("--all-leases", action="store_true", help="also every live lease")
    p.add_argument("--no-probe", action="store_true", help="skip the port and Redfish probes")

    def body(args: argparse.Namespace, out: Output) -> int:
        _, site = _site(args.site)
        source = discovery.lease_source(site, args.via)
        try:
            d = discovery.discover(site, source, int(time.time()), probe=not args.no_probe,
                                   all_leases=args.all_leases, emit=out.event)
        finally:
            source.close()
        text = [f"lease source: {d.lease_source} on {d.via} ({d.provider})",
                f"== unreserved leases on {', '.join(d.segments)}: {len(d.candidates)}"]
        if d.candidates:
            text.append(_table(list(d.candidates), ["segment", "ip", "mac", "kind", "hostname",
                                                    "age", "expires"]))
            if any(c.kind == "bmc?" for c in d.candidates):
                text.append("bmc?: only 22 answers on a young lease - a BMC still starting "
                            "Redfish, or a fresh OS; run again")
        text.append(f"== reserved MACs leasing elsewhere: {len(d.misplaced)}")
        if d.misplaced:
            text.append(_table(list(d.misplaced), ["segment", "ip", "mac", "owner",
                                                   "reserved_ip", "hostname"]))
        if d.leases is not None:
            text.append(f"== every live lease: {len(d.leases)}")
            text.append(_table(list(d.leases), ["segment", "ip", "mac", "status", "owner",
                                                "in_pool", "hostname", "age", "expires"]))
        out.result(d.to_dict(), "\n".join(text))
        return OK

    return _run("discover", p, argv, body)


# --- adopt ------------------------------------------------------------------------------

def _store(site_dir: Path) -> Any:
    from fundament_secrets.store import open_store

    try:
        return open_store(site_dir)
    except Exception as exc:  # noqa: BLE001 - the store's own errors
        raise IntakeError(STORE, f"{type(exc).__name__}: {exc}") from None


def _factory(store: Any) -> Callable[[], str | None]:
    def read() -> str | None:
        try:
            if not store.exists(adoption.FACTORY_REF):
                return None
            return store.get(adoption.FACTORY_REF, "text")
        except Exception as exc:  # noqa: BLE001
            raise IntakeError(STORE, f"{adoption.FACTORY_REF}: {exc}") from None
    return read


def _exists(store: Any) -> Callable[[str], bool]:
    def exists(name: str) -> bool:
        try:
            return store.exists(f"host/{name}/bmc-login")
        except Exception:  # noqa: BLE001 - a ref for a host the store's view lacks
            return False
    return exists


def adopt_main(argv: list[str] | None = None) -> int:
    p = _base("adopt", "A new BMC machine into the model: identify, name, plan, apply.")
    p.add_argument("--class", dest="cls", required=True, help="the host's class, required")
    p.add_argument("--name", help="the name; must be free (default: the first free of --pool)")
    p.add_argument("--pool", help="the pool (default: names.yml's default)")
    p.add_argument("--serial", help="the carton at hand: its factory login is tried first")
    p.add_argument("--bmc", help="the BMC's address; skips the search")
    p.add_argument("--os", dest="os_key", help="the host's OS definition (default: the "
                   "installer medium's; with several media, site.yml default_os where one "
                   "is its)")
    p.add_argument("--segment", help="the segment of the OS address (default: derived)")
    p.add_argument("--addin-prefix", default=adoption.ADDIN_PREFIX,
                   help="the name of add-in ports before their number (default %(default)s)")
    p.add_argument("--via", help="the SSH destination of the DHCP provider")
    p.add_argument("--apply", action="store_true", help="write; the default shows the plan")

    def body(args: argparse.Namespace, out: Output) -> int:
        if args.bmc:
            try:
                args.bmc = str(ipaddress.IPv4Address(args.bmc))
            except ValueError:
                raise IntakeError(USAGE, f"--bmc {args.bmc!r} is no IPv4 address") from None
        site_dir, site = _site(args.site)
        os_key = args.os_key
        if os_key is None:
            from fundament_model.netboot import default_medium, installer_media
            medium = default_medium(site)
            if medium is None and installer_media(site):
                raise IntakeError(USAGE, "virt.yml has installer media of several releases and "
                                  "site.yml default_os is none of their OSes: say --os, one of "
                                  + ", ".join(m.os for m in installer_media(site)))
            os_key = medium.os if medium else None
        store = _store(site_dir)
        source = discovery.lease_source(site, args.via)
        try:
            result = adoption.adopt(
                site_dir, site, adoption.Deps(source, _factory(store), _exists(store)),
                cls=args.cls, name=args.name, pool=args.pool, bmc_ip=args.bmc,
                serial=args.serial, os_key=os_key, segment=args.segment,
                addin_prefix=args.addin_prefix, emit=out.event)
        finally:
            source.close()
        if result.plan is None:
            out.result(result.to_dict(), f"adopted already as {result.adopted_as}")
            return OK
        return _apply(result.plan, out, args.apply)

    return _run("adopt", p, argv, body)


# --- flows ------------------------------------------------------------------------------

def flows_main(argv: list[str] | None = None) -> int:
    p = _base("flows", "The site's policy.lock against the rule set the model gives now, and "
              "the rows policy.proposed.yml proposes: exit 0 equal and current, 1 different, "
              "2 the site does not load.")
    write = p.add_mutually_exclusive_group()
    write.add_argument("--apply", action="store_true",
                       help="rewrite policy.lock and policy.proposed.yml from the model")
    write.add_argument("--baseline", action="store_true",
                       help="write the first policy.lock; refused where one exists")
    write.add_argument("--accept", nargs="+", metavar="NAME",
                       help="move these proposed rows into policy.yml; never commits")
    p.add_argument("--prune", action="store_true",
                   help="remove policy.proposed.yml where the model proposes nothing")

    def body(args: argparse.Namespace, out: Output) -> int:
        site_dir, site = _site(args.site, part=True)
        if args.accept:
            if args.prune:
                raise IntakeError(USAGE, "--prune goes alone or with --apply")
            done = lock.accept(site, site_dir, args.accept)
            out.result({"accepted": [p.name for p in done], "written": lock.POLICY_FILE},
                       "\n".join(f"# {p.comment}\n{p.text}" for p in done)
                       + f"\nwritten: {lock.POLICY_FILE}")
            return OK
        r = lock.report(site, site_dir)
        written = []
        if args.apply or args.baseline:
            written = lock.write(site, site_dir, baseline=args.baseline)
        if args.prune:
            written += lock.prune(site, site_dir)
        if not written and not (args.apply or args.baseline or args.prune):
            # A site answers for itself and then for each of its parts, each section naming
            # its part; a write is for the load named alone.
            parts = {} if site.part is not None else {
                name: lock.report(*reversed(_site(str(site_dir / name), part=True)))
                for name in parts_of(site_dir)}
            sections = [lock.text(r), *(f"part {name}:\n{lock.text(p)}"
                                        for name, p in parts.items())]
            data = r.to_dict() | ({"parts": {n: p.to_dict() for n, p in parts.items()}}
                                  if parts else {})
            out.result(data, "\n".join(sections))
            good = all(x.lock and x.diff.equal and x.proposed_current
                       for x in (r, *parts.values()))
            return OK if good else FAILED
        out.result({**r.to_dict(), "written": written},
                   lock.text(r) + (f"\nwritten: {', '.join(written)}" if written else ""))
        return OK

    return _run("flows", p, argv, body)


# --- boot -------------------------------------------------------------------------------

def logins(store: Any, host: str) -> list[dict[str, str]]:
    """The administrator password first (bmc_setup moved the login to it), then the
    record's own."""
    try:
        record = store.get(f"host/{host}/bmc-login")
        out = []
        if store.exists(f"host/{host}/bmc-admin-password"):
            out.append({"user": record["user"],
                        "password": store.get(f"host/{host}/bmc-admin-password")})
        return out + [{"user": record["user"], "password": record["password"]}]
    except Exception as exc:  # noqa: BLE001
        raise IntakeError(STORE, f"host/{host}/bmc-login: {exc}") from None


def boot_main(argv: list[str] | None = None) -> int:
    p = _base("boot", "One boot of a host through its BMC: the network, the BIOS or the shell.")
    p.add_argument("host")
    p.add_argument("--to", choices=sorted(booting.TARGETS), default="pxe")
    p.add_argument("--list", action="store_true", help="the boot options, booting nothing")

    def body(args: argparse.Namespace, out: Output) -> int:
        site_dir, site = _site(args.site)
        if args.host not in site.hosts:
            raise IntakeError(USAGE, f"no host {args.host}")
        r = booting.boot(site, args.host, args.to, logins(_store(site_dir), args.host),
                         list_only=args.list, emit=out.event)
        text = "\n".join(f"{o.order or '-':<3} {o.id:<9} {'*' if o.id == r.boot_next else ' '} "
                         f"{o.name}  {o.path}" for o in sorted(
                             r.options, key=lambda o: o.order or 99)) if args.list else \
            f"{r.host}: one boot to {r.to} via {r.via}" + (
                f", BootNext {r.boot_next}" if r.boot_next else "")
        out.result(r.to_dict(), text)
        return OK

    return _run("boot", p, argv, body)
