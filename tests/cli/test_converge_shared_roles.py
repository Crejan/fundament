"""The converge with a shared roles directory (fix-3) or an origin site: the boundary checks it
with the site, the snapshot carries it beside the site under a marked top, and the loader
resolves it there."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from fundament_cli.converge import boundary, cli, preflight, snapshot
from fundament_model import load_site, site_roles_root

SITES = Path(__file__).resolve().parents[1] / "model" / "fixtures" / "sites"
EXAMPLE = SITES / "example"


def _git(cwd: Path, *args: str) -> str:
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org"}
    return subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True,
                          check=True).stdout.strip()


def _checkout(tmp_path: Path) -> Path:
    """A clean checkout on main: the site `one` with `site_roles: ../collections`."""
    top = tmp_path.resolve() / "checkout"
    shutil.copytree(EXAMPLE, top / "one")
    site = top / "one" / "site.yml"
    site.write_text(site.read_text().replace("name: example\n", "name: one\n")
                    + "site_roles: ../collections\n")
    shutil.move(top / "one" / "collections", top / "collections")
    (top / ".gitignore").write_text("*.bak\n")
    _git(top, "init", "-q", "--template=", "-b", "main")
    _git(top, "add", ".")
    _git(top, "commit", "-qm", "init")
    return top


def test_the_boundary_and_the_snapshot_take_the_shared_directory(tmp_path):
    top = _checkout(tmp_path)
    site = top / "one"
    shared = cli.shared_dirs(site, str(top))
    assert shared == boundary.Shared(("collections/",))
    assert cli.shared_dirs(EXAMPLE, str(EXAMPLE.parent)) == boundary.Shared()  # its own
    commit = boundary.checked_commit(site, "site", shared=shared)
    run = tmp_path / "run"
    snap = snapshot.export_site(str(top), "one/", shared, commit, run / "site", "one")
    assert snap == run / "site" / "one"
    assert (run / "site" / ".git").is_dir()  # the top the loader bounds site_roles by
    assert site_roles_root(snap) == run / "site" / "collections"
    loaded = load_site(snap)
    assert loaded.catalogue.roles["example.site.realtime"].site
    assert preflight.snapshot_refusal(str(snap), str(run / "ansible.cfg")) is None
    # The site's own path in a deeper checkout is kept under the snapshot's top.
    deep = snapshot.export_site(str(top), "one/", None, commit, tmp_path / "deep" / "site", "x")
    assert deep == tmp_path / "deep" / "site" / "one"


def test_the_boundary_refuses_what_the_shared_directory_hides(tmp_path):
    top = _checkout(tmp_path)
    site, shared = top / "one", boundary.Shared(("collections/",))
    (top / "collections" / "stray.bak").write_text("")
    refusal = boundary.checkout_refusal(site, "site", shared)
    assert refusal and "git ignores collections/stray.bak" in refusal, refusal
    assert boundary.checkout_refusal(site, "site") is None  # the site alone sees nothing
    (top / "collections" / "stray.bak").unlink()
    os.symlink("..", top / "collections" / "ansible_collections" / "linked")
    _git(top, "add", ".")
    _git(top, "commit", "-qm", "a committed link")
    refusal = boundary.checkout_refusal(site, "site", shared)
    assert refusal and "collections/ansible_collections/linked is a link" in refusal, refusal
    assert boundary.checkout_refusal(site, "site") is None


def test_the_boundary_and_the_snapshot_take_the_origin(tmp_path):
    """The origin's directory is checked as a site directory is and carried beside the site;
    the site loads its visitors from the read-only snapshot, so nothing of its run writes to
    the origin."""
    top = tmp_path.resolve() / "checkout"
    for name in ("example-home", "example-away"):
        shutil.copytree(SITES / name, top / name)
    (top / ".gitignore").write_text(".cache/\nstray.*\n")
    _git(top, "init", "-q", "--template=", "-b", "main")
    _git(top, "add", ".")
    _git(top, "commit", "-qm", "init")
    site = top / "example-away"
    shared = cli.shared_dirs(site, str(top))
    assert shared == boundary.Shared((), "example-home/")
    (top / "example-home" / ".cache").mkdir()
    (top / "example-home" / ".cache" / "scratch").write_text("")  # read by nothing
    (top / "example-home" / "hosts" / "stray.bak").write_text("")
    commit = boundary.checked_commit(site, "site", shared=shared)
    snap = snapshot.export_site(str(top), "example-away/", shared, commit, tmp_path / "run" /
                                "site", "example-away")
    assert not os.access(snap.parent / "example-home" / "hosts", os.W_OK)
    assert load_site(snap).hosts["bench-1"].origin == "example-home"
    (top / "example-home" / "hosts" / "stray.yml").write_text("kind: device\n")
    refusal = boundary.checkout_refusal(site, "site", shared)
    assert refusal and "git ignores example-home/hosts/stray.yml" in refusal, refusal
