"""`fundament controller rename-site` on throwaway git-crypt stores under a home of the test's own
(`sandboxed`; the suite's home guard keeps the real one out of reach), with no socket allowed:
the move needs no network."""

from __future__ import annotations

import errno
import os
import re
import shlex
import shutil
import socket
import subprocess
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from secret_fakes import home_at

from fundament_cli import controller, rename_site
from fundament_secrets import StoreDenied, cli, open_store, parse_ref
from fundament_secrets.errors import OperatorStep
from fundament_secrets.site import load_view

pytestmark = pytest.mark.skipif(shutil.which("git-crypt") is None,
                                reason="git-crypt is not installed")
ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "tests" / "model" / "fixtures" / "sites" / "example"
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org"}
REF = parse_ref("site/licence")
VALUE = b"a value no output shows"
OLD, NEW = "example.org", "example.net"


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **GIT_ENV}, check=True,
                   capture_output=True)


class Controller:
    """A controller (the test's home) with the fixture site's store under its old base domain,
    its converge settings and its run state, and the site changed to the new one."""

    def __init__(self, home: Path, snapshot: Path) -> None:
        self.home, self.snapshot = home, snapshot
        self.site = home / "work" / "example"
        self.secrets = home / ".config" / "fundament" / "secrets"
        self.state = home / ".local" / "state" / "fundament"
        shutil.copytree(EXAMPLE, self.site)
        text = (self.site / "site.yml").read_text()
        (self.site / "site.yml").write_text(text + "secrets:\n  type: git-crypt\n")
        git(self.site, "init", "-q", "--template=", "-b", "main")
        git(self.site, "add", "-A")
        git(self.site, "commit", "-qm", "site")
        self.old_view = load_view(self.site)
        git(home, "init", "-q", "--bare", "--template=", "remote.git")
        store = open_store(self.site, view=self.old_view, env={})
        cli.cmd_init_store(store, SimpleNamespace(remote=str(home / "remote.git")))
        open_store(self.site, view=self.old_view, env={}).providers["git-crypt"].put(REF, VALUE)
        (self.secrets / "converge").mkdir()
        (self.secrets / "converge" / f"example.{OLD}.toml").write_text("store_refresh = true\n")
        os.chmod(self.secrets / "converge" / f"example.{OLD}.toml", 0o600)
        for key, name in ((f"example.{OLD}", "known_hosts"), (f"example.{OLD}+net", "marker")):
            (self.state / key).mkdir(parents=True, mode=0o700)
            (self.state / key / name).write_text("carried\n")
        (self.state / f"example.{OLD}" / "run" / "dead").mkdir(parents=True)
        for file in self.site.rglob("*.yml"):
            file.write_text(file.read_text().replace(OLD, NEW))
        shutil.copytree(home, snapshot, symlinks=True)

    def reset(self) -> None:
        for child in self.home.iterdir():
            shutil.rmtree(child) if child.is_dir() else child.unlink()
        shutil.copytree(self.snapshot, self.home, symlinks=True, dirs_exist_ok=True)

    def run(self, capsys, *argv: str) -> tuple[int, str, str]:
        capsys.readouterr()
        code = controller.main(["rename-site", "--site", str(self.site), *argv])
        out = capsys.readouterr()
        return code, out.out, out.err

    def old_store_is_usable(self) -> bool:
        provider = open_store(self.site, view=self.old_view, env={}).providers["git-crypt"]
        return provider.get(REF) == VALUE and (self.secrets / f"example.{OLD}.toml").is_file()

    def new_store_is_usable(self) -> bool:
        view = replace(self.old_view, base_domain=NEW)
        return open_store(self.site, view=view, env={}).providers["git-crypt"].get(REF) == VALUE

    def untouched(self) -> bool:
        """Nothing under the new key, no staging, nothing put aside."""
        names = [*self.secrets.rglob("*"), *self.state.rglob("*")]
        return not self.staging() and not any(
            NEW in p.name or p.name.endswith(".moved") for p in names)

    def staging(self) -> list[Path]:
        return [*self.secrets.glob(".rename-*"), *self.state.glob(".rename-*")]


