"""`fundament cp [SITE_DIR] SRC DST [--owner USER[:GROUP]] [--mode MODE] [--delete]`

One copy between this controller and a model host, `HOST:PATH` on one side, in a
`fundament ssh` session: root with the automation key in a short-lived agent, every host key
pinned, the runner's jump path, a record naming paths, sizes and sha256, never content.

Transport, after one probe of the target (exit codes only: rsync there, the path a
directory):
- a file with `--owner` or `--mode`, a file into a pct guest, or a file to a host without
  rsync streams over ssh into `install -m MODE [-o USER] [-g GROUP] /dev/stdin PATH`: owner
  and mode right at once, nothing on the node;
- a directory, a pull, or a file without owner or mode goes by rsync (openrsync's subset:
  `-c`, `-r`, `--delete` only when asked) with the session's ssh as its remote shell; a pct
  guest's by rsync through `pct exec <vmid> --` on its node, which no run has measured;
  owner and mode then set over the same session (`chown -R`, `chmod` on the files);
- a host without rsync: a pulled file streams out with `cat`; a directory is refused.

Exit: the failing step's code; else 2 refused, 3 a missing key or slot, 4 the store.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shlex
import shutil
import stat
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fundament_model._check import NAME

from .converge import cli, ssh
from .converge.errors import OK, Refused
from .converge.settings import path_refusal
from .ssh_session import Live, Reach, parse, run_session_verb, session, timed

# A path on a host: absolute, no whitespace, no shell or rsync syntax; it reaches the host's
# shell unquoted in rsync's server command.
REMOTE_PATH = re.compile(r"/[A-Za-z0-9_.,+@=/-]*")
MODE = re.compile(r"[0-7]{3,4}")
ACCOUNT = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]{0,31}|[0-9]{1,10}")
# The target's facts, as one exit code: 10, plus 1 without rsync, plus 2 for a directory.
PROBE = ('r=10; command -v rsync >/dev/null 2>&1 || r=$((r+1)); '
         'test -d "$1" && r=$((r+2)); exit $r')
FIX_RSYNC = "converge the host once: the base role installs rsync"


@dataclass(frozen=True)
class End:
    """One side of a copy: `host` None for a local path."""
    host: str | None
    path: str


def end(word: str) -> End:
    """`HOST:PATH` when the part before the first `:` is a model name (no `/`); else a local
    path (`./a:b` for a local name with a colon)."""
    head, sep, tail = word.partition(":")
    if sep and NAME.fullmatch(head):
        if not REMOTE_PATH.fullmatch(tail) or tail == "/" or "/../" in f"{tail}/":
            raise Refused(f"{word}: a host's path is absolute, without '..', whitespace or "
                          "shell syntax, and not / itself")
        return End(head, tail)
    if not word:
        raise Refused("an empty path")
    return End(None, os.path.abspath(word))


@dataclass(frozen=True)
class Step:
    argv: list[str]
    stdin: Path | None = None  # a local file streamed in
    stdout: Path | None = None  # a local file the stream fills


@dataclass(frozen=True)
class Copy:
    push: bool
    remote: str  # the path on the host
    local: str
    owner: str | None = None
    group: str | None = None
    mode: str | None = None
    delete: bool = False


def remote_words(way: Reach, words: list[str]) -> list[str]:
    """`words` as the command ssh hands to the host's shell: each quoted; on a pct guest's
    node inside `pct exec <vmid> --`, which runs them without a shell."""
    quoted = [shlex.quote(w) for w in words]
    return quoted if way.vmid is None else ["pct", "exec", str(way.vmid), "--", *quoted]


def over(ssh_path: str, config: Path, site: str, way: Reach, words: list[str]) -> list[str]:
    return [ssh_path, "-F", str(config), f"{way.host}.{site}", "--", *remote_words(way, words)]


def rsync_argv(rsync: str, ssh_path: str, config: Path, site: str, way: Reach, copy: Copy,
               directory: bool) -> list[str]:
    """rsync with the session's ssh as its remote shell. A pct guest's runs on its node as
    `pct exec <vmid> -- rsync --server ...`: the shell ends in `pct exec <vmid> --`, the host
    part is `rsync:` and --rsync-path is empty, so the host word names the program."""
    shell = [ssh_path, "-F", str(config)]
    options = ["-c", *(["-r"] if directory else []), *(["--delete"] if copy.delete else [])]
    if way.vmid is None:
        remote = f"{way.host}.{site}:{copy.remote}"
    else:
        shell += [f"{way.host}.{site}", "pct", "exec", str(way.vmid), "--"]
        options.append("--rsync-path=")
        remote = f"rsync:{copy.remote}"
    if any(c.isspace() for c in "".join(shell)):
        raise Refused(f"{' '.join(shell)}: rsync splits its remote shell at whitespace; a "
                      "state or ssh path without whitespace is needed for rsync")
    local = copy.local + ("/" if directory and copy.push else "")
    if directory and not copy.push:
        remote += "/"
    pair = [local, remote] if copy.push else [remote, local]
    return [rsync, *options, "-e", " ".join(shell), *pair]


def after(copy: Copy, directory: bool) -> list[str] | None:
    """The owner and mode set at the target after rsync, as one shell command's words."""
    owner = copy.owner and (copy.owner + (f":{copy.group}" if copy.group else ""))
    target = shlex.quote(copy.remote)
    parts = []
    if owner:
        parts.append(f"chown {'-R ' if directory else ''}{shlex.quote(owner)} {target}")
    if copy.mode:
        parts.append(f"find {target} -type f -exec chmod {copy.mode} {{}} +" if directory
                     else f"chmod {copy.mode} {target}")
    return ["sh", "-c", " && ".join(parts)] if parts else None


