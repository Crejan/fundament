"""fundament-package-inventory: the host's package database as plain files, for the scanner.

A collector of the slow tier (fundament.observability.package_inventory). It copies
os-release and the package database of the host's one family under `--dest`, laid out as the
host lays them out, so Grype reads the tree as it reads a root file system: no format of
ours. dpkg replaces its status file by rename, so a plain read is whole; rpm's rpmdb.sqlite is
live SQLite, so it is taken through SQLite's backup, consistent, and switched to a rollback
journal so a reader needs no -wal beside it. A file is rewritten only where it differs, and
`published <path>` on stdout says so. Every run sets the files' times to now: the scanner
reads their age as the inventory's, so a collector that stopped reads as stale, never as clean.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

from .files import atomic_write
from .updates.collect import FAMILY_MARKS, detect_family

OS_RELEASE = ("/etc/os-release", "/usr/lib/os-release")
OS_RELEASE_AT = "etc/os-release"
# Family -> (the database, where it lands under --dest): Syft's own paths for both.
DATABASES = {"apt": ("/var/lib/dpkg/status", "var/lib/dpkg/status"),
             "dnf": ("/var/lib/rpm/rpmdb.sqlite", "var/lib/rpm/rpmdb.sqlite")}


def read_os_release(paths: tuple[str, ...] = OS_RELEASE) -> bytes:
    for path in paths:
        try:
            return Path(path).read_bytes()
        except FileNotFoundError:
            continue
    raise FileNotFoundError(f"none of {', '.join(paths)}")


def read_sqlite(path: str) -> bytes:
    """A consistent copy of a live SQLite database, in rollback-journal mode."""
    with tempfile.TemporaryDirectory(prefix="fundament-inventory-") as work:
        copy = os.path.join(work, "copy.sqlite")
        source = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        target = sqlite3.connect(copy)
        try:
            source.backup(target)
            target.execute("PRAGMA journal_mode=DELETE")
        finally:
            target.close()
            source.close()
        return Path(copy).read_bytes()


def publish(dest: Path, rel: str, data: bytes) -> bool:
    """Write `data` under `dest` where it differs, then stamp it now; True when written."""
    target = dest / rel
    for parent in reversed(target.relative_to(dest).parents):
        directory = dest / parent
        if not directory.is_dir():
            directory.mkdir()
            directory.chmod(0o755)
    try:
        same = target.read_bytes() == data
    except FileNotFoundError:
        same = False
    if not same:
        atomic_write(target, data, mode=0o644)
    os.utime(target)
    return not same


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fundament-package-inventory", description=__doc__)
    parser.add_argument("--dest", required=True, help="the published tree")
    args = parser.parse_args(argv)
    family = detect_family()
    if family is None:
        marks = ", ".join(FAMILY_MARKS.values())
        print(f"cannot tell the package family: exactly one of {marks} must exist; nothing "
              "published", file=sys.stderr)
        return 2
    source, rel = DATABASES[family]
    try:
        files = {OS_RELEASE_AT: read_os_release(),
                 rel: read_sqlite(source) if source.endswith(".sqlite")
                 else Path(source).read_bytes()}
    except (OSError, sqlite3.Error) as exc:
        print(f"cannot read the inventory, nothing published: {exc}", file=sys.stderr)
        return 1
    if not files[rel]:
        print(f"{source} is empty, nothing published", file=sys.stderr)
        return 1
    dest = Path(args.dest)
    for path, data in files.items():
        if publish(dest, path, data):
            print(f"published {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
