"""`fundament-backup cold-restore` against real restic on a repository at a local path.

The in-host verify tests stand in for restic; a stand-in would test the stand-in, and the
property here is what restic itself does with only a repository, a password and the entry.
"""

import hashlib
import json
import os
import pathlib
import shutil
import subprocess

import pytest

from fundament_host.backup_engines import cli as program

pytestmark = pytest.mark.skipif(shutil.which("restic") is None, reason="restic is not installed")

DAY = 86400


def _restic(env: dict, *args: str) -> None:
    subprocess.run(["restic", "-q", *args], env=env, check=True, capture_output=True)


def _tree(repo: pathlib.Path) -> dict:
    """What a read must leave alone: the packs, the indexes and the snapshots, by content."""
    return {
        str(p.relative_to(repo)): hashlib.sha256(p.read_bytes()).hexdigest()
        for sub in ("data", "index", "snapshots")
        for p in sorted((repo / sub).rglob("*"))
        if p.is_file()
    }


@pytest.mark.parametrize(
    ("row", "ends", "says"),
    [
        ("sound", 0, "1 verified"),
        ("wrong_password", 1, "wrong password"),
        ("empty_repository", 1, "holds no snapshot"),
        ("stale_snapshot", 1, "older than stale_after"),
    ],
)
def test_cold_restore_proves_a_repository_from_the_store_secrets_alone(
    tmp_path, monkeypatch, row, ends, says
):
    repo, src, scratch = tmp_path / "repo", tmp_path / "src", tmp_path / "scratch"
    password = tmp_path / "password"
    password.write_text("store-secret\n")
    (src / "docs").mkdir(parents=True)
    (src / "docs" / "note.txt").write_text("what the source held\n")
    env = {
        **os.environ,
        "RESTIC_REPOSITORY": str(repo),
        "RESTIC_PASSWORD_FILE": str(password),
        "RESTIC_CACHE_DIR": str(tmp_path / "cache"),
    }
    _restic(env, "init")
    if row != "empty_repository":
        taken = ["--time", "2020-01-01 00:00:00"] if row == "stale_snapshot" else []
        _restic(env, "backup", "--tag", str(src), *taken, str(src))
    if row == "wrong_password":
        password.write_text("not-the-store-secret\n")
    before = _tree(repo)

    # Only what the settings of the restore host hold: no source, no ZFS, no snapshot of the
    # source on this side, a repository and its password file.
    settings = tmp_path / "cold-restore.json"
    settings.write_text(
        json.dumps(
            {
                "cold_restores": {
                    "docs": {
                        "target": "restic:docs",
                        "repository": str(repo),
                        "password_file": str(password),
                        "sftp_command": "",
                        "source": {"tree": [str(src)]},
                        "stale_after_sec": 2 * DAY,
                        "sources": 1,
                        "timeout_sec": 120,
                        "lock_wait_sec": 5,
                        "scratch_dir": str(scratch),
                        "log_file": str(tmp_path / "cold.log"),
                        "list_command": "",
                    }
                }
            }
        )
    )
    monkeypatch.setenv("FUNDAMENT_COLD_RESTORE_SETTINGS", str(settings))

    assert program.main(["cold-restore", "docs"]) == ends

    line = (tmp_path / "cold.log").read_text().strip().splitlines()[-1]
    assert (" | ok | " in line) == (ends == 0)
    assert says in line
    assert not scratch.joinpath("cold-docs").exists()
    assert _tree(repo) == before
