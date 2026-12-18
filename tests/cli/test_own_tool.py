"""a_command_that_opens_the_store_refuses_a_tool_another_account_can_replace: the layout of a
controller's shell that kept the caller's PATH, the tool under another account's home, is
refused by every command that opens the store, converges or plays, before the store is read;
this account's own tool and a root-owned one pass."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

import fundament_cli
from fundament_cli import programs

EXAMPLE = Path(__file__).resolve().parents[1] / "model" / "fixtures" / "sites" / "example"
GATED = ("adopt", "boot", "ca", "converge", "controller", "cp", "part", "person", "play",
         "secret", "ssh")
READING = ("check", "clients", "discover", "doc", "flows", "names", "overview", "query",
           "ssh-config")


def tool_in(home: Path) -> tuple[str, str, str]:
    """uv's layout: the tool's environment under the home's share, a link in its bin."""
    env = home / ".local" / "share" / "uv" / "tools" / "fundament-cli"
    (env / "bin").mkdir(parents=True)
    (env / "bin" / "fundament").write_text("#!/bin/sh\n")
    (env / "bin" / "python").write_text("")
    (env / "lib").mkdir()
    link = home / ".local" / "bin" / "fundament"
    link.parent.mkdir(parents=True)
    link.symlink_to(env / "bin" / "fundament")
    return str(link), str(env / "bin" / "python"), str(env / "lib")


@pytest.fixture
def commands(monkeypatch):
    ran = []

    class Command:
        def __init__(self, name):
            self.name = name

        def load(self):
            return lambda argv: ran.append(self.name) or 0

    monkeypatch.setattr(fundament_cli, "_commands",
                        lambda: {n: Command(n) for n in (*GATED, *READING)})
    return ran


def as_another_account(monkeypatch, tool):
    """The tool lies in the home of the account that runs the test, and the running account is
    another one: a test cannot give a file away."""
    monkeypatch.setattr(programs, "running", lambda: tool)
    monkeypatch.setattr(os, "geteuid", lambda: os.getuid() + 1)


def test_a_tool_under_another_accounts_home_is_refused_before_the_store_opens(
        tmp_path, monkeypatch, capsys):
    from fundament_secrets import store

    def opened(*args, **kwargs):
        raise AssertionError("the store was opened")

    monkeypatch.setattr(store, "open_store", opened)
    monkeypatch.setattr("fundament_secrets.open_store", opened, raising=False)
    tool = tool_in(tmp_path / "home" / "other")
    as_another_account(monkeypatch, tool)
    assert fundament_cli.main(["secret", "--site", str(EXAMPLE), "list"]) == 2
    err = capsys.readouterr().err
    assert f"the command {tool[0]} is not " in err and "the account " in err
    assert "command -v fundament" in err


def test_every_command_that_opens_the_store_converges_or_plays_refuses_and_none_else(
        tmp_path, monkeypatch, commands, capsys):
    as_another_account(monkeypatch, tool_in(tmp_path / "home" / "other"))
    for name in GATED:
        assert fundament_cli.main([name, "--site", str(EXAMPLE), "whatever"]) == 2, name
    for name in READING:
        assert fundament_cli.main([name, "--site", str(EXAMPLE)]) == 0, name
    # What they leave open: help, and the verbs that read the model alone.
    for argv in (["play", "--help"], ["ca", "--site", str(EXAMPLE), "client-config"],
                 ["controller", "check", "--site", str(EXAMPLE)]):
        assert fundament_cli.main(argv) == 0, argv
    for argv in (["ca", "list"], ["controller", "rename-site"],
                 ["controller", "import-known-hosts"]):
        assert fundament_cli.main(argv) == 2, argv
    assert set(commands) == {*READING, "play", "ca", "controller"}
    capsys.readouterr()


def test_this_accounts_own_tool_and_a_root_owned_one_pass(tmp_path, monkeypatch, commands):
    monkeypatch.setattr(programs, "running", lambda: tool_in(tmp_path / "home" / "me"))
    assert fundament_cli.main(["converge", "--site", str(EXAMPLE)]) == 0
    monkeypatch.setattr(programs, "running", lambda: ("/usr/bin/env", "/usr/bin/env", "/usr/lib"))
    monkeypatch.setattr(os, "geteuid", lambda: os.getuid() + 1)
    assert fundament_cli.main(["converge", "--site", str(EXAMPLE)]) == 0
    assert commands == ["converge", "converge"]
