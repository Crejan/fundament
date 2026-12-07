"""Who can change what this account runs.

A program, or a directory on the way to it, that an account other than this one and root can
change lets that account choose what runs here, with whatever this account holds open then.
Read from owners and mode bits along the path, every link followed; an access control list is
not read.
"""

from __future__ import annotations

import grp
import os
import pwd
import stat

# Links followed before a path counts as a loop.
MAX_LINKS = 40


def account(uid: int) -> str:
    try:
        return pwd.getpwuid(uid).pw_name
    except KeyError:
        return f"uid {uid}"


def _group(gid: int) -> str | None:
    """The group and who is in it, None where that is nobody but this account and root."""
    try:
        group = grp.getgrgid(gid)
    except KeyError:
        return f"the group gid {gid}"
    members = set(group.gr_mem) | {p.pw_name for p in pwd.getpwall() if p.pw_gid == gid}
    others = sorted(members - {"root", account(os.geteuid())})
    if not others:
        return None
    more = ", ..." if len(others) > 3 else ""
    return f"the group {group.gr_name} ({', '.join(others[:3])}{more})"


def _entry(path: str, info: os.stat_result) -> str | None:
    if info.st_uid not in (0, os.geteuid()):
        return f"the account {account(info.st_uid)} owns {path}"
    if stat.S_ISLNK(info.st_mode):
        return None  # a link's mode means nothing; its directory says who can replace it
    # Sticky: others add entries and replace none of another's; each entry is looked at.
    if stat.S_ISDIR(info.st_mode) and info.st_mode & stat.S_ISVTX:
        return None
    if info.st_mode & stat.S_IWOTH:
        return f"every account can write {path}"
    if info.st_mode & stat.S_IWGRP and (group := _group(info.st_gid)):
        return f"{group} can write {path}"
    return None


def changeable(path: str | os.PathLike) -> str | None:
    """Why an account other than this one and root can change what `path` names: the first
    entry on the way to it, itself included, and that account; None where there is none."""
    text = os.fspath(path)
    if not os.path.isabs(text):
        return f"{text!r} is relative: it names whatever lies in the working directory"
    current, links = os.sep, 0
    parts = [p for p in text.split(os.sep) if p not in ("", ".")]
    try:
        problem = _entry(current, os.lstat(current))
        while parts and problem is None:
            name = parts.pop(0)
            if name == "..":
                current = os.path.dirname(current)
                continue
            parent, current = current, os.path.join(current, name)
            try:
                info = os.lstat(current)
            except (FileNotFoundError, NotADirectoryError):
                mode = os.stat(parent).st_mode
                open_ = mode & stat.S_IWOTH or (
                    mode & stat.S_IWGRP and _group(os.stat(parent).st_gid))
                return f"another account can make {current}" if open_ else None
            problem = _entry(current, info)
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
