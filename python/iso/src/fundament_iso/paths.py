"""Where installer images live, in and out, one home for the builder and the USB writer.

Outside the checkout on purpose: a clean of a tree must not throw away a multi-gigabyte
download, a worktree must not fetch its own copy, and `~/.cache` says "safe to delete", which
a download over a slow link is not. Sources sit in `~/Downloads`, where an image fetched by hand
is found too; built images in a directory of their own, obviously disposable.
"""

from __future__ import annotations

import os
from pathlib import Path


def source_dir() -> Path:
    """Downloaded installer images. `FUNDAMENT_ISO_DIR` overrides."""
    override = os.environ.get("FUNDAMENT_ISO_DIR")
    return Path(override).expanduser() if override else Path.home() / "Downloads"


def output_dir() -> Path:
    """Images this package builds. `FUNDAMENT_ISO_OUTPUT` overrides."""
    override = os.environ.get("FUNDAMENT_ISO_OUTPUT")
    return Path(override).expanduser() if override else source_dir() / "custom-iso"
