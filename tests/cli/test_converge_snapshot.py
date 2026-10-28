"""Decision 46, ruling 4: what the run reads is the checked commit. The guiding review's G3
to G7 as tests on real git repositories, no fake child, nothing under test patched.

G3 links, G4 ignored files a reader reads, G5 replace refs and grafts, G6 converting
attributes: refused by the boundary. G7: the commit is pinned across the check, the
snapshot is written from raw verified blobs, and every reader reads the snapshot.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import zlib
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from fundament_cli.converge import boundary, snapshot
from fundament_cli.converge.errors import Refused
from fundament_cli.converge.settings import remove_run_dir
from fundament_cli.converge.targets import Targets, write_run_files
from fundament_model import ModelError, load_site
from fundament_secrets.gitcrypt import git_env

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


def test_a_committed_link_inside_the_checkout_is_refused(repo):
    top, site = repo
    os.symlink("jump.yml", site / "hosts" / "x.yml")
    commit(top)
    refused(site, "hosts/x.yml is a link")


def test_a_committed_directory_link_is_refused(repo, tmp_path):
    top, site = repo
    elsewhere = tmp_path / "hw"
    (site / "catalogue" / "hardware").rename(elsewhere)
    os.symlink(elsewhere, site / "catalogue" / "hardware")
    commit(top)
    refused(site, "catalogue/hardware is a link")


# -- G4: ignored files a reader reads -----------------------------------------------------


def test_an_ignored_file_the_loader_reads_is_refused(repo):
    top, site = repo
    (site / ".gitignore").write_text("hosts/extra.yml\nnotes.txt\n")
    commit(top)
    (site / "hosts" / "extra.yml").write_text("kind: machine\n")
    refused(site, "hosts/extra.yml, a file the site's readers read")


def test_an_ignored_file_in_an_ignored_directory_is_refused(repo):
    top, site = repo
    (site / ".gitignore").write_text("public/\n")
    commit(top)
    (site / "public" / "host" / "x").mkdir(parents=True)
    (site / "public" / "host" / "x" / "ssh-host-key.pub").write_text("ssh-ed25519 AAAA\n")
    refused(site, "public/host/x/ssh-host-key.pub, a file the site's readers read")


def test_an_ignored_file_no_reader_reads_passes(repo):
    top, site = repo
    (site / ".gitignore").write_text("*.swp\nscratch/\n")
    commit(top)
    (site / "site.yml.swp").write_text("x")
    (site / "scratch").mkdir()
    (site / "scratch" / "a.yml").write_text("x: 1\n")
    assert boundary.checkout_refusal(site, "site") is None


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


def test_a_replace_ref_that_makes_a_staged_edit_compare_clean_is_refused(repo):
    top, site = repo
    first = git(top, "rev-parse", "HEAD")
    (site / "site.yml").write_text((site / "site.yml").read_text() + "# edited\n")
    second = commit(top, "edit")
    git(top, "reset", "-q", "--soft", first)  # HEAD on the reviewed commit, edit staged
    git(top, "replace", first, second)
    plain = git(top, "status", "--porcelain")
    assert plain == ""  # what git shows without the switch: the evasion
    hermetic = git(top, "status", "--porcelain", env={**git_env(os.environ), **{
        k: v for k, v in ENV.items() if k.startswith("GIT_CONFIG")}})
    assert "site.yml" in hermetic  # GIT_NO_REPLACE_OBJECTS is in effect
    refused(site, "a replace ref or graft makes git show other objects")


def test_a_replace_ref_alone_is_refused(repo):
    top, site = repo
    first = git(top, "rev-parse", "HEAD")
    (site / "notes.md").write_text("x\n")
    second = commit(top)
    git(top, "replace", first, second)
    refused(site, "refs/replace/")


def test_grafts_are_refused(repo):
    top, site = repo
    (top / ".git" / "info").mkdir(exist_ok=True)
    (top / ".git" / "info" / "grafts").write_text(git(top, "rev-parse", "HEAD") + "\n")
    refused(site, "info/grafts: a replace ref or graft")


# -- G6: attributes -----------------------------------------------------------------------


@pytest.mark.parametrize("line, attribute", [
    ("site.yml ident", "site.yml has the attribute ident=set"),
    ("site.yml eol=crlf", "site.yml has the attribute eol=crlf"),
    ("site.yml text", "site.yml has the attribute text=set"),
    ("*.yml text=auto", "has the attribute text=auto"),
    ("site.yml crlf", "site.yml has the attribute crlf=set"),
])
def test_a_converting_attribute_on_a_site_file_is_refused(repo, line, attribute):
    top, site = repo
    (site / ".gitattributes").write_text(line + "\n")
    commit(top)
    assert git(top, "status", "--porcelain") == ""
    refused(site, f"{attribute} (.gitattributes)")


def test_working_tree_encoding_is_refused(repo):
    top, site = repo
    (site / ".gitattributes").write_text("enc.txt working-tree-encoding=UTF-16\n")
    (site / "enc.txt").write_bytes("plain\n".encode("utf-16"))
    commit(top)
    assert git(top, "status", "--porcelain") == ""
    refused(site, "enc.txt has the attribute working-tree-encoding=UTF-16")


@pytest.mark.parametrize("line", ["site.yml -text", "*.pub binary", "site.yml -ident"])
def test_attributes_that_convert_nothing_pass(repo, line):
    top, site = repo
    (site / ".gitattributes").write_text(line + "\n")
    commit(top)
    assert boundary.checkout_refusal(site, "site") is None


# -- G7: the pinned commit and the snapshot -----------------------------------------------


def test_head_moving_during_the_check_is_refused(repo):
    top, site = repo

    def move():
        (site / "notes.md").write_text("committed while the run checks\n")
        commit(top, "meanwhile")

    with pytest.raises(Refused, match="HEAD moved from .* during the check"):
        boundary.checked_commit(site, during=move)


def test_the_pin_comparison():
    a, b = "a" * 40, "b" * 40
    assert boundary.pinned(a, a, "refs/heads/main") is None
    assert "moved" in boundary.pinned(a, b, "refs/heads/main")
    assert "left branch main" in boundary.pinned(a, a, "refs/heads/other")
    assert "unreadable" in boundary.pinned(None, None, None)
    assert "unreadable" in boundary.pinned("HEAD", "HEAD", "refs/heads/main")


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


def test_the_snapshot_ignores_conversions(repo, tmp_path):
    """Raw blobs: an ident attribute that would expand `$Id$` on checkout does nothing to
    the snapshot (git archive would expand it)."""
    top, site = repo
    (site / "ids.txt").write_text("$Id$\n")
    (site / ".gitattributes").write_text("ids.txt ident\n")
    head = commit(top)
    dest = snapshot.export(str(top), boundary.prefix(site), head, tmp_path / "s" / "example")
    assert (dest / "ids.txt").read_text() == "$Id$\n"


def test_a_corrupt_object_is_refused(repo, tmp_path):
    top, site = repo
    head = git(top, "rev-parse", "HEAD")
    oid = git(top, "rev-parse", f"HEAD:{boundary.prefix(site)}site.yml")
    loose = top / ".git" / "objects" / oid[:2] / oid[2:]
    other = b"name: example\n# not the committed bytes\n"
    loose.chmod(0o644)
    loose.write_bytes(zlib.compress(b"blob %d\0" % len(other) + other))
    assert hashlib.sha1(b"blob %d\0" % len(other) + other).hexdigest() != oid
    with pytest.raises(Refused, match=f"the object {oid} does not hash to its id"):
        snapshot.export(str(top), boundary.prefix(site), head, tmp_path / "s" / "example")


def case_insensitive(path: Path) -> bool:
    probe = path / "CaseProbe"
    probe.write_text("x")
    try:
        return (path / "caseprobe").exists()
    finally:
        probe.unlink()


def test_two_paths_colliding_on_the_filesystem_are_refused(repo, tmp_path):
    top, site = repo
    if not case_insensitive(tmp_path):
        pytest.skip("the filesystem is case-sensitive; no two paths of a commit collide")
    blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=top, input="kind: x\n",
                          capture_output=True, text=True, check=True,
                          env={**os.environ, **ENV}).stdout.strip()
    rel = f"{boundary.prefix(site)}hosts/JUMP.yml"
    git(top, "update-index", "--add", "--cacheinfo", f"100644,{blob},{rel}")
    git(top, "commit", "-qm", "collide")
    head = git(top, "rev-parse", "HEAD")
    with pytest.raises(Refused, match="collides with another path of the commit"):
        snapshot.export(str(top), boundary.prefix(site), head, tmp_path / "s" / "example")


def test_a_link_in_the_commit_is_refused_by_the_export_too(repo, tmp_path):
    top, site = repo
    os.symlink("jump.yml", site / "hosts" / "x.yml")
    head = commit(top)
    with pytest.raises(Refused, match="hosts/x.yml is a link"):
        snapshot.export(str(top), boundary.prefix(site), head, tmp_path / "s" / "example")
    assert not (tmp_path / "s" / "example").exists()


def test_remove_run_dir_removes_a_read_only_snapshot(repo, tmp_path, monkeypatch):
    from secret_fakes import home_at

    top, site = repo
    home_at(monkeypatch, tmp_path.resolve() / "home")
    run = tmp_path.resolve() / "state" / "run" / "r1"
    export(top, site, run / "site" / "example")
    remove_run_dir(run)
    assert not run.exists()


# -- the gate writes the halves into the checkout -----------------------------------------


@pytest.fixture
def gate(tmp_path, monkeypatch):
    from collection_loader import init_collections
    from secret_fakes import build_store

    init_collections()
    from ansible.plugins.loader import action_loader
    from ansible_collections.fundament.core.plugins.plugin_utils import secret_store

    from fundament_secrets import Store

    snap = tmp_path.resolve() / "run" / "site" / "example"
    snap.parent.mkdir(parents=True)
    built = build_store(snap)
    snap.chmod(0o500)
    monkeypatch.setattr(secret_store, "open_store", lambda directory, public_root=None: Store(
        built.view, built.providers, None if public_root is None else Path(public_root)))

    def run(args):
        task = MagicMock()
        task.args, task.action, task.check_mode = args, "fundament.core.secret_gate", False
        task.async_val, task.diff, task.no_log = 0, False, False
        plugin = action_loader.get("fundament.core.secret_gate", task, MagicMock(),
                                   MagicMock(), MagicMock(), MagicMock(), MagicMock())
        return plugin.run(task_vars={"fundament_site_dir": str(snap)})

    yield snap, run
    snap.chmod(0o700)


def test_the_gate_writes_a_minted_half_into_the_checkout(gate, tmp_path):
    snap, run = gate
    checkout = tmp_path.resolve() / "checkout"
    checkout.mkdir()
    result = run({"slots": ["host/h1/ssh-host-key"], "public_dir": str(checkout / "public")})
    assert not result.get("failed"), result
    assert (checkout / "public" / "host" / "h1" / "ssh-host-key.pub").is_file()
    assert not (snap / "public").exists()


def test_a_gate_public_dir_behind_a_link_is_refused(gate, tmp_path):
    _snap, run = gate
    real = tmp_path.resolve() / "real"
    real.mkdir()
    os.symlink(real, tmp_path.resolve() / "linked")
    result = run({"slots": ["host/h1/ssh-host-key"],
                  "public_dir": str(tmp_path.resolve() / "linked" / "public")})
    assert result["failed"] and "must be absolute and its own real path" in result["msg"]
    assert not list(real.iterdir())
