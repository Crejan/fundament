"""The fixture site, copied: adoption and the plans write into it."""

from __future__ import annotations

import shutil

import pytest
from intake_fakes import SITES


@pytest.fixture
def site_dir(tmp_path):
    shutil.copytree(SITES / "example", tmp_path / "example")
    return tmp_path / "example"
