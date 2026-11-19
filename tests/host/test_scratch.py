"""fundament-scratch-quota: the quota follows the directory owner, and the two traps."""

from __future__ import annotations

import json

from fake_command import calls, fake

from fundament_host import scratch

SPEC = {"pool": "tank", "quota": 10737418240, "dedup": False, "dedup_table_quota": "auto"}


def _settings(tmp_path, zfs, *, dedup=False, version="2.3.1-1"):
    mount = tmp_path / "scratch"
    mount.mkdir(exist_ok=True)
    (tmp_path / "version").write_text(version + "\n")
    path = tmp_path / "scratch.json"
    path.write_text(json.dumps({
        "datasets": {"tank/scratch": {**SPEC, "mountpoint": str(mount), "dedup": dedup}},
        "metrics_file": str(tmp_path / "scratch.prom"), "zfs_command": zfs,
        "zpool_command": zfs, "zfs_version_file": str(tmp_path / "version")}))
    return str(path)


def test_a_quota_follows_the_directory_and_leaves_with_it():
    steps = scratch.plan("tank/scratch", SPEC, {1001: "alice"},
                         {1001: (5, None), 1002: (7, 5), 1003: (1, None)}, "off", None)
    assert [argv for _what, argv in steps] == [
        ["zfs", "set", "userquota@1001=10737418240", "tank/scratch"],
        ["zfs", "set", "userquota@1002=none", "tank/scratch"]]


def test_dedup_before_fast_dedup_is_refused_before_anything_runs(tmp_path, capsys):
    zfs = fake(tmp_path / "bin", {"*": {"out": ""}})
    assert scratch.quota_main(["--apply", "--settings", _settings(tmp_path, zfs, dedup=True,
                                                                  version="2.2.7-1")]) == 2
    assert "OpenZFS 2.3 or later" in capsys.readouterr().err
    assert calls(tmp_path / "bin") == []


def test_an_unmounted_dataset_clears_no_quota(tmp_path):
    zfs = fake(tmp_path / "bin", {"mounted,mountpoint": {"out": "no\n/tank/scratch\n"},
                                  "*": {"out": "1002\t0\t5\n"}})
    assert scratch.quota_main(["--apply", "--settings", _settings(tmp_path, zfs)]) == 2
    assert not any("set" in argv for argv, _env, _at in calls(tmp_path / "bin"))
