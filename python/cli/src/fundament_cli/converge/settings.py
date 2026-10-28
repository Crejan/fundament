"""Controller-local converge settings and the run directory (runner design note 2).

`~/.config/fundament/secrets/converge/<site>.toml`, optional, held to the store's settings
rule: it names where the agent socket and the carried `known_hosts` live, and the agent
socket is root on every host, so an agent that could rewrite the file could take both.

    state = "/home/op/.local/state/fundament/secrets/example"   # default
    output = "/home/op/.local/state/fundament/secrets/example/out"  # default: <state>/out
    agent_key_lifetime = 7200                                    # seconds, default
"""

from __future__ import annotations

import fcntl
import hashlib
import os
import secrets
import shutil
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from fundament_secrets import provider
from fundament_secrets.errors import StoreDenied
from fundament_secrets.provider import outside_sandbox
from fundament_secrets.settings import _trusted

from .errors import Refused, Unavailable

# The backstop against a SIGKILLed runner: the agent drops the key after this, whatever
# happens to the run (2 h: a run's bound, not a working day).
AGENT_KEY_LIFETIME = 7200
# sun_path is 104 bytes on macOS (108 on Linux), one for the terminating NUL.
SUN_PATH = 103
# What Ansible and ssh add to control_path_dir: a separator, Ansible's 10 hex digits, and
# ssh's 17-byte temporary suffix while it binds.
CONTROL_SUFFIX = 28
_KEYS = {"state": str, "output": str, "agent_key_lifetime": int}
# The run's sockets (agent, ssh and persistent control paths) under the passwd home, beside
# the default state, under the store's path rule: short whatever the state setting, so a
# macOS home fits sun_path. The leading dot keeps it apart from every site's state.
SOCKET_ROOT = (".local", "state", "fundament", "secrets", ".s")


def path_refusal(text: str) -> str | None:
    """Why a path cannot be written into ssh's configuration or ansible.cfg, or None: `%`
    is an ssh token, `$` starts ssh's ${ENV} expansion in path options, a double quote ends
    ssh's quoting, ` ;` starts an inline comment in ansible.cfg, a control character ends
    the line. Spaces are quoted where the path is written."""
    bad = sorted({c for c in text if c in '%"$;' or ord(c) < 32 or ord(c) == 127})
    if bad:
        return (f"{text!r} holds {', '.join(map(repr, bad))}, which cannot be written into "
                "ssh's configuration or ansible.cfg; use a path without them")
    return None


def caller_home() -> Path:
    return provider.caller_home()


def socket_dir(run: Path) -> Path:
    """The run's socket directory: the root plus 8 hex digits of the run directory's path."""
    digest = hashlib.sha256(str(run).encode()).hexdigest()[:8]
    return caller_home().joinpath(*SOCKET_ROOT, digest)


@dataclass(frozen=True)
class RunSettings:
    state: Path
    output: Path
    agent_key_lifetime: int
    file: Path | None  # the settings file read, None for the defaults


def settings_file(site: str) -> Path:
    return caller_home() / ".config" / "fundament" / "secrets" / "converge" / f"{site}.toml"


def _read(file: Path) -> dict:
    try:
        _trusted(file)
        return tomllib.loads(file.read_text(encoding="utf-8"))
    except StoreDenied as exc:
        raise Refused(str(exc)) from None
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise Refused(f"{file}: unreadable: {exc}") from None


def _place(name: str, text: str, outside: tuple[Path, ...]) -> Path:
    """A directory setting, created 0700, under the store's path rule and outside every
    checkout: the runner writes nothing into a checkout (C3), and a checkout is where
    agents write."""
    if not os.path.isabs(text) or ".." in Path(text).parts:
        raise Refused(f"converge setting {name} {text!r}: an absolute path without '..' is "
                      "required")
    if problem := path_refusal(text):
        raise Refused(f"converge setting {name}: {problem}")
    path = Path(text.rstrip("/") or "/")
    for checkout in outside:
        if path == checkout or path.is_relative_to(checkout):
            raise Refused(f"converge setting {name} {path} lies inside the checkout "
                          f"{checkout}; the run's state and outputs stay outside every "
                          "checkout")
    _real(f"converge setting {name}", path)  # before mkdir: a refused path makes nothing
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    _real(f"converge setting {name}", path)  # a link swapped in meanwhile
    problem = outside_sandbox(path)
    if problem:
        raise Refused(f"converge setting {name}: {problem}")
    return path


def _real(what: str, path: Path) -> None:
    """No link anywhere on `path`, the existing prefix of a path not made yet included: the
    lexical checks above hold for the real path, and a link cannot carry a mkdir into a
    checkout."""
    real = os.path.realpath(path)
    if real != str(path):
        raise Refused(f"{what} {path} is not its real path ({real}); configure the real "
                      "path, so a link cannot place it inside a checkout")


