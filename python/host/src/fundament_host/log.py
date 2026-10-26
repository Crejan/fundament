"""Logging for a program whose stderr is the journal.

Each line carries systemd's priority marker when the stream is not a terminal, so a
traceback files at its priority and `journalctl -p warning` sees it; the handler writes
per record, so a unit killed at its start timeout loses nothing to block buffering.
"""

from __future__ import annotations

import logging
import sys
from typing import IO

_PRIORITY = {
    logging.CRITICAL: 2,
    logging.ERROR: 3,
    logging.WARNING: 4,
    logging.INFO: 6,
    logging.DEBUG: 7,
}


def _priority(level: int) -> int:
    for threshold, priority in sorted(_PRIORITY.items(), reverse=True):
        if level >= threshold:
            return priority
    return 7


class _JournalHandler(logging.Handler):
    def __init__(self, stream: IO[str] | None):
        super().__init__()
        self._stream = stream
        self.setFormatter(logging.Formatter("%(message)s"))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            stream = self._stream if self._stream is not None else sys.stderr
            text = self.format(record)
            marker = "" if stream.isatty() else f"<{_priority(record.levelno)}>"
            stream.write("".join(f"{marker}{line}\n" for line in text.split("\n")))
            stream.flush()
        except Exception:
            self.handleError(record)


def journal(ident: str, *, level: int = logging.INFO, stream: IO[str] | None = None,
            ) -> logging.Logger:
    """Install the journal handler on the root logger once; return the logger `ident`.

    Without an explicit stream it follows `sys.stderr` as it is at each write. The journal
    tag is the unit's `SyslogIdentifier=`, not `ident`.
    """
    root = logging.getLogger()
    if not any(isinstance(handler, _JournalHandler) for handler in root.handlers):
        root.addHandler(_JournalHandler(stream))
    root.setLevel(level)
    return logging.getLogger(ident)
