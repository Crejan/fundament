"""Controller-local converge settings and the run directory (runner design note 2).

`~/.config/fundament/secrets/converge/<site>.toml`, optional, held to the store's settings
rule: it names where the carried `known_hosts` and the run directories live, and the file
the child's configuration is read from is in a run directory.

    state = "/home/op/.local/state/fundament/example"         # default
    output = "/home/op/.local/state/fundament/example/out"    # default: <state>/out
    agent_key_lifetime = 7200                                  # seconds, default
    store_refresh = true                                       # default; false: offline

The state holds no secret: logs, snapshots, the carried known_hosts and the lock (fix-8).
It is not under a `secrets` segment, so every tool can read a run's log; the agent socket,
which is root on every host, stays apart under SOCKET_ROOT, under that segment.
"""

from __future__ import annotations

import fcntl
import hashlib
import os
import pwd
import secrets
import shutil
import socket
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
_KEYS = {"state": str, "output": str, "agent_key_lifetime": int, "store_refresh": bool}
# The run's sockets (agent, ssh and persistent control paths) under the passwd home, beside
# the default state, under the store's path rule: short whatever the state setting, so a
# macOS home fits sun_path. The leading dot keeps it apart from every site's state.
SOCKET_ROOT = (".local", "state", "fundament", "secrets", ".s")
# The default state of a site: beside the store's own `secrets/` (fix-8).
STATE_ROOT = (".local", "state", "fundament")
# The default of the releases before fix-8, left alone and named once in a run's report.
OLD_STATE_ROOT = (".local", "state", "fundament", "secrets")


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
    # The store's clones brought to their remotes' tips before a run reads the store; false
    # for a controller that works alone offline, named in every report.
    store_refresh: bool = True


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


def _place(name: str, text: str, outside: tuple[Path, ...], create: bool = True) -> Path:
    """A directory setting, created 0700, its own real path under the caller's home and
    outside every checkout: the runner writes nothing into a checkout (C3), and a checkout
    is where agents write. No `secrets` segment: it holds no secret (fix-8). Without
    `create`, the rules only."""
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
    try:
        home = caller_home()
    except StoreDenied as exc:
        raise Refused(str(exc)) from None
    if not path.is_relative_to(home) or path == home:
        raise Refused(f"converge setting {name} {path} is not under {home}, the caller's home")
    _real(f"converge setting {name}", path)  # before mkdir: a refused path makes nothing
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        _real(f"converge setting {name}", path)  # a link swapped in meanwhile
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
                      file: Path | None = None, create: bool = True) -> RunSettings:
    """The run's settings for `site`; `outside` names the checkouts (site, product) no
    directory setting may lie in. Without `create` no directory is made (a check)."""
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
    if "state" not in data and site == OLD_STATE_ROOT[-1]:
        raise Refused(f"site {site!r}: its default state would be the secret store's own "
                      f"directory; set state in {file}")
    resolved = tuple(Path(os.path.realpath(c)) for c in outside)
    state = _place("state", data.get("state", str(home.joinpath(*STATE_ROOT, site))), resolved,
                   create)
    output = _place("output", data.get("output", str(state / "out")), resolved, create)
    return RunSettings(state, output, lifetime, file if data else None,
                       data.get("store_refresh", True))


def old_state(site: str) -> Path | None:
    """The state directory a release before fix-8 used by default, when it exists: left
    alone, named in the report."""
    path = caller_home().joinpath(*OLD_STATE_ROOT, site)
    return path if path.is_dir() else None


