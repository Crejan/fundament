"""The runner's failures, each with the store CLI's exit code (`fundament secret`)."""

from __future__ import annotations

OK, FAILED, USAGE, MISSING, UNAVAILABLE = 0, 1, 2, 3, 4


class ConvergeError(Exception):
    code = FAILED


class Refused(ConvergeError):
    """A call or a checkout the runner will not run: usage, a boundary, a setting."""

    code = USAGE


class RefusedSteps(Refused):
    """A refusal that tells the operator what to run: `lines`, a command's indented, for a
    printer that escapes a newline within one."""

    def __init__(self, lines) -> None:
        self.lines = tuple(lines)
        super().__init__("\n".join(self.lines))


class Missing(ConvergeError):
    """The automation key or a `stop` slot is absent."""

    code = MISSING


class HostKeyRefused(ConvergeError):
    """A host with a public half presents a key that is neither its half nor the line
    carried for it: refused before the play, with a host key's other failure's code."""

    code = MISSING


class Unavailable(ConvergeError):
    """The store or the site's run lock is locked, denied or unreachable."""

    code = UNAVAILABLE
