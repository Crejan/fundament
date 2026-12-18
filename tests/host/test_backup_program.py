"""fundament-backup and its two engines (fundament_host.backup_engines) against
stand-ins for zfs, zpool, restic, syncoid, mount and umount.

What the shell it replaces got wrong is here case by case: it left with exit
0 when it lost its lock, held the one lock for the whole upload so the USB
run never got it, read a hung `zfs list` as nothing to back up, and dropped
the series of a dataset that failed.
"""

import datetime
import io
import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import threading
import time

import pytest
from fake_command import calls, fake

import fundament_host
from fundament_host import backup, parse_metrics, query
from fundament_host.backup_engines import cli as program
from fundament_host.backup_engines import reprovision
from fundament_host.backup_engines import restic_engine as engine
from fundament_host.backup_engines import zfs_send as backup_zfs_send

ROOT = pathlib.Path(__file__).resolve().parents[2]
TARGET = "restic:f_store"
SUMMARY = (
    json.dumps({"message_type": "summary", "data_added_packed": 512, "snapshot_id": "0d1e2f"})
    + "\n"
)
LISTED = [
    {
        "id": "aaaa1111" * 8,
        "short_id": "aaaa1111",
        "hostname": "kit-host",
        "time": "2026-10-07T03:00:12.5+02:00",
        "tags": ["tank/data/a"],
        "paths": ["/mnt/restic-snap/tank/data/a"],
        "summary": {"total_bytes_processed": 11088781312, "data_added": 19608371},
    },  # restic 0.17+ stores it
    {
        "id": "bbbb2222" * 8,
        "short_id": "bbbb2222",
        "hostname": "kit-host",
        "time": "2026-10-07T03:04:00.1+02:00",
        "tags": ["tank/data/b"],
        "paths": ["/mnt/restic-snap/tank/data/b"],
    },
]  # an older writer: no summary


class Site:
    """A host with one declared backup: two datasets, each with a snapshot,
    and a repository."""

    def __init__(self, tmp_path, monkeypatch):
        self.dir = tmp_path
        self.mnt = tmp_path / "mnt"
        self.ledger = tmp_path / "pairs.prom"
        self.answers = {
            "zfs": {
                "snapshot": {"out": "tank/x@autosnap_1\n"},
                "-r": {"out": "tank/data/a\ntank/data/b\n"},
            },
            "restic": {
                "version": {"out": "restic 0.18.0 compiled\n"},
                "unlock": {},
                "cat": {},
                "backup": {"out": SUMMARY},
                "forget": {"out": "kept 3\n"},
                "snapshots": {"out": json.dumps(LISTED)},
                "restore": {},
                "check": {},
                "mount": {"sleep": 60},
            },
            "mount": {"-t": {}},
            "umount": {"*": {}},
        }
        self.entry = {
            "engine": "restic",
            "source": {"zfs": ["tank/data"]},
            "target": TARGET,
            "writer": True,
            "repository": "sftp:f_store@host:/repo",
            "password_file": "/root/backup.secret",
            "sftp_command": "",
            "repo_lock": str(tmp_path / "repo.lock"),
            "group_lock": str(tmp_path / "group.lock"),
            "lock_wait_sec": 0.3,
            "read_lock_wait_sec": 0.3,
            "dataset_timeout_sec": 60,
            "upload_limit_kib": 0,
            "limit_start_hour": 8,
            "limit_end_hour": 22,
            "ledger_file": str(self.ledger),
            "check_file": str(tmp_path / "check.prom"),
            "scratch_dir": str(tmp_path / "scratch"),
            "prune": {
                "keep": {"within": "7d", "daily": 186},
                "max_repack": "50G",
                "timeout_sec": 60,
                "lock_wait_sec": 0.3,
            },
            "check": {"read_groups": 12, "timeout_sec": 60, "lock_wait_sec": 0.3},
            "verify": {
                "datasets": 8,
                "timeout_sec": 60,
                "lock_wait_sec": 0.3,
                "log_file": str(tmp_path / "tests.log"),
                "scratch_dir": str(tmp_path / "scratch"),
                "exporter_command": "",
            },
            "mount_root": str(self.mnt),
            "browse_root": str(tmp_path / "browse"),
            "command_timeout_sec": 10,
        }
        monkeypatch.setenv("FUNDAMENT_BACKUP_SETTINGS", str(tmp_path / "settings.json"))
        monkeypatch.setattr(engine, "MOUNTS", str(tmp_path / "mounts"))
        monkeypatch.setattr(engine, "YIELD_SEC", 0)
        (tmp_path / "mounts").write_text("")

    def write(self):
        for name in self.answers:
            self.entry[name + "_command"] = fake(self.dir / name, self.answers[name])
        (self.dir / "settings.json").write_text(json.dumps({"backups": {"offsite": self.entry}}))

    def run(self, verb, *rest):
        self.write()
        return program.main([verb, "offsite", *rest])

    def ran(self, name, word=None):
        return [
            argv for argv, _env, _when in calls(self.dir / name) if word is None or word in argv
        ]

    def pairs(self, family=backup.LAST_SUCCESS):
        return {
            m.labels["source"]: m.value
            for m in parse_metrics(self.ledger.read_text())
            if m.name == family and m.value is not None
        }


@pytest.fixture
def site(tmp_path, monkeypatch):
    return Site(tmp_path, monkeypatch)


def short_deadline(monkeypatch, binary, word, seconds=0.5):
    """Only the call of `binary` carrying `word` gets the short deadline: every
    other stand-in pays an interpreter start, which under load outlasts it. A
    stand-in is `<binary>/fake`: its directory, not its file, names the binary."""
    real = query.run

    def run(argv, *, timeout, **rest):
        hung = pathlib.Path(argv[0]).parent.name == binary and word in argv[1:]
        return real(argv, timeout=seconds if hung else timeout, **rest)

    monkeypatch.setattr(query, "run", run)


# --- run -------------------------------------------------------------------------


