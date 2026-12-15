#!/usr/bin/env python3
"""Read how macOS's own PATH entries (the cryptex ones) lie, so the controller check's rule for them
rests on the Mac's record. Reads only; changes nothing; one log; a few seconds.

Run on the operator's Mac, in your own account, from the workspace checkout:

    bash <(git show agent/main:gastown/hand) fundament tools/probe/path_reading.py

For each directory the check named as one another account can put a program into (the list below,
and every entry of the PATH that /usr/libexec/path_helper prints) and for every directory on the
way to it, links followed: whether it exists, its type, owner, group, mode, flags and access control
list, its device, whether it is a mount point or lies on one, and that mount's options (read-only,
sealed). Then who mounted the cryptex images, and the members of the group daemon. The last line
printed is the log's path; send that one file back.
"""

from __future__ import annotations

import argparse
import grp
import os
import platform
import pwd
import re
import stat
import sys
from pathlib import Path

from handlib import Hand, refuse_agent

NAME = "path-reading"
PATH_HELPER = "/usr/libexec/path_helper"
# What the check's line named, 2026-12-08 (macOS 27): the four entries and the two parents that
# line blamed.
FINDING = (
    "/System/Cryptexes/App/usr/bin",
    "/var/run/com.apple.security.cryptexd/codex.system/bootstrap/usr/local/bin",
    "/var/run/com.apple.security.cryptexd/codex.system/bootstrap/usr/bin",
    "/var/run/com.apple.security.cryptexd/codex.system/bootstrap/usr/appleinternal/bin",
)
BLAMED_PARENTS = ("/System/Volumes/Preboot/Cryptexes", "/private/var/run")
# The group whose write bit the check named.
GROUP = "daemon"
MOUNT_LINE = re.compile(r"^(?P<device>.+?) on (?P<point>/.*) \((?P<options>[^)]*)\)$")
MAX_LINKS = 40


def mounts(text: str) -> dict[str, tuple[str, str]]:
    """The mount table as `mount` prints it: mount point -> (device, options)."""
    table = {}
    for line in text.splitlines():
        if found := MOUNT_LINE.match(line.strip()):
            table[found["point"]] = (found["device"], found["options"])
    return table


def enclosing(table: dict[str, tuple[str, str]], path: str) -> str | None:
    """The mount point `path` lies on: the longest one that is `path` or above it."""
    best = None
    for point in table:
        if path == point or point == "/" or path.startswith(point.rstrip("/") + "/"):
            if best is None or len(point) > len(best):
                best = point
    return best


def path_helper_entries(hand: Hand, helper: str) -> list[str]:
    """The entries of the PATH `path_helper -s` prints (`PATH="a:b"; export PATH;`)."""
    done = hand.run([helper, "-s"])
    found = re.search(r'PATH="([^"]*)"', done.stdout)
    if not found:
        hand.say("path_helper: no PATH line in its answer (not macOS, or another shape)")
        return []
    return [e for e in found.group(1).split(os.pathsep) if e]


def lexical_prefixes(path: str) -> list[str]:
    parts = [p for p in path.split("/") if p]
    return ["/"] + ["/" + "/".join(parts[:i + 1]) for i in range(len(parts))]


def walk(path: str) -> list[str]:
    """Every directory on the way to `path`, as the lookup takes it: each link followed,
    its target's own way walked before the walk goes on. In the order met, `path` last,
    without repeats."""
    seen: list[str] = []
    pending, current, links = [p for p in path.split("/") if p], "/", 0
    seen.append("/")
    while pending:
        name = pending.pop(0)
        if name in (".", ""):
            continue
        if name == "..":
            current = os.path.dirname(current)
            continue
        current = os.path.join(current, name)
        if current not in seen:
            seen.append(current)
        try:
            is_link = stat.S_ISLNK(os.lstat(current).st_mode)
        except OSError:
            break  # absent: the entry's own line says so
        if is_link:
            links += 1
            if links > MAX_LINKS:
                break
            target = os.readlink(current)
            pending = [p for p in target.split("/") if p] + pending
            if os.path.isabs(target):
                current = "/"
            else:
                current = os.path.dirname(current)
    return seen


def writers(info: os.stat_result) -> str:
    """Which write bits of this entry the check looks at, in its own terms: not a verdict."""
    bits = []
    if info.st_mode & stat.S_IWOTH:
        bits.append("other-write")
    if info.st_mode & stat.S_IWGRP:
        bits.append(f"group-write(gid {info.st_gid})")
    if stat.S_ISDIR(info.st_mode) and info.st_mode & stat.S_ISVTX:
        bits.append("sticky")
    if info.st_uid not in (0, os.geteuid()):
        bits.append(f"owner-not-root(uid {info.st_uid})")
    return ", ".join(bits) or "none of write bits, sticky, other owner"


def name_of(kind, number: int) -> str:
    try:
        return kind(number)[0]
    except KeyError:
        return f"id {number}"


