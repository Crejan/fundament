"""`fundament secret [--site DIR] <op> ...`: the operator's door to the store.

The site is `--site DIR`, before or after the op; omitted, the nearest directory at or above
the working directory holding `site.yml` (`site.site_directory`).

Precondition (decisions 34, 40): on a controller that also runs agents, the agent boundary
is the sandbox's path rule, not this program. Every local store path (the git-crypt checkout,
its git dir, the settings file, the exported key) is its own real path under the caller's
home, below a directory spelled `secrets` on disk, which the agent sandbox denies
(`~/**/secrets/**`, read and write); `check` refuses a store path that is not. Whoever can
run this program against the store can read every value (`get` is ungated) and write any;
only `get --print` refuses an agent session, as `fundament ssh` and `fundament person` do.

No value on argv or in a prompt: `put` and `import` read files. The plaintext exits are
`get --to-file` and `get --print` to a terminal; stdout holds no value on any other path.
`--print` is refused when stdout is no terminal, so a pipe, a file or a log never holds the
value; a pseudo-terminal passes, so it stops a capture by mistake, not a person. `init`
fills a `generate` slot through the slot's generator and prints only the public part. `rm`
and every `--replace` ask for the ref typed back on a terminal: a typo guard against
overwriting the wrong value, not a security control (any pseudo-terminal passes it). One
stderr line per call: `secret <op> <ref> <outcome>`.

`hold -- COMMAND [ARG ...]` opens the store once, runs COMMAND with it held and lets go when
COMMAND has ended, so a script that calls the product many times is asked once.

Exit: 0 ok, 1 failure, 2 usage or refused, 3 missing, 4 locked, denied or unreachable; `hold`
exits as its command did, or with one of these where the command never ran.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path

from . import owner
from .errors import (
    ModeError,
    RefError,
    SecretError,
    SecretExists,
    SecretMissing,
    SettingsError,
    SiteLoadError,
    SlotPinned,
    StoreDenied,
    StoreLocked,
    StoreUnreachable,
)
from .generators import generator
from .kinds import KINDS, encode, normalise
from .modes import secret_mode
from .provider import AGENT_SESSION, SANDBOX_SEGMENT, agent_session
from .refs import parse_ref
from .site import add_site_option, load_view, parts_of, site_directory, split_part
from .store import Store, open_store

OK, FAILED, USAGE, MISSING, UNAVAILABLE = 0, 1, 2, 3, 4
# What `hold` passes on to its command, and what the terminal sends the command itself.
PASSED_ON = (signal.SIGTERM, signal.SIGHUP)
THE_COMMANDS = (signal.SIGINT, signal.SIGQUIT)


class Refused(Exception):
    """A call made the wrong way (no terminal, a wrong confirmation, a forbidden path)."""


def _code(exc: Exception) -> int:
    if isinstance(exc, Refused | SlotPinned | SiteLoadError):
        return USAGE
    if isinstance(exc, SecretMissing):
        return MISSING
    if isinstance(exc, StoreLocked | StoreDenied | StoreUnreachable):
        return UNAVAILABLE
    return FAILED


def _log(op: str, ref: str, outcome: str) -> None:
    print(f"secret {op} {ref or '-'} {outcome}", file=sys.stderr, flush=True)


def _confirm(what: str, typed: str) -> None:
    """A typo guard for the destructive operations: `typed` typed back on a terminal.

    Not a security control: any pseudo-terminal passes it. It keeps an operator from
    replacing or removing the wrong ref; the prompt shows no value.
    """
    if not sys.stdin.isatty():
        raise Refused(f"{what} asks for the ref typed back on a terminal (a typo guard)")
    sys.stderr.write(f"{what}: type {typed!r} to confirm: ")
    sys.stderr.flush()
    if sys.stdin.readline().strip() != typed:
        raise Refused(f"{what}: confirmation did not match")


def _mode(text: str) -> int:
    """The file mode of `get --to-file`, under the store's rule for a secret's file."""
    try:
        mode, warning = secret_mode(text)
    except ModeError as exc:
        raise Refused(f"--{exc}") from None
    if warning:
        print(f"secret get: warning: --{warning}", file=sys.stderr, flush=True)
    return mode


def _refuse_print() -> None:
    """`get --print`'s guards, before the store opens."""
    if agent_session():
        raise Refused(f"--print is the operator's: an agent session ({AGENT_SESSION}=1) never "
                      "shows a value")
    if not sys.stdout.isatty():
        raise Refused("--print writes only to a terminal, never into a pipe or a file; "
                      "use --to-file with the path of a new file")