def test_a_run_backs_every_dataset_up_from_its_newest_snapshot(site):
    (site.dir / "mounts").write_text(
        f"tank/x@old {site.mnt}/tank/data/a zfs ro 0 0\nproc /proc proc rw 0 0\n"
    )
    excludes = site.mnt / "tank/data/a/.backup_excludes"
    excludes.parent.mkdir(parents=True)
    excludes.write_text("cache\n")
    began = time.time()
    assert site.run("run") == 0
    assert [argv[-1] for argv in site.ran("restic")] == [
        "version",
        "unlock",
        "config",
        f"{site.mnt}/tank/data/a",
        f"{site.mnt}/tank/data/b",
    ]
    first, second = site.ran("restic", "backup")
    assert first[first.index("--tag") + 1] == "tank/data/a" and first[
        first.index("--exclude-file") + 1
    ] == str(excludes)
    assert (
        "snap:autosnap_1" in first
    )  # the copy says which snapshot it was read from: `verify` compares against it
    assert "--exclude-file" not in second and "--limit-upload" not in second
    assert site.ran("mount")[0] == [
        "-t",
        "zfs",
        "-o",
        "ro",
        "tank/x@autosnap_1",
        f"{site.mnt}/tank/data/a",
    ]
    # the mount a killed run left goes first; then each dataset's own
    assert [argv[0] for argv in site.ran("umount")] == [
        f"{site.mnt}/tank/data/{name}" for name in "aab"
    ]
    assert not (site.mnt / "tank/data/b").exists()
    assert set(site.pairs()) == {"tank/data/a", "tank/data/b"} and min(
        site.pairs().values()
    ) >= int(began)
    assert pathlib.Path(site.entry["group_lock"]).read_text() == ""


def test_a_tree_is_read_live_beside_the_datasets_and_a_missing_one_fails(site, tmp_path):
    """A tree source: its own path, its own tag, no snapshot, no mount."""
    tree = tmp_path / "etc-x"
    tree.mkdir()
    (tree / ".backup_excludes").write_text("cache\n")
    site.entry["source"] = {"tree": [str(tree), str(tmp_path / "gone")]}
    assert site.run("run") == 1
    (backed,) = site.ran("restic", "backup")
    assert backed[-1] == str(tree) and backed[backed.index("--tag") + 1] == str(tree)
    assert not [w for w in backed if w.startswith("snap:")]
    assert backed[backed.index("--exclude-file") + 1] == str(tree / ".backup_excludes")
    assert site.ran("zfs") == [] and site.ran("mount") == []
    assert set(site.pairs()) == {str(tree)}


def test_a_dataset_that_fails_keeps_its_series_and_fails_the_run(site, caplog):
    old = backup.ledger(str(site.ledger))
    for source in ("tank/data/b", "tank/data/destroyed"):
        old.succeeded(source, TARGET, 1000, 0)
    old.succeeded("tank/data/a", "restic:an_account_since_renamed", 1000, 0)
    old.write()
    said = (
        "".join(f"error: file {n} unreadable\n" for n in range(40))
        + "Fatal: unable to save snapshot\n"
    )
    site.answers["restic"] = {
        f"{site.mnt}/tank/data/b": {"rc": 1, "err": said},
        **site.answers["restic"],
    }
    assert site.run("run") == 1
    pairs = site.pairs()
    assert pairs["tank/data/b"] == 1000 and pairs["tank/data/a"] > 1000  # b ages, a is fresh
    # what restic said last is what the journal keeps
    assert (
        "tank/data/b: restic: Fatal: unable to save snapshot" in caplog.text
        and "file 0 unreadable" not in caplog.text
    )
    # a destroyed dataset and a target that is no longer declared are retired, because the listing
    # answered
    assert sorted(
        (m.labels["source"], m.labels["target"])
        for m in parse_metrics(site.ledger.read_text())
        if m.name == backup.LAST_SUCCESS
    ) == [("tank/data/a", TARGET), ("tank/data/b", TARGET)]


@pytest.mark.parametrize(
    "broken", ["zfs-hangs", "no-source", "no-entry", "no-repository", "no-snapshot"]
)
def test_a_run_that_backs_up_nothing_is_never_green(site, broken, monkeypatch):
    old = backup.ledger(str(site.ledger))
    old.succeeded("tank/data/a", TARGET, 1000, 0)
    old.write()
    if broken == "zfs-hangs":
        site.answers["zfs"]["-r"] = {"sleep": 30}
        short_deadline(monkeypatch, "zfs", "-r")
    elif broken == "no-source":
        site.entry["source"] = {"zfs": []}
    elif broken == "no-repository":
        site.answers["restic"]["cat"] = {"rc": 10}
        (site.dir / "mounts").write_text(f"tank/x@old {site.mnt}/tank/data/a zfs ro 0 0\n")
    elif broken == "no-snapshot":
        site.answers["zfs"]["snapshot"] = {"out": ""}
    site.write()
    if broken == "no-entry":
        (site.dir / "settings.json").write_text("{}")
    assert program.main(["run", "offsite"]) == 1
    assert site.ran("restic", "backup") == [] and site.ran("restic", "init") == []
    assert site.pairs()["tank/data/a"] == 1000  # a listing that did not answer retires nothing
    if (
        broken == "no-repository"
    ):  # a mount a killed run left does not wait for a repository that cannot be asked
        assert site.ran("umount") == [[f"{site.mnt}/tank/data/a"]]
        # and a dataset that was never backed up has now failed once: it ages, though the run
        # reached no dataset
        assert set(site.pairs(backup.FIRST_ATTEMPT)) == {"tank/data/b"}
    if (
        broken == "no-snapshot"
    ):  # never backed up, and no sentinel says it was: it ages from its first attempt
        assert set(site.pairs(backup.FIRST_ATTEMPT)) == {"tank/data/b"}


def test_a_ledger_that_cannot_be_written_fails_the_run_in_one_line(site, caplog):
    """A traceback reaches the journal without a priority, and
    `journalctl -p err` is where a failed backup is looked for."""
    site.entry["ledger_file"] = str(site.dir / "no-such-directory" / "pairs.prom")
    assert site.run("run") == 1
    assert (
        "no-such-directory" in caplog.records[-1].getMessage()
        and caplog.records[-1].levelname == "ERROR"
    )
    fundament_host.lock(site.entry["repo_lock"], wait_sec=0).release()


