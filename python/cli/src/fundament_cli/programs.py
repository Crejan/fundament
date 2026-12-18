"""Who can change what this account runs.

A program, or a directory on the way to it, that an account other than this one and root can
change lets that account choose what runs here, with whatever this account holds open then.
One case is accepted (doc/adr/controller-keeps-its-tools-under-homebrews-prefix.md): what lies
under Homebrew's prefix and only administrator accounts can change. Read from owners and mode
bits along the path, every link followed; an access control list is not read.
"""

from __future__ import annotations

import grp
import os
import pwd
import stat
import sys
from pathlib import Path

# Links followed before a path counts as a loop.
MAX_LINKS = 40
HOMEBREW = "/opt/homebrew"
ADMINS = "admin"  # macOS' group of the administrator accounts


def account(uid: int) -> str:
    try:
        return pwd.getpwuid(uid).pw_name
    except KeyError:
        return f"uid {uid}"


def _members(group: grp.struct_group) -> set[str]:
    return set(group.gr_mem) | {p.pw_name for p in pwd.getpwall() if p.pw_gid == group.gr_gid}


def _accepted(path: str) -> set[str]:
    """The accounts that may change the entry at `path` as the accepted limit: the
    administrators under Homebrew's prefix, none anywhere else."""
    if path != HOMEBREW and not path.startswith(HOMEBREW + os.sep):
        return set()
    try:
        return _members(grp.getgrnam(ADMINS))
    except KeyError:
        return set()


def _group(path: str, gid: int, limit: set[str]) -> str | None:
    """Why the group's write bit on `path` is a reason: the group and who is in it. None where
    that is nobody but this account and root, or, added to `limit`, the accepted accounts."""
    try:
        group = grp.getgrgid(gid)
    except KeyError:
        return f"the group gid {gid} can write {path}"
    others = _members(group) - {"root", account(os.geteuid())}
    if others <= _accepted(path):
        limit |= others
        return None
    names = sorted(others)
    more = ", ..." if len(names) > 3 else ""
    return f"the group {group.gr_name} ({', '.join(names[:3])}{more}) can write {path}"


def _entry(path: str, info: os.stat_result, limit: set[str]) -> str | None:
    if info.st_uid not in (0, os.geteuid()):
        owner = account(info.st_uid)
        if owner not in _accepted(path):
            return f"the account {owner} owns {path}"
        limit.add(owner)  # its mode may still let a further account write it
    if stat.S_ISLNK(info.st_mode):
        return None  # a link's mode means nothing; its directory says who can replace it
    # Sticky: others add entries and replace none of another's; each entry is looked at.
    if stat.S_ISDIR(info.st_mode) and info.st_mode & stat.S_ISVTX:
        return None
    if info.st_mode & stat.S_IWOTH:
        return f"every account can write {path}"
    if info.st_mode & stat.S_IWGRP:
        return _group(path, info.st_gid, limit)
    return None


def changeable(path: str | os.PathLike, limit: set[str] | None = None) -> str | None:
    """Why an account other than this one and root can change what `path` names: the first
    entry on the way to it, itself included, and that account; None where there is none.
    The accepted limit is no reason: its accounts are added to `limit`."""
    text = os.fspath(path)
    if not os.path.isabs(text):
        return f"{text!r} is relative: it names whatever lies in the working directory"
    limit = set() if limit is None else limit
    current, links = os.sep, 0
    parts = [p for p in text.split(os.sep) if p not in ("", ".")]
    try:
        problem = _entry(current, os.lstat(current), limit)
        while parts and problem is None:
            name = parts.pop(0)
            if name == "..":
                current = os.path.dirname(current)
                continue
            parent, current = current, os.path.join(current, name)
            try:
                info = os.lstat(current)
            except (FileNotFoundError, NotADirectoryError):
                held = os.stat(parent)
                open_ = held.st_mode & stat.S_IWOTH or (
                    held.st_mode & stat.S_IWGRP and _group(parent, held.st_gid, limit))
                return f"another account can make {current}" if open_ else None
            problem = _entry(current, info, limit)
            if problem is None and stat.S_ISLNK(info.st_mode):
                links += 1
                if links > MAX_LINKS:
                    return f"{text} is a loop of links"
                target = os.readlink(current)
                parts = [p for p in target.split(os.sep) if p not in ("", ".")] + parts
                current = os.sep if os.path.isabs(target) else parent
    except OSError as exc:
        return f"{current} cannot be looked at ({exc.strerror}), so who changes it is unknown"
    return problem


def running() -> tuple[str, str, str]:
    """The tool that runs: the `fundament` executable as invoked, the interpreter under it and
    the directory of its code."""
    command = (os.path.abspath(sys.argv[0]) if Path(sys.argv[0]).name == "fundament"
               else str(Path(sys.executable).with_name("fundament")))
    return command, sys.executable, os.path.dirname(os.path.abspath(__file__))


def own_tool_refusal() -> str | None:
    """Why the tool that runs is not this account's own, or None: the command, its interpreter
    or its code, or a directory on the way to one, can be changed by an account other than
    this one and root (doc/adr/a-controller-runs-its-own-tool.md)."""
    me = account(os.geteuid())
    for what, path in zip(("the command", "its interpreter", "its code"), running(),
                          strict=True):
        if problem := changeable(path):
            return (f"{what} {path} is not {me}'s own: {problem}, so an account other than {me} "
                    f"and root chooses what runs here with whatever {me} holds open. Start "
                    f"with {me}'s own PATH, so that `command -v fundament` names a tool of "
                    f"{me}'s home (doc/operate/new-controller.md#the-accounts-own-path)")
    return None
