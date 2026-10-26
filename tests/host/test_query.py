"""`query`: the bind checks, answer shapes, and a default that covers answered failures only."""

from __future__ import annotations

import logging

import pytest

from fundament_host.query import CommandFailed, Tool, tool


def test_tool_checks_binary_and_timeout_at_the_bind():
    assert isinstance(tool("sh", timeout=5), Tool)
    assert tool("/bin/sh", timeout="2.5").timeout == 2.5
    for binary, timeout in [("", 1), ("bin/sh", 1), ("surely-not-installed", 1),
                            ("sh", "soon"), ("sh", None), ("sh", 0), ("sh", True),
                            ("sh", "inf"), ("sh", "nan"), ("sh", float("inf")), ("sh", -1)]:
        with pytest.raises(CommandFailed):
            tool(binary, timeout=timeout)


def test_arguments_numbers_are_stringified_others_refused():
    sh = tool("sh", timeout=5)
    assert sh.argv("-c", 3, 1.5) == [sh.binary, "-c", "3", "1.5"]
    for bad in (None, True, False, [], {}):
        with pytest.raises(CommandFailed):
            sh.argv("-c", bad)


def test_lines_strips_and_drops_empties():
    assert tool("sh", timeout=5).lines("-c", "printf ' a \\n\\n b\\n'") == ["a", "b"]


def test_one_wants_exactly_one_line():
    sh = tool("sh", timeout=5)
    assert sh.one("-c", "echo one") == "one"
    with pytest.raises(CommandFailed):
        sh.one("-c", "printf 'a\\nb\\n'")
    with pytest.raises(CommandFailed):
        sh.one("-c", "true")
    assert sh.one("-c", "true", default="fallback") == "fallback"


def test_key_values_first_occurrence_wins():
    sh = tool("sh", timeout=5)
    out = sh.key_values("-c", "printf 'a=1\\nb: 2\\na=3\\nnoise\\n'")
    assert out == {"a": "1"}
    assert sh.key_values("-c", "printf 'a: 1\\na: 2\\n'", sep=":") == {"a": "1"}


def test_default_covers_an_answered_failure_and_is_copied(caplog):
    sh = tool("sh", timeout=5)
    fallback = ["kept"]
    with caplog.at_level(logging.WARNING):
        got = sh.lines("-c", "echo bad >&2; exit 2", default=fallback)
    assert got == fallback and got is not fallback
    assert "exited 2" in caplog.text and "bad" in caplog.text


def test_timeout_and_not_started_raise_whatever_the_default():
    slow = tool("sh", timeout=0.2)
    with pytest.raises(CommandFailed) as info:
        slow.lines("-c", "sleep 5", default=[])
    assert not info.value.answered and "timed out after 0.2 s" in str(info.value)
    bad = Tool("/nonexistent/binary", 1.0)
    with pytest.raises(CommandFailed) as info:
        bad.one(default="x")
    assert not info.value.answered and "could not be started" in str(info.value)


def test_command_failed_is_one_line_with_collapsed_stderr():
    sh = tool("sh", timeout=5)
    with pytest.raises(CommandFailed) as info:
        sh.lines("-c", "printf 'line one\\n   line two\\n' >&2; exit 1", "arg with space")
    text = str(info.value)
    assert text.startswith(f"{sh.binary} -c ")
    assert "'arg with space'" in text
    assert text.endswith("exited 1: line one line two")
    assert "\n" not in text
    with pytest.raises(CommandFailed) as info:
        sh.lines("-c", "head -c 1000 /dev/zero | tr '\\0' x >&2; exit 1")
    assert len(str(info.value).rsplit(": ", 1)[1]) == 300


def test_succeeded_logs_every_way_of_not_working(caplog):
    sh = tool("sh", timeout=0.2)
    with caplog.at_level(logging.WARNING):
        assert sh.succeeded("-c", "true")
        assert not sh.succeeded("-c", "exit 1")
        assert not sh.succeeded("-c", "sleep 5")
    assert "exited 1" in caplog.text and "timed out after 0.2 s" in caplog.text


def test_run_passes_env_and_input():
    sh = tool("sh", timeout=5)
    result = sh.run("-c", "cat; echo $MARK", env={"MARK": "m"}, input="in\n")
    assert result.stdout == "in\nm\n"