@pytest.mark.parametrize(
    "verb,held,expected",
    [
        ("run", "group_lock", fundament_host.EXIT_BUSY),
        ("run", "repo_lock", fundament_host.EXIT_BUSY),
        ("prune", "repo_lock", fundament_host.EXIT_BUSY),
        ("check", "repo_lock", fundament_host.EXIT_BUSY),
        ("snapshots", "repo_lock", fundament_host.EXIT_BUSY),
        ("prune", "group_lock", 0),
    ],
)  # the prune never costs a USB run, nor the other way round
def test_a_lock_that_is_not_had_fails_the_verb_and_is_never_a_skip(site, verb, held, expected):
    with fundament_host.lock(site.entry[held], wait_sec=0):
        assert site.run(verb) == expected
    assert [
        argv[0] for argv in site.ran("restic") if argv[0] in ("backup", "check", "snapshots")
    ] == []
    assert bool(site.ran("restic", "forget")) == (expected == 0)


def test_the_usb_run_gets_the_group_lock_between_two_datasets(site, monkeypatch):
    """The incident: one lock held for the whole upload, every night."""
    monkeypatch.setattr(engine, "YIELD_SEC", 1.5)
    site.answers["restic"]["backup"] = {"out": SUMMARY, "sleep": 1}
    got = []

    def usb_run():
        until = time.time() + 30
        while (
            not site.ran("restic", "backup") and time.time() < until
        ):  # until the first dataset is being uploaded
            time.sleep(0.05)
        with fundament_host.lock(site.entry["group_lock"], wait_sec=30):
            got.append(time.time())

    waiter = threading.Thread(target=usb_run)
    waiter.start()
    assert site.run("run") == 0
    waiter.join()
    first, second = [when for argv, _env, when in calls(site.dir / "restic") if "backup" in argv]
    assert first < got[0] < second


