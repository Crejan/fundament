"""`zfs` and `restic` over fake binaries: argument shapes, outcomes, the bind refusals."""

from __future__ import annotations

import json
import logging

import pytest

from fundament_host import restic, zfs
from fundament_host.names import SYSTEM_PATH
from fundament_host.process import Result
from fundament_host.query import CommandFailed, tool

RESTIC_SCRIPT = """
if [ "$1" = args ] || [ "$3" = args ]; then printf '%s\\n' "$@"; exit 0; fi
while [ "$1" = -o ]; do shift 2; done
case "$1" in
  version) echo "restic {version} compiled with go1.22 on linux/amd64"; exit 0 ;;
  env) env | sort; exit 0 ;;
  cat) exit {cat_exit} ;;
  backup) echo '{{"message_type":"status","percent_done":1}}'
          echo 'not json'
          echo '{{"message_type":"summary","snapshot_id":"abc123","data_added_packed":42,'\\
               '"files_new":2,"files_changed":1,"dirs_new":1,"dirs_changed":0}}'
          exit {backup_exit} ;;
  snapshots) echo '{snapshots}'; exit 0 ;;
  unlock) echo "Fatal: cannot unlock" >&2; exit 1 ;;
  *) echo "unknown $1" >&2; exit 1 ;;
esac
"""


def _fake_restic(script, version="0.17.3", cat_exit=0, backup_exit=0, snapshots="[]"):
    return script("restic", RESTIC_SCRIPT.format(version=version, cat_exit=cat_exit,
                                                 backup_exit=backup_exit, snapshots=snapshots))


def test_zfs_datasets_and_newest_snapshot(script):
    binary = script("zfs", 'printf "%s\\n" "$@" > "$0.args"\n'
                    'printf "tank/data@old\\ntank/data@sync-1\\ntank/data/child@sync-2\\n"'
                    '"tank/data@sync-3\\n"')
    zfs_tool = tool(binary, timeout=5)
    assert zfs.datasets(zfs_tool, "tank", depth=1) == [
        "tank/data@old", "tank/data@sync-1", "tank/data/child@sync-2", "tank/data@sync-3"]
    assert open(binary + ".args").read().split() == ["list", "-H", "-o", "name", "-r", "-d",
                                                     "1", "tank"]
    assert zfs.newest_snapshot(zfs_tool, "tank/data", prefix="sync-") == "tank/data@sync-3"
    assert zfs.newest_snapshot(zfs_tool, "tank/data", prefix="none-") is None
    assert open(binary + ".args").read().split() == ["list", "-H", "-t", "snapshot", "-o",
                                                     "name", "-s", "creation", "-d", "1",
                                                     "tank/data"]


def test_zfs_failures_follow_the_tool(script, caplog):
    failing = tool(script("zfs", "echo no pool >&2; exit 1"), timeout=5)
    with pytest.raises(CommandFailed):
        zfs.datasets(failing, "tank")
    with caplog.at_level(logging.WARNING):
        assert zfs.datasets(failing, "tank", default=[]) == []
        assert zfs.newest_snapshot(failing, "tank", default=None) is None
    assert caplog.text.count("using default") == 2
    hung = tool(script("zfs", "sleep 5"), timeout=0.2)
    with pytest.raises(CommandFailed):
        zfs.datasets(hung, "tank", default=[])
    with pytest.raises(CommandFailed):
        zfs.newest_snapshot(hung, "tank", default=None)


def test_repo_binds_environment_and_refuses_old_restic(script, tmp_path):
    binary = _fake_restic(script)
    repo = restic.repo("sftp:backup@store.example.org:/srv/restic", password_file="/run/pw",
                       timeout=30, sftp_command="ssh -i /run/key", cache_dir=str(tmp_path),
                       binary=binary)
    env = dict(line.split("=", 1) for line in repo.run("env").stdout.splitlines() if "=" in line)
    assert env["PATH"] == SYSTEM_PATH
    assert env["RESTIC_REPOSITORY"] == "sftp:backup@store.example.org:/srv/restic"
    assert env["RESTIC_PASSWORD_FILE"] == "/run/pw"
    assert env["RESTIC_CACHE_DIR"] == str(tmp_path)
    assert env["RESTIC_FEATURES"] == "device-id-for-hardlinks"
    assert env["HOME"]
    assert "PYTEST_CURRENT_TEST" not in env
    assert repo.run("args", "x").stdout.splitlines() == ["-o", "sftp.command=ssh -i /run/key",
                                                         "args", "x"]
    with pytest.raises(CommandFailed) as info:
        restic.repo("r", password_file="p", timeout=1, binary=_fake_restic(script, "0.16.4"))
    assert "older than 0.17" in str(info.value)
    with pytest.raises(CommandFailed):
        restic.repo("r", password_file="p", timeout=1, binary="surely-not-installed")


