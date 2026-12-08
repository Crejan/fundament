"""The provider contract: a provider moves bytes; refs, kinds and generators live above it.

A provider type is an entry point in `fundament.secrets.providers`; the built-ins
register the same way, so a site's own provider is a package, never a patch.
"""

from __future__ import annotations

import os
import pwd
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any, ClassVar

from .errors import SettingsError, StoreDenied
from .refs import PARTS, Ref, parse_ref

GROUP = "fundament.secrets.providers"
STATES = ("usable", "locked", "unreachable", "denied", "unconfigured")
REQUIRED = object()
# The store's one precondition on a controller that also runs agents (decision 34): every
# local store path lies under a segment of this name, which the agent sandbox denies.
SANDBOX_SEGMENT = "secrets"
# The variable an agent harness sets in every shell it starts; its guard refuses a command
# that unsets or changes it. The operator's verbs (`fundament ssh`, an operator play,
# `fundament person`, `secret get --print`) refuse it; the path rule above stays the boundary.
AGENT_SESSION = "CLAUDECODE"
_TRUE, _FALSE = {"1", "true", "yes", "on"}, {"0", "false", "no", "off"}


def agent_session() -> bool:
    return os.environ.get(AGENT_SESSION) == "1"


@dataclass(frozen=True)
class Status:
    state: str
    detail: str = ""

    @property
    def usable(self) -> bool:
        return self.state == "usable"


@dataclass(frozen=True)
class Limits:
    max_bytes: int | None = None
    refused_kinds: frozenset[str] = field(default_factory=frozenset)


def _coerce(type_: str, key: str, kind: type, value: Any) -> Any:
    """A setting from TOML is typed; one from the environment is a string to coerce."""
    if isinstance(value, str) and kind is not str:
        word = value.strip().lower()
        if kind is bool and word in _TRUE | _FALSE:
            return word in _TRUE
        if kind is int and word.lstrip("-").isdigit():
            return int(word)
    if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
        raise SettingsError(f"{type_}.{key}: expected {kind.__name__}, got {type(value).__name__}")
    return value


@dataclass(frozen=True)
class Unpushed:
    """Where the unpushed writes lie, the remote that lacks them, and a line per commit,
    oldest first: its id and subject, which names refs and no value."""
    copy: str
    remote: str
    commits: tuple[str, ...]