def test_a_run_that_is_terminated_unmounts_and_gives_the_locks_up(site):
    site.answers["restic"]["backup"] = {"sleep": 60}
    site.write()
    child = subprocess.Popen(
        [sys.executable, "-m", "fundament_host.backup_engines.cli", "run", "offsite"],
        stderr=subprocess.PIPE,
        text=True,
        env={
            **os.environ,
            "PYTHONPATH": str(ROOT / "host"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "FUNDAMENT_BACKUP_SETTINGS": str(site.dir / "settings.json"),
        },
    )
    until = time.time() + 30
    while not site.ran("restic", "backup") and time.time() < until:
        time.sleep(0.1)
    child.send_signal(signal.SIGTERM)
    assert child.wait(timeout=30) == 1
    assert (
        "<3>SIGTERM" in child.stderr.read()
    )  # at a priority: `journalctl -p err` shows the run was stopped
    assert site.ran("umount")[-1] == [f"{site.mnt}/tank/data/a"]
    for name in ("group_lock", "repo_lock"):
        fundament_host.lock(site.entry[name], wait_sec=0).release()


@pytest.mark.parametrize("hour,limit", [(7, 0), (8, 300), (21, 300), (22, 0)])
def test_the_upload_is_throttled_inside_the_daytime_window_only(monkeypatch, hour, limit):
    monkeypatch.setattr(
        engine.time, "localtime", lambda: time.struct_time((2026, 10, 7, hour, 0, 0, 2, 280, 1))
    )
    assert (
        engine.upload_limit(
            {"upload_limit_kib": "300", "limit_start_hour": "8", "limit_end_hour": "22"}
        )
        == limit
    )


# --- the program around the engine -------------------------------------------------


def test_an_entry_that_lacks_a_setting_is_refused_by_name(site, caplog):
    del site.entry["dataset_timeout_sec"], site.entry["repo_lock"]
    assert site.run("run") == 1 and site.ran("restic") == []
    assert "lacks repo_lock, dataset_timeout_sec for offsite" in caplog.text


def test_an_instance_that_is_not_the_writer_cannot_write_even_by_hand(site, caplog):
    """Two instances of a service share one repository. The one that is not
    the writer - a rehearsal, the old VM - must not put its dump at the head
    of the live one's snapshots, whoever types the command."""
    site.entry["writer"] = False
    assert site.run("run") == 1 and site.run("prune") == 1 and site.run("unlock") == 1
    assert site.ran("restic") == [] and "is not the writer of restic:f_store" in caplog.text
    assert site.run("snapshots") == 0  # reading is what such an instance is for


def test_a_crash_is_one_line_at_a_priority_before_its_traceback(site, caplog):
    site.entry["lock_wait_sec"] = "soon"
    with pytest.raises(ValueError):
        site.run("run")
    assert caplog.records[-1].levelname == "ERROR" and caplog.records[-1].getMessage().startswith(
        "crashed: ValueError"
    )


# --- prune, check ----------------------------------------------------------------


@pytest.mark.parametrize("rest,flags", [([], []), (["--dry-run"], ["--dry-run"])])
def test_the_prune_unlocks_then_forgets_by_the_policy_under_its_cap(site, rest, flags):
    assert site.run("prune", *rest) == 0
    # the unlock comes first, and a dry run changes nothing, a stale lock included
    assert [call[0] for call in site.ran("restic")] == [
        "version",
        *([] if rest else ["unlock"]),
        "forget",
    ]
    assert site.ran("restic", "forget")[0] == [
        "forget",
        "--host",
        os.uname().nodename,
        "--keep-within",
        "7d",
        "--keep-daily",
        "186",
        "--prune",
        *flags,
        "--max-repack-size",
        "50G",
    ]
    site.entry["prune"] = None
    assert (
        site.run("prune") == 1 and len(site.ran("restic", "forget")) == 1
    )  # never forget without a policy


@pytest.mark.parametrize(
    "answer,ok",
    [
        ({}, 1),
        ({"rc": 1, "err": "error: pack 1f2e not found\nFatal: repository contains errors\n"}, 0),
    ],
)
def test_a_check_publishes_how_it_went_whichever_way_it_went(site, answer, ok):
    """The announcement of a completed check is a rule over these series and
    nothing else, so a failed check has to publish as well."""
    site.answers["restic"]["check"] = answer
    assert site.run("check") == (0 if ok else 1)
    assert site.ran("restic", "check")[0][:2] == ["check", "--read-data-subset"]
    said = {m.name: m for m in parse_metrics(pathlib.Path(site.entry["check_file"]).read_text())}
    assert said["fundament_backup_check_last_success"].value == ok
    assert said["fundament_backup_check_errors"].value == (0 if ok else 2)
    assert said["fundament_backup_check_last_run_timestamp_seconds"].value >= time.time() - 60
    assert said["fundament_backup_check_duration_seconds"].labels == {
        "backup": "offsite",
        "target": TARGET,
    }


def test_twelve_monthly_checks_read_the_repository_whole(site, monkeypatch):
    """restic's n/t reads group n, always the same packs: a fixed 1/12 read
    one twelfth for ever and called the target sound each month."""
    asked = set()
    for month in range(1, 13):
        monkeypatch.setattr(
            engine.datetime,
            "date",
            type(
                "Then",
                (datetime.date,),
                {"today": classmethod(lambda cls, month=month: cls(2027, month, 1))},
            ),
        )
        assert site.run("check") == 0
        asked.add(site.ran("restic", "check")[-1][-1])
    assert asked == {f"{n}/12" for n in range(1, 13)}


# --- snapshots, restore, mount -------------------------------------------------------


def test_snapshots_lists_what_the_target_holds(site, capsys):
    assert site.run("snapshots") == 0
    assert (
        capsys.readouterr().out.splitlines()
        == [  # size of the source and what the run added, where the snapshot knows
            "aaaa1111 2026-10-07T03:00:12 kit-host  10.3 GiB  18.7 MiB tank/data/a "
            "/mnt/restic-snap/tank/data/a",
            "bbbb2222 2026-10-07T03:04:00 kit-host         -         - tank/data/b "
            "/mnt/restic-snap/tank/data/b",
        ]
    )


def test_a_restore_goes_into_an_empty_directory_and_nowhere_else(site, tmp_path, caplog):
    into, stored = tmp_path / "out", "/mnt/restic-snap/tank/data/b"
    site.answers["restic"]["restore"] = {"write": {f"{into}{stored}/etc/passwd": "root:x:0\n"}}
    assert site.run("restore", "bbbb", "etc/passwd", "--into", str(into)) == 0
    # a path inside the snapshot is taken relative to the tree the snapshot holds, or as the
    # snapshot stores it
    assert site.ran("restic", "restore")[0] == [
        "restore",
        "bbbb2222" * 8,
        "--target",
        str(into),
        "--include",
        f"{stored}/etc/passwd",
    ]
    assert site.run("restore", "bbbb", "--into", str(into)) == 1  # never over what is there
    (tmp_path / "link").symlink_to(tmp_path / "elsewhere")
    for refused in (
        ["cccc"],  # an id the target does not hold
        ["bbbb", "../a/etc/passwd"],  # out of the snapshot
        ["bbbb", "/etc/passwd"],
    ):  # not a path the snapshot stores
        assert site.run("restore", *refused, "--into", str(tmp_path / "other")) == 1
    assert (
        site.run("restore", "bbbb", "--into", str(tmp_path / "link")) == 1
    )  # a symlink is not a new directory
    assert len(site.ran("restic", "restore")) == 1
    # restic ends well when a path matches nothing; a mistyped path must not read as a restore
    site.answers["restic"]["restore"] = {}
    assert site.run("restore", "bbbb", "etc/pasword", "--into", str(tmp_path / "typo")) == 1
    assert "is not in snapshot bbbb2222" in caplog.text
    # --include is a pattern to restic: a path with a glob character in it is escaped, or it
    # matches nothing
    odd = "docs/[Content_Types].xml"
    site.answers["restic"]["restore"] = {"write": {f"{tmp_path}/odd{stored}/{odd}": "<x/>"}}
    assert site.run("restore", "bbbb", odd, "--into", str(tmp_path / "odd")) == 0
    assert site.ran("restic", "restore")[-1][-1] == f"{stored}/docs/\\[Content_Types].xml"


def test_a_restore_that_meets_its_deadline_says_so_and_what_is_left(site, tmp_path, caplog):
    site.answers["restic"]["restore"] = {"sleep": 30}
    assert site.run("restore", "bbbb", "--into", str(tmp_path / "out"), "--hours", "0.0002") == 1
    assert "the deadline of 0.0002h ended the restore" in caplog.text and "--hours" in caplog.text


def test_a_mount_ends_by_itself_and_gives_the_target_back(site):
    """It holds the repository lock: a forgotten one must not hold a run for
    ever. And restic killed at the lifetime cannot unmount: the endpoint it
    leaves answers no stat, so the mount table is what is asked."""
    at = site.dir / "browse" / "offsite"
    (site.dir / "mounts").write_text(f"restic {at} fuse ro 0 0\n")
    began = time.monotonic()
    assert (
        site.run("mount", "--hours", "0.0003", "--at", f"{at}/") == 0
    )  # typed with a slash the mount table does not have
    assert time.monotonic() - began < 20
    assert site.ran("restic", "mount")[0] == ["mount", str(at)]
    assert site.ran("umount") == [[str(at)]]
    fundament_host.lock(site.entry["repo_lock"], wait_sec=0).release()
    # `unmount` is umount as root of a typed path: only what restic mounted
    (site.dir / "mounts").write_text(f"tank/data /tank/data zfs rw 0 0\nrestic {at} fuse ro 0 0\n")
    assert site.run("unmount", "--at", "/tank/data") == 1 and site.run("unmount") == 0
    assert site.ran("umount") == [[str(at)], [str(at)]]
    (site.dir / "holds-something").mkdir()
    (site.dir / "holds-something" / "file").write_text("x")
    assert (
        site.run("mount", "--at", str(site.dir / "holds-something")) == 1
    )  # it would hide what is there


# --- verify --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "case,line,code",
    [
        ("matches", "| ok | 1 verified, 0 failed, 1 skipped", 0),
        (
            "differs",
            "| fail | 0 verified, 1 failed, 1 skipped - nothing was verified - tank/data/a: "
            "checksum mismatch",
            1,
        ),
        ("not-in-the-target", "| fail | 0 verified, 2 failed, 0 skipped - nothing was verified", 1),
        ("zfs-hangs", None, 1),
    ],
)
def test_verify_takes_a_file_out_of_the_target_and_never_claims_a_test_it_did_not_make(
    site, case, line, code, monkeypatch
):
    """A line in the log disarms RestoreTestOverdue for a quarter, so a run
    that could attempt nothing writes none."""
    held = site.dir / "tank-a" / ".zfs" / "snapshot" / "autosnap_1"
    held.mkdir(parents=True)
    (held / "payload.txt").write_text("the byte-for-byte proof\n")
    stored = [
        {**LISTED[0], "tags": ["tank/data/a", "snap:autosnap_1"]},
        LISTED[1],
    ]  # b predates the snapshot tag
    restored = site.dir / "scratch" / "verify-offsite" / "mnt/restic-snap/tank/data/a/payload.txt"
    site.answers["zfs"] = {"get": {"out": f"{site.dir}/tank-a\n"}, **site.answers["zfs"]}
    site.answers["restic"]["snapshots"] = {
        "out": json.dumps([] if case == "not-in-the-target" else stored)
    }
    site.answers["restic"]["restore"] = {
        "write": {str(restored): "the byte-for-byte proof\n" if case == "matches" else "rot\n"}
    }
    if case == "zfs-hangs":
        site.answers["zfs"]["-r"] = {"sleep": 30}
        short_deadline(monkeypatch, "zfs", "-r")
    assert site.run("verify") == code
    log = pathlib.Path(site.entry["verify"]["log_file"])
    if line is None:
        assert not log.exists()
    else:
        assert (
            f"auto: sha256 round-trip out of {TARGET} " in log.read_text()
            and line in log.read_text()
        )
        assert not (site.dir / "scratch" / "verify-offsite").exists()


