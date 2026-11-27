"""The `fundament` dispatcher: commands from entry points, usage and exit codes."""

import subprocess
import sys
from pathlib import Path

import fundament_cli

BIN = Path(sys.executable).parent / "fundament"


def test_lists_installed_commands(capsys):
    assert fundament_cli.main(["--help"]) == 0
    out = capsys.readouterr().out
    assert all(c in out for c in ("check", "secret", "converge", "play")), out


def test_no_command_and_unknown_command_are_usage(capsys):
    assert fundament_cli.main([]) == 2
    assert fundament_cli.main(["nope"]) == 2
    assert "unknown command" in capsys.readouterr().err


def test_dispatches_to_the_secret_command():
    r = subprocess.run([str(BIN), "secret", "--help"], capture_output=True, text=True)
    assert r.returncode == 0 and "fundament secret" in r.stdout


def test_version_from_metadata(capsys):
    """A source tree records no build commit, and says so."""
    from importlib.metadata import version

    assert fundament_cli.main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == \
        f"fundament {version('fundament-cli')} (a source tree, no build commit)"