def install_words(copy: Copy, mode: str) -> list[str]:
    return ["install", "-m", mode, *(["-o", copy.owner] if copy.owner else []),
            *(["-g", copy.group] if copy.group else []), "/dev/stdin", copy.remote]


def plan(live: Live, copy: Copy, rsync: str | None, has_rsync: bool, directory: bool,
         source_mode: str) -> tuple[list[Step], list[str]]:
    """The steps of one copy and the notes on its way, given the probe's facts."""
    ssh_path, config, site, way = live.tools["ssh"], live.config, live.site, live.way
    host = live.record.get("host")
    notes: list[str] = []
    usable = has_rsync and rsync is not None
    if not usable and directory:
        why = f"{host} has no rsync" if not has_rsync else "this controller has no rsync"
        raise Refused(f"{why}; a directory goes by rsync only: "
                      + (FIX_RSYNC if not has_rsync else "install rsync on PATH"))
    lacking = f"{host} has no rsync" if not has_rsync else "this controller has no rsync"
    chosen = copy.owner or copy.mode or way.vmid is not None
    if copy.push and not directory and (chosen or not usable):
        if not chosen:
            notes.append(f"{lacking}: the file streams into install ({FIX_RSYNC})")
        words = install_words(copy, copy.mode or source_mode)
        return [Step(over(ssh_path, config, site, way, words), stdin=Path(copy.local))], notes
    if not copy.push and not usable:
        notes.append(f"{lacking}: the file streams out with cat ({FIX_RSYNC})")
        return [Step(over(ssh_path, config, site, way, ["cat", copy.remote]),
                     stdout=Path(copy.local))], notes
    steps = [Step(rsync_argv(rsync, ssh_path, config, site, way, copy, directory))]
    if copy.push and (words := after(copy, directory)):
        steps.append(Step(over(ssh_path, config, site, way, words)))
    return steps, notes


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def files_of(local: Path, remote: str, push: bool) -> list[dict[str, Any]]:
    """Each regular file of the copy, at its target path: size and sha256, never content."""
    if local.is_file():
        found = [(local, "")]
    else:
        found = [(Path(d) / f, os.path.relpath(Path(d) / f, local))
                 for d, _dirs, fs in os.walk(local) for f in sorted(fs)
                 if stat.S_ISREG(os.lstat(Path(d) / f).st_mode)]
    out = []
    for path, rel in sorted(found):
        target = (f"{remote}/{rel}" if rel else remote) if push else str(path)
        out.append({"path": target, "size": path.stat().st_size, "sha256": digest(path)})
    return out


def resolve_rsync() -> str | None:
    found = shutil.which("rsync")
    if found is None:
        return None
    if problem := path_refusal(os.path.abspath(found)):
        raise Refused(f"rsync: {problem}")
    return os.path.abspath(found)


def owner_of(text: str | None) -> tuple[str | None, str | None]:
    if text is None:
        return None, None
    user, sep, group = text.partition(":")
    if not ACCOUNT.fullmatch(user) or (sep and not ACCOUNT.fullmatch(group)):
        raise Refused(f"--owner {text!r}: USER[:GROUP], each a name or a number")
    return user, group or None