class Provider(ABC):
    """`settings_schema` maps a key to (type, default or REQUIRED).

    Unknown keys and wrong types fail construction; a missing required key leaves the
    provider `unconfigured`, and every operation then raises SettingsError.
    """

    type: ClassVar[str]
    settings_schema: ClassVar[dict[str, tuple[type, Any]]] = {}

    def __init__(self, site: str, settings: Mapping[str, Any], *, key: str) -> None:
        self.site = site
        self.key = key  # what the store goes by on a controller (`SiteView.key`)
        unknown = sorted(set(settings) - set(self.settings_schema))
        if unknown:
            raise SettingsError(f"{self.type}: unknown setting(s) {', '.join(unknown)} "
                                f"(takes: {', '.join(self.settings_schema)})")
        self.settings: dict[str, Any] = {}
        self.missing: list[str] = []
        for key, (kind, default) in self.settings_schema.items():
            if key in settings:
                self.settings[key] = _coerce(self.type, key, kind, settings[key])
            elif default is REQUIRED:
                self.missing.append(key)
            else:
                self.settings[key] = default

    def unconfigured(self) -> Status | None:
        if self.missing:
            return Status("unconfigured", f"{self.type}: missing setting(s) "
                          f"{', '.join(self.missing)}")
        return None

    def require(self) -> None:
        status = self.unconfigured()
        if status:
            raise SettingsError(status.detail)

    @property
    def limits(self) -> Limits:
        return Limits()

    def walk_warning(self) -> str | None:
        """Why the provider nears a bound of its own that would refuse it, or None."""
        return None

    def paths(self) -> tuple[Path, ...]:
        """The paths on this controller that hold plaintext or a key; `check` holds each to
        the store's path rule. A provider without a local path has none."""
        return ()

    def present(self) -> bool:
        """Whether there is a store to open here: one not made yet belongs to no repository."""
        return self.unconfigured() is None

    def prepare_write(self) -> None:
        """Repair what an interrupted write left, as `put` would, so that the reads a caller
        runs ahead of a write (`exists`, `list`) see the repaired store; none by default."""
        return None

    def hold(self) -> None:
        """Open now what the provider would open at its first operation, and keep it until
        `release`; nothing by default."""
        return None

    def at_rest(self) -> str | None:
        """How the provider's store lies after `release`, for the operator; None where it
        has nothing that opens or closes."""
        return None

    def release(self) -> None:
        """Let go of what the provider holds open for the process (a closed-between-runs
        store locks again if this was its last holder); none by default."""
        return None

    def refresh(self) -> str | None:
        """Bring this controller's copy of the store to its remote's tip before a run reads
        it; what was done, or None for a provider without such a copy."""
        return None

    def unpushed(self) -> Unpushed | None:
        """The writes this controller's copy of the store holds and its remote lacked at the
        last fetch or push, without asking the remote; None for none, and for a provider
        without such a copy."""
        return None

    def push(self) -> int:
        """Bring `unpushed`'s writes to the remote, under the checks of a write; how many
        were sent. Raises `NotPushed` when they stay."""
        return 0

    def planted(self) -> dict[Ref, str]:
        """The refs whose stored value could be put there without the store's key, each with
        why, for `check`; `get` refuses them. None for a provider that has no such way in."""
        return {}

    @abstractmethod
    def status(self, *, remote: bool = False) -> Status: ...

    @abstractmethod
    def get(self, ref: Ref) -> bytes: ...

    @abstractmethod
    def exists(self, ref: Ref) -> bool: ...

    @abstractmethod
    def put(self, ref: Ref, data: bytes, *, replace: bool = False) -> bool:
        """False when `replace` met identical bytes and nothing changed.

        An exception says the call did not complete, not that nothing was stored: an
        interrupt after the push leaves the value on the remote, `NotPushed(committed=True)`
        leaves it committed locally. A caller that must know asks `exists`, as `Store.init`
        does before it removes a public half.
        """

    @abstractmethod
    def list(self, prefix: str = "") -> list[Ref]: ...

    @abstractmethod
    def delete(self, ref: Ref) -> None: ...


class Scoped:
    """A site's provider as one part of the site sees it: the part's refs lie behind
    `parts/<part>/` in the site's store, and this is all of the store a part's load is
    handed. Here alone a ref gets its prefix (`at`): a ref is slugs, so none leaves the
    part's scope, and a name outside it is neither listed nor resolved. Everything that is
    not a ref's (status, paths, refresh) is the provider's."""

    def __init__(self, inner: Provider, part: str) -> None:
        self._inner = inner
        self.part = part

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def at(self, ref: Any) -> Ref:
        """The name the provider holds the part's `ref` under."""
        return Ref(f"{PARTS}/{self.part}/{parse_ref(str(ref))}")

    def _mine(self, stored: str) -> Ref | None:
        """The part's ref of a stored name, None for a name that is not the part's."""
        head, _, rest = stored.partition("/")
        part, _, bare = rest.partition("/")
        return Ref(bare) if head == PARTS and part == self.part and bare else None

    def get(self, ref: Ref) -> bytes:
        return self._inner.get(self.at(ref))

    def exists(self, ref: Ref) -> bool:
        return self._inner.exists(self.at(ref))

    def put(self, ref: Ref, data: bytes, *, replace: bool = False) -> bool:
        return self._inner.put(self.at(ref), data, replace=replace)

    def delete(self, ref: Ref) -> None:
        self._inner.delete(self.at(ref))

    def list(self, prefix: str = "") -> list[Ref]:
        return sorted(ref for name in self._inner.list("")
                      if (ref := self._mine(name)) is not None)

    def planted(self) -> dict[Ref, str]:
        return {ref: why for name, why in self._inner.planted().items()
                if (ref := self._mine(name)) is not None}


def _passwd_home() -> str:
    return pwd.getpwuid(os.getuid()).pw_dir


