"""`fundament part build --site SITE/PART`: the traps of the build, on a copy of the invented site
example-home whose part example-away serves a share from its twin. The runs are replaced, as
the converge tests replace ansible-playbook: a converge and a play are the operator's, and
nothing here reaches a host or a store."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from secret_fakes import home_at

from fundament_cli import part as part_module

HOME = Path(__file__).resolve().parents[1] / "model" / "fixtures" / "sites" / "example-home"
PART = "example-away"
KEY = "example-home.example.org+example-away"


def tree(site: Path) -> dict[str, bytes]:
    return {str(path.relative_to(site)): path.read_bytes()
            for path in sorted(site.rglob("*")) if path.is_file()}


@pytest.fixture
def away(tmp_path: Path, monkeypatch):
    """A home of the test's own; a copy of the site in which the keeper serves the share
    `files` and the part takes it, every host key's half of the part in place; what the build
    starts, in place of the runs."""
    top = tmp_path.resolve()
    home_at(monkeypatch, top)
    site = Path(shutil.copytree(HOME, top / "checkout" / HOME.name))
    (site / "storage.yml").write_text(
        "shares:\n  files:\n    service: files\n    export: /srv/files\n"
        "    clients: {segment: office}\n    sec: sys\n")
    with (site / "services.yml").open("a") as services:
        services.write("files:\n  type: nfs\n  provided_by: {host: vault}\n"
                       "  segments: [office]\n")
    with (site / "parts" / f"{PART}.yml").open("a") as part:
        part.write("shares: [files]\n")
    line = (HOME / "public" / "site" / "ca" / "ssh.pub").read_text().split(" ", 2)[2]
    for host in ("case", "kiosk", "vault"):
        half = site / "public" / "parts" / PART / "host" / host / "ssh-host-key.pub"
        half.parent.mkdir(parents=True)
        half.write_text(line)
    ran: list[tuple[str, ...]] = []
    monkeypatch.setattr(part_module, "run",
                        lambda command, args: ran.append((command, *args)) or 0)
    state = top / ".local" / "state" / "fundament" / KEY
    return {"site": site, "where": str(site / PART), "ran": ran, "state": state}


def test_a_part_build_stops_where_a_human_must_act_and_names_what_follows(away, capsys):
    """Nothing in the product brings a share's content from the site: after the node's
    converge the build stops there, says what a hand does and how to go on, and starts none
    of what follows. Every run it starts is a run of the part: the part's path is its site."""
    where = away["where"]
    assert part_module.main(["build", "--site", where]) == 3
    err = capsys.readouterr().err
    assert away["ran"] == [("converge", "--site", where, "--limit", "case", "--no-hubs")]
    assert "step 2 of 3: stopped, a human's act" in err
    assert ("share files: no play of the product brings its content from site example-home. "
            "By hand: what vault serves under /srv/files") in err
    assert f"then run it again: fundament part build --site {where}" in err


def test_a_second_build_redoes_nothing(away, capsys):
    """In the sense the build is ported with: a converge and a play are idempotent, so they
    are started again, unchanged, and their hosts say what is done; of a run the build keeps
    nothing. What only a hand could redo is asked for once: the act it showed is kept in the
    part's run state, by the part's key and never in the site's directory, and a second build
    goes on from it to the end. A record that cannot be read says so, and the act is not
    done."""
    where, ran, record = away["where"], away["ran"], away["state"] / "build.json"
    before = tree(away["site"])
    assert part_module.main(["build", "--site", where]) == 3
    capsys.readouterr()
    del ran[:]
    assert part_module.main(["build", "--site", where]) == 0
    err = capsys.readouterr().err
    assert ran == [("converge", "--site", where, "--limit", "case", "--no-hubs"),
                   ("converge", "--site", where, "--limit", "vault", "--no-hubs")]
    assert "a human's act" not in err and "build: built" in err
    assert f"taken as done by hand: share/files ({record})" in err
    assert f"left to a hand: kiosk, the part's own: once it is installed, `fundament " \
           f"converge --site {where} --limit kiosk`" in err
    assert json.loads(record.read_text()) == ["share/files"]
    assert tree(away["site"]) == before
    record.write_text("{")
    assert part_module.main(["build", "--site", where]) == 3
    err = capsys.readouterr().err
    assert "the build's record cannot be read" in err and "stopped, a human's act" in err