def entry(hand: Hand, path: str, table: dict[str, tuple[str, str]]) -> None:
    """One directory on the way: what a person reading the record needs about it."""
    try:
        info = os.lstat(path)
    except OSError as exc:
        hand.say(f"{path}: cannot be looked at: {exc.strerror}")
        return
    kind = "link" if stat.S_ISLNK(info.st_mode) else "dir" if stat.S_ISDIR(info.st_mode) else "file"
    flags = getattr(info, "st_flags", None)
    own, group = name_of(pwd.getpwuid, info.st_uid), name_of(grp.getgrgid, info.st_gid)
    shown = f"{flags:#x}" if flags is not None else "not on this system"
    hand.say(f"{path}: {kind} {stat.filemode(info.st_mode)} {own}:{group} flags {shown} "
             f"dev {info.st_dev}")
    hand.say(f"  write bits seen: {writers(info)}")
    if kind == "link":
        hand.say(f"  link to: {os.readlink(path)} (real path {os.path.realpath(path)})")
    real = os.path.realpath(path)
    point = enclosing(table, real)
    if real in table:
        device, options = table[real]
        hand.say(f"  mount point: yes, {device} ({options}); os.path.ismount: "
                 f"{os.path.ismount(real)}")
    elif point is not None:
        device, options = table[point]
        hand.say(f"  mount point: no; lies on {point}: {device} ({options}); os.path.ismount: "
                 f"{os.path.ismount(real)}")
    else:
        hand.say("  mount point: no mount table entry covers it")
    # Flags and the access control list, which the check does not read, as ls shows them.
    hand.run(["ls", "-ldOe", path])


def members(hand: Hand) -> None:
    try:
        group = grp.getgrnam(GROUP)
    except KeyError:
        hand.say(f"group {GROUP}: not on this system")
        return
    primary = sorted(p.pw_name for p in pwd.getpwall() if p.pw_gid == group.gr_gid)
    hand.say(f"group {GROUP}: gid {group.gr_gid}, listed members {sorted(group.gr_mem)}, "
             f"accounts with it as primary group {primary}")
    hand.run(["dscl", ".", "-read", f"/Groups/{GROUP}", "GroupMembership", "PrimaryGroupID"])


def body(hand: Hand, a: argparse.Namespace) -> None:
    hand.begin("system", "what this reads")
    hand.say(f"system: {platform.system()} {platform.mac_ver()[0] or platform.release()}")
    if platform.system() != "Darwin":
        hand.say("NOT A MAC: this log shows this machine's tree, not macOS's cryptex mounts")
    hand.run(["sw_vers"])

    hand.begin("entries", "the paths read")
    caller = [e for e in os.environ.get("PATH", "").split(os.pathsep) if e]
    hand.say(f"the PATH of this run: {os.pathsep.join(caller)}")
    from_helper = path_helper_entries(hand, a.path_helper)
    finding = list(a.finding)
    cryptex = [e for e in from_helper if "ryptex" in e]
    hand.say(f"path_helper entries: {len(from_helper)}; the ones with cryptex in the name: "
             f"{len(cryptex)}")
    paths = list(dict.fromkeys([*finding, *cryptex]))
    only = [e for e in finding if e not in from_helper]
    if only:
        hand.say(f"in the finding and not in path_helper's answer: {only}")
    for item in from_helper:
        if item not in paths:
            hand.say(f"not read (not named by the finding, no cryptex in its name): {item}")

    hand.begin("mounts", "the mount table")
    table = mounts(hand.run(["mount"], show=False).stdout)
    hand.say(f"{len(table)} mounts; the ones whose point has cryptex or bootstrap in it, or that "
             "are read-only or sealed:")
    for point, (device, options) in sorted(table.items()):
        if re.search(r"ryptex|bootstrap|read-only|sealed", point + " " + options):
            hand.say(f"  {point}: {device} ({options})")

    for number, path in enumerate([*paths, *a.parents], 1):
        hand.begin(f"path {number}", path)
        exists = os.path.lexists(path)
        hand.say(f"exists: {exists}" + ("" if exists else " (a program can only be put there "
                                        "where someone can make it: read its parents below)"))
        for part in dict.fromkeys([*walk(path), *lexical_prefixes(path)]):
            entry(hand, part, table)

    hand.begin("cryptexes", "who mounted the cryptex images")
    for line in hand.run(["ps", "-axo", "user,pid,ppid,command"], show=False).stdout.splitlines():
        if "cryptexd" in line and "grep" not in line:
            hand.say(f"  {line.strip()}")
    hand.run(["hdiutil", "info"])
    for tool in (["cryptexctl", "list"], ["/usr/libexec/cryptexctl", "list"]):
        if hand.run(tool).returncode != 127:
            break
    for point in sorted(p for p in table if "ryptex" in p or "bootstrap" in p):
        hand.run(["diskutil", "info", point])

    hand.begin("group", f"the group {GROUP}")
    members(hand)
    hand.say("\nnothing was changed; this log is a reading, with no verdict")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--log-dir", type=Path, help="default ~/Library/Logs/fundament")
    # For the script's test, whose tree is a fixture.
    parser.add_argument("--path-helper", default=PATH_HELPER, help=argparse.SUPPRESS)
    parser.add_argument("--finding", nargs="*", default=list(FINDING), help=argparse.SUPPRESS)
    parser.add_argument("--parents", nargs="*", default=list(BLAMED_PARENTS),
                        help=argparse.SUPPRESS)
    a = parser.parse_args()
    refuse_agent()
    hand = Hand(NAME, a.log_dir.resolve() if a.log_dir else None)
    hand.header({"reads": "paths, owners, modes, flags, mounts; changes nothing"})
    return hand.main(lambda: body(hand, a))


if __name__ == "__main__":
    sys.exit(main())
