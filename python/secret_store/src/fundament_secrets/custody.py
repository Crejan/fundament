"""A store closed between runs: unlocked for a run, locked when the last run on it ends.

Two lock files in the clone's git dir, beside the store's own lock. `OPEN` is held shared by
every process that has the store open, so the kernel drops a process's claim however it
ends. `OPENING` is held exclusive while one process unlocks, so two never unlock at once.

The first process to open unlocks; the last to end locks. A process ends by dropping its
shared claim and trying the exclusive one without waiting: got it, nobody else holds the
store, lock it; not got, whoever holds it locks later. A process that is killed leaves a
watcher behind (own session, holding no key and no lock) that waits for the end of a pipe
only that process holds, and then does the same. If the watcher is killed too, or the machine
goes down, the store stays open; the next process to open finds it open with nobody holding
it, says so, and closes it at its end.

A program the holder starts (ansible-playbook and its workers) names the clone in `MARK`: it
finds the store held and opens nothing, because its parent outlives it.
"""

from __future__ import annotations

import atexit
import fcntl
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from .errors import LockBusy

OPEN = "fundament-store.open"
OPENING = "fundament-store.opening"
# Names the git dir of a store the process holds open, for the programs it starts.
MARK = "FUNDAMENT_STORE_HELD"
_POLL_SEC = 0.1


def state(root: Path) -> str:
    """`closed` when the sentinel is ciphertext (git-crypt's header is what a locked file
    holds), `open` when it is there in the clear, `none` when it is not there: no store this
    module can judge, which the provider names."""
    from .gitcrypt import HEADER, SENTINEL

    try:
        with open(root / SENTINEL, "rb") as handle:
            return "closed" if handle.read(len(HEADER)) == HEADER else "open"
    except OSError:
        return "none"


def _try(handle, mode: int) -> bool:
    try:
        fcntl.flock(handle, mode | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


def _wait(handle, mode: int, wait: float, what: str) -> None:
    deadline = time.monotonic() + wait
    while not _try(handle, mode):
        if time.monotonic() >= deadline:
            raise LockBusy(f"{what}: another run holds it for longer than {wait:g}s")
        time.sleep(_POLL_SEC)


def close_if_last(gitdir: Path, root: Path) -> str | None:
    """git-crypt lock unless another process holds the store open. None when it closed or
    somebody else will; else the reason the store stays open."""
    from .gitcrypt import git_env

    with open(gitdir / OPEN, "a+") as handle:
        if not _try(handle, fcntl.LOCK_EX) or state(root) != "open":
            return None
        # A session of its own: a Ctrl-C or a hangup of the terminal never cuts a lock short.
        done = subprocess.run(["git-crypt", "lock"], cwd=root, env=git_env(os.environ),
                              capture_output=True, text=True, check=False,
                              start_new_session=True)
    if done.returncode != 0:
        why = " ".join(done.stderr.split()) or f"git-crypt lock exited {done.returncode}"
        return f"the store stays open: {why}"
    return None


class Hold:
    """One process's claim on an open store."""

    def __init__(self, gitdir: Path, root: Path, shared, pipe: int | None) -> None:
        self.gitdir, self.root, self.shared, self.pipe = gitdir, root, shared, pipe
        self.pid = os.getpid()
        self.done = False

    def release(self) -> str | None:
        """Drop the claim and lock the store if it was the last; the reason it stays open,
        printed too. Only the process that opened releases: a forked worker inherits the
        object and never closes what its parent holds."""
        if self.done or os.getpid() != self.pid:
            return None
        self.done = True
        problem = None
        if self.shared is not None:
            self.shared.close()
            problem = close_if_last(self.gitdir, self.root)
        if self.pipe is not None:
            os.close(self.pipe)
        if problem:
            print(f"fundament: {problem}", file=sys.stderr)
        return problem


def _watcher(gitdir: Path, root: Path) -> int:
    """The write end of the pipe a detached process waits on; it closes the store when
    this end is gone, whatever ended the holder."""
    read, write = os.pipe()
    try:
        subprocess.Popen([sys.executable, "-m", __spec__.name, str(read), str(gitdir), str(root)],
                         pass_fds=(read,), start_new_session=True, cwd="/",
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    except BaseException:
        os.close(write)
        raise
    finally:
        os.close(read)
    return write


def _signals() -> None:
    """A TERM or HUP ends the process through the exit handlers; a program that set its own
    handler keeps it (it raises into its own teardown)."""
    for number in (signal.SIGTERM, signal.SIGHUP):
        try:
            if signal.getsignal(number) == signal.SIG_DFL:
                signal.signal(number, lambda n, _frame: sys.exit(128 + n))
        except ValueError:  # not the main thread
            return


def begin(gitdir: Path, root: Path, *, wait: float, unlock: Callable[[], None],
          note: Callable[[str], None]) -> Hold:
    """The store open for this process: unlocked by `unlock` if it was closed, held until
    `Hold.release` or the process's end. `note` is told what the operator should know."""
    opening = open(gitdir / OPENING, "a+")
    shared = open(gitdir / OPEN, "a+")
    try:
        _wait(opening, fcntl.LOCK_EX, wait, f"{gitdir / OPENING}")
        alone = _try(shared, fcntl.LOCK_EX)  # nobody holds the store open
        if not alone and os.environ.get(MARK) == str(gitdir) and state(root) == "open":
            shared.close()
            return Hold(gitdir, root, None, None)
        _wait(shared, fcntl.LOCK_SH, wait, f"{gitdir / OPEN}")  # waits while somebody closes
        # The watcher first: a kill between the unlock and its start would leave no one to lock.
        pipe = _watcher(gitdir, root)
        try:
            if state(root) == "closed":
                unlock()
            elif alone:
                note("the store was open and no run held it (a run was killed, or closing between "
                     "runs was only just set up); this run closes it at its end")
        except BaseException:
            os.close(pipe)
            raise
    except BaseException:
        shared.close()
        raise
    finally:
        opening.close()
    hold = Hold(gitdir, root, shared, pipe)
    os.environ[MARK] = str(gitdir)
    atexit.register(hold.release)
    _signals()
    return hold


if __name__ == "__main__":
    fd, git_dir, checkout = int(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    while os.read(fd, 1):
        pass
    close_if_last(git_dir, checkout)