def parser() -> argparse.ArgumentParser:
    p = cli._Parser(prog="fundament cp", allow_abbrev=False, add_help=False,
                    usage="fundament cp [SITE_DIR] SRC DST [--owner USER[:GROUP]] "
                          "[--mode MODE] [--delete]",
                    description="Copy a file or directory to or from a model host, HOST:PATH "
                                "on one side, as root with the site's automation key. -h or "
                                "--help, as the only argument, prints this.")
    p.add_argument("site_dir", metavar="SITE_DIR", nargs="?",
                   help="the site checkout (default: the nearest site.yml at or above .)")
    p.add_argument("src", metavar="SRC", help="a local path or HOST:PATH")
    p.add_argument("dst", metavar="DST", help="a local path or HOST:PATH, the exact target")
    p.add_argument("--owner", metavar="USER[:GROUP]", help="the target's owner on the host")
    p.add_argument("--mode", metavar="MODE", help="the target file's mode, octal")
    p.add_argument("--delete", action="store_true",
                   help="a directory: delete what the source lacks at the target")
    return p


def copy_command(args: argparse.Namespace, record: dict[str, Any]) -> int:
    src, dst = end(args.src), end(args.dst)
    if (src.host is None) == (dst.host is None):
        raise Refused("one side is HOST:PATH, the other a local path")
    push = dst.host is not None
    remote, local = (dst, src) if push else (src, dst)
    user, group = owner_of(args.owner)
    if args.mode is not None and not MODE.fullmatch(args.mode):
        raise Refused(f"--mode {args.mode!r}: octal, three or four digits")
    if not push and (args.owner or args.mode):
        raise Refused("--owner and --mode set the target on the host; a pull writes a local "
                      "file")
    local_path = Path(local.path)
    if push and not (local_path.is_file() or local_path.is_dir()):
        raise Refused(f"{local.path}: no file or directory here")
    if not push and local_path.is_dir():
        raise Refused(f"{local.path}: a directory here; DST names the exact target")
    host = ssh.alias_word(remote.host, "HOST")
    copy = Copy(push, remote.path, local.path, user, group, args.mode, args.delete)
    record.update(host=host, source=args.src, destination=args.dst, owner=args.owner,
                  mode=args.mode, delete=args.delete)
    rsync = resolve_rsync()
    record["rsync"] = rsync
    with session(args.site_dir, host, record) as live:
        with timed(record, "probe"):
            probed = live.run(over(live.tools["ssh"], live.config, live.site, live.way,
                                   ["sh", "-c", PROBE, "sh", remote.path]))
        if probed not in (10, 11, 12, 13):
            print(f"refused: the probe of {host} failed (exit {probed}); ssh's line above "
                  "names the cause", file=sys.stderr)
            record["exit"] = probed
            return probed
        has_rsync, remote_dir = probed in (10, 12), probed in (12, 13)
        directory = local_path.is_dir() if push else remote_dir
        if push and not directory and remote_dir:
            raise Refused(f"{dst.path} is a directory on {host}; DST names the exact target")
        if args.delete and not directory:
            raise Refused("--delete is for a directory")
        mode = f"{stat.S_IMODE(local_path.stat().st_mode) & 0o755:04o}" if push else "0600"
        steps, notes = plan(live, copy, rsync, has_rsync, directory, mode)
        for note in notes:
            print(f"note: {note}", file=sys.stderr)
        record["way"] = "rsync" if steps[0].argv[0] == rsync else "stream"
        code = OK
        with timed(record, "transfer"):
            for step in steps:
                code = run_step(live, step)
                if code != OK:
                    break
        if code == OK:
            with timed(record, "digest"):
                record["files"] = files_of(local_path, remote.path, push)
        record["exit"] = code
        return code


def run_step(live: Live, step: Step) -> int:
    """One step; a stream's local end is a file, a pulled one written beside its target and
    renamed over it only when the stream ended well."""
    if step.stdin is not None:
        with open(step.stdin, "rb") as handle:
            return live.run(step.argv, stdin=handle)
    if step.stdout is not None:
        part = step.stdout.with_name(f".{step.stdout.name}.fundament-cp")
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "wb") as handle:
                code = live.run(step.argv, stdout=handle)
            if code == OK:
                os.replace(part, step.stdout)
            return code
        finally:
            part.unlink(missing_ok=True)
    return live.run(step.argv)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv in (["-h"], ["--help"]):
        parser().print_help()
        return OK
    return run_session_verb("cp", lambda record: copy_command(parse(parser(), argv), record))
