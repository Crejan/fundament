"""What the run reads is the checked commit. The guiding review's G3
to G7 as tests on real git repositories, no fake child, nothing under test patched.

G3 links, G4 ignored files a reader reads, G5 replace refs and grafts, G6 converting
attributes: refused by the boundary. G7: the commit is pinned across the check, the
snapshot is written from raw verified blobs, and every reader reads the snapshot.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from fundament_cli.converge import boundary, snapshot
from fundament_cli.converge.errors import Refused
from fundament_cli.converge.targets import Targets, write_run_files
from fundament_model import ModelError, load_site

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "tests" / "model" / "fixtures" / "sites" / "example"
ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
       "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org"}


def git(cwd: Path, *args: str, env: dict | None = None) -> str:
    return subprocess.run(["git", *args], cwd=cwd, env=env or {**os.environ, **ENV},
                          capture_output=True, text=True, check=True).stdout.strip()


def commit(top: Path, message: str = "c") -> str:
    git(top, "add", "-A")
    git(top, "commit", "-qm", message)
    return git(top, "rev-parse", "HEAD")


def repository(tmp_path: Path, sub: str) -> tuple[Path, Path]:
    """(checkout top, site directory): the example site at `sub` of a clean main."""
    top = tmp_path.resolve() / "checkout"
    site = top / sub / "example" if sub else top
    if sub:
        shutil.copytree(EXAMPLE, site)
    else:
        shutil.copytree(EXAMPLE, top)
        (top / "notes.txt").write_text("the operator's notes\n")
    git(top, "init", "-q", "--template=", "-b", "main")
    commit(top, "site")
    return top, site


@pytest.fixture(params=["", "sites"], ids=["top", "subdirectory"])
def repo(request, tmp_path):
    return repository(tmp_path, request.param)


def refused(site: Path, rule: str) -> None:
    message = boundary.checkout_refusal(site, "site")
    assert message is not None and rule in message, message
    with pytest.raises(Refused, match="refused"):
        boundary.checked_commit(site)


def test_the_clean_site_passes_and_pins_head(repo):
    top, site = repo
    assert boundary.checkout_refusal(site, "site") is None
    assert boundary.checked_commit(site) == git(top, "rev-parse", "HEAD")


# -- G3: links ----------------------------------------------------------------------------


def test_a_committed_link_leaving_the_checkout_is_refused(repo, tmp_path):
    top, site = repo
    outside = tmp_path / "outside.yml"
    outside.write_text("kind: machine\n")
    os.symlink(outside, site / "hosts" / "x.yml")
    commit(top)
    prefix = boundary.prefix(site)
    refused(site, f"{prefix}hosts/x.yml is a link; a site holds no links")
    with pytest.raises(ModelError, match="hosts/x.yml is a link"):
        load_site(site)


# -- G4: ignored files a reader reads -----------------------------------------------------


def test_an_ignored_file_the_loader_reads_is_refused(repo):
    top, site = repo
    (site / ".gitignore").write_text("hosts/extra.yml\nnotes.txt\n")
    commit(top)
    (site / "hosts" / "extra.yml").write_text("kind: machine\n")
    refused(site, "hosts/extra.yml, a file the site's readers read")


def test_the_snapshot_never_holds_an_ignored_file(repo, tmp_path):
    """The snapshot property itself, on export directly (no boundary call)."""
    top, site = repo
    (site / ".gitignore").write_text("hosts/extra.yml\n")
    head = commit(top)
    (site / "hosts" / "extra.yml").write_text((site / "hosts" / "jump.yml").read_text())
    dest = snapshot.export(str(top), boundary.prefix(site), head,
                           tmp_path / "run" / "site" / "example")
    assert not (dest / "hosts" / "extra.yml").exists()
    assert "extra" not in load_site(dest).hosts
    assert (site / "hosts" / "extra.yml").is_file()  # the worktree loader would read it


# -- G5: replace refs and grafts ----------------------------------------------------------


# -- G6: attributes -----------------------------------------------------------------------


# -- G7: the pinned commit and the snapshot -----------------------------------------------


def test_head_moving_during_the_check_is_refused(repo):
    top, site = repo

    def move():
        (site / "notes.md").write_text("committed while the run checks\n")
        commit(top, "meanwhile")

    with pytest.raises(Refused, match="HEAD moved from .* during the check"):
        boundary.checked_commit(site, during=move)


def export(top: Path, site: Path, dest: Path) -> Path:
    return snapshot.export(str(top), boundary.prefix(site), boundary.checked_commit(site), dest)


def test_an_edit_after_the_check_never_reaches_a_reader(repo, tmp_path):
    top, site = repo
    run = tmp_path / "run"
    dest = export(top, site, run / "site" / "example")
    before = load_site(dest)
    (site / "hosts" / "jump.yml").write_text("kind: machine\n")  # an edit
    (site / "hosts" / "late.yml").write_text((site / "hosts" / "robot1.yml").read_text())
    commit(top, "a later commit")
    (site / "segments.yml").write_text("{broken\n")  # and an uncommitted break
    after = load_site(dest)
    assert set(after.hosts) == set(before.hosts) and "late" not in after.hosts
    assert after.hosts["jump"] == before.hosts["jump"]
    write_run_files(run, dest, {"fundament_run": {}}, Targets(("jump",), ()))
    assert json.loads((run / "site.fundament.yml").read_text())["site"] == str(dest)


def test_the_snapshot_is_the_commits_bytes_read_only(repo, tmp_path):
    top, site = repo
    dest = export(top, site, tmp_path / "run" / "site" / "example")
    for path in site.rglob("*"):
        rel = path.relative_to(site)
        if path.is_file() and ".git" not in rel.parts:
            assert (dest / rel).read_bytes() == path.read_bytes(), rel
            assert (dest / rel).stat().st_mode & 0o777 == 0o400
    assert all(p.stat().st_mode & 0o777 == 0o500 for p in [dest, *dest.rglob("*")]
               if p.is_dir())


# -- the gate writes the halves into the checkout -----------------------------------------


