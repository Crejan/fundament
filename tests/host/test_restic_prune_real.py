"""The kit's prune against the real restic: a repository two hosts wrote."""

from __future__ import annotations

import shutil
import subprocess

import pytest

from fundament_host import restic

RESTIC = shutil.which("restic")
pytestmark = pytest.mark.skipif(RESTIC is None, reason="restic is not installed")

OTHER = "another-writer"
SNAPSHOTS = 2


def test_prune_forgets_only_its_own_hosts_snapshots(tmp_path):
    password = tmp_path / "password"
    password.write_text("not-a-secret\n")
    source = tmp_path / "source"
    source.mkdir()
    (source / "file").write_text("content")
    cache = tmp_path / "cache"
    repository = tmp_path / "repository"
    env = {"RESTIC_REPOSITORY": str(repository), "RESTIC_PASSWORD_FILE": str(password),
           "RESTIC_CACHE_DIR": str(cache), "PATH": "/usr/bin:/bin"}
    subprocess.run([RESTIC, "init"], env=env, check=True, capture_output=True)
    repo = restic.repo(str(repository), password_file=str(password), timeout=120,
                       cache_dir=str(cache), binary=RESTIC)
    assert repo.host != OTHER
    for number in range(SNAPSHOTS):
        (source / "file").write_text(f"content {number}")
        assert repo.backup(str(source)).outcome == restic.OK
        subprocess.run([RESTIC, "backup", "--host", OTHER, str(source)], env=env, check=True,
                       capture_output=True)

    def ids(host: str) -> set[str]:
        return {snap["short_id"] for snap in repo.snapshots() if snap["hostname"] == host}

    own, other = ids(repo.host), ids(OTHER)
    assert len(own) == len(other) == SNAPSHOTS

    planned = repo.forget({"last": 1}, dry_run=True)
    assert restic.outcome(planned) == restic.OK
    assert not any(short in planned.stdout for short in other)
    assert all(short in planned.stdout for short in own)
    assert (ids(repo.host), ids(OTHER)) == (own, other)  # a dry run changes nothing

    assert restic.outcome(repo.forget({"last": 1})) == restic.OK
    assert ids(OTHER) == other
    assert len(ids(repo.host)) == 1 and ids(repo.host) < own