# --- a dump as the source ---------------------------------------------------------------


@pytest.fixture
def service(site):
    """The entry of a cloud service: one file its own command writes."""
    dump = site.dir / "dump" / "db.sql"
    site.entry.update(
        group_lock=None,
        source={
            "dump": {
                "command": "printf 'the dump\\n-- PostgreSQL database dump complete\\n'",
                "directory": False,
                "path": str(dump),
                "guard": str(site.dir / "initialized"),
            }
        },
    )
    site.entry["verify"]["list_command"] = "grep -q 'dump complete' {path}"
    site.dump = dump
    return site


@pytest.mark.parametrize(
    "case,code",
    [
        ("initialized", 0),
        ("never-initialized", 1),
        ("directory", 0),
        ("dump-fails", 1),
        ("dump-writes-nothing", 1),
        ("restic-fails", 1),
    ],
)
def test_a_dump_is_backed_up_only_from_an_initialized_instance_and_kept_until_it_is_safe(
    service, case, code, caplog
):
    """An instance that was never restored would ship an empty dump as the
    newest snapshot of the repository that holds the real one."""
    if case != "never-initialized":
        pathlib.Path(service.entry["source"]["dump"]["guard"]).touch()
    if case == "directory":  # the command is given the path and fills it
        service.entry["source"]["dump"].update(
            command="""sh -c 'mkdir "$1" && echo row > "$1/table.dat"' fill""", directory=True
        )
    if case == "dump-fails":
        service.entry["source"]["dump"]["command"] = "exit 3"
    if (
        case == "dump-writes-nothing"
    ):  # ends well, writes elsewhere: the journal must not blame a command that exited 0
        service.entry["source"]["dump"].update(command="true", directory=True)
    if case == "restic-fails":
        service.answers["restic"]["backup"] = {"rc": 1, "err": "Fatal: unable to save snapshot"}
    assert service.run("run") == code
    backed = service.ran("restic", "backup")
    assert len(backed) == (1 if case in ("initialized", "directory", "restic-fails") else 0)
    if backed:
        assert (
            backed[0][-1] == str(service.dump)
            and backed[0][backed[0].index("--tag") + 1] == "offsite"
        )
    assert service.dump.exists() == (
        case == "restic-fails"
    )  # removed only once it is in the repository
    assert service.ran("restic", "init") == []
    if case == "dump-writes-nothing":
        assert "ended well and left no file" in caplog.text and "exited 0" not in caplog.text
    # every way of not backing up is a failed pair, the instance that was never initialized included
    family = backup.LAST_SUCCESS if code == 0 else backup.FIRST_ATTEMPT
    assert set(service.pairs(family)) == {str(service.dump)}
    if (
        case == "restic-fails"
    ):  # a dump is the service's whole data: its directory and the file are root's alone
        assert (
            service.dump.stat().st_mode & 0o077 == 0
            and service.dump.parent.stat().st_mode & 0o077 == 0
        )


@pytest.mark.parametrize(
    "restored,line",
    [
        ("the dump\n-- PostgreSQL database dump complete\n", "| ok | 1 verified"),
        ("truncated", "| fail | 0 verified, 1 failed"),
    ],
)
def test_a_dump_is_verified_by_restoring_it_and_reading_it(service, restored, line):
    """There is no original to compare a dump with; that it can be read is
    what a restore of it needs. The newest dump is the newest instant, not
    the newest string: restic writes local time, and the offset changes."""
    stored = {
        **LISTED[0],
        "tags": ["offsite"],
        "time": "2026-10-25T02:30:00+02:00",
    }  # 00:30Z, the older
    newer = {**LISTED[1], "tags": ["offsite"], "time": "2026-10-25T02:10:00+01:00"}  # 01:10Z
    where = service.dir / "scratch" / "verify-offsite" / str(service.dump).lstrip("/")
    service.answers["restic"]["snapshots"] = {"out": json.dumps([newer, stored])}
    service.answers["restic"]["restore"] = {"write": {str(where): restored}}
    assert service.run("verify") == (0 if "ok" in line else 1)
    assert service.ran("restic", "restore")[0][1] == newer["id"]
    said = pathlib.Path(service.entry["verify"]["log_file"]).read_text()
    assert f"auto: restored and listed out of {TARGET} " in said and line in said


# --- the zfs_send engine: the USB drives ---------------------------------------------------

POOLS = "backup_store_01"
SCRUBBED = "  scan: scrub repaired 0B in 04:12:33 with 0 errors on Sun Jul  6 07:12:33 2026\n"
USB_TARGET = "zpool_class:backup_store_"


