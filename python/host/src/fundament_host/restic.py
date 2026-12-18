"""Drive restic: a repository bound with its environment, outcomes named, not numbered.

The child environment is built from scratch at the bind (a unit has no HOME; restic's
cache and ssh's known_hosts hang on it). `device-id-for-hardlinks` is on by default: without
it a freshly mounted snapshot has a new device number and every run rewrites every tree.
restic older than 0.17 ignores the flag silently and lacks exit codes 10-12, so it is
refused at the bind.
"""

from __future__ import annotations

import json
import logging
import os
import pwd
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import IO, Any

from .names import SYSTEM_PATH
from .process import Result, run, which
from .query import CommandFailed

_log = logging.getLogger(__name__)

MIN_VERSION = (0, 17)
VERSION_TIMEOUT_SEC = 30
OK = "ok"
INCOMPLETE = "incomplete"
NO_REPOSITORY = "no-repository"
LOCKED = "locked"
WRONG_PASSWORD = "wrong-password"
FAILED = "failed"
TIMED_OUT = "timed-out"
NOT_RUN = "not-run"
_EXIT = {0: OK, 3: INCOMPLETE, 10: NO_REPOSITORY, 11: LOCKED, 12: WRONG_PASSWORD}
_FRACTION = re.compile(r"(\.\d{6})\d+")


def outcome(result: Result) -> str:
    """The named outcome of a restic run."""
    if not result.started:
        return NOT_RUN
    if result.timed_out:
        return TIMED_OUT
    return _EXIT.get(result.returncode, FAILED)


def tail(result: Result, n: int = 5) -> str:
    """The last non-empty stderr lines: restic's `Fatal:` is at the end, not the head."""
    lines = [line for line in result.stderr.splitlines() if line.strip()]
    return "\n".join(lines[-n:])


def literal(path: str) -> str:
    """Escape a path so restic's glob-taking options read it literally."""
    return re.sub(r"([\\*?\[])", r"\\\1", path)


def human(size: float) -> str:
    """A byte count in binary units."""
    value = float(size)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB"):
        if abs(value) < 1024 or unit == "PiB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} PiB"


def when(snapshot: Mapping[str, Any]) -> float:
    """A snapshot's time as epoch seconds; offsets are parsed, not compared as strings."""
    text = _FRACTION.sub(r"\1", str(snapshot["time"]))
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def sizes(snapshot: Mapping[str, Any]) -> tuple[int, int]:
    """(files, bytes) processed by a snapshot from its summary; zeros without one."""
    summary = snapshot.get("summary") or {}
    return int(summary.get("total_files_processed", 0)), int(
        summary.get("total_bytes_processed", 0))


@dataclass(frozen=True)
class BackupSummary:
    outcome: str
    snapshot_id: str | None
    added_bytes: int
    files: int
    dirs: int
    result: Result


def _version(text: str) -> tuple[int, ...]:
    match = re.search(r"restic (\d+)\.(\d+)(?:\.(\d+))?", text)
    if not match:
        raise ValueError(text.strip())
    return tuple(int(part) for part in match.groups() if part is not None)


def _home() -> str:
    try:
        return pwd.getpwuid(os.getuid()).pw_dir
    except KeyError:
        return "/"


