"""A fresh instance of a service restores from its repository, or aborts.

Governing invariant: it bootstraps empty only on a repository proven absent or empty. "Could
not tell" is never "empty": an unreachable host, an auth failure, a wrong password or a lock
is fatal on a fresh install. A config absent beside surviving files is not a fresh account
either. The guard file is touched only after a restore or a proven bootstrap, and the backup
run refuses without it. Runs before the service starts, and never in a scheduled run.

It restores only the newest snapshot under its own entry's tag: another entry's snapshot in
the same repository is never restored, and a repository that holds snapshots but none of its
own is refused, not bootstrapped. The host is no part of the filter: a move restores what the
old host wrote for the same entry.

Prints `changed` when it restored, bootstrapped or initialised, and `seed` when the
repository holds nothing of an initialised instance, for the role.
"""

from __future__ import annotations

import logging
import os
import re
import shlex
import shutil

from fundament_host import CommandFailed, restic
from fundament_host import run as run_command

from .restic_engine import repo_of

log = logging.getLogger("fundament-backup")

_ABSENT = re.compile(r"unable to open config file|the repository does not exist|no such file")
_ERROR = re.compile(
    r"permission denied|too many authentication failures|no supported authentication"
    r"|host key verification failed|remote host identification has changed"
    r"|no matching host key|connection refused|connection closed|connection reset"
    r"|broken pipe|no route to host|network is unreachable|could not resolve"
    r"|name or service not known|timed out|timeout|unable to start the sftp session"
    r"|subsystem request failed|kex_exchange|handshake|wrong password|invalid password|decrypt"
)
SFTP_TIMEOUT_SEC = 120


def classify(returncode: int, text: str) -> str:
    """`readable`, `absent` (positively proven) or `unknown`, from `restic cat config`."""
    if returncode == 0:
        return "readable"
    blob = text.lower()
    signal = (
        returncode == 10
        or bool(_ABSENT.search(blob))
        or ("does not exist" in blob and "config" in blob)
    )
    return "absent" if signal and not _ERROR.search(blob) else "unknown"


def _entries_in_directory(cfg: dict) -> int | None:
    """How many entries the repository's directory holds; None when the listing failed (the
    usual fresh case: it does not exist yet), which relaxes nothing."""
    done = run_command(
        cfg["sftp_list"], input=f"cd {cfg['sftp_path']}\nls -1\n", timeout=SFTP_TIMEOUT_SEC
    )
    if not done.ok:
        return None
    lines = [
        line
        for line in done.stdout.splitlines()
        if line.strip() and not line.startswith(("sftp>", "Changing to:", cfg["sftp_path"]))
    ]
    return len(lines)


def _run_step(command: str, *args: str, timeout: float) -> None:
    done = run_command([*shlex.split(command), *args], timeout=timeout)
    if not done.ok:
        raise CommandFailed.of([*shlex.split(command), *args], done, timeout=timeout)


def _touch(path: str) -> None:
    os.makedirs(os.path.dirname(path), mode=0o755, exist_ok=True)
    with open(path, "a", encoding="utf-8"):
        pass


def _restore(cfg: dict, repo, guard: str, snapshot: str) -> None:
    plan = cfg["reprovision"]
    staging = plan["staging_dir"]
    deadline = float(cfg["dataset_timeout_sec"])
    if os.path.exists(staging):
        shutil.rmtree(staging)  # a retry never mixes two snapshots
    os.makedirs(staging, mode=0o700)
    done = repo.restore(snapshot, staging, timeout=deadline)
    if restic.outcome(done) != restic.OK:
        raise CommandFailed.of([repo.binary, "restore", snapshot], done, timeout=deadline)
    if plan.get("stop"):
        _run_step(plan["stop"], timeout=deadline)
    if plan.get("load"):
        _run_step(plan["load"], staging, timeout=deadline)
    _touch(guard)
    shutil.rmtree(staging, ignore_errors=True)
    log.info("%s: restored from %s", cfg["name"], cfg["target"])


def _own(cfg: dict, listed: list[dict]) -> list[dict]:
    """The snapshots the entry wrote: the dump is backed up under the entry's name as its tag."""
    return [one for one in listed if cfg["name"] in (one.get("tags") or [])]


def reprovision(cfg: dict) -> int:
    if not cfg["source"].get("dump") or not cfg.get("reprovision"):
        log.error("%s backs up no service: there is nothing to reprovision", cfg["name"])
        return 1
    guard = cfg["source"]["dump"]["guard"]
    fresh = not os.path.exists(guard)  # a half-restored store without a guard is retried
    repo = repo_of(cfg)
    probed = repo.run("cat", "config")
    state = classify(probed.returncode, f"{probed.stderr} {probed.stdout}")
    listed = None
    if state == "absent":
        held = _entries_in_directory(cfg)
        if held:
            log.error(
                "%s: no repository config, and %s holds %d entries: a lost config beside "
                "surviving packs, or the wrong account. Nothing is bootstrapped over it",
                cfg["name"],
                cfg["sftp_path"],
                held,
            )
            return 1
    elif state == "readable":
        try:
            listed = repo.snapshots()
        except CommandFailed as unlistable:
            if fresh:
                log.error(
                    "%s: the repository is readable and unlistable (lock or corruption): "
                    "%s. Resolve it (restic unlock, check), then run again",
                    cfg["name"],
                    unlistable,
                )
                return 1
            log.warning("%s: %s", cfg["name"], unlistable)
    elif fresh:
        log.error(
            "%s: the repository %s could not be reached or authenticated and was not "
            "proven absent (restic exit %s): %s. Refusing to bootstrap on an unknown "
            "state",
            cfg["name"],
            cfg["target"],
            probed.returncode,
            restic.tail(probed),
        )
        return 1
    own = _own(cfg, listed) if listed else []
    if fresh and listed and not own:
        log.error(
            "%s: the repository %s holds %d snapshots and none under the tag %s: they are "
            "another entry's. A repository with snapshots is not empty, so nothing is "
            "bootstrapped over it. Point the entry at its own repository or restore by hand",
            cfg["name"],
            cfg["target"],
            len(listed),
            cfg["name"],
        )
        return 1
    changed = False
    if fresh and own:
        _restore(cfg, repo, guard, max(own, key=restic.when)["id"])
        changed = True
    elif fresh and (state == "absent" or listed == []):
        _touch(guard)
        log.info(
            "%s: fresh instance on a proven-empty repository: it bootstraps empty", cfg["name"]
        )
        changed = True
    if state == "absent" and cfg["writer"]:
        done = repo.run("init")
        if not done.ok:
            log.error("restic init: %s", restic.tail(done))
            return 1
        changed = True
    if not fresh and not own and state != "unknown" and cfg["writer"]:
        print("seed")  # an initialised instance on an empty repository: the role backs up now
    if changed:
        print("changed")
    return 0
