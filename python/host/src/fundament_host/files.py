"""Replace a file atomically with the right mode.

`mkstemp` creates 0600 whatever the umask, and an unprivileged collector silently drops a
textfile it cannot read; the mode is explicit and the kit self-test checks it under umask
077. No directory fsync: a rename can be lost in a crash, accepted because no current
caller persists a decision to disk (halt state and sentinels live on tmpfs, markers are
appends, a lost textfile rename is one stale scrape); the next caller that does brings
the question back.
"""

from __future__ import annotations

import os
import tempfile

from .names import TEMP_PREFIX


def atomic_write(path: str | os.PathLike, data: str | bytes, *, mode: int = 0o644) -> None:
    """Write `data` to a temp file beside `path`, fsync, chmod, rename over the target.

    On any failure the temp file is removed, the exception re-raised and the target keeps
    its old contents. The parent directory is the deployer's to create.
    """
    path = os.fspath(path)
    payload = data.encode("utf-8") if isinstance(data, str) else bytes(data)
    directory = os.path.dirname(path) or "."
    fd, temp = tempfile.mkstemp(prefix=TEMP_PREFIX, dir=directory)
    try:
        try:
            view = memoryview(payload)
            while view:
                view = view[os.write(fd, view):]
            os.fsync(fd)
            os.fchmod(fd, mode)
        finally:
            os.close(fd)
        os.replace(temp, path)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise
