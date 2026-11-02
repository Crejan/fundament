"""The loader refuses a link
anywhere in the layout before it reads a file, and names what a reader reads."""

from __future__ import annotations

import os
import re

import pytest

from fundament_model import ModelError


def refused(copy, rel: str) -> None:
    with pytest.raises(ModelError, match=re.escape(f"{rel} is a link; a site holds no links")):
        copy.load()


def test_a_host_file_linked_out_of_the_site_is_refused_unread(copy, tmp_path):
    outside = tmp_path / "outside.yml"
    outside.write_text("{not yaml")  # never read: the link is refused first
    os.symlink(outside, copy.root / "hosts" / "x.yml")
    refused(copy, "hosts/x.yml")


def test_a_linked_layout_directory_is_refused(copy, tmp_path):
    hardware = copy.root / "catalogue" / "hardware"
    elsewhere = tmp_path / "hw"
    hardware.rename(elsewhere)
    os.symlink(elsewhere, hardware)
    refused(copy, "catalogue/hardware")