def stops_at_rename(monkeypatch, after: int) -> None:
    """The `after`+1st rename of the command fails: what a run killed there leaves."""
    real, done = os.rename, []

    def flaky(src, dst, **kwargs):
        if len(done) == after:
            raise OSError(errno.EIO, "the disk went away")
        done.append(src)
        return real(src, dst, **kwargs)

    monkeypatch.setattr(os, "rename", flaky)


def test_rename_site_leaves_the_old_store_until_the_new_one_opens(
        tmp_path, tmp_path_factory, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    home_at(monkeypatch, home)
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.setattr(socket.socket, "connect", lambda *_a: pytest.fail("a connection"))
    box = Controller(home, tmp_path_factory.mktemp("snapshot") / "home")
    old_toml = box.secrets / f"example.{OLD}.toml"

    with pytest.raises(OperatorStep, match="rename-site .*--from-domain example.org"):
        open_store(box.site, view=replace(box.old_view, base_domain=NEW), env={})
    code, out, err = box.run(capsys, "--check")
    assert code == 0 and "copy: store checkout" in out and box.old_store_is_usable(), err
    assert not (box.secrets / f"example.{NEW}.toml").exists()

    # A refusal changes nothing: another repository's record, and a taken target.
    old_toml.write_text(re.sub(r"[0-9a-f]{40}", "0" * 40, old_toml.read_text()))
    assert box.run(capsys)[0] == 2 and box.untouched()
    box.reset()
    (box.state / f"example.{NEW}").mkdir(mode=0o700)
    code, _out, err = box.run(capsys)
    assert code == 2 and "stand" in err and box.old_store_is_usable() and not box.staging()
    box.reset()

    # A copy that does not open as the new store leaves the old one in place and usable.
    real_open = rename_site.open_store

    def opens(site_dir, **kwargs):
        if ".rename-" in str(kwargs.get("settings_path")):
            raise StoreDenied("the copy does not open")
        return real_open(site_dir, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(rename_site, "open_store", opens)
        assert box.run(capsys)[0] == 4
    assert box.old_store_is_usable() and not box.staging()
    assert not list(box.secrets.glob(f"*{NEW}*")) and not list(box.state.glob(f"*{NEW}*"))
    box.reset()

    # A stop at any stage: the next run finishes, or refuses with the commands that do.
    for stage in ("copy", 0, 2, 5, 7):
        with monkeypatch.context() as patch:
            if stage == "copy":
                patch.setattr(shutil, "copytree", lambda *_a, **_k: (_ for _ in ()).throw(
                    OSError(errno.EIO, "the disk went away")))
            else:
                stops_at_rename(patch, stage)
            assert box.run(capsys)[0] != 0, stage
        if stage in ("copy", 0, 2):
            assert box.old_store_is_usable(), stage
        code, _out, err = box.run(capsys)
        if code != 0:
            commands = [line.strip() for line in err.splitlines() if line.startswith("  ")]
            assert commands, (stage, err)
            for command in commands:
                subprocess.run(shlex.split(command), check=True)
            if commands[0].startswith("rm"):
                assert box.run(capsys)[0] == 0, stage
        assert box.new_store_is_usable() and not box.staging(), stage
        assert (box.secrets / "converge" / f"example.{NEW}.toml").is_file(), stage
        assert (box.state / f"example.{NEW}" / "known_hosts").read_text() == "carried\n"
        assert (box.state / f"example.{NEW}+net" / "marker").is_file()
        assert not (box.state / f"example.{NEW}" / "run").exists()
        # Nothing is deleted: the old items are there under their new names.
        for aside in (old_toml, box.secrets / f"example.{OLD}", box.state / f"example.{OLD}"):
            assert aside.with_name(aside.name + ".moved").exists(), (stage, aside)
        assert not old_toml.exists()
        box.reset()
