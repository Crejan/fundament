#!/usr/bin/env python3
"""Run a command under a temporary directory of its own and say what it left there.

    leaves_nothing.py COMMAND [ARG ...]

`make check` and `make check/landing` run through this program. The command's TMPDIR is a
fresh directory and the check is red where the directory is not empty when the command ends or a
process still names it: leaves_nothing_in_the_temporary_directory. The directory is removed
either way, so a red result does not fill the shared temp directory, which is memory on the
guest.

The command's last line of output stays the last line: the landing check ends on its wall time
line, which the refinery copies, so this program's verdict goes in front of it.

A run that is killed cannot report. Its directory is named in .cache/leaves-nothing of the
checkout, and the next run in the same checkout removes that one path, nothing by pattern.

The directory is short on purpose: the tests that bind a unix socket under it need a path of
at most 29 bytes for the directory they make there.

Stdlib only: it runs before any environment exists.
"""

from __future__ import annotations

import getpass
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MARKER = ROOT / ".cache" / "leaves-nothing"
PREFIX = "chk"
# uv's own lock file for a workspace, empty, made by every `uv sync` and `uv run`.
UV_LOCK = re.compile(r"uv-[0-9a-f]{16}\.lock")


def remove(path: Path) -> None:
    """A tree whose directories a test made read-only is opened first."""
    for folder, _dirs, _files in os.walk(path):
        os.chmod(folder, 0o700)
    shutil.rmtree(path)


def remove_the_last_runs_directory() -> None:
    if not MARKER.is_file():
        return
    path = Path(MARKER.read_text().strip())
    if path.name.startswith(PREFIX) and path.is_dir() and not path.is_symlink():
        remove(path)
    MARKER.unlink()


def left_in(path: Path) -> list[str]:
    """What stays in the directory, and the processes that still name it."""
    left = []
    for entry in sorted(path.iterdir()):
        # pytest's root for this user, which its own cleanup leaves empty.
        if entry.name == f"pytest-of-{getpass.getuser()}" and not any(entry.iterdir()):
            continue
        if UV_LOCK.fullmatch(entry.name) and entry.is_file() and entry.stat().st_size == 0:
            continue
        left.append(f"{entry.name}{'/' if entry.is_dir() else ''}")
    listing = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True,
                             check=True).stdout
    own = os.getpid()
    left += [f"process {line.split(None, 1)[0]}: {line.split(None, 1)[1][:150]}"
             for line in listing.splitlines()
             if str(path) in line and line.split(None, 1)[0] != str(own)]
    return left


def main(command: list[str]) -> int:
    if not command:
        print(__doc__, file=sys.stderr)
        return 2
    remove_the_last_runs_directory()
    MARKER.parent.mkdir(exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix=PREFIX))
    MARKER.write_text(f"{scratch}\n")
    run = subprocess.Popen(command, env={**os.environ, "TMPDIR": str(scratch)},
                           stdout=subprocess.PIPE, text=True)
    last = ""
    for line in run.stdout:
        print(last, end="", flush=True)
        last = line
    status = run.wait()
    left = left_in(scratch)
    remove(scratch)
    MARKER.unlink()
    if left:
        print("leaves_nothing_in_the_temporary_directory: the run left", flush=True)
        for item in left:
            print(f"  {item}", flush=True)
        status = status or 1
    else:
        print("leaves_nothing_in_the_temporary_directory: nothing left", flush=True)
    print(last, end="", flush=True)
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
