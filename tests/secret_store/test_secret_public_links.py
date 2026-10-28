"""Decision 48, ruling 5: the gate writes a public half by descriptor, never through a link,
and the store's walk of the public root reports a link instead of following it."""

from __future__ import annotations

import os

import pytest
from secret_fakes import SLOTS, build_store

from fundament_secrets import SecretExists, StoreDenied

REF = "host/h1/ssh-host-key"


def test_a_link_at_the_leaf_is_never_written_through(store, tmp_path):
    target = tmp_path / "target.pub"
    leaf = store.public_path(REF)
    leaf.parent.mkdir(parents=True)
    os.symlink(target, leaf)
    with pytest.raises(SecretExists):
        store.init(REF)
    assert not target.exists()


def test_a_dangling_link_at_the_leaf_creates_nothing(store, tmp_path):
    leaf = store.public_path(REF)
    leaf.parent.mkdir(parents=True)
    os.symlink(tmp_path / "nowhere" / "x.pub", leaf)
    with pytest.raises(SecretExists):
        store._write_public(leaf, b"ssh-ed25519 AAAA\n")
    assert not (tmp_path / "nowhere").exists()


def test_a_link_in_the_middle_is_refused(store, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "h1").mkdir(parents=True)
    store.public_root.mkdir(parents=True)
    os.symlink(elsewhere, store.public_root / "host")
    with pytest.raises(StoreDenied, match="component host is not a directory of its own"):
        store.init(REF)
    assert not list(elsewhere.rglob("*.pub"))


def test_a_public_root_that_is_a_link_is_refused_at_open(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    site = tmp_path / "site"
    site.mkdir()
    os.symlink(real, site / "public")
    with pytest.raises(StoreDenied, match="is not its own real path"):
        build_store(site, SLOTS, (), None, None)


def test_check_reports_a_link_under_the_public_root(store, tmp_path):
    (tmp_path / "out.pub").write_text("ssh-ed25519 AAAA\n")
    store.public_root.mkdir(parents=True)
    os.symlink(tmp_path, store.public_root / "host")
    findings = {f.ref: f.problem for f in store.check()}
    assert "is a link" in findings["host"]
    assert not any("out" in ref for ref in findings)


def test_the_walk_uses_no_rglob():
    import inspect

    from fundament_secrets import store

    assert "rglob" not in inspect.getsource(store)


def test_l3_a_parent_of_the_public_root_swapped_for_a_link_is_refused(store, tmp_path):
    """Review L3: after the store opened, a parent of the public root becomes a link; the
    descent from / by descriptor refuses it instead of following."""
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    site = store.view.site_dir
    os.rename(site, tmp_path / "moved-site")
    os.symlink(elsewhere, site)
    with pytest.raises(StoreDenied, match="is not a directory of its own"):
        store.init(REF)
    assert not list(elsewhere.rglob("*"))


def test_l3_open_dir_follows_no_link(tmp_path):
    from fundament_secrets import open_dir

    (tmp_path / "real").mkdir()
    os.symlink(tmp_path / "real", tmp_path / "link")
    os.close(open_dir(tmp_path / "real"))
    with pytest.raises(OSError) as caught:
        open_dir(tmp_path / "link" / "below", create=True)
    assert caught.value.filename == str(tmp_path / "link")
    assert not (tmp_path / "real" / "below").exists()
