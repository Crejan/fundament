"""The node-side runtime the service pushes.

A node runs the runner and units the service last pushed, not the ones its image
happened to bake, so what matters here is that the push is content-addressed
(an unchanged file writes nothing and reloads nothing), that only a changed
UNIT reaches systemd, and that a missing asset dir degrades to the baked copy
instead of failing a prepare.

The last test is about the repo rather than the service: the file the role ships
to the booking host and the file the image bakes must be the same file, or the
two would drift apart the first time one of them is edited.
"""

from __future__ import annotations

import base64
import hashlib
from pathlib import Path

import pytest
import yaml

from fundament_booking import shell
from fundament_booking.shell import NODE_RUNTIME, installer

REPO = Path(__file__).resolve().parents[2]
ROLES = REPO / "collections" / "ansible_collections" / "fundament" / "cloud" / "roles"


@pytest.fixture
def assets(tmp_path, monkeypatch):
    """An asset dir holding one recognisable line per runtime file."""
    for rel, _dest, _mode, _unit in NODE_RUNTIME:
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {rel}\n")
    monkeypatch.setattr(shell, "NODE_ASSET_DIR", str(tmp_path))
    return tmp_path


def _blob_after(script: str, marker: str) -> str:
    head = f"base64 -d >{marker} <<'FUNDAMENTB64'\n"
    return base64.b64decode(
        script.split(head)[1].split("\nFUNDAMENTB64")[0]).decode()


def test_every_runtime_file_is_pushed_with_its_sha_and_mode(assets):
    script = installer("alice", "j1", "#!/bin/bash\n", [])
    for rel, dest, mode, _unit in NODE_RUNTIME:
        body = f"# {rel}\n"
        digest = hashlib.sha256(body.encode()).hexdigest()
        assert f'!= "{digest}" ]; then' in script
        assert f"chmod {mode} {dest}.new" in script
        assert f"mv {dest}.new {dest}" in script
        assert _blob_after(script, f"{dest}.new") == body


def test_an_unchanged_file_writes_nothing(assets):
    """The write is guarded by the sha, so the node decides, not the service."""
    script = installer("alice", "j1", "", [])
    for _rel, dest, _mode, _unit in NODE_RUNTIME:
        guard = f'if [ "$(sha256sum {dest} 2>/dev/null | cut -d" " -f1)" != '
        assert guard in script


def test_only_a_changed_unit_reaches_systemd(assets):
    script = installer("alice", "j1", "", [])
    units = [u for _r, _d, _m, u in NODE_RUNTIME if u]
    for unit in units:
        assert f'units="$units {unit}"' in script
    assert script.count('units="$units') == len(units)
    assert "systemctl daemon-reload" in script
    assert "systemctl enable $units" in script
    # Enable, never restart: re-running fundament-nvidia-xorg would rewrite
    # xorg.conf under a live gdm.
    assert "systemctl restart" not in script


def test_a_missing_asset_dir_leaves_the_baked_copy_alone(tmp_path, monkeypatch):
    monkeypatch.setattr(shell, "NODE_ASSET_DIR", str(tmp_path / "absent"))
    script = installer("alice", "j1", "#!/bin/bash\n", [])
    assert "systemctl" not in script
    assert "/var/lib/fundament-booking/volumes.new" in script


def test_the_service_and_the_image_ship_the_same_files():
    shipped = yaml.safe_load((ROLES / "booking" / "vars" / "main.yml").read_text())
    # The booking role reads the image's tree rather than a copy of its own.
    assert sorted(f["src"] for f in shipped["booking_node_runtime"]) == sorted(
        rel for rel, _dest, _mode, _unit in NODE_RUNTIME)
    for rel, _dest, _mode, _unit in NODE_RUNTIME:
        source = ROLES / "cloud_node_image" / "files" / "node" / "central" / rel
        assert source.is_file(), f"{rel} is not in the image's node tree"
        copies = [p for p in REPO.joinpath("collections").rglob(source.name)
                  if p != source]
        assert not copies, f"a second copy of {source.name}: {copies}"
