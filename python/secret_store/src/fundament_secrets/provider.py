"""The provider contract: a provider moves bytes; refs, kinds and generators live above it.

A provider type is an entry point in `fundament.secrets.providers`; the built-ins
register the same way, so a site's own provider is a package, never a patch.
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any, ClassVar

from .errors import SettingsError
from .refs import Ref

GROUP = "fundament.secrets.providers"
STATES = ("usable", "locked", "unreachable", "denied", "unconfigured")
REQUIRED = object()
# The store's one precondition on a controller that also runs agents (decision 34): every
# local store path lies under a segment of this name, which the agent sandbox denies.
SANDBOX_SEGMENT = "secrets"
_TRUE, _FALSE = {"1", "true", "yes", "on"}, {"0", "false", "no", "off"}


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


class Provider(ABC):
    """`settings_schema` maps a key to (type, default or REQUIRED).

    Unknown keys and wrong types fail construction; a missing required key leaves the
    provider `unconfigured`, and every operation then raises SettingsError.
    """

    type: ClassVar[str]
    settings_schema: ClassVar[dict[str, tuple[type, Any]]] = {}

    def __init__(self, site: str, settings: Mapping[str, Any]) -> None:
        self.site = site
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

    def paths(self) -> tuple[Path, ...]:
        """The paths on this controller that hold plaintext or a key; `check` holds each to
        the store's path rule. A provider without a local path has none."""
        return ()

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


def outside_sandbox(path: Path) -> str | None:
    """Why `path` breaks the path rule, or None. The real path counts: it is the one the
    sandbox matches, so a symlink into a `secrets` directory passes and one out of it fails."""
    if SANDBOX_SEGMENT in Path(os.path.realpath(path)).parts:
        return None
    return (f"{path} has no {SANDBOX_SEGMENT!r} path segment; the agent sandbox denies that "
            f"segment, which keeps agents out of the store; move the store under a "
            f"{SANDBOX_SEGMENT}/ directory")


def provider_types() -> list[str]:
    return sorted(ep.name for ep in entry_points(group=GROUP))


def provider_class(type_: str) -> type[Provider]:
    found = [ep for ep in entry_points(group=GROUP) if ep.name == type_]
    if not found:
        raise SettingsError(f"secret provider {type_!r} is not registered in {GROUP} "
                            f"(known: {', '.join(provider_types()) or 'none'})")
    return found[0].load()
