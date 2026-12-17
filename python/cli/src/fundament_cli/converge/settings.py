"""Controller-local converge settings and the run directory (runner design note 2).

`~/.config/fundament/secrets/converge/<key>.toml`, optional, held to the store's settings
rule: it names where the carried `known_hosts` and the run directories live, and the file
the child's configuration is read from is in a run directory. The key is the load's
(`SiteInfo.key`): a site's is its store's, a part's is that with the part's name, so what a
run trusts is one site's or one part's alone.

    state = "/home/op/.local/state/fundament/<key>"         # default
    output = "/home/op/.local/state/fundament/<key>/out"    # default: <state>/out
    agent_key_lifetime = 7200                               # seconds, default
    store_refresh = true                                    # default; false: offline

The state holds no secret: logs, snapshots, the carried known_hosts and the lock.
It is not under a `secrets` segment, so every tool can read a run's log; the agent socket,
which is root on every host, stays apart under SOCKET_ROOT, under that segment.
"""

from __future__ import annotations

import fcntl
import hashlib
import os
import pwd
import secrets
import shlex
import shutil
import socket
import stat
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fundament_secrets import owner, provider
from fundament_secrets.errors import OperatorStep, SettingsError, StoreDenied
from fundament_secrets.provider import outside_sandbox
from fundament_secrets.rename import MOVED, Item
from fundament_secrets.settings import _trusted, settings_path

from .errors import Refused, Unavailable

if TYPE_CHECKING:
    from fundament_model.entities import SiteInfo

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
AGENT = "a"  # the agent's socket in the socket directory of its run or session
# The default state of a site: beside the store's own `secrets/`.
STATE_ROOT = (".local", "state", "fundament")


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


def settings_file(key: str) -> Path:
    return caller_home() / ".config" / "fundament" / "secrets" / "converge" / f"{key}.toml"


def _read(file: Path) -> dict[str, Any]:
    """The file's settings, held to the path rule; no file is none."""
    if not os.path.lexists(file):
        return {}
    try:
        _trusted(file)
        data = tomllib.loads(file.read_text(encoding="utf-8"))
    except StoreDenied as exc:
        raise Refused(str(exc)) from None
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise Refused(f"{file}: unreadable: {exc}") from None
    for key, value in data.items():
        if key not in _KEYS:
            raise Refused(f"{file}: unknown setting {key!r} (known: {', '.join(_KEYS)})")
        if type(value) is not _KEYS[key]:
            raise Refused(f"{file}: {key} must be a {_KEYS[key].__name__}")
    return data


