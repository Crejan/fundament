"""`fundament controller SITE check|import-known-hosts`: what the check never reads, and the
import's refusal of a contradicting carried line."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from secret_fakes import MemoryProvider, build_store, derived, home_at, ssh_key

from fundament_cli import controller
from fundament_cli.converge import release
from fundament_cli.converge.ssh import fingerprint, key_of

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "tests" / "model" / "fixtures" / "sites" / "example"
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org"}


class NoValue(MemoryProvider):
    """A provider whose values cannot be read: `exists` answers, `get` fails the test."""

    def get(self, ref):
        raise AssertionError(f"the controller check read the value of {ref}")


@pytest.fixture
def site(tmp_path, monkeypatch) -> Path:
    """The fixture site, a clean checkout on main, its automation key in a store that holds
    it but never gives it out."""
    home_at(monkeypatch, tmp_path)
    site = tmp_path / "example"
    shutil.copytree(EXAMPLE, site)
    for args in (("init", "-q", "--template=", "-b", "main"), ("add", "-A"),
                 ("commit", "-qm", "site")):
        subprocess.run(["git", *args], cwd=site, env={**os.environ, **GIT_ENV}, check=True,
                       capture_output=True)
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
    code = controller.main([str(site), "check"])
    out = capsys.readouterr().out
    assert code in (0, 1), out
    assert "ok: automation key: site/automation-key is in the store" in out
    assert f"ok: site boundary: {site}: on main, clean" in out


def test_an_import_contradicting_a_carried_line_writes_nothing(site, tmp_path, capsys):
    """A host presents one key of a type: the carried line and the file's cannot both be
    its key. Both fingerprints are named and nothing is merged, the other host's line
    neither."""
    carried_key, other_key, spoke_key = (ssh_key(bytes([n]) * 32)[1] for n in (1, 2, 3))
    state = tmp_path / ".local" / "state" / "fundament" / "example"
    state.mkdir(parents=True)
    (state / "known_hosts").write_text(f"anchor1 {carried_key}\n")
    before = (state / "known_hosts").read_bytes()
    file = tmp_path / "other-controller-known_hosts"
    file.write_text(f"spoke1 {spoke_key}\nanchor1 {other_key}\n|1|abc= {spoke_key}\n")
    assert controller.main([str(site), "import-known-hosts", str(file)]) == 2
    err = capsys.readouterr().err
    assert (f"anchor1: {fingerprint(key_of(carried_key))} carried here, "
            f"{fingerprint(key_of(other_key))} in the file") in err
    assert "nothing was written" in err
    assert (state / "known_hosts").read_bytes() == before