class Repo:
    """A bound repository; every verb returns a `Result` or something parsed from one."""

    def __init__(self, binary: str, env: dict[str, str], timeout: float,
                 sftp_command: str | None, echo: IO[str] | None,
                 retry_lock: float | None = None):
        self.binary = binary
        # One value for the name a backup records and the name a forget selects by: a
        # repository may hold another writer's snapshots, which this host never thins.
        # It is restic's own default (the kernel's node name), passed explicitly.
        self.host = os.uname().nodename
        self.env = env
        self.timeout = timeout
        self.echo = echo
        self._global: list[str] = ["-o", f"sftp.command={sftp_command}"] if sftp_command else []
        if retry_lock:  # a reader that does not own the repository waits out the writer's prune
            self._global += ["--retry-lock", f"{int(retry_lock)}s"]

    def run(self, *args: str, timeout: float | None = None,
            input: bytes | str | None = None) -> Result:
        argv = [self.binary, *self._global, *args]
        return run(argv, timeout=self.timeout if timeout is None else timeout,
                   env=self.env, input=input, echo=self.echo)

    def unlock(self) -> bool:
        """Remove stale repository locks; a run killed at its deadline leaves its own."""
        result = self.run("unlock")
        if not result.ok:
            _log.warning("restic unlock: %s: %s", outcome(result), tail(result))
        return result.ok

    def exists(self) -> bool:
        """True or False on restic's own answer only; anything else raises."""
        result = self.run("cat", "config")
        if result.ok:
            return True
        if outcome(result) == NO_REPOSITORY:
            return False
        raise CommandFailed.of([self.binary, "cat", "config"], result,
                               None if not result.started or result.timed_out
                               else f"{outcome(result)}: {tail(result)}", timeout=self.timeout)

    def backup(self, path: str, *, tags: Iterable[str] = (), exclude_file: str | None = None,
               limit_upload_kib: int | None = None, timeout: float | None = None,
               ) -> BackupSummary:
        args = ["backup", "--json", "--quiet", "--host", self.host]
        for tag in tags:
            args += ["--tag", tag]
        if exclude_file:
            args += ["--exclude-file", exclude_file]
        if limit_upload_kib:
            args += ["--limit-upload", str(int(limit_upload_kib))]
        args.append(path)
        result = self.run(*args, timeout=timeout)
        summary: dict[str, Any] = {}
        for line in result.stdout.splitlines():
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if isinstance(message, dict) and message.get("message_type") == "summary":
                summary = message
        return BackupSummary(
            outcome(result), summary.get("snapshot_id"),
            int(summary.get("data_added_packed", 0)),
            int(summary.get("files_new", 0)) + int(summary.get("files_changed", 0)),
            int(summary.get("dirs_new", 0)) + int(summary.get("dirs_changed", 0)), result)

    def forget(self, keep: Mapping[str, int | str], *, prune: bool = True, dry_run: bool = False,
               max_repack: str | None = None, timeout: float | None = None) -> Result:
        args = ["forget", "--host", self.host]  # only this host's snapshots, never another writer's
        for policy, count in keep.items():
            args += [f"--keep-{policy}", str(count)]  # `within` takes a duration
        if prune:
            args.append("--prune")
        if dry_run:
            args.append("--dry-run")
        if max_repack:
            args += ["--max-repack-size", max_repack]
        return self.run(*args, timeout=timeout)

    def snapshots(self) -> list[dict[str, Any]]:
        """`snapshots --json`; raises unless restic answered with a JSON list."""
        argv = ["snapshots", "--json"]
        result = self.run(*argv)
        if not result.ok:
            raise CommandFailed.of([self.binary, *argv], result, timeout=self.timeout)
        try:
            listing = json.loads(result.stdout)
        except ValueError:
            listing = None
        if not isinstance(listing, list):
            raise CommandFailed.of([self.binary, *argv], result, "answer is not a JSON list")
        return listing

    def restore(self, snapshot: str, target: str, include: str | None = None,
                timeout: float | None = None, verify: bool = False) -> Result:
        """`verify`: restic reads the restored files back and compares them with the hashes
        it stores."""
        args = ["restore", snapshot, "--target", target]
        if include:
            args += ["--include", literal(include)]
        if verify:
            args.append("--verify")
        return self.run(*args, timeout=timeout)

    def ls(self, snapshot: str, path: str) -> list[dict[str, Any]]:
        """The entries directly under `path` of a snapshot; raises unless restic answered."""
        argv = ["ls", "--json", snapshot, path]
        result = self.run(*argv)
        if not result.ok:
            raise CommandFailed.of([self.binary, *argv], result, timeout=self.timeout)
        nodes = []
        for line in result.stdout.splitlines():
            try:
                found = json.loads(line)
            except ValueError:
                continue
            if isinstance(found, dict) and found.get("struct_type") == "node":
                nodes.append(found)
        return nodes

    def check(self, read_subset: str | None = None, timeout: float | None = None) -> Result:
        args = ["check"]
        if read_subset:
            args += ["--read-data-subset", read_subset]
        return self.run(*args, timeout=timeout)


def repo(repository: str, *, password_file: str, timeout: float, sftp_command: str | None = None,
         cache_dir: str | None = None, features: Iterable[str] = ("device-id-for-hardlinks",),
         binary: str = "restic", echo: IO[str] | None = None,
         retry_lock: float | None = None) -> Repo:
    """Bind a repository: resolve the binary, build the environment, refuse an old restic."""
    if os.path.isabs(binary):
        resolved = binary
    else:
        found = which(binary)
        if found is None:
            raise CommandFailed([binary], "not installed", answered=False)
        resolved = found
    home = _home()
    env = {
        "PATH": SYSTEM_PATH,
        "HOME": home,
        "RESTIC_REPOSITORY": repository,
        "RESTIC_PASSWORD_FILE": password_file,
        "RESTIC_CACHE_DIR": cache_dir or os.path.join(home, ".cache", "restic"),
        "RESTIC_FEATURES": ",".join(features),
    }
    bound = Repo(resolved, env, float(timeout), sftp_command, echo, retry_lock)
    result = run([resolved, "version"], timeout=VERSION_TIMEOUT_SEC, env=env)
    if not result.ok:
        raise CommandFailed.of([resolved, "version"], result, timeout=VERSION_TIMEOUT_SEC)
    try:
        found_version = _version(result.stdout)
    except ValueError:
        raise CommandFailed([resolved, "version"], f"unreadable version {result.stdout!r}",
                            answered=True) from None
    if found_version < MIN_VERSION:
        raise CommandFailed([resolved, "version"],
                            f"restic {'.'.join(map(str, found_version))} is older than "
                            f"{'.'.join(map(str, MIN_VERSION))}", answered=True)
    return bound