def _place(name: str, text: str, outside: tuple[Path, ...], create: bool = True) -> Path:
    """A directory setting, created 0700, its own real path under the caller's home and
    outside every checkout: the runner writes nothing into a checkout (C3), and a checkout
    is where agents write. No `secrets` segment: it holds no secret. Without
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


def load_run_settings(site: SiteInfo, site_dir: Path, *, outside: tuple[Path, ...] = (),
                      create: bool = True) -> RunSettings:
    """The run's settings for `site`, whose directory is `site_dir`; `outside` names the
    checkouts (site, product) no directory setting may lie in. Without `create` no directory
    is made (a check). StoreDenied where the store of the key is another repository's, before
    anything that goes by the key is read; OperatorStep while something of a release before
    lies under the bare name (`_require_moved`)."""
    try:
        home = caller_home()
        file = settings_file(site.key)
    except StoreDenied as exc:
        raise Refused(str(exc)) from None
    try:
        # The store is the site's, also for a part, whose settings and state go by its own key.
        owner.belongs(site.store_key, settings_path(site.store_key), site_dir)
    except SettingsError as exc:
        raise Refused(str(exc)) from None
    default = home.joinpath(*STATE_ROOT, site.key)
    if site.key == site.store_key:  # a site: no release kept a part's state under a bare name
        _require_moved(site, site_dir, file, default)
    data = _read(file)
    lifetime = data.get("agent_key_lifetime", AGENT_KEY_LIFETIME)
    if lifetime <= 0:
        raise Refused(f"{file}: agent_key_lifetime must be positive seconds")
    resolved = tuple(Path(os.path.realpath(c)) for c in outside)
    state = _place("state", data.get("state", str(default)), resolved, create)
    output = _place("output", data.get("output", str(state / "out")), resolved, create)
    return RunSettings(state, output, lifetime, file if data else None,
                       data.get("store_refresh", True))


class StateInUse(Unavailable):
    """A run or a session may be open on what is about to move: no command is printed."""


def _require_moved(site: SiteInfo, site_dir: Path, file: Path, state: Path) -> None:
    """OperatorStep while the settings, or the state where they name none, lie under the bare
    site name of a release before; StateInUse first, while a run may be open there. The
    operator moves them: no code does."""
    bare = file.with_name(f"{site.name}.toml")
    unmoved = os.path.lexists(bare) and not os.path.lexists(file)
    data = _read(bare if unmoved else file)
    sockets = caller_home().joinpath(*SOCKET_ROOT)
    # The newest first: an earlier layout kept it beside the sockets, whose directory is no state.
    old = [path for path in (state.with_name(site.name), sockets.with_name(site.name))
           if path != sockets.parent]
    moves = []
    if "state" in data:
        old = [Path(data["state"])]  # stays where the settings say
    elif not os.path.lexists(state):
        moves += [(path, state) for path in old if os.path.lexists(path)][:1]
    if unmoved:
        moves.append((bare, file))
    if not moves:
        return
    for path in old:
        if problem := in_use(path):
            raise StateInUse(
                f"run state {site.key}: {problem}. What site {site.name} keeps here still lies "
                "under its bare name, and nothing moves under a run: wait for it or stop it, "
                "then run this again for the operator's commands")
    lines = [f"run state {site.key}: a site's converge settings and run state go by its name "
             "and base domain, and these lie under the bare name: "
             f"{', '.join(str(path) for path, _new in moves)}; nothing was moved. If they are "
             f"those of {site_dir}, run:"]
    lines += [f"  mv {shlex.quote(str(path))} {shlex.quote(str(new))}" for path, new in moves]
    if Path(data.get("output", "/")).is_relative_to(moves[0][0]):
        lines.append(f"The setting output names a path under {moves[0][0]}: correct it in {file}.")
    lines.append(
        f"If they are another site's (a site {site.name} of another repository), run that "
        "site's commands first. Only where it is to keep them, make here instead, empty: "
        + ", ".join(f"the file {new} (mode 600)" if new == file
                    else f"the directory {new} (mode 700)" for _path, new in moves))
    raise OperatorStep(lines)


def in_use(state: Path) -> str | None:
    """Why a run or a session may be open on `state`, or None. The flocks tell one from its
    first moment; the agent's socket, found by the hash of its run's path, also tells an agent
    that outlived its runner: after the move no sweep finds it, and it holds the key."""
    sessions = _entries(state / SESSIONS, "s-")
    for lock in (state / "lock", state / SESSIONS / "lock", *(s / "lock" for s in sessions)):
        try:
            fd = os.open(lock, os.O_RDONLY | os.O_NOFOLLOW)
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError as exc:
            return f"whether a run or a session holds {lock} cannot be told ({exc.strerror})"
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return f"a run or a session is open and holds {lock}"
        finally:
            os.close(fd)
    for path in (*_entries(state / "run"), *sessions):
        agent = socket_dir(path) / AGENT
        with socket.socket(socket.AF_UNIX) as probe:
            probe.settimeout(1)
            try:
                # Asked first: Linux refuses a connect to a plain file as to a dead socket.
                if not stat.S_ISSOCK(os.stat(agent).st_mode):
                    return _untold(agent, path, "not a socket")
                probe.connect(str(agent))
            except (FileNotFoundError, NotADirectoryError, ConnectionRefusedError):
                continue  # none, or a dead agent's
            except OSError as exc:
                return _untold(agent, path, exc)
        return (f"an agent answers on {agent}, the socket of {path}: a run or a session is open, "
                f"or died and left it (pkill -f {shlex.quote(str(agent))} stops it)")
    return None


def _untold(agent: Path, path: Path, why: object) -> str:
    return (f"the agent socket {agent} of {path} cannot be told from an open run's ({why}); "
            "where none is open, remove it")


def _entries(folder: Path, prefix: str = "") -> list[Path]:
    try:
        return sorted(path for path in folder.iterdir() if path.name.startswith(prefix))
    except (FileNotFoundError, NotADirectoryError):
        return []


def rename_items(old_key: str, new_key: str) -> tuple[list[Item], list[Path], list[str]]:
    """What a change of the base domain moves of the converge's: the settings and the default
    run state of the site and of each part that has either under the old key, the state a
    setting names staying where it is; the state directories to ask `in_use` about; and what
    keeps a move from being made (a setting that names a path inside the state that moves)."""
    home = caller_home()
    states = home.joinpath(*STATE_ROOT)
    folder = settings_file(old_key).parent
    suffixes = {"", *(path.name[len(old_key):-len(".toml")]
                      for path in folder.glob(f"{old_key}+*.toml")),
                *(path.name[len(old_key):] for path in states.glob(f"{old_key}+*")
                  if not path.name.endswith(MOVED))}
    items, busy, refusals = [], [], []
    for suffix in sorted(suffixes):
        old, new = old_key + suffix, new_key + suffix
        file = settings_file(old)
        data = _read(file)
        default = states / old
        if data:
            items.append(Item("converge settings", file, settings_file(new)))
        for setting in ("state", "output"):
            if setting in data and Path(data[setting]).is_relative_to(default):
                refusals.append(f"{file}: the setting {setting} names a path inside {default}, "
                                "which moves: correct it first")
        state = Path(data["state"]) if "state" in data else default
        if os.path.lexists(state):
            busy.append(state)
        if "state" not in data and os.path.lexists(default):
            # Dead runs and sessions are swept by the next converge; none is open (`in_use`).
            items.append(Item("run state", default, states / new, skip=("run", SESSIONS)))
    return items, busy, refusals


def moved_aside(key: str) -> list[Path]:
    """What `rename-site` put aside under the old `key`, and the product keeps naming until the
    operator removed it: the store's, the converge's and the run state's, of the site and of
    each part."""
    secrets = settings_path(key).parent
    states = caller_home().joinpath(*STATE_ROOT)
    found = []
    for folder in (secrets, secrets / "converge", states):
        for path in sorted(folder.glob(f"{key}*{MOVED}")):
            rest = path.name[len(key):]
            if rest in (f".toml{MOVED}", MOVED) or rest.startswith("+"):
                found.append(path)
    return found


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
                         ("agent socket", len(str(sockets / AGENT)))):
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
