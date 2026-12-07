"""`fundament controller check|import-known-hosts`: what the check never reads, the import's
refusal of a contradicting carried line, and what two sites of one name do not share."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest
from secret_fakes import MemoryProvider, build_store, derived, home_at, sandboxed, ssh_key

from fundament_cli import controller
from fundament_cli.converge import release
from fundament_cli.converge.settings import RunLock
from fundament_cli.converge.ssh import fingerprint, key_of
from fundament_secrets.errors import OperatorStep
from fundament_secrets.gitcrypt import GitCrypt
from fundament_secrets.owner import root_commit
from fundament_secrets.refs import Ref
from fundament_secrets.routes import StoreConfig

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "tests" / "model" / "fixtures" / "sites" / "example"
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org"}


class NoValue(MemoryProvider):
    """A provider whose values cannot be read: `exists` answers, `get` fails the test."""

    def get(self, ref):
        raise AssertionError(f"the controller check read the value of {ref}")


def repository(base: Path, base_domain: str) -> Path:
    """A site `example` in a repository of its own, of a root commit of its own."""
    site = base / "example"
    shutil.copytree(EXAMPLE, site)
    for file in site.rglob("*.yml"):
        file.write_text(file.read_text().replace("example.org", base_domain))
    for args in (("init", "-q", "--template=", "-b", "main"), ("add", "-A"),
                 ("commit", "-qm", str(site))):
        subprocess.run(["git", *args], cwd=site, env={**os.environ, **GIT_ENV}, check=True,
                       capture_output=True)
    return site


@pytest.fixture
def site(tmp_path, monkeypatch) -> Path:
    """The fixture site, a clean checkout on main, its automation key in a store that holds
    it but never gives it out."""
    home_at(monkeypatch, tmp_path)
    site = repository(tmp_path, "example.org")
    store = build_store(tmp_path / "store-view", slots=(
        derived("site/automation-key", "blob", "stop"),),
        entities={"host": None, "service": None, "account": None, "person": None})
    provider = NoValue()
    provider.data["site/automation-key"] = ssh_key(b"k" * 32)[0]
    store.providers["memory"] = provider
    monkeypatch.setattr("fundament_secrets.open_store", lambda site_dir: store)
    monkeypatch.setattr(release, "product_checkout", lambda: None)
    return site


def test_controller_check_reads_no_secret_value(site, capsys):
    code = controller.main(["check", "--site", str(site)])
    out = capsys.readouterr().out
    assert code in (0, 1), out
    assert "ok: automation key: site/automation-key is in the store" in out
    assert f"ok: site boundary: {site}: on main, clean" in out


def test_the_store_end_reads_the_lines_the_check_prints(site, tmp_path, monkeypatch, capsys):
    """tools/probe/store_end.py removes a clone only on these three lines of a real store."""
    monkeypatch.syspath_prepend(str(ROOT / "tools" / "probe"))
    import store_end

    for name, value in GIT_ENV.items():
        monkeypatch.setenv(name, value)
    sandboxed(tmp_path, monkeypatch, "unused")
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    clone = tmp_path / "secrets" / "example.example.org"
    provider = GitCrypt("example", {"checkout": str(clone)}, key="example.example.org")
    provider.init_store(str(remote))
    store = build_store(tmp_path / "gitcrypt-view", slots=(
        derived("site/automation-key", "blob", "stop"),), providers={"git-crypt": provider})
    store.view = replace(store.view, config=StoreConfig("git-crypt", ()))
    provider.put(Ref("site/automation-key"), ssh_key(b"k" * 32)[0])
    monkeypatch.setattr("fundament_secrets.open_store", lambda site_dir: store)
    controller.main(["check", "--site", str(site)])
    out = capsys.readouterr().out
    found = store_end.CLONE_LINE.search(out)
    assert found, out
    assert (found["checkout"], found["remote"]) == (str(clone), str(remote))
    assert store_end.STORE_NAME.search(out)["key"] == "example.example.org", out
    assert store_end.AUTOMATION_LINE.search(out), out


def test_an_import_contradicting_a_carried_line_writes_nothing(site, tmp_path, capsys):
    """A host presents one key of a type: the carried line and the file's cannot both be
    its key. Both fingerprints are named and nothing is merged, the other host's line
    neither."""
    carried_key, other_key, spoke_key = (ssh_key(bytes([n]) * 32)[1] for n in (1, 2, 3))
    state = tmp_path / ".local" / "state" / "fundament" / "example.example.org"
    state.mkdir(parents=True)
    (state / "known_hosts").write_text(f"anchor1 {carried_key}\n")
    before = (state / "known_hosts").read_bytes()
    file = tmp_path / "other-controller-known_hosts"
    file.write_text(f"spoke1 {spoke_key}\nanchor1 {other_key}\n|1|abc= {spoke_key}\n")
    assert controller.main(["import-known-hosts", "--site", str(site), str(file)]) == 2
    err = capsys.readouterr().err
    assert (f"anchor1: {fingerprint(key_of(carried_key))} carried here, "
            f"{fingerprint(key_of(other_key))} in the file") in err
    assert "nothing was written" in err
    assert (state / "known_hosts").read_bytes() == before


def test_two_sites_of_one_name_share_no_lock_no_known_hosts_no_settings(site, tmp_path, capsys):
    """In two repositories on one controller: each carries its own host keys, imports while a
    run of the other holds its lock, and reads its own settings. A third of the first's base
    domain too is refused before it reads or writes anything of the first's."""
    other = repository(tmp_path / "b", "example.com")
    third = repository(tmp_path / "c", "example.org")
    states = tmp_path / ".local" / "state" / "fundament"
    secrets = tmp_path / ".config" / "fundament" / "secrets"
    (secrets / "converge").mkdir(parents=True)
    settings = secrets / "converge" / "example.example.org.toml"
    settings.write_text("store_refresh = false\n")
    settings.chmod(0o600)
    files = []
    for n in (1, 2):
        files.append(tmp_path / f"known_hosts-{n}")
        files[-1].write_text(f"anchor1 {key_of(ssh_key(bytes([n]) * 32)[1])}\n")

    def imported(directory: Path, file: Path) -> int:
        return controller.main(["import-known-hosts", "--site", str(directory), str(file)])

    assert imported(site, files[0]) == 0
    with RunLock(states / "example.example.org"):
        assert imported(other, files[1]) == 0, capsys.readouterr().err
        assert imported(site, files[0]) == 4
    carried = {path.name: (path / "known_hosts").read_text() for path in states.iterdir()}
    assert carried == {"example.example.org": files[0].read_text(),
                       "example.example.com": files[1].read_text()}
    capsys.readouterr()
    controller.main(["check", "--site", str(site)])
    assert f"store refresh: off (store_refresh = false in {settings})" in capsys.readouterr().out
    controller.main(["check", "--site", str(other)])
    assert "ok: store refresh: on" in capsys.readouterr().out

    recorded = secrets / "example.example.org.toml"
    recorded.write_text(f'[site]\nrepository = "{root_commit(site)}"\n')
    recorded.chmod(0o600)
    settings.write_text("read by the third, this would be refused as no settings file\n")
    assert imported(third, files[1]) == 4
    assert "it belongs to the repository with root commit" in capsys.readouterr().err
    assert (states / "example.example.org" / "known_hosts").read_text() == files[0].read_text()


def test_the_check_prints_every_command_of_the_repin_and_none_under_a_run(
        site, tmp_path, monkeypatch, capsys):
    """The converge's and the store's, a line each. While a run is open the store's are not
    printed either: they move the store under it."""
    def denied(site_dir):
        raise OperatorStep(["store x: run:", "  mv a b", "If not, not."])

    monkeypatch.setattr("fundament_secrets.open_store", denied)
    bare = tmp_path / ".local" / "state" / "fundament" / "example"
    bare.mkdir(parents=True)
    assert controller.main(["check", "--site", str(site)]) == 1
    out = capsys.readouterr().out.splitlines()
    assert out.index(f"  mv {bare} {bare}.example.org") < out.index("  mv a b")
    assert "finding: store: store x: run:" in out
    with RunLock(bare):
        assert controller.main(["check", "--site", str(site)]) == 1
    out = capsys.readouterr().out
    assert "finding: converge settings: run state example.example.org: a run or a session" in out
    assert "  mv " not in out
