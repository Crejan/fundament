"""Decision 46, ruling 4 (G3) for every reader of a worktree: the loader refuses a link
anywhere in the layout before it reads a file, and names what a reader reads."""

from __future__ import annotations

import os
import re

import pytest

from fundament_model import ModelError, load_site, load_site_info
from fundament_model.loader import layout_reads


def refused(copy, rel: str) -> None:
    with pytest.raises(ModelError, match=re.escape(f"{rel} is a link; a site holds no links")):
        copy.load()


def test_a_host_file_linked_out_of_the_site_is_refused_unread(copy, tmp_path):
    outside = tmp_path / "outside.yml"
    outside.write_text("{not yaml")  # never read: the link is refused first
    os.symlink(outside, copy.root / "hosts" / "x.yml")
    refused(copy, "hosts/x.yml")


def test_a_link_that_stays_inside_is_refused_too(copy):
    os.symlink(copy.root / "hosts" / "jump.yml", copy.root / "hosts" / "x.yml")
    refused(copy, "hosts/x.yml")


def test_a_linked_top_file_is_refused(copy, tmp_path):
    (tmp_path / "s.yml").write_text((copy.root / "services.yml").read_text())
    (copy.root / "services.yml").unlink()
    os.symlink(tmp_path / "s.yml", copy.root / "services.yml")
    refused(copy, "services.yml")
    with pytest.raises(ModelError):
        load_site_info(copy.root)


def test_a_linked_layout_directory_is_refused(copy, tmp_path):
    hardware = copy.root / "catalogue" / "hardware"
    elsewhere = tmp_path / "hw"
    hardware.rename(elsewhere)
    os.symlink(elsewhere, hardware)
    refused(copy, "catalogue/hardware")


def test_a_dot_file_link_is_refused(copy, tmp_path):
    os.symlink(tmp_path, copy.root / "hosts" / ".hidden")
    refused(copy, "hosts/.hidden")


def test_a_link_in_the_site_collections_is_refused(copy, tmp_path):
    role = copy.root / "collections" / "ansible_collections" / "example" / "site" / "roles"
    os.symlink(tmp_path, role / "realtime" / "files")
    refused(copy, "collections/ansible_collections/example/site/roles/realtime/files")


def test_the_unlinked_copy_loads(copy):
    assert load_site(copy.root).info.name == "example"


@pytest.mark.parametrize("rel, read", [
    ("site.yml", True), ("services.yml", True), ("notes.txt", False), ("extra.yml", False),
    ("hosts/extra.yml", True), ("attachments/a.yml", True), ("hosts/x.txt", False),
    ("catalogue/roles.yml", True), ("catalogue/other.yml", False),
    ("catalogue/hardware/box.yml", True), ("public/host/h/ssh-host-key.pub", True),
    ("public/x.txt", False), ("doc/index.md", False), ("hosts/sub/x.yml", False),
    ("collections/ansible_collections/example/site/roles/r/files/x.bin", True),
])
def test_layout_reads(rel, read):
    assert layout_reads(rel) is read