def caller_home() -> Path:
    """The real path of the caller's home from the passwd entry, where the agent harness
    anchors `~`; StoreDenied when `$HOME` names another directory, which a wrapper or a
    runner may set to a place no agent deny covers."""
    try:
        home = os.path.realpath(_passwd_home())
    except KeyError:
        raise StoreDenied(f"uid {os.getuid()} has no passwd entry; the store's path rule "
                          "anchors at the passwd home, where the agent sandbox's deny is") from None
    env = os.environ.get("HOME")
    if env is not None and (not env or os.path.realpath(env) != home):
        raise StoreDenied(f"$HOME is {env or 'empty'}, the passwd home of uid {os.getuid()} "
                          f"is {home}; the store's path rule anchors at the passwd home, where "
                          f"the agent sandbox's deny is: unset HOME or set it to {home}")
    return Path(home)


def outside_sandbox(path: str | os.PathLike) -> str | None:
    """Why `path` breaks the path rule, or None (decision 40).

    The rule is never wider than the deny it relies on (`~/**/secrets/**`, read and write):
    an absolute path that is its own real path, so no symlink, `..` or `~` lets whoever can
    change it move the store; under the real path of the caller's passwd home, where the
    harness's deny reaches; every existing component spelled as on disk, and a segment below
    home spelled `secrets` on disk. The spelling is read from each parent's listing: APFS
    `realpath` keeps the requested case, and the deny glob is expected to match the name on
    disk (the operator's test verifies it).
    """
    text = os.fspath(path)
    if not os.path.isabs(text):
        return f"{text} is not an absolute path"
    real = os.path.realpath(text)
    if real != str(Path(text)):
        return (f"{text} is not its real path ({real}); a symlink or '..' in a store path "
                "lets whoever can change it move the store; configure the real path")
    try:
        home = str(caller_home())
    except StoreDenied as exc:
        return f"{text}: {exc}"
    if not Path(real).is_relative_to(home) or real == home:
        return (f"{text} is not under {home}, the caller's home; the agent sandbox's deny "
                "of the secrets segment is relied on only there")
    parts = Path(real).relative_to(home).parts
    segment = False
    for index, part in enumerate(parts):
        parent = Path(home, *parts[:index])
        try:
            names = os.listdir(parent)
        except OSError as exc:
            return f"{text}: {parent} cannot be listed ({exc.strerror}); the rule is unverified"
        if part not in names:
            on_disk = next((n for n in names if n.lower() == part.lower()), None)
            if on_disk is None and (segment or SANDBOX_SEGMENT not in
                                    (p.lower() for p in parts[index:])):
                break  # the store's own directory, not made yet, or no segment at all
            if on_disk is None:
                return (f"{text}: {parent / part} does not exist; the rule is checked on "
                        "disk, down to the secrets segment")
            what = "the segment" if part.lower() == SANDBOX_SEGMENT else f"{parent}/{part}"
            return (f"{text}: {what} is {part!r} here and {on_disk!r} on disk; the two "
                    "spellings must match, since the sandbox's deny and git see the one on "
                    "disk: rename the directory or the setting")
        segment = segment or part == SANDBOX_SEGMENT
    if segment:
        return None
    variant = next((p for p in parts if p.lower() == SANDBOX_SEGMENT), None)
    if variant is not None:
        return (f"{text}: the segment is {variant!r} here and on disk; it must be "
                f"{SANDBOX_SEGMENT!r}, since the sandbox's deny matches one spelling: rename "
                "the directory and the setting")
    return (f"{text} has no {SANDBOX_SEGMENT!r} path segment; the agent sandbox denies that "
            f"segment, which keeps agents out of the store; move the store under a "
            f"{SANDBOX_SEGMENT}/ directory below {home}")


def provider_types() -> list[str]:
    return sorted(ep.name for ep in entry_points(group=GROUP))


def provider_class(type_: str) -> type[Provider]:
    found = [ep for ep in entry_points(group=GROUP) if ep.name == type_]
    if not found:
        raise SettingsError(f"secret provider {type_!r} is not registered in {GROUP} "
                            f"(known: {', '.join(provider_types()) or 'none'})")
    return found[0].load()
