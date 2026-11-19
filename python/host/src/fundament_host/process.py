"""Start a child with a deadline and read everything it says.

`run` is the one way a product program starts a child: bare names resolve over the fixed
system path, stdin is closed unless fed, the child gets its own session, and at the
deadline the whole group is killed and reaped for a bounded grace only.
"""

from __future__ import annotations

import codecs
import errno
import locale
import math
import os
import selectors
import signal
import subprocess
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import IO

from .names import SYSTEM_PATH

TIMED_OUT = 124  # as timeout(1)
NOT_RUN = 127  # as a shell's "command not found"
# How long a killed child is given to die before it is abandoned; a child in
# uninterruptible sleep (hard NFS) never dies and must not hang its caller.
REAP_GRACE_SEC = 2.0
_CHUNK = 64 * 1024
_POLL_SEC = 0.05


def which(name: str) -> str | None:
    """The absolute path of a bare command name over the system path; a path is not a name."""
    if not name or os.sep in name:
        return None
    for directory in SYSTEM_PATH.split(os.pathsep):
        candidate = os.path.join(directory, name)
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


@dataclass(frozen=True)
class Result:
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool
    started: bool
    abandoned: bool = False

    @property
    def ok(self) -> bool:
        return self.started and not self.timed_out and self.returncode == 0


def _encoding() -> str:
    return locale.getencoding()


def _decode(data: bytes) -> str:
    text = data.decode(_encoding(), errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _kill(child: subprocess.Popen, own_session: bool) -> None:
    """Kill the child's whole group (or the child alone); a reaped child is not followed."""
    if child.returncode is not None:
        return
    try:
        if own_session:
            os.killpg(child.pid, signal.SIGKILL)
        else:
            child.kill()
    except ProcessLookupError:
        pass


def _reap(child: subprocess.Popen, grace: float) -> bool:
    """Poll for the child's exit for at most `grace` seconds; False when it is still there."""
    end = time.monotonic() + grace
    while True:
        if child.poll() is not None:
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(0.01)


def _close_pipes(child: subprocess.Popen) -> None:
    for stream in (child.stdin, child.stdout, child.stderr):
        if stream is not None:
            try:
                stream.close()
            except OSError:
                pass


def run(
    argv: Sequence[str],
    *,
    timeout: float,
    input: bytes | str | None = None,
    echo: IO[str] | None = None,
    start_new_session: bool = True,
    env: dict[str, str] | None = None,
    limit: int | None = None,
) -> Result:
    """Run `argv` to completion or to the deadline.

    argv[0] is absolute or a bare name resolved over the system path; a relative path is
    refused. A name that is not installed, or an exec the OS refuses, is a NOT_RUN result
    with `started=False`. `input=` feeds stdin (how a secret stays off argv); without it
    the child reads EOF. `echo=` receives stderr live on top of the capture. At the
    deadline, or on any exception, the process group is killed; a child that does not
    die within REAP_GRACE_SEC is abandoned with its pipes closed and the result says so.
    `limit=` caps what is kept of each of stdout and stderr, in bytes: the rest is read and
    dropped, so a child that writes without end costs the caller no memory, only the
    deadline (a child run as another user, whose output the caller does not trust).
    """
    argv = list(argv)
    if not argv:
        raise ValueError("empty argv")
    name = argv[0]
    if os.path.isabs(name):
        pass
    elif os.sep in name:
        raise ValueError(f"{name}: a relative path is not a command")
    else:
        resolved = which(name)
        if resolved is None:
            return Result(NOT_RUN, "", f"{name}: not installed", False, False)
        argv[0] = resolved
    timeout = float(timeout)
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError(f"timeout {timeout!r} is not a positive finite number")
    if isinstance(input, str):
        input = input.encode(_encoding())
    try:
        child = subprocess.Popen(
            argv,
            stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=start_new_session,
            env=env,
        )
    except OSError as exc:
        return Result(NOT_RUN, "", f"{name}: {exc}", False, False)

    out: list[bytes] = []
    err: list[bytes] = []
    echo_decoder = codecs.getincrementaldecoder(_encoding())("replace") if echo else None
    pending = input or b""
    deadline = time.monotonic() + timeout
    timed_out = False
    abandoned = False
    sel = selectors.DefaultSelector()
    try:
        sel.register(child.stdout, selectors.EVENT_READ, out)
        sel.register(child.stderr, selectors.EVENT_READ, err)
        if child.stdin is not None:
            os.set_blocking(child.stdin.fileno(), False)
            sel.register(child.stdin, selectors.EVENT_WRITE)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                break
            # Sampled before the select: a child that wrote and exited after a select came back
            # empty would otherwise end the call with its output unread in the pipe.
            exited = child.poll() is not None
            if sel.get_map():
                events = sel.select(min(remaining, _POLL_SEC))
            else:
                events = []
                try:
                    child.wait(min(remaining, _POLL_SEC))
                except subprocess.TimeoutExpired:
                    pass
            for key, _mask in events:
                if key.fileobj is child.stdin:
                    try:
                        written = os.write(key.fd, pending[:_CHUNK])
                        pending = pending[written:]
                    except BrokenPipeError:
                        pending = b""
                    except OSError as exc:
                        if exc.errno != errno.EAGAIN:
                            pending = b""
                    if not pending:
                        sel.unregister(child.stdin)
                        child.stdin.close()
                    continue
                chunk = os.read(key.fd, _CHUNK)
                if not chunk:
                    sel.unregister(key.fileobj)
                    key.fileobj.close()
                    continue
                if limit is not None:
                    kept = sum(len(c) for c in key.data)
                    chunk = chunk[:max(0, limit - kept)]
                    if not chunk:
                        continue
                key.data.append(chunk)
                if echo_decoder is not None and key.data is err:
                    echo.write(echo_decoder.decode(chunk))
                    echo.flush()
            # The child gone before a select that found its pipes quiet ends the call, whatever
            # grandchild still holds a pipe; the pipes are closed below and a later writer gets
            # EPIPE.
            if not events and exited:
                break
    except BaseException:
        _kill(child, start_new_session)
        abandoned = not _reap(child, REAP_GRACE_SEC)
        raise
    finally:
        if timed_out:
            _kill(child, start_new_session)
            abandoned = not _reap(child, REAP_GRACE_SEC)
        sel.close()
        _close_pipes(child)
    if echo_decoder is not None:
        echo.write(echo_decoder.decode(b"", final=True))
        echo.flush()
    if timed_out:
        return Result(TIMED_OUT, _decode(b"".join(out)), _decode(b"".join(err)), True, True,
                      abandoned)
    return Result(child.returncode, _decode(b"".join(out)), _decode(b"".join(err)), False, True)