def test_outcomes_are_named():
    assert restic.outcome(Result(0, "", "", False, True)) == restic.OK
    assert restic.outcome(Result(3, "", "", False, True)) == restic.INCOMPLETE
    assert restic.outcome(Result(10, "", "", False, True)) == restic.NO_REPOSITORY
    assert restic.outcome(Result(11, "", "", False, True)) == restic.LOCKED
    assert restic.outcome(Result(12, "", "", False, True)) == restic.WRONG_PASSWORD
    assert restic.outcome(Result(1, "", "", False, True)) == restic.FAILED
    assert restic.outcome(Result(124, "", "", True, True)) == restic.TIMED_OUT
    assert restic.outcome(Result(127, "", "", False, False)) == restic.NOT_RUN


def test_exists_answers_only_on_restics_own_exit(script):
    make = lambda code: restic.repo("r", password_file="p", timeout=5,  # noqa: E731
                                    binary=_fake_restic(script, cat_exit=code))
    assert make(0).exists() is True
    assert make(10).exists() is False
    with pytest.raises(CommandFailed):
        make(1).exists()


def test_backup_parses_the_last_summary_and_unlock_logs(script, caplog):
    repo = restic.repo("r", password_file="p", timeout=5, binary=_fake_restic(script))
    summary = repo.backup("/srv/data", tags=["nightly"], exclude_file="/etc/x",
                          limit_upload_kib=512)
    assert summary.outcome == restic.OK and summary.snapshot_id == "abc123"
    assert summary.added_bytes == 42 and summary.files == 3 and summary.dirs == 1
    partial = restic.repo("r", password_file="p", timeout=5,
                          binary=_fake_restic(script, backup_exit=3))
    assert partial.backup("/srv").outcome == restic.INCOMPLETE
    with caplog.at_level(logging.WARNING):
        assert repo.unlock() is False
    assert "cannot unlock" in caplog.text


def test_snapshots_wants_a_json_list(script):
    listing = [{"short_id": "a", "time": "2026-01-01T00:00:00Z"}]
    repo = restic.repo("r", password_file="p", timeout=5,
                       binary=_fake_restic(script, snapshots=json.dumps(listing)))
    assert repo.snapshots() == listing
    bad = restic.repo("r", password_file="p", timeout=5,
                      binary=_fake_restic(script, snapshots='{"not": "a list"}'))
    with pytest.raises(CommandFailed):
        bad.snapshots()


def test_argument_shapes_of_the_writers(script):
    repo = restic.repo("r", password_file="p", timeout=5, binary=_fake_restic(script))
    repo.binary = script("restic-args", 'printf "%s\\n" "$@"')
    assert repo.forget({"last": 7, "daily": 14}, dry_run=True, max_repack="1G").stdout.split() \
        == ["forget", "--keep-last", "7", "--keep-daily", "14", "--prune", "--dry-run",
            "--max-repack-size", "1G"]
    assert repo.restore("abc", "/tmp/r", include="/a[1]*").stdout.split() == \
        ["restore", "abc", "--target", "/tmp/r", "--include", "/a\\[1]\\*"]
    assert repo.check(read_subset="10%").stdout.split() == ["check", "--read-data-subset",
                                                            "10%"]


def test_helpers():
    assert restic.literal("a\\b*c?d[e]") == "a\\\\b\\*c\\?d\\[e]"
    assert restic.tail(Result(1, "", "a\n\nb\nFatal: x\n", False, True), n=2) == "b\nFatal: x"
    assert restic.human(512) == "512 B" and restic.human(1536) == "1.5 KiB"
    assert restic.human(3 * 1024**3) == "3.0 GiB"
    early = restic.when({"time": "2026-03-29T01:30:00.123456789+01:00"})
    late = restic.when({"time": "2026-03-29T01:30:00Z"})
    assert abs((late - early) - 3600) < 1
    assert restic.sizes({"summary": {"total_files_processed": 3, "total_bytes_processed": 9}}) \
        == (3, 9)
    assert restic.sizes({}) == (0, 0)