@pytest.fixture
def drives(site):
    """The `usb` entry: a class of pools, of which one is attached."""
    site.pool = lambda names: site.answers["zpool"].update(
        {
            "list": {"out": "".join(name + "\n" for name in names)},
            "*": {"out": "".join(f"   pool: {name}\n" for name in names)},
        }
    )
    site.answers.update(
        zpool={
            "-N": {},
            "health": {"out": "ONLINE\n"},
            "export": {},
            "wait": {},
            "-s": {},
            "scrub": {},
            "status": {"out": SCRUBBED},
        },
        syncoid={"*": {}},
        sanoid={"*": {}},
        cp={"*": {}},
        status_exporter={"*": {}},
    )
    site.answers["zfs"] = {
        "load-key": {},
        "get": {"out": f"{site.dir}/tank-a\n"},
        **site.answers["zfs"],
    }
    del site.answers["restic"]
    site.pool([POOLS])
    site.entry = {
        "engine": "zfs_send",
        "source": {"zfs": ["tank/data"]},
        "target": USB_TARGET,
        "pool_prefix": "backup_store_",
        "writer": True,
        "pool_lock": str(site.dir / "pool.lock"),
        "group_lock": str(site.dir / "group.lock"),
        "lock_wait_sec": 0.3,
        "read_lock_wait_sec": 0.3,
        "sync_timeout_sec": 60,
        "ledger_file": str(site.ledger),
        "check_file": str(site.dir / "check.prom"),
        "scrub_file": str(site.dir / "scrub.prom"),
        "scratch_dir": str(site.dir / "scratch"),
        "command_timeout_sec": 10,
        "check": {"timeout_sec": 5, "lock_wait_sec": 0.3},
        "verify": {
            "datasets": 8,
            "timeout_sec": 60,
            "lock_wait_sec": 0.3,
            "log_file": str(site.dir / "tests.log"),
            "exporter_command": "",
        },
    }
    return site


@pytest.mark.parametrize(
    "attached,failing,code,fresh",
    [
        ([POOLS], [], 0, True),
        (
            [POOLS, "backup_store_02"],
            ["backup_store_02/data"],
            0,
            True,
        ),  # one drive took it: that is a backup
        ([POOLS, "backup_store_02"], ["-r"], 1, False),  # none did
        ([], [], 1, False),  # no drive attached is a failure, and it ages
    ],
    ids=["one-drive", "the-second-drive-fails", "every-sync-fails", "no-drive"],
)
def test_a_usb_run_backs_up_to_whichever_drive_is_attached_and_exports_every_pool(
    drives, attached, failing, code, fresh
):
    """A pool left imported is the failure this engine must not create."""
    drives.pool(attached)
    drives.answers["syncoid"] = {
        **{word: {"rc": 1, "err": "cannot receive"} for word in failing},
        "*": {},
    }
    assert drives.run("run") == code
    assert [argv[-2:] for argv in drives.ran("syncoid")] == [
        ["tank/data", pool + "/data"] for pool in attached
    ]
    assert sorted(argv[-1] for argv in drives.ran("zpool", "export")) == sorted(attached)
    assert all(
        "-a" not in argv for argv in drives.ran("zpool", "-N")
    )  # by name: a foreign disk is not ours to import
    family = backup.LAST_SUCCESS if fresh else backup.FIRST_ATTEMPT
    assert set(drives.pairs(family)) == {"tank/data/a", "tank/data/b"}
    # freshness is the class's, never a pool's: a drive away on rotation ages into nothing
    assert {
        m.labels["target"] for m in parse_metrics(drives.ledger.read_text()) if m.value is not None
    } == {USB_TARGET}
    # the status collector is refreshed once the pools are gone, so they leave its file at once
    exported = [when for argv, _env, when in calls(drives.dir / "zpool") if "export" in argv]
    assert all(
        when > max(exported, default=0)
        for _argv, _env, when in calls(drives.dir / "status_exporter")
    )
    assert len(calls(drives.dir / "status_exporter")) == 1