def load_run_settings(site: str, *, outside: tuple[Path, ...] = (),
                      file: Path | None = None) -> RunSettings:
    """The run's settings for `site`; `outside` names the checkouts (site, product) no
    directory setting may lie in."""
    try:
        home = caller_home()
        file = settings_file(site) if file is None else file
    except StoreDenied as exc:
        raise Refused(str(exc)) from None
    data = _read(file) if os.path.lexists(file) else {}
    for key, value in data.items():
        if key not in _KEYS:
            raise Refused(f"{file}: unknown setting {key!r} (known: {', '.join(_KEYS)})")
        if type(value) is not _KEYS[key]:
            raise Refused(f"{file}: {key} must be a {_KEYS[key].__name__}")
    lifetime = data.get("agent_key_lifetime", AGENT_KEY_LIFETIME)
    if lifetime <= 0:
        raise Refused(f"{file}: agent_key_lifetime must be positive seconds")
    resolved = tuple(Path(os.path.realpath(c)) for c in outside)
    state = _place("state", data.get("state", str(
        home / ".local" / "state" / "fundament" / "secrets" / site)), resolved)
    output = _place("output", data.get("output", str(state / "out")), resolved)
    return RunSettings(state, output, lifetime, file if data else None)


def run_id(now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    return f"{now.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(2)}"


def run_dir(state: Path, rid: str) -> Path:
    """`<state>/run/<run-id>` and its socket directory, both 0700, the socket paths checked
    against sun_path first."""
    path = state / "run" / rid
    try:
        sockets = socket_dir(path)
    except StoreDenied as exc:
        raise Refused(str(exc)) from None
    if problem := path_refusal(str(sockets)):
        raise Refused(f"the run's socket directory: {problem}")
    for name, length in (("control path", len(str(sockets / "c")) + CONTROL_SUFFIX),
                         ("persistent control path", len(str(sockets / "pc")) + CONTROL_SUFFIX),
                         ("agent socket", len(str(sockets / "a")))):
        if length > SUN_PATH:
            raise Refused(f"the socket directory {sockets} is too long for the {name} "
                          f"({length} bytes, a socket path holds {SUN_PATH}); the home "
                          "directory's path is too long for the run's sockets")
    for what, where in (("the run directory", path), ("the run's socket directory", sockets)):
        _real(what, where)  # before any mkdir: a refused path makes nothing
    (state / "run").mkdir(mode=0o700, parents=True, exist_ok=True)
    sockets.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    for what, where in (("the run directory", path), ("the run's socket directory", sockets)):
        _real(what, where)
    problem = outside_sandbox(sockets.parent)
    if problem:
        raise Refused(f"the run's socket directory: {problem}")
    try:  # first, and never shared: two runs whose paths hash alike must not meet here
        sockets.mkdir(mode=0o700)
    except FileExistsError:
        raise Refused(f"the socket directory {sockets} exists already: another run uses it, "
                      "or a dead run left it; nothing was created") from None
    os.chmod(sockets, 0o700)
    path.mkdir(mode=0o700)
    os.chmod(path, 0o700)
    for sub in ("c", "pc"):
        (sockets / sub).mkdir(mode=0o700, exist_ok=True)
    return path


def stale_runs(state: Path, current: str | None = None) -> list[Path]:
    """Run directories left behind: with the site's run lock held, every other one is a
    dead runner's."""
    root = state / "run"
    if not root.is_dir():
        return []
    return sorted(p for p in root.iterdir() if p.name != current)


def remove_run_dir(path: Path) -> None:
    """The run and socket directories, the read-only snapshot included: its directories
    are made writable first, else rmtree(ignore_errors) would leave it without a word."""
    try:
        shutil.rmtree(socket_dir(path), ignore_errors=True)
    except StoreDenied:
        pass  # no home to anchor at: no socket directory was made either
    for folder, _dirs, _files in os.walk(path):  # top-down: each is opened after its chmod
        if not os.path.islink(folder):
            os.chmod(folder, 0o700)
    shutil.rmtree(path, ignore_errors=True)


class RunLock:
    """One run per site and controller: runs share the carried known_hosts."""

    def __init__(self, state: Path) -> None:
        self.path = state / "lock"
        self._fd: int | None = None

    def __enter__(self) -> RunLock:
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            raise Unavailable(f"{self.path}: another converge of this site runs on this "
                              "controller") from None
        self._fd = fd
        return self

    def __exit__(self, *exc) -> None:
        if self._fd is not None:
            fcntl.flock(self._fd, fcntl.LOCK_UN)
            os.close(self._fd)
            self._fd = None