def run_id(now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    return f"{now.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(2)}"


def socket_refusal(sockets: Path) -> str | None:
    """Why the run's socket paths under `sockets` cannot be written or overflow sun_path,
    or None; the length is the same for every run (`socket_dir`)."""
    if problem := path_refusal(str(sockets)):
        return f"the run's socket directory: {problem}"
    for name, length in (("control path", len(str(sockets / "c")) + CONTROL_SUFFIX),
                         ("persistent control path", len(str(sockets / "pc")) + CONTROL_SUFFIX),
                         ("agent socket", len(str(sockets / "a")))):
        if length > SUN_PATH:
            return (f"the socket directory {sockets} is too long for the {name} ({length} "
                    f"bytes, a socket path holds {SUN_PATH}); the home directory's path is "
                    "too long for the run's sockets")
    return None


def run_dir(state: Path, rid: str) -> Path:
    """`<state>/run/<run-id>` and its socket directory, both 0700, the socket paths checked
    against sun_path first."""
    path = state / "run" / rid
    try:
        sockets = socket_dir(path)
    except StoreDenied as exc:
        raise Refused(str(exc)) from None
    if problem := socket_refusal(sockets):
        raise Refused(problem)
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


SESSIONS = "ssh"


def session_dir(state: Path, sid: str) -> Path:
    """`<state>/ssh/s-<id>`, 0700: a `fundament ssh` or `fundament cp` session's, never under
    `<state>/run`, so a converge's sweep of dead runs never takes a live session."""
    path = state / SESSIONS / f"s-{sid}"
    _real("the session directory", path)
    (state / SESSIONS).mkdir(mode=0o700, parents=True, exist_ok=True)
    _real("the session directory", path)
    path.mkdir(mode=0o700)
    os.chmod(path, 0o700)
    return path


def session_sockets(session: Path) -> Path:
    """The session's socket directory (`socket_dir`), 0700 and never shared, under the same
    rules as a run's: the store's path rule and sun_path."""
    try:
        sockets = socket_dir(session)
    except StoreDenied as exc:
        raise Refused(str(exc)) from None
    if problem := socket_refusal(sockets):
        raise Refused(problem)
    _real("the session's socket directory", sockets)
    sockets.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    _real("the session's socket directory", sockets)
    if problem := outside_sandbox(sockets.parent):
        raise Refused(f"the session's socket directory: {problem}")
    try:
        sockets.mkdir(mode=0o700)
    except FileExistsError:
        raise Refused(f"the socket directory {sockets} exists already: another session uses "
                      "it, or a dead one left it; nothing was created") from None
    os.chmod(sockets, 0o700)
    return sockets


def stale_sessions(state: Path) -> list[Path]:
    """Session directories whose flock is free: their session is gone. Called under the
    sessions' lock (`SessionLock`), so no session is between its mkdir and its flock."""
    root = state / SESSIONS
    if not root.is_dir():
        return []
    out = []
    for path in sorted(root.glob("s-*")):
        try:
            fd = os.open(path / "lock", os.O_RDWR)
        except FileNotFoundError:
            out.append(path)
            continue
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            out.append(path)
        except BlockingIOError:
            pass
        finally:
            os.close(fd)
    return out


class SessionLock:
    """A flock held for a session's life on `<session>/lock`; `<state>/ssh/lock` is held only
    while a session is made, so a sweep never takes one between its mkdir and its flock."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._fd: int | None = None

    def __enter__(self) -> SessionLock:
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        self._fd = fd
        return self

    def __exit__(self, *exc) -> None:
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None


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


def holder(verb: str, rid: str | None = None, now: datetime | None = None) -> str:
    """Who takes the run lock, as its file and a refusal name it."""
    now = now or datetime.now(UTC)
    return (f"pid {os.getpid()} on {socket.gethostname()}, user "
            f"{pwd.getpwuid(os.getuid()).pw_name}: {verb}{f' run {rid}' if rid else ''} "
            f"since {now.strftime('%Y-%m-%dT%H:%M:%SZ')}")


class RunLock:
    """One run per site and controller: runs share the carried known_hosts. The holder's
    line is written into the file once the flock is taken. The descriptor goes to the
    ansible-playbook child (`fds`), so a runner killed alone leaves the lock held by its
    child. Nothing unlocks: the flock belongs to the open file description, and LOCK_UN on
    the runner's descriptor would free it under a child still playing; closing it frees it
    once the last holder is gone."""

    def __init__(self, state: Path, line: str = "") -> None:
        self.path = state / "lock"
        self.line = line
        self._fd: int | None = None

    def __enter__(self) -> RunLock:
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            try:
                held = os.read(fd, 4096).decode(errors="replace").strip()
            finally:
                os.close(fd)
            raise Unavailable(
                f"{self.path}: another run of this site holds the run lock on this controller "
                f"({held or 'its holder line is not written yet'}); the lock goes with the "
                "last process holding it, the runner or its ansible-playbook, so it is never "
                "stale: wait for that run, or stop it") from None
        self._fd = fd
        self.write(self.line)
        return self

    @property
    def fds(self) -> tuple[int, ...]:
        """The descriptor a child takes along (`subprocess.Popen(pass_fds=...)`)."""
        return () if self._fd is None else (self._fd,)

    def write(self, line: str) -> None:
        """The holder's line, replacing the one before."""
        if self._fd is not None:
            os.ftruncate(self._fd, 0)
            os.pwrite(self._fd, f"{line}\n".encode(), 0)

    def __exit__(self, *exc) -> None:
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None
