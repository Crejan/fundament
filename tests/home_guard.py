"""No test looks below the operator's `~/.config/fundament/secrets` or depends on what lies there.

`arm` pins the home of this process, the passwd entry (where the store anchors) and `$HOME`, to a
directory of the test run, and watches the real one: a look at it by path raises `Reached` before
the call reaches the disk. `reached` keeps it where the code under test swallowed the exception.

A child inherits only `$HOME`. The store refuses a `$HOME` other than the passwd home before it
looks anywhere, so a Python child must not start with the real one or with none. A child that
opens a store runs under this file, which arms it there too:
`python tests/home_guard.py SCRIPT [ARG ...]`, with `$HOME` the directory to pin.

Not seen: a descriptor walked component by component, and what a child that is no Python does.
"""

from __future__ import annotations

import functools
import os
import pwd
import runpy
import sys

REAL_HOME = os.path.realpath(pwd.getpwuid(os.getuid()).pw_dir)
REAL = os.path.join(REAL_HOME, ".config", "fundament", "secrets")
reached: list[str] = []
# What looks at a path without an audit event; everything else raises one.
UNAUDITED = ("stat", "lstat", "readlink", "access")
PYTHONS = ("python", "ansible", "fundament")


class Reached(BaseException):
    """No Exception: code that takes every error of a look for "not there" must not hide it."""


def _refuse(what: str) -> None:
    reached.append(what)
    raise Reached(f"{what}: a test reaches the operator's secrets; give it a home of its own")


def look(path: object) -> None:
    if not isinstance(path, str | bytes | os.PathLike):
        return
    text = os.fsdecode(path)
    if "secrets" not in text.casefold():  # every path below REAL, however it is spelled
        return
    full = os.path.normpath(os.path.join(os.getcwd(), text)).casefold()
    if full == REAL.casefold() or full.startswith(REAL.casefold() + "/"):
        _refuse(text)


def child(executable: object, args: object, cwd: object, env: object) -> None:
    parts = [args] if isinstance(args, str | bytes | os.PathLike) else list(args or ())
    for part in (executable, cwd, *parts):
        if isinstance(part, str | bytes | os.PathLike) \
                and REAL.casefold() in os.fsdecode(part).casefold():
            _refuse(f"a child's {os.fsdecode(part)}")
    program = os.path.basename(os.fsdecode(executable)) if executable else ""
    if program.startswith(PYTHONS):
        environ = os.environ if env is None else env
        home = environ.get("HOME", environ.get(b"HOME") if env is not None else None)
        if not home or os.path.normpath(os.fsdecode(home)) == REAL_HOME:
            _refuse(f"{program} with HOME={home!r}")


def _audit(event: str, args: tuple) -> None:
    if event == "open" or event.startswith(("os.", "shutil.", "glob.")):
        for arg in args:
            look(arg)
    elif event == "subprocess.Popen":
        child(*args)


def _watch(name: str) -> None:
    real = getattr(os, name)

    @functools.wraps(real)
    def watched(path, *args, **kwargs):
        look(path)
        return real(path, *args, **kwargs)

    setattr(os, name, watched)
    for able in (os.supports_dir_fd, os.supports_effective_ids, os.supports_fd,
                 os.supports_follow_symlinks):
        if real in able:
            able.add(watched)


def arm(home: str) -> None:
    home = os.path.realpath(home)
    os.environ["HOME"] = home
    entry_of = pwd.getpwuid

    def getpwuid(uid: int) -> pwd.struct_passwd:
        entry = entry_of(uid)
        return pwd.struct_passwd((*entry[:5], home, entry[6])) if uid == os.getuid() else entry

    pwd.getpwuid = getpwuid
    for name in UNAUDITED:
        _watch(name)
    sys.addaudithook(_audit)


def under(argv: list[str]) -> list[str]:
    """The command that runs a Python script with its home pinned and the guard armed."""
    return [sys.executable, os.path.abspath(__file__), *argv]


if __name__ == "__main__":
    arm(os.environ["HOME"])
    del sys.argv[0]
    sys.path[0] = os.path.dirname(sys.argv[0])  # the script's own, as without this file
    runpy.run_path(sys.argv[0], run_name="__main__")