def _in_repository(path: Path) -> Path | None:
    for parent in path.parents:
        if (parent / ".git").exists():
            return parent
    return None


def _write_exclusive(path: Path, data: bytes, mode: int, owner: str | None,
                     group: str | None) -> None:
    holder = _in_repository(path.resolve().parent / path.name)
    if holder is not None:
        raise Refused(f"{path}: inside the repository checkout {holder}; plaintext stays out")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags, mode)
    except FileExistsError:
        raise Refused(f"{path}: exists; get writes only a new file") from None
    try:
        os.fchmod(fd, mode)
        if owner or group:
            import grp
            import pwd

            uid = pwd.getpwnam(owner).pw_uid if owner else -1
            gid = grp.getgrnam(group).gr_gid if group else -1
            os.fchown(fd, uid, gid)
        with os.fdopen(fd, "wb") as handle:
            fd = -1
            handle.write(data)
    except BaseException:
        if fd != -1:
            os.close(fd)
        path.unlink(missing_ok=True)
        raise


# -- commands --------------------------------------------------------------------------


def cmd_init(store: Store, args) -> str:
    public = store.init(args.ref)
    for key, value in sorted(public.fields.items()):
        print(f"{key}: {value}")
    if public.public_half is not None:
        print(f"public file: {store.public_path(args.ref)}")
    return "created"


def cmd_put(store: Store, args) -> str:
    if args.replace:
        store.refuse_pinned(args.ref)  # before the prompt: no typing back for a refusal
        _confirm("put --replace", args.ref)
    data = Path(args.from_file).read_bytes()
    changed = store.put(args.ref, data, args.kind, replace=args.replace)
    if store.public_half(parse_ref(args.ref), data) is not None:
        # The site reads the half from its checkout: it is a file to commit (decision 51).
        print(f"public file: {store.public_path(args.ref)} (commit it to the site)")
    if not changed:
        return "unchanged"
    return "replaced" if args.replace else "created"


def cmd_get(store: Store, args) -> str | None:
    ref = parse_ref(args.ref)
    mode = None if args.print else _mode(args.mode)
    kind = store.kind_of(ref, args.kind)
    data = encode(kind, store.get(ref, kind), ref=ref)
    if args.print:
        # The call's line before the value, so the value ends the output: no newline is
        # added, and the next prompt follows it.
        _log("get", args.ref, "printed to the terminal")
        sys.stdout.buffer.write(data)
        sys.stdout.flush()
        return None
    _write_exclusive(Path(args.to_file), data, mode, args.owner, args.group)
    return f"written to {args.to_file}"


def cmd_exists(store: Store, args) -> str:
    if not store.exists(args.ref):
        raise SecretMissing(f"{args.ref}: absent")
    return "present"


def cmd_list(store: Store, args) -> str:
    refs = store.list(args.prefix or "")
    for ref in refs:
        print(ref)
    return f"{len(refs)} ref(s)"


def cmd_rm(store: Store, args) -> str:
    _confirm("rm", args.ref)
    public = store.delete(args.ref)
    return "removed" + (" with its public file" if public else "")


def cmd_status(store: Store, args) -> str:
    states = store.status(remote=args.remote)
    for type_, status in states.items():
        print(f"{type_}: {status.state} {status.detail}".rstrip())
    bad = {t: s for t, s in states.items() if not s.usable}
    if bad:
        first = next(iter(bad.values()))
        raise {"locked": StoreLocked, "unreachable": StoreUnreachable,
               "unconfigured": SettingsError}.get(first.state, StoreDenied)(
            ", ".join(f"{t} {s.state}" for t, s in bad.items()))
    return "usable"


def cmd_check(store: Store, args) -> str:
    outside = store.boundary()
    if outside:
        for f in outside:
            print(f"{f.ref} {f.problem}")
        raise Refused(f"{len(outside)} store path(s) break the {SANDBOX_SEGMENT}/ path rule; "
                      "the store's precondition does not hold")
    for warning in store.walk_warnings():
        print(f"warning: {warning}", file=sys.stderr)
    findings = store.check()
    for f in findings:
        print(f"{f.ref}: {f.problem}")
    if findings:
        raise SecretError(f"{len(findings)} finding(s)")
    return "clean"


