"""Ask a command a question: a binary bound with its deadline, answers in one shape each.

`tool` checks the binary and the deadline at the bind, where a settings file is read, so a
bad command fails there and not inside the first child on the halt path. A `default=`
covers an answered failure only; a timeout or a child that never started always raises,
because silence read as absence has published green backups of nothing.
"""

from __future__ import annotations

import copy
import logging
import math
import os
import shlex
from typing import Any

from ._missing import NO_DEFAULT
from .process import Result, run, which

_log = logging.getLogger(__name__)
_STDERR_CHARS = 300


class CommandFailed(Exception):
    """The one exception of the layer; its text is one journal line.

    `answered` tells a failure the command reported (non-zero exit, wrong shape) from one
    where nothing answered (timed out, not started); only the former may take a default.
    """

    def __init__(self, argv: list[str], why: str, stderr: str = "", *, answered: bool):
        self.argv = argv
        self.why = why
        self.answered = answered
        tail = " ".join(stderr.split())[:_STDERR_CHARS]
        text = f"{shlex.join(argv)}: {why}"
        super().__init__(f"{text}: {tail}" if tail else text)

    @classmethod
    def of(cls, argv: list[str], result: Result, reason: str | None = None, *,
           timeout: float | None = None) -> CommandFailed:
        if not result.started:
            return cls(argv, "could not be started", result.stderr, answered=False)
        if result.timed_out:
            after = f" after {timeout:g} s" if timeout is not None else ""
            return cls(argv, f"timed out{after}", result.stderr, answered=False)
        if reason is not None:
            return cls(argv, reason, result.stderr, answered=True)
        return cls(argv, f"exited {result.returncode}", result.stderr, answered=True)


class Tool:
    """A bound binary; every method takes the command's arguments."""

    def __init__(self, binary: str, timeout: float):
        self.binary = binary
        self.timeout = timeout

    def __repr__(self) -> str:
        return f"Tool({self.binary!r}, timeout={self.timeout})"

    def argv(self, *args: Any) -> list[str]:
        argv = [self.binary]
        for arg in args:
            if isinstance(arg, bool) or arg is None or not isinstance(arg, str | int | float):
                raise CommandFailed([self.binary, *map(str, args)],
                                    f"argument {arg!r} is not a string or a number",
                                    answered=False)
            argv.append(arg if isinstance(arg, str) else str(arg))
        return argv

    def run(self, *args: Any, env: dict[str, str] | None = None,
            input: bytes | str | None = None) -> Result:
        """The primitive's `Result`, for a question an exit code answers."""
        return run(self.argv(*args), timeout=self.timeout, env=env, input=input)

    def _answered(self, args: tuple, env: dict[str, str] | None) -> tuple[list[str], Result]:
        argv = self.argv(*args)
        result = run(argv, timeout=self.timeout, env=env)
        if not result.started or result.timed_out:
            raise CommandFailed.of(argv, result, timeout=self.timeout)
        return argv, result

    @staticmethod
    def _take(default: Any, failure: CommandFailed) -> Any:
        if default is NO_DEFAULT or not failure.answered:
            raise failure
        _log.warning("%s; using default %r", failure, default)
        return copy.deepcopy(default)

    def lines(self, *args: Any, default: Any = NO_DEFAULT,
              env: dict[str, str] | None = None) -> list[str]:
        """Every non-empty stripped line of stdout."""
        try:
            argv, result = self._answered(args, env)
            if result.returncode != 0:
                raise CommandFailed.of(argv, result)
        except CommandFailed as failure:
            return self._take(default, failure)
        return [line.strip() for line in result.stdout.splitlines() if line.strip()]

    def one(self, *args: Any, default: Any = NO_DEFAULT,
            env: dict[str, str] | None = None) -> str:
        """Exactly one line; anything else is an answer of the wrong shape."""
        try:
            argv, result = self._answered(args, env)
            if result.returncode != 0:
                raise CommandFailed.of(argv, result)
            lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
            if len(lines) != 1:
                raise CommandFailed.of(argv, result, f"expected one line, got {len(lines)}")
        except CommandFailed as failure:
            return self._take(default, failure)
        return lines[0]

    def key_values(self, *args: Any, sep: str = "=", default: Any = NO_DEFAULT,
                   env: dict[str, str] | None = None) -> dict[str, str]:
        """`key<sep>value` lines as a dict; the first occurrence of a key wins."""
        try:
            lines = self.lines(*args, env=env)
        except CommandFailed as failure:
            return self._take(default, failure)
        found: dict[str, str] = {}
        for line in lines:
            key, found_sep, value = line.partition(sep)
            if found_sep and key.strip() not in found:
                found[key.strip()] = value.strip()
        return found

    def succeeded(self, *args: Any, env: dict[str, str] | None = None) -> bool:
        """True on exit 0; every way of not working is logged at warning."""
        argv = self.argv(*args)
        result = run(argv, timeout=self.timeout, env=env)
        if not result.ok:
            _log.warning("%s", CommandFailed.of(argv, result, timeout=self.timeout))
        return result.ok


def tool(binary: str, *, timeout: Any) -> Tool:
    """Bind a binary and a deadline, checking both now."""
    if not isinstance(binary, str) or not binary:
        raise CommandFailed([str(binary)], "no command given", answered=False)
    if os.path.isabs(binary):
        resolved = binary
    elif os.sep in binary:
        raise CommandFailed([binary], "a relative path is not a command", answered=False)
    else:
        resolved = which(binary)
        if resolved is None:
            raise CommandFailed([binary], "not installed", answered=False)
    try:
        seconds = float(timeout)
    except (TypeError, ValueError):
        raise CommandFailed([binary], f"timeout {timeout!r} is not a number",
                            answered=False) from None
    if isinstance(timeout, bool) or not math.isfinite(seconds) or seconds <= 0:
        raise CommandFailed([binary], f"timeout {timeout!r} is not a positive finite number",
                            answered=False)
    return Tool(resolved, seconds)
