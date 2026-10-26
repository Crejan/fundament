"""`log` and `syslogger`: priority markers per line, one handler, errors swallowed."""

from __future__ import annotations

import io
import logging
import sys

import pytest

from fundament_host import log as journal_module
from fundament_host import syslogger
from fundament_host.log import journal
from fundament_host.syslogger import syslog_journal


class _Tty(io.StringIO):
    def isatty(self):
        return True


@pytest.fixture(autouse=True)
def clean_root():
    root = logging.getLogger()
    saved = list(root.handlers), root.level
    for handler in list(root.handlers):
        root.removeHandler(handler)
    yield
    for handler in list(root.handlers):
        root.removeHandler(handler)
    for handler in saved[0]:
        root.addHandler(handler)
    root.setLevel(saved[1])


def test_journal_marks_every_line_when_not_a_terminal():
    stream = io.StringIO()
    logger = journal("prog", stream=stream)
    assert logger.name == "prog"
    logger.warning("one\ntwo")
    try:
        raise ValueError("boom")
    except ValueError:
        logger.error("failed")
        logger.exception("with traceback")
    lines = stream.getvalue().splitlines()
    assert lines[0] == "<4>one" and lines[1] == "<4>two" and lines[2] == "<3>failed"
    assert all(line.startswith("<3>") for line in lines[3:])
    assert any("ValueError: boom" in line for line in lines)


def test_journal_no_marker_on_a_terminal_and_debug_level():
    stream = _Tty()
    journal("prog", level=logging.DEBUG, stream=stream).debug("plain")
    assert stream.getvalue() == "plain\n"


def test_journal_installs_once_and_follows_sys_stderr(monkeypatch):
    journal("a")
    journal("b")
    root = logging.getLogger()
    assert sum(isinstance(h, journal_module._JournalHandler) for h in root.handlers) == 1
    first, second = io.StringIO(), io.StringIO()
    monkeypatch.setattr(sys, "stderr", first)
    logging.getLogger("a").info("one")
    monkeypatch.setattr(sys, "stderr", second)
    logging.getLogger("a").info("two")
    assert first.getvalue() == "<6>one\n" and second.getvalue() == "<6>two\n"


def test_syslog_journal_adds_one_root_handler_and_swallows_errors(monkeypatch):
    sent = []
    monkeypatch.setattr(syslogger.syslog, "openlog", lambda *a, **k: None)
    monkeypatch.setattr(syslogger.syslog, "syslog", lambda prio, line: sent.append((prio, line)))
    logger = syslog_journal("hook")
    syslog_journal("hook")
    root = logging.getLogger()
    assert logger.name == "hook"
    assert sum(isinstance(h, syslogger._SyslogHandler) for h in root.handlers) == 1
    logger.warning("a\nb")
    assert sent == [(syslogger.syslog.LOG_WARNING, "a"), (syslogger.syslog.LOG_WARNING, "b")]

    def broken(prio, line):
        raise OSError("syslog down")

    monkeypatch.setattr(syslogger.syslog, "syslog", broken)
    logger.error("lost but harmless")
