"""Stand-in executables for the tests: a program a test hands to the code under test in place
of a real command (zfs, ssh, wg) or a hook it must never run.

macOS holds the first run of a freshly written executable while it scans it, for up to
seconds under load: a stand-in written per test raced the deadlines under test. A stand-in
is written once per content under the checkout's .cache/test-programs and each test links to
it, so its file is scanned once, ever. A link runs with the link's path as its $0 or
argv[0]: a stand-in finds what is the test's own (its answers, its call log) beside that
path, never by a path written into its text, which would make every test's text new.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path

PROGRAMS = Path(__file__).resolve().parents[1] / ".cache" / "test-programs"


def program(text: str) -> Path:
    """The one executable holding `text`, written by whichever process needs it first."""
    path = PROGRAMS / f"stand-in-{hashlib.sha256(text.encode()).hexdigest()[:16]}"
    if not path.is_file():
        PROGRAMS.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=PROGRAMS, delete=False) as part:
            part.write(text)
        os.chmod(part.name, 0o755)
        os.replace(part.name, path)  # a concurrent writer wrote the same bytes
    return path


def stand_in(path: Path, text: str) -> str:
    """`path` as a link to the program holding `text`; its absolute path as a string."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    path.symlink_to(program(text))
    return str(path)
