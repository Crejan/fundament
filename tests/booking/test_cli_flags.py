"""`-h` and `--version`.

The CLI is also what the Zulip bot runs, so a flag that works in a shell must
work as a chat message too; both go through the same click tree, which is why
one test per flag is enough.
"""

from __future__ import annotations

from typer.testing import CliRunner

from fundament_booking import __version__
from fundament_booking.cli import app


def test_short_help_at_every_level():
    runner = CliRunner()
    for argv in (["-h"], ["job", "-h"], ["job", "create", "-h"]):
        result = runner.invoke(app, argv)
        assert result.exit_code == 0, result.output
        assert "Usage" in result.output


def test_version_flag_prints_the_package_version():
    runner = CliRunner()
    for argv in (["--version"], ["-V"]):
        result = runner.invoke(app, argv)
        assert result.exit_code == 0, result.output
        assert result.output.strip() == f"fundament-booking {__version__}"


def test_storage_completion_offers_what_rm_accepts(monkeypatch):
    """Every volume in the account but the service's own, not only `<you>-`
    ones: `rm` takes any of them, so the completion must too."""
    from fundament_booking import cli
    seen = {}

    def fake_quiet_call(op, **payload):
        seen[op] = payload
        return {"volumes": [{"name": "maria-home", "id": "v1"},
                            {"name": "datasets-raw", "id": "v2"},
                            {"name": "_C_cuda13", "id": "v3"}]}

    monkeypatch.setattr(cli, "_quiet_call", fake_quiet_call)
    assert cli._complete_volumes("") == ["maria-home", "datasets-raw"]
    assert seen["volumes"] == {"all": True}