def cmd_slots(site: Path) -> str:
    """The slots the model derives, from the site alone: no store is opened, no provider
    read, nothing written; so it runs before a store exists. A site's are followed by those
    of each of its parts, every such line naming its part; a part's path gives that part's
    alone."""
    site_dir, part = split_part(site)
    views = [load_view(site)]
    if part is None:
        views += [load_view(site_dir / name) for name in parts_of(site_dir)]
    for view in views:
        for derived in view.slots:
            ref, slot = derived.ref, derived.slot
            public = view.public / f"{ref}.pub" \
                if slot.generator and generator(slot.generator).pair else None
            print(" ".join([ref, f"kind={slot.kind}", f"gate={slot.gate}",
                            f"generator={slot.generator or '-'}",
                            f"required={'yes' if slot.required else 'no'}",
                            *([f"part={view.part}"] if view.part and part is None else []),
                            *([f"public={public}"] if public else [])]))
    counts = [f"{len(views[0].slots)} slot(s)",
              *(f"{len(v.slots)} of part {v.part}" for v in views[1:])]
    return f"{', '.join(counts)}, store not read"


def _yaml():
    try:
        import yaml
    except ImportError:
        raise SettingsError("import --map reads YAML; install fundament-secrets[import]") from None
    return yaml


def _import_value(yaml, path: Path, row: dict, kind: str) -> bytes:
    raw = path.read_bytes()
    if "key" not in row and kind != "record":
        return raw
    data = yaml.safe_load(raw)
    if "key" in row:
        if not isinstance(data, dict) or row["key"] not in data:
            raise SecretError(f"{path}: no key {row['key']!r}")
        data = data[row["key"]]
    if kind == "record":
        return encode("record", data)
    if isinstance(data, bytes):
        return data
    if not isinstance(data, str):
        raise SecretError(f"{path}: key {row.get('key')!r} is a {type(data).__name__}, "
                          f"not a string; quote it in the old store")
    return data.encode()


def cmd_import(store: Store, args) -> str:
    """Even the dry run reads every value of the old store: an operator's command."""
    yaml = _yaml()
    try:
        rows = yaml.safe_load(Path(args.map).read_text(encoding="utf-8"))
    except yaml.YAMLError:
        # PyYAML's message quotes the offending line; it may hold a value.
        raise SecretError(f"{args.map}: not YAML") from None
    if not isinstance(rows, list):
        raise SecretError(f"{args.map}: a list of rows {{from, key?, ref, kind}} or "
                          "{from, public}")
    source = Path(args.from_dir)
    mapped: set[Path] = set()
    failed = 0
    for n, row in enumerate(rows, 1):
        where = f"{args.map} row {n}"
        try:
            if not isinstance(row, dict) or "from" not in row:
                raise SecretError(f"{where}: needs from")
            path = source / str(row["from"])
            mapped.add(path.resolve())
            if not path.is_file():
                raise SecretError(f"{where}: {row['from']}: no such file")
            if "public" in row:
                if set(row) - {"from", "public"}:
                    raise SecretError(f"{where}: a public row is {{from, public}}")
                print(_import_public(store, parse_ref(row["public"]), path, args.apply))
                continue
            if set(row) - {"from", "key", "ref", "kind"} or "ref" not in row:
                raise SecretError(f"{where}: a row is {{from, key?, ref, kind}}")
            ref = parse_ref(row["ref"])
            kind = store.kind_of(ref, row.get("kind"))
            data = normalise(kind, _import_value(yaml, path, row, kind), ref=ref)
            if store.exists(ref):
                print(f"{ref}: exists, skipped")
            elif args.apply:
                store.put(ref, data, kind)
                print(f"{ref}: imported ({kind}, {len(data)} bytes)")
            else:
                print(f"{ref}: would import ({kind}, {len(data)} bytes)")
        except (SecretError, OSError) as exc:
            failed += 1
            print(f"{where}: failed: {exc}")
        except yaml.YAMLError:
            failed += 1
            print(f"{where}: {row['from']}: not YAML")
        except Exception as exc:  # a parser's message may quote a value: the type only
            failed += 1
            print(f"{where}: failed ({type(exc).__name__})")
    for path in sorted(p for p in source.rglob("*") if p.is_file()):
        if path.resolve() not in mapped:
            print(f"unmapped: {path.relative_to(source)}")
    if failed:
        raise SecretError(f"{failed} row(s) failed")
    return "imported" if args.apply else "dry run"


