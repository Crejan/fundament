"""Whose store a site's key opens: two sites of one name, another repository, a store still
under the bare site name. Real repositories and git-crypt stores under a temporary home."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from secret_fakes import sandboxed

from fundament_secrets import SiteView, StoreConfig, StoreDenied, cli, open_store, parse_ref
from fundament_secrets.owner import root_commit

pytestmark = pytest.mark.skipif(shutil.which("git-crypt") is None,
                                reason="git-crypt is not installed")
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org"}
REF = parse_ref("site/licence")


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **GIT_ENV},
                          capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    sandboxed(tmp_path, monkeypatch)
    return tmp_path


@pytest.fixture
def secrets(home) -> Path:
    return home / ".config" / "fundament" / "secrets"


def repository(home: Path, name: str) -> Path:
    """A repository of two commits, of its own root, with a site directory `main`."""
    site = home / name / "main"
    site.mkdir(parents=True)
    git(site.parent, "init", "-q", "--template=", "-b", "main")
    for text in ("one", "two"):
        (site / "site.yml").write_text(f"{name} {text}\n")
        git(site.parent, "add", "-A")
        git(site.parent, "commit", "-qm", f"{name} {text}")
    return site


def site_view(site: Path, base_domain: str = "example.org") -> SiteView:
    return SiteView("main", site, StoreConfig("git-crypt"), base_domain)


def opened(view: SiteView, **kwargs):
    return open_store(view.site_dir, view=view, env={}, **kwargs)


def made(home: Path, view: SiteView, remote: str, value: bytes):
    """The site's store as init-store makes it, holding `value`."""
    git(home, "init", "-q", "--bare", "--template=", f"{remote}.git")
    cli.cmd_init_store(opened(view), SimpleNamespace(remote=str(home / f"{remote}.git")))
    opened(view).providers["git-crypt"].put(REF, value)


def value(view: SiteView, **kwargs) -> bytes:
    return opened(view, **kwargs).providers["git-crypt"].get(REF)


def refused(view: SiteView, **kwargs) -> str:
    with pytest.raises(StoreDenied) as caught:
        opened(view, **kwargs)
    return str(caught.value)


def test_two_sites_of_one_name_get_two_stores(home, secrets):
    a = site_view(repository(home, "a"))
    b = site_view(repository(home, "b"), "example.net")
    made(home, a, "store-a", b"of a")
    made(home, b, "store-b", b"of b")
    assert (value(a), value(b)) == (b"of a", b"of b")
    assert {p.name for p in secrets.iterdir()} == {
        "main.example.org", "main.example.org.toml", "main.example.net", "main.example.net.toml"}


def test_every_clone_of_the_repository_and_no_other_opens_its_store(home, secrets):
    a = site_view(repository(home, "a"))
    made(home, a, "store-a", b"of a")
    root = root_commit(a.site_dir)
    # A clone, a history merged in, and a run's snapshot, which lies in no repository.
    git(home, "clone", "-q", str(home / "a"), "a-clone")
    assert value(site_view(home / "a-clone" / "main")) == b"of a"
    other = repository(home, "b")
    git(home / "a", "fetch", "-q", str(home / "b"), "main")
    git(home / "a", "merge", "-q", "--allow-unrelated-histories", "-s", "ours", "-m", "merge",
        "FETCH_HEAD")
    assert root_commit(a.site_dir) == root and value(a) == b"of a"
    snapshot = home / "snapshot" / "main"
    snapshot.mkdir(parents=True)
    assert value(site_view(snapshot), checkout=a.site_dir) == b"of a"
    assert "git names no root commit" in refused(site_view(snapshot))

    text = refused(site_view(other))
    assert text.startswith("store main.example.org: it belongs to the repository with root "
                           f"commit {root} ({secrets}/main.example.org.toml, ")
    assert f"{other} lies in the repository with root commit {root_commit(other)}." in text
    assert "give this site a name or a base domain of its own" in text
    git(home, "clone", "-q", "--depth", "1", f"file://{home}/a", "shallow")
    assert "fetch --unshallow" in refused(site_view(home / "shallow" / "main"))


@pytest.mark.parametrize("named", [False, True])
def test_a_store_under_the_bare_name_is_refused_with_the_commands_and_nothing_moves(
        home, secrets, named):
    """The commands move what lies under the bare name, a checkout the settings name stays
    where they say; run as printed, in order, they open the store, and no earlier step does."""
    view = site_view(repository(home, "a"))
    made(home, view, "store-a", b"of a")
    old = secrets / "main"
    (secrets / view.key).rename(old)
    (secrets / f"{view.key}.toml").unlink()
    (secrets / "main.key").write_bytes(b"the exported key")
    (secrets / "main.toml").write_text(
        f'[git-crypt]\ncheckout = "{old}"' if named else "[git-crypt]\nlock_wait_sec = 5")
    (secrets / "main.toml").chmod(0o600)  # a group-writable one is refused (umask 0002)
    before = sorted(p.relative_to(secrets) for p in secrets.rglob("*"))

    def commands() -> list[str]:
        return [line.strip() for line in refused(view).splitlines() if line.startswith("  ")]

    settings = secrets / f"{view.key}.toml"
    moves = [f"mv {secrets}/main{end} {secrets}/{view.key}{end}"
             for end in (*(() if named else ("",)), ".toml", ".key")]
    line = (f"printf '\\n[site]\\nrepository = \"%s\"\\n' {root_commit(view.site_dir)} >> "
            f"{settings} && chmod 600 {settings}")
    assert commands() == [*moves, line]
    text = refused(view)
    assert f"{secrets}/main.toml; nothing was moved" in text
    assert "a site main of another repository" in text
    assert sorted(p.relative_to(secrets) for p in secrets.rglob("*")) == before

    for command in (*moves, line):
        assert command in commands()
        subprocess.run(["sh", "-c", command], check=True)
    assert value(view) == b"of a"
