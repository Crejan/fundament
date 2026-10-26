"""A lock that is had or refused by name; there is no way to spell "skip".

An off-site backup once left with exit 0 while another job held its lock. Here an
uncaught `LockBusy` ends the program non-zero, naming the holder; programs exit
`EXIT_BUSY`. The holder record is truncated on release so the next loser is not told a
holder that has gone; an empty record at the end of the wait means "releasing", one more
try. The descriptor is not inherited by children.
"""

from __future__ import annotations

import fcntl
import logging
import os
import sys
import time

from .names import UNIT_ENV

_log = logging.getLogger(__name__)
EXIT_BUSY = 75  # EX_TEMPFAIL
_POLL_SEC = 0.2


class LockBusy(Exception):
    def __init__(self, path: str, wait_sec: float, holder: str):
        self.path = path
        self.wait_sec = wait_sec
        self.holder = holder
        who = f"held by {holder}" if holder else "held by an unknown process"
        super().__init__(f"{path}: {who} after waiting {wait_sec:g} s")


def _holder_name() -> str:
    return os.environ.get(UNIT_ENV) or os.path.basename(sys.argv[0] or "") or "python"


def _read_holder(fd: int) -> str:
    try:
        return os.pread(fd, 4096, 0).decode("utf-8", "replace").strip()
    except OSError:
        return ""


class Lock:
    """A held lock; `release()` is idempotent; usable as a context manager."""

    def __init__(self, path: str, fd: int):
        self.path = path
        self._fd: int | None = fd

    @property
    def held(self) -> bool:
        return self._fd is not None

    def release(self) -> None:
        fd, self._fd = self._fd, None
        if fd is None:
            return
        try:
            os.ftruncate(fd, 0)
        finally:
            os.close(fd)

    def __enter__(self) -> Lock:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.release()


def _try(fd: int) -> bool:
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def lock(path: str | os.PathLike, *, wait_sec: float) -> Lock:
    """Take the lock at `path`, polling for up to `wait_sec` (0 tries once), else `LockBusy`."""
    path = os.fspath(path)
    wait_sec = float(wait_sec)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o644)
    try:
        deadline = time.monotonic() + wait_sec
        taken = _try(fd)
        if not taken:
            _log.info("%s: held by %s, waiting up to %g s", path, _read_holder(fd) or "?",
                     wait_sec)
        while not taken and time.monotonic() < deadline:
            time.sleep(min(_POLL_SEC, max(0.0, deadline - time.monotonic())))
            taken = _try(fd)
        if not taken and not _read_holder(fd):
            time.sleep(_POLL_SEC)
            taken = _try(fd)
        if not taken:
            raise LockBusy(path, wait_sec, _read_holder(fd))
        os.ftruncate(fd, 0)
        os.pwrite(fd, f"{_holder_name()} pid {os.getpid()}\n".encode(), 0)
    except BaseException:
        os.close(fd)
        raise
    return Lock(path, fd)
