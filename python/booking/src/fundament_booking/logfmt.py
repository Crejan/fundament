"""How this service writes a log line, and how much of a remote one it keeps.

Its own module because every layer logs: the service, the licensing tunnel, the
clone pool. Importing it from service.py would have made each of them depend on
the thing they were split out of.
"""

from __future__ import annotations

import logging
import subprocess
import sys

# What of a failed remote command reaches the job message and the journal.
MAX_REMOTE_OUTPUT = 400

_PRIORITY = {logging.CRITICAL: 2, logging.ERROR: 3, logging.WARNING: 4,
             logging.INFO: 6, logging.DEBUG: 7}


class _JournalFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return f"<{_PRIORITY.get(record.levelno, 6)}>{super().format(record)}"


def setup_logging() -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(_JournalFormatter("%(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)


def fields(**kw) -> str:
    # One event per line: journald splits on newlines, and the SDK's exception
    # text carries them.
    return " ".join(f"{k}={str(v).replace(chr(10), ' ')}"
                    for k, v in kw.items() if v not in (None, ""))


def tail(done: subprocess.CompletedProcess) -> str:
    """The end of what a remote command said - stderr if it said anything
    there, else stdout. Bounded: a failing script can print a lot, and all of
    it would otherwise land in a job message a user reads."""
    text = (done.stderr or "").strip() or (done.stdout or "").strip()
    text = " ".join(text.split())
    return text[-MAX_REMOTE_OUTPUT:] or "no output"
