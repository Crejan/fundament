"""The gate writes a public half by descriptor, never through a link,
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


def test_a_public_root_that_is_a_link_is_refused_at_open(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    site = tmp_path / "site"
    site.mkdir()
    os.symlink(real, site / "public")
    with pytest.raises(StoreDenied, match="is not its own real path"):
        build_store(site, SLOTS, (), None, None)




def test_a_delete_does_not_unlink_through_a_linked_public_directory(store, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    leaf = store.public_path(REF)
    (outside / leaf.name).write_text("kept\n")
    leaf.parent.parent.mkdir(parents=True)
    os.symlink(outside, leaf.parent)
    store.providers["memory"].data[REF] = b"invented"
    with pytest.raises(StoreDenied):
        store.delete(REF)
    assert (outside / leaf.name).read_text() == "kept\n"
