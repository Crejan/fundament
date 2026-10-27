"""The store: refs, kinds, slots and generators over the site's providers.

Every operation the library, the CLI and the Ansible plugins offer goes through `Store`.
No method returns a generated secret; `get` is the one plaintext read, and its callers
(the lookup, the delivery action, `get --to-file`) are the only plaintext exits.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .errors import (
    GeneratorError,
    KindError,
    LimitExceeded,
    RefError,
    SecretError,
    SecretExists,
    SettingsError,
    StoreDenied,
    StoreLocked,
    StoreUnreachable,
)
from .generators import Public, generator
from .kinds import decode, normalise
from .provider import Provider, Status, provider_class
from .refs import Ref, entity_check, parse_prefix, parse_ref, under
from .settings import load_settings
from .site import SiteView, load_view
from .slots import DerivedSlot, Slot

PUBLIC_DIR = "public"
_RAISE = {"locked": StoreLocked, "denied": StoreDenied, "unreachable": StoreUnreachable,
          "unconfigured": SettingsError}


@dataclass(frozen=True)
class Finding:
    ref: str
    problem: str


@dataclass
class GateResult:
    """Phase 0 of a run: what stops it, what was generated, what the play mints."""

    missing: list[str] = field(default_factory=list)
    generated: dict[str, Public] = field(default_factory=dict)
    to_mint: list[str] = field(default_factory=list)
    disabled: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.missing


class Store:
    def __init__(self, view: SiteView, providers: Mapping[str, Provider]) -> None:
        if view.config is None:
            raise SettingsError(f"site {view.name}: site.yml has no secrets: {{type}}")
        self.view = view
        self.providers = dict(providers)
        self._slots = {d.ref: d.slot for d in view.slots}
        self._entity = entity_check(view)

    # -- resolution ---------------------------------------------------------------------

    def _ref(self, ref: Any) -> Ref:
        ref = parse_ref(ref)
        problem = self._entity(ref)
        if problem:
            raise RefError(problem)
        return ref

    def slot(self, ref: str) -> Slot | None:
        return self._slots.get(ref)

    def provider(self, ref: str) -> Provider:
        return self.providers[self.view.config.provider_for(ref)]

    def kind_of(self, ref: Ref, kind: str | None) -> str:
        slot = self.slot(ref)
        if slot is not None:
            if kind is not None and kind != slot.kind:
                raise KindError(f"{ref}: the slot's kind is {slot.kind}, not {kind}")
            return slot.kind
        if kind is None:
            raise KindError(f"{ref}: no slot derives this ref; name its kind")
        return kind

    def _collision(self, ref: Ref) -> None:
        """A ref may not be a prefix of another: a file store holds `a` as a file and `a/b`
        under a directory `a`, and the two cannot both exist. Only the provider the ref is
        routed to is asked: a ref's provider depends on the ref alone, so a routed provider
        that is unconfigured on this controller never blocks a write elsewhere."""
        first = "/".join(ref.parts[:2])
        for other in self.provider(ref).list(first):
            if other != ref and (under(other, ref) or under(ref, other)):
                raise RefError(f"{ref}: collides with {other}; a ref cannot be a prefix of "
                               "another")

    def public_path(self, ref: str) -> Path:
        return self.view.site_dir / PUBLIC_DIR / f"{ref}.pub"

    def _limits(self, ref: Ref, kind: str, size: int) -> None:
        provider = self.provider(ref)
        limits = provider.limits
        if kind in limits.refused_kinds:
            raise LimitExceeded(f"{ref}: provider {provider.type} refuses kind {kind}; "
                                "route the prefix to another provider")
        if limits.max_bytes is not None and size > limits.max_bytes:
            raise LimitExceeded(f"{ref}: {size} bytes exceed provider {provider.type}'s "
                                f"{limits.max_bytes}; route the prefix to another provider")

    # -- operations ---------------------------------------------------------------------

    def get(self, ref: str, kind: str | None = None) -> Any:
        ref = self._ref(ref)
        kind = self.kind_of(ref, kind)
        return decode(kind, self.provider(ref).get(ref), ref=ref)

    def exists(self, ref: str) -> bool:
        ref = self._ref(ref)
        return self.provider(ref).exists(ref)

    def init(self, ref: str, generator_name: str | None = None,
             params: Mapping[str, Any] | None = None) -> Public:
        """Create-only: run a generator, write its secret, return only its public part.

        Only a `generate` slot is filled this way, by the generator it names (decision 14): a
        `stop` slot is the operator's import and a `mint` slot the target's, so a random value
        there would satisfy its gate with a wrong secret. The slot's parameters apply as
        declared; a caller cannot weaken them. A ref no slot derives needs the generator
        named, takes the caller's parameters, and the generator decides its kind.
        """
        ref = self._ref(ref)
        slot = self.slot(ref)
        if slot is not None:
            if slot.gate != "generate":
                how = "imported by the operator" if slot.gate == "stop" else "written by its target"
                raise GeneratorError(f"{ref}: the slot's gate is {slot.gate}; it is {how}, "
                                     "never generated")
            if generator_name is not None and generator_name != slot.generator:
                raise GeneratorError(f"{ref}: the slot names {slot.generator}, "
                                     f"not {generator_name}")
            if params is not None:
                raise GeneratorError(f"{ref}: the slot fixes its generator's parameters; "
                                     "pass none")
            name, params = slot.generator, slot.params
        elif generator_name is None:
            raise GeneratorError(f"{ref}: no slot derives this ref; name a generator")
        else:
            name = generator_name
        gen = generator(name)
        kind = self.kind_of(ref, gen.kind) if slot else gen.kind
        if gen.kind != kind:
            raise KindError(f"{ref}: generator {name} stores {gen.kind}, the slot is {kind}")
        provider = self.provider(ref)
        if provider.exists(ref):
            raise SecretExists(f"{ref}: exists; init is create-only")
        self._collision(ref)
        public_file = self.public_path(ref)
        if public_file.exists():
            raise SecretExists(f"{ref}: {public_file} exists without its private ref; "
                               "remove it or import the private half")
        secret, public = gen.generate(params)
        self._limits(ref, kind, len(secret))
        provider.put(ref, secret, replace=False)
        if public.public_half is not None:
            self._write_public(public_file, public.public_half)
        return public

    def put(self, ref: str, data: bytes, kind: str | None = None, *,
            replace: bool = False) -> bool:
        """A value from outside the store (an import, a minted credential), kind-checked.

        False when `replace` met the identical value and nothing changed.
        """
        ref = self._ref(ref)
        kind = self.kind_of(ref, kind)
        data = normalise(kind, data, ref=ref)
        self._limits(ref, kind, len(data))
        self._collision(ref)
        return self.provider(ref).put(ref, data, replace=replace)

    def list(self, prefix: str = "") -> list[Ref]:
        if prefix:
            parse_prefix(prefix)
        refs: set[Ref] = set()
        for provider in self.providers.values():
            refs.update(r for r in provider.list(prefix) if under(r, prefix))
        return sorted(refs)

    def delete(self, ref: str) -> bool:
        """Remove the ref and its public file; True when a public file was removed too."""
        ref = self._ref(ref)
        self.provider(ref).delete(ref)
        public_file = self.public_path(ref)
        if public_file.exists():
            public_file.unlink()
            return True
        return False

    def status(self, *, remote: bool = False) -> dict[str, Status]:
        return {t: p.status(remote=remote) for t, p in self.providers.items()}

    # -- check and gate -----------------------------------------------------------------

    def check(self) -> list[Finding]:
        findings: list[Finding] = []
        stored: dict[str, str] = {}
        for type_, provider in self.providers.items():
            for ref in provider.list(""):
                stored.setdefault(ref, type_)
                if self.view.config.provider_for(ref) != type_:
                    findings.append(Finding(ref, f"stored in {type_}, routed to "
                                            f"{self.view.config.provider_for(ref)}"))
        for ns, names in sorted(self.view.entities.items()):
            if names is None:
                findings.append(Finding(f"{ns}/", "namespace not modelled yet; "
                                        "entities accepted unchecked"))
        for derived in self.view.slots:
            ref, slot = derived.ref, derived.slot
            if ref not in stored:
                if slot.required:
                    findings.append(Finding(ref, f"required ({slot.gate}) and missing"))
                continue
            try:
                decode(slot.kind, self.provider(ref).get(ref), ref=ref)
            except KindError as exc:
                findings.append(Finding(ref, str(exc)))
            except SecretError as exc:
                findings.append(Finding(ref, f"unreadable: {exc}"))
        for ref in sorted(stored):
            try:
                parsed = parse_ref(ref)
            except RefError as exc:
                findings.append(Finding(ref, str(exc)))
                continue
            problem = self._entity(parsed)
            if problem:
                findings.append(Finding(ref, problem))
            if ref not in self._slots:
                findings.append(Finding(ref, "orphan: no slot derives it"))
        public_root = self.view.site_dir / PUBLIC_DIR
        for path in sorted(public_root.rglob("*.pub")) if public_root.is_dir() else []:
            ref = path.relative_to(public_root).as_posix()[:-len(".pub")]
            if ref not in stored:
                findings.append(Finding(ref, f"public file {path} without its private ref"))
        for pointer, owner in sorted(self.view.shared.items()):
            if owner not in self._slots:
                findings.append(Finding(pointer, f"points at {owner}, which no slot derives"))
        return findings

    def gate(self, slots: Iterable[DerivedSlot] | None = None) -> GateResult:
        """Phase 0: every missing stop slot at once; then generate, then list what to mint.

        The missing stop refs are named before anything else, so a failure lists all of
        them whatever the remote's state; the remote is checked once per provider before
        the first generate or mint, and a down remote stops the gate before any change.
        """
        slots = list(self.view.slots if slots is None else slots)
        result = GateResult()
        absent = [d for d in slots if not self.exists(d.ref)]
        for d in absent:
            if d.slot.gate == "stop" and d.slot.required:
                result.missing.append(d.ref)
            elif not d.slot.required and d.slot.gate != "generate":
                result.disabled.append(d.ref)
        if result.missing:
            return result
        acting = [d for d in absent
                  if d.slot.gate == "generate" or (d.slot.gate == "mint" and d.slot.required)]
        for type_ in dict.fromkeys(self.view.config.provider_for(d.ref) for d in acting):
            status = self.providers[type_].status(remote=True)
            if not status.usable:
                raise _RAISE.get(status.state, SecretError)(
                    f"{type_}: {status.state}: {status.detail}; the gate stops before any "
                    "change")
        for d in acting:
            if d.slot.gate == "generate":
                result.generated[d.ref] = self.init(d.ref)
            else:
                result.to_mint.append(d.ref)
        return result

    def _write_public(self, path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data.rstrip(b"\n") + b"\n")
        os.chmod(path, 0o644)


def open_store(site_dir: str | os.PathLike, *, settings_path: str | os.PathLike | None = None,
               env: Mapping[str, str] = os.environ) -> Store:
    """The site's store: its view from the model, its providers from this controller's settings."""
    view = load_view(site_dir)
    if view.config is None:
        raise SettingsError(f"site {view.name}: site.yml has no secrets: {{type}}")
    classes = {t: provider_class(t) for t in view.config.types}
    settings = load_settings(view.name, path=settings_path, env=env)
    providers = {t: cls(view.name, settings.get(t, {})) for t, cls in classes.items()}
    return Store(view, providers)
