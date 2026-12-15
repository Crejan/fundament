"""The `fundament` dispatcher: commands from entry points, usage and exit codes."""

import subprocess
import sys
from pathlib import Path

import fundament_cli
from fundament_secrets.provider import AGENT_SESSION

BIN = Path(sys.executable).parent / "fundament"
EXAMPLE = Path(__file__).resolve().parents[1] / "model" / "fixtures" / "sites" / "example"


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
        f"fundament {version('fundament-cli')} (not a release: a source tree, no build commit)"


def test_a_site_given_the_old_way_is_refused(tmp_path, monkeypatch, capsys):
    """Every form that named a site without `--site` is refused by the parser, from inside a
    site too, so the old word never lands on another site; no variable names one."""
    site = str(EXAMPLE)
    old = [
        ("check", site), ("clients", site), ("doc", site), ("ssh-config", site),
        ("converge", site), ("play", site, "network.mesh_inventory"),
        ("secret", site, "list"), ("controller", site, "check"),
        ("part", f"{site}/venue", "build"), ("ssh", site, "web"),
        ("cp", site, "file", "web:/tmp/file"),
        ("person", "invite", site, "carol"), ("person", "enrol", site, "carol.enrolment"),
        ("person", "status", site, "carol"), ("person", "offboard", site, "carol"),
        ("ca", "client-config", site), ("ca", "revoke", site, "carol"),
    ]
    monkeypatch.delenv(AGENT_SESSION, raising=False)  # ssh and cp refuse an agent first
    (tmp_path / "site.yml").write_text("")
    monkeypatch.chdir(tmp_path)
    for argv in old:
        assert fundament_cli.main(list(argv)) == 2, argv
        err = capsys.readouterr().err
        assert "unrecognized arguments" in err or "invalid choice" in err, (argv, err)
    (tmp_path / "site.yml").unlink()
    monkeypatch.setenv("FUNDAMENT_SITE_DIR", site)
    assert fundament_cli.main(["secret", "list"]) == 2
    assert "no site.yml" in capsys.readouterr().err
