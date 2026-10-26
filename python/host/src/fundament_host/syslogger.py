"""Logging for a program a caller enters, whose stderr is not the journal's.

pam_exec points stderr at /dev/null and a forced command's stderr is the remote client's;
their lines go to syslog, under LOG_AUTH beside sshd's and PAM's. The handler swallows its
own errors: a login hook must not die of its logging.
"""

from __future__ import annotations

import logging
import syslog

_PRIORITY = {
    logging.CRITICAL: syslog.LOG_CRIT,
    logging.ERROR: syslog.LOG_ERR,
    logging.WARNING: syslog.LOG_WARNING,
    logging.INFO: syslog.LOG_INFO,
    logging.DEBUG: syslog.LOG_DEBUG,
}


def _priority(level: int) -> int:
    for threshold, priority in sorted(_PRIORITY.items(), reverse=True):
        if level >= threshold:
            return priority
    return syslog.LOG_DEBUG


class _SyslogHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.setFormatter(logging.Formatter("%(message)s"))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            priority = _priority(record.levelno)
            for line in self.format(record).split("\n"):
                syslog.syslog(priority, line)
        except Exception:
            pass


def syslog_journal(ident: str, *, facility: int = syslog.LOG_AUTH) -> logging.Logger:
    """Open syslog as `ident`, install the handler on the root logger once; return the logger."""
    syslog.openlog(ident, syslog.LOG_PID, facility)
    root = logging.getLogger()
    if not any(isinstance(handler, _SyslogHandler) for handler in root.handlers):
        root.addHandler(_SyslogHandler())
    if root.level == logging.NOTSET or root.level > logging.INFO:
        root.setLevel(logging.INFO)
    return logging.getLogger(ident)