def _import_public(store: Store, ref, path: Path, apply: bool) -> str:
    target = store.public_path(ref)
    data = path.read_bytes().rstrip(b"\n") + b"\n"
    present = store.read_public(target)
    if present is not None:
        if store.same_public(ref, present, data):
            return f"{ref}: public file present, skipped"
        raise SecretExists(f"{ref}: {target} exists and differs")
    if not apply:
        return f"{ref}: would write public file {target}"
    store.write_public(target, data)
    return f"{ref}: public file written {target}"


def cmd_init_store(store: Store, args) -> str:
    """The git-crypt store created at the controller's checkout path, the settings file naming
    the repository it belongs to before the store is there; its refusals (the path rule, no
    git-crypt, a directory in use) are the caller's to fix: exit 2."""
    if store.view.part is not None:
        raise Refused(f"init-store makes a site's store, and part {store.view.part} keeps its "
                      f"slots in the store of site {store.view.name}: name the site")
    provider = store.providers.get("git-crypt")
    if provider is None:
        raise Refused("init-store creates a git-crypt store; this site's secrets are of "
                      f"type(s) {', '.join(store.providers) or 'none'}")
    owner.record(store.view)
    try:
        return provider.init_store(args.remote)
    except SettingsError as exc:
        raise Refused(str(exc)) from None


def cmd_hold(store: Store, command: list[str]) -> int:
    """The store open from before `command` starts until it has ended, however it ends; the
    product's calls it makes find the store open and ask nothing. Returns its exit status, or
    ends this process by the signal that ended it."""
    if not command:
        raise Refused("hold takes its command after --")
    if shutil.which(command[0]) is None:  # before the prompt: nothing typed for a typing error
        raise Refused(f"{command[0]}: no such program, or not executable")
    previous = {n: signal.getsignal(n) for n in (*PASSED_ON, *THE_COMMANDS)}
    try:
        # While the store opens, an end goes through the exit handlers, and takes the unlock
        # command along.
        for number in PASSED_ON:
            if previous[number] == signal.SIG_DFL:
                signal.signal(number, lambda n, _frame: sys.exit(128 + n))
        store.hold()
        status = _run_held(command)
    finally:
        # A second Ctrl-C, TERM or hangup must not cut the closing short.
        for number in previous:
            signal.signal(number, signal.SIG_IGN)
        store.release()
        for number, handler in previous.items():
            signal.signal(number, handler)
    ended = f"ended by {signal.Signals(-status).name}" if status < 0 else f"exited {status}"
    with contextlib.suppress(OSError):  # the terminal may be gone
        _log("hold", "", "; ".join([f"the command {ended}", *store.at_rest()]))
    if status >= 0:
        return status
    # The same end as the command's, for whoever waits for this process.
    with contextlib.suppress(OSError, ValueError):  # KILL takes no handler and needs none
        signal.signal(-status, signal.SIG_DFL)
    os.kill(os.getpid(), -status)
    return 128 - status


def _run_held(command: list[str]) -> int:
    """`command` on this process's terminal and in its process group, as a shell runs it; its
    status as `Popen.wait` gives it. INT and QUIT are the command's: the terminal sends them
    to it too, and passing them on would give it each twice. TERM and HUP are passed on, and
    the wait goes on until the command has ended. A signal this process was started to ignore
    stays ignored, in the command too."""
    child: subprocess.Popen | None = None
    early: list[int] = []

    def passed_on(number, _frame) -> None:
        if child is None:
            early.append(number)
        else:
            child.send_signal(number)

    for numbers, handler in ((PASSED_ON, passed_on), (THE_COMMANDS, lambda *_: None)):
        for number in numbers:
            if signal.getsignal(number) != signal.SIG_IGN:
                signal.signal(number, handler)
    sys.stdout.flush()
    sys.stderr.flush()
    child = subprocess.Popen(command)
    for number in early:
        child.send_signal(number)
    return child.wait()


