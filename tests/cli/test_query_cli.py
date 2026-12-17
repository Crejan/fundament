"""`fundament query`: the names a hand script reads from the model instead of writing out."""

from __future__ import annotations

from pathlib import Path

from fundament_cli import query

EXAMPLE = Path(__file__).resolve().parents[1] / "model" / "fixtures" / "sites" / "example"


def ask(capsys, *argv: str) -> tuple[int, list[str]]:
    status = query.main([*argv, "--site", str(EXAMPLE)])
    return status, capsys.readouterr().out.splitlines()


def test_a_script_reads_the_domain_the_realm_and_a_hosts_name_from_the_model(capsys):
    assert ask(capsys, "domain") == (0, ["example.org"])
    assert ask(capsys, "realm") == (0, ["EXAMPLE.ORG"])
    status, lines = ask(capsys, "host", "jump")
    assert status == 0 and lines[0].endswith(".example.org") and len(lines) > 1


def test_an_unknown_host_is_refused(capsys):
    assert query.main(["host", "nobody", "--site", str(EXAMPLE)]) == 2
    assert "no host nobody" in capsys.readouterr().err