@pytest.mark.parametrize(
    "ended_by", [signal.SIGTERM, signal.SIGHUP]
)  # HUP: the SSH session of a verb typed by hand dropped
def test_a_usb_run_that_is_stopped_exports_its_pool_and_keeps_what_reached_a_drive(
    drives, ended_by
):
    drives.entry["source"] = {"zfs": ["tank/data", "tank/more"]}
    drives.answers["zfs"] = {"tank/more": {"out": "tank/more/c\n"}, **drives.answers["zfs"]}
    drives.answers["syncoid"] = {"tank/more": {"sleep": 60}, "*": {}}
    drives.write()
    child = subprocess.Popen(
        [sys.executable, "-m", "fundament_host.backup_engines.cli", "run", "offsite"],
        stderr=subprocess.PIPE,
        text=True,
        env={
            **os.environ,
            "PYTHONPATH": str(ROOT / "host"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "FUNDAMENT_BACKUP_SETTINGS": str(drives.dir / "settings.json"),
        },
    )
    until = time.time() + 30
    while len(drives.ran("syncoid")) < 2 and time.time() < until:
        time.sleep(0.1)
    child.send_signal(ended_by)
    assert child.wait(timeout=30) == 1
    assert drives.ran("zpool", "export") == [["export", POOLS]]
    for name in ("pool_lock", "group_lock"):
        fundament_host.lock(drives.entry[name], wait_sec=0).release()
    # the first root reached the drive before the stop, and the ledger says so; the second is a
    # failed pair
    assert set(drives.pairs()) == {"tank/data/a", "tank/data/b"} and set(
        drives.pairs(backup.FIRST_ATTEMPT)
    ) == {"tank/more/c"}


@pytest.mark.parametrize(
    "broken,said",
    [
        ("suspended", "is imported and not ONLINE: not exported"),
        ("listing-hangs", "import: timed out"),
    ],
)
def test_a_pool_that_cannot_be_asked_or_exported_is_said_and_not_guessed(
    drives, caplog, broken, said, monkeypatch
):
    """An export of a suspended pool blocks in the kernel; and a listing that
    hung is not "no drive attached"."""
    if broken == "suspended":
        drives.answers["zpool"]["health"] = {"out": "SUSPENDED\n"}
    else:
        drives.answers["zpool"]["*"] = {"sleep": 30}
        short_deadline(monkeypatch, "zpool", "import")
    assert drives.run("run") == 1
    assert said in caplog.text and drives.ran("syncoid") == []
    assert bool(drives.ran("zpool", "export")) == (
        broken == "listing-hangs"
    )  # what is found imported and ONLINE still goes


@pytest.mark.parametrize("finishes", [True, False])
def test_a_scrub_is_cancelled_at_its_deadline_and_the_pool_keeps_the_completion_it_had(
    drives, finishes, monkeypatch
):
    """A paused scrub survives the export and nothing resumes it; and a pool
    whose scrub was cancelled must age into the overdue alert, not vanish.
    The check's deadline also pays every stand-in's interpreter start, so it is
    one no load reaches; the hung wait alone ends at a short one, long before
    its stand-in would answer."""
    pathlib.Path(drives.entry["scrub_file"]).write_text(
        "# HELP zfs_pool_last_scrub_timestamp x\n# TYPE zfs_pool_last_scrub_timestamp gauge\n"
        f'zfs_pool_last_scrub_timestamp{{pool="{POOLS}"}} 1000\n'
    )
    drives.entry["check"]["timeout_sec"] = 3600
    drives.answers["zpool"]["wait"] = {} if finishes else {"sleep": 30}
    if not finishes:
        short_deadline(monkeypatch, "zpool", "wait")
    assert drives.run("check") == (0 if finishes else 1)
    assert bool(drives.ran("zpool", "-s")) == (not finishes) and drives.ran("zpool", "export") == [
        ["export", POOLS]
    ]
    scrubbed = {
        m.name: m.value
        for m in parse_metrics(pathlib.Path(drives.entry["scrub_file"]).read_text())
        if m.value is not None
    }
    assert (scrubbed["zfs_pool_last_scrub_timestamp"] > 1000) == finishes
    checked = {
        m.name: m.value for m in parse_metrics(pathlib.Path(drives.entry["check_file"]).read_text())
    }
    assert checked["fundament_backup_check_last_success"] == int(finishes)
    assert (
        backup_zfs_send._scrubbed("scan: scrub repaired 0B in 1h with 0 errors on some day\n")
        is None
    )  # a date it cannot read is no crash


def test_a_pool_that_stayed_imported_is_not_published_by_two_files(drives):
    """While it is imported the status collector publishes the pool; the same
    series from two textfiles is one node_exporter has to choose between."""
    drives.answers["zpool"]["export"] = {"rc": 1, "err": "pool is busy"}
    assert drives.run("check") == 0
    assert [
        m
        for m in parse_metrics(pathlib.Path(drives.entry["scrub_file"]).read_text())
        if m.value is not None
    ] == []
    exporter = (
        ROOT / "collections/ansible_collections/fundament/storage/roles/backup"
        / "templates/zfs-backup-exporter.sh.j2"
    ).read_text()
    for family, text in backup_zfs_send.SCRUB_HELP.items():
        assert (
            f"# HELP {family} {text}" in exporter
        )  # one HELP per family, or node_exporter reports the file
        assert f"""'$1 !~ own {{printf "{family}""" in exporter


def test_reading_a_usb_target_names_one_pool_and_writes_into_no_live_dataset(
    drives, capsys, caplog
):
    drives.pool([POOLS, "backup_store_02"])
    drives.answers["zfs"]["snapshot"] = {"out": f"{POOLS}/data/a@autosnap_1\n"}
    assert (
        drives.run("snapshots") == 1
    )  # two drives attached: which one is not this program's guess
    assert (
        drives.run("snapshots", "--pool", POOLS) == 0
        and capsys.readouterr().out == f"{POOLS}/data/a@autosnap_1\n"
    )
    assert all(
        "readonly=on" in argv for argv in drives.ran("zpool", "-N")
    )  # a read verb imports read-only
    snapshot = f"{POOLS}/data/a@autosnap_1"
    assert (
        drives.run("restore", snapshot) == 1
        and drives.run("restore", snapshot, "--into", "x", "--as-dataset", "y") == 1
    )
    drives.answers["zfs"] = {"tank/restore/a": {"out": "tank/restore/a\n"}, **drives.answers["zfs"]}
    assert (
        drives.run("restore", snapshot, "--as-dataset", "tank/restore/a") == 1
    )  # it exists: never over a dataset
    assert (
        drives.run("restore", snapshot, "--as-dataset", "tank/data/a-back") == 1
    )  # a child of a root this backup reads
    tree = drives.dir / "scratch" / "restore-offsite"
    assert drives.run("restore", snapshot, "etc", "--into", str(drives.dir / "out")) == 0
    assert drives.ran("mount")[-1] == ["-t", "zfs", "-o", "ro", snapshot, str(tree)]
    assert drives.ran("cp") == [["-a", str(tree / "etc"), str(drives.dir / "out")]]
    assert (
        drives.run("mount") == 1
    )  # a pool class is no tree, and the answer says so, not that --hours was typed
    assert "there is no tree to mount" in caplog.text and "--hours" not in caplog.text
    assert drives.run("unlock") == 1 and "holds no restic lock" in caplog.text


@pytest.mark.parametrize("typed", ["/etc/hosts", "../../etc/hosts", "way-out/hosts"])
def test_a_usb_restore_never_hands_back_the_live_file(drives, typed):
    """Joined onto the mounted snapshot, an absolute path or `..` named the
    host's own file: it was copied, and the restore reported success."""
    tree = drives.dir / "scratch" / "restore-offsite"
    tree.mkdir(parents=True)
    (tree / "way-out").symlink_to("/etc")  # a symlink in the snapshot that leads out of it
    assert (
        drives.run(
            "restore", f"{POOLS}/data/a@autosnap_1", typed, "--into", str(drives.dir / "out")
        )
        == 1
    )
    assert drives.ran("cp") == [] and drives.ran("zpool", "export") == [["export", POOLS]]


def test_a_usb_copy_is_verified_against_the_same_snapshot_on_the_source(drives):
    held = drives.dir / "tank-a" / ".zfs" / "snapshot" / "autosnap_1"
    held.mkdir(parents=True)
    (held / "payload.txt").write_text("the byte-for-byte proof\n")
    # syncoid's own sync snapshot is the newest on the drive and is gone from the source by the
    # next sync
    drives.answers["zfs"]["snapshot"] = {
        "out": f"{POOLS}/data/a@autosnap_1\n{POOLS}/data/a@syncoid_store_2\n"
    }
    copy = drives.dir / "scratch" / "verify-offsite"
    drives.answers["mount"] = {
        "-t": {"write": {str(copy / "payload.txt"): "the byte-for-byte proof\n"}}
    }
    assert drives.run("verify") == 0
    assert (
        f"auto: sha256 round-trip out of {USB_TARGET} | "
        in pathlib.Path(drives.entry["verify"]["log_file"]).read_text()
    )
    assert drives.ran("mount")[0][-2] == f"{POOLS}/data/a@autosnap_1"
    assert drives.ran("zpool", "export") == [["export", POOLS]]


@pytest.mark.parametrize(
    "answer,code",
    [
        ({"out": "successfully removed 1 locks\n"}, 0),
        ({"rc": 1, "err": "Fatal: unable to open repository\n"}, 1),
    ],
)
def test_unlock_removes_what_a_killed_restic_left_and_says_what_restic_said(
    site, answer, code, caplog
):
    """A dry run and the read verbs leave a stale lock alone; this is the one
    way to remove it by hand, under the local lock so no run is met."""
    site.answers["restic"]["unlock"] = answer
    assert site.run("unlock") == code
    assert site.ran("restic", "unlock") == [["unlock"]]
    assert ("successfully removed 1 locks" in caplog.text) == (code == 0)


class Terminal(io.StringIO):
    def isatty(self):
        return True


def test_a_verb_typed_at_a_terminal_shows_restics_progress_as_it_comes(site, monkeypatch):
    """restic reports progress on stderr; captured only, a prune by hand is
    an hour of silence. A unit has no terminal and keeps the journal's shape."""
    site.answers["restic"]["snapshots"]["err"] = "loading indexes...\nloading all snapshots...\n"
    shown = Terminal()
    monkeypatch.setattr(sys, "stderr", shown)
    assert site.run("snapshots") == 0
    assert "loading indexes...\nloading all snapshots...\n" in shown.getvalue()
    monkeypatch.setattr(sys, "stderr", io.StringIO())  # no terminal: nothing is echoed
    assert site.run("snapshots") == 0 and "loading" not in sys.stderr.getvalue()


def test_a_verb_refuses_an_option_its_engine_does_not_take(site):
    assert site.run("snapshots", "--pool", "backup_store_01") == 1 and site.ran("restic") == []


# --- reprovision -----------------------------------------------------------------


@pytest.fixture
def fresh(site):
    guard = site.dir / "state" / "wiki.initialized"
    site.entry.update(
        source={
            "dump": {
                "command": "dump",
                "directory": False,
                "path": str(site.dir / "d"),
                "guard": str(guard),
            }
        },
        reprovision={"stop": None, "load": None, "staging_dir": str(site.dir / "staging")},
        sftp_list=["false"],
        sftp_path="/repo",
    )
    site.guard = guard
    site.answers["restic"]["init"] = {}
    site.answers["restic"]["snapshots"] = {
        "out": json.dumps([{**LISTED[0], "tags": ["offsite"]}])
    }  # a dump is backed up under the entry's name
    return site


@pytest.mark.parametrize(
    "rc,err,state",
    [
        (0, "", "readable"),
        (10, "repository does not exist", "absent"),
        (1, "Fatal: unable to open config file: no such file", "absent"),
        (1, "no such file; ssh: permission denied", "unknown"),
        (12, "wrong password", "unknown"),
        (1, "connection refused", "unknown"),
    ],
)
def test_cannot_tell_is_never_empty(rc, err, state):
    assert reprovision.classify(rc, err) == state


def test_a_fresh_instance_on_an_unknown_repository_aborts_and_stays_fresh(fresh):
    fresh.answers["restic"]["cat"] = {"rc": 1, "err": "ssh: connection refused"}
    assert fresh.run("reprovision") == 1 and not fresh.guard.exists()


def test_a_fresh_instance_restores_loads_and_only_then_is_initialised(fresh, capsys):
    loader = fake(fresh.dir / "load", {"*": {}})
    fresh.entry["reprovision"]["load"] = loader
    leftover = fresh.dir / "staging" / "of-an-earlier-attempt"
    leftover.parent.mkdir()
    leftover.touch()
    assert fresh.run("reprovision") == 0 and fresh.guard.exists()
    assert not leftover.exists()  # a retry never loads two snapshots mixed
    assert fresh.ran("restic", "restore") and fresh.ran("load")[0] == [str(fresh.dir / "staging")]
    assert capsys.readouterr().out == "changed\n"


def test_a_lost_config_beside_surviving_files_is_no_fresh_account(fresh):
    fresh.answers["restic"]["cat"] = {"rc": 10, "err": "repository does not exist"}
    fresh.entry["sftp_list"] = [
        fake(fresh.dir / "sftp", {"*": {"out": "sftp> ls -1\ndata\nindex\n"}})
    ]
    assert fresh.run("reprovision") == 1
    assert not fresh.guard.exists() and not fresh.ran("restic", "init")


def test_a_proven_absent_repository_bootstraps_and_is_initialised_by_the_writer_only(fresh, capsys):
    fresh.answers["restic"]["cat"] = {"rc": 10, "err": "repository does not exist"}
    fresh.entry["writer"] = False
    assert (
        fresh.run("reprovision") == 0 and fresh.guard.exists() and not fresh.ran("restic", "init")
    )
    fresh.guard.unlink()
    fresh.entry["writer"] = True
    assert fresh.run("reprovision") == 0 and fresh.ran("restic", "init")


@pytest.mark.skipif(shutil.which("restic") is None, reason="restic is not on PATH")
def test_reprovision_restores_only_its_own_entrys_snapshot(tmp_path):
    repo, secret = tmp_path / "repo", tmp_path / "secret"
    secret.write_text("pw\n")
    env = {**os.environ, "RESTIC_REPOSITORY": str(repo), "RESTIC_PASSWORD_FILE": str(secret)}

    def restic(*args):
        subprocess.run(["restic", *args], env=env, check=True, capture_output=True)

    def entry(name):
        return {
            "name": name,
            "target": f"restic:{name}",
            "writer": False,
            "repository": str(repo),
            "password_file": str(secret),
            "sftp_command": "",
            "restic_command": "restic",
            "repo_timeout_sec": 60,
            "dataset_timeout_sec": 60,
            "source": {"dump": {"guard": str(tmp_path / name / "guard")}},
            "reprovision": {
                "stop": None,
                "load": f"sh -c 'cp -r \"$0\"/. {tmp_path / name}/loaded'",
                "staging_dir": str(tmp_path / name / "staging"),
            },
            "sftp_list": ["false"],
            "sftp_path": "/repo",
        }

    restic("init")
    for name in ("first", "second"):  # the second entry writes last, so its snapshot is newer
        dump = tmp_path / "dumps" / name / "dump.sql"
        dump.parent.mkdir(parents=True)
        dump.write_text(name)
        restic("backup", "--tag", name, str(dump))
    first = tmp_path / "first" / "loaded"
    assert reprovision.reprovision(entry("first")) == 0
    assert [one.read_text() for one in first.rglob("dump.sql")] == ["first"]
    third = entry("third")
    assert reprovision.reprovision(third) == 1
    assert not pathlib.Path(third["source"]["dump"]["guard"]).exists()