COMMANDS = {"init": cmd_init, "init-store": cmd_init_store, "put": cmd_put, "get": cmd_get,
            "exists": cmd_exists, "list": cmd_list, "rm": cmd_rm, "status": cmd_status,
            "check": cmd_check, "import": cmd_import, "slots": cmd_slots}


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fundament secret", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="op", required=True)
    s = sub.add_parser("init", help="fill a generate slot with its generator; prints the "
                       "public part")
    s.add_argument("ref")
    s = sub.add_parser("init-store", help="create the git-crypt store at the controller's "
                       "checkout path (default ~/.config/fundament/secrets/<site>.<base "
                       "domain>): git init, git-crypt init, the attributes, the sentinel, one "
                       "commit; the settings file records the repository it belongs to")
    s.add_argument("--remote", metavar="URL",
                   help="the store's remote, added and pushed with the branch tracking it")
    s = sub.add_parser("put", help="import a value from a file (operator, create-only)")
    s.add_argument("ref")
    s.add_argument("--from-file", required=True)
    s.add_argument("--kind", choices=KINDS)
    s.add_argument("--replace", action="store_true")
    s = sub.add_parser("get", help="write a value to a new file or show it on a terminal, "
                       "the plaintext exits")
    s.add_argument("ref")
    out = s.add_mutually_exclusive_group(required=True)
    out.add_argument("--to-file", metavar="F",
                     help="a new file, never an existing path, a link, a device or a path in "
                          "a checkout")
    out.add_argument("--print", action="store_true",
                     help="the value on stdout as its kind encodes it, no newline added; "
                          "refused when stdout is no terminal and in an agent session; clear "
                          "the scrollback afterwards")
    s.add_argument("--mode", default="0600", help="the file's mode (--to-file)")
    s.add_argument("--owner", help="the file's owner (--to-file, root)")
    s.add_argument("--group", help="the file's group (--to-file, root)")
    s.add_argument("--kind", choices=KINDS)
    s = sub.add_parser("exists", help="exit 0 when present, 3 when absent")
    s.add_argument("ref")
    s = sub.add_parser("list", help="the refs under a prefix")
    s.add_argument("prefix", nargs="?")
    s = sub.add_parser("rm", help="remove a ref and its public file (operator)")
    s.add_argument("ref")
    s = sub.add_parser("status", help="each provider's state")
    s.add_argument("--remote", action="store_true", help="also reach the remote")
    sub.add_parser("check", help="the path rule, then missing, malformed, planted, orphaned "
                   "and misrouted refs")
    sub.add_parser("slots", help="the slots the model derives (ref, kind, gate, generator, "
                   "required, public file); reads the site only, never the store")
    s = sub.add_parser("import", help="migrate an old store directory (operator)")
    s.add_argument("--map", required=True)
    s.add_argument("--from", dest="from_dir", required=True)
    s.add_argument("--apply", action="store_true", help="write; without it a dry run")
    sub.add_parser("hold", usage="fundament secret hold [--site DIR] -- COMMAND [ARG ...]",
                   help="open the store once, run COMMAND with it held, close it when COMMAND "
                        "has ended (operator)")
    add_site_option(p, *sub.choices.values(), part=True)
    return p


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    command: list[str] = []
    if "--" in argv and "hold" in argv[:argv.index("--")]:
        # `hold`'s command as it stands: argparse would read its options and `--` as its own.
        at = argv.index("--")
        argv, command = argv[:at], argv[at + 1:]
    try:
        args = parser().parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)
    ref = getattr(args, "ref", None) or getattr(args, "prefix", None) or ""
    try:
        if getattr(args, "print", False):
            _refuse_print()
        if ref and args.op != "list":
            parse_ref(ref)
        try:
            site = site_directory(args.site, part=True)
        except SettingsError as exc:
            raise Refused(str(exc)) from None
        if args.op == "hold":
            return cmd_hold(open_store(site), command)
        if args.op == "slots":
            outcome = cmd_slots(site)
        else:
            outcome = COMMANDS[args.op](open_store(site), args)
    except (SecretError, Refused, OSError, KeyError, ValueError) as exc:
        if isinstance(exc, RefError):
            _log(args.op, ref, f"refused: {exc}")
            return USAGE
        _log(args.op, ref, f"failed: {exc}")
        return _code(exc)
    if outcome is not None:
        _log(args.op, ref, outcome)
    return OK
