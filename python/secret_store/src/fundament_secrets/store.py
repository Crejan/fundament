"""The store: refs, kinds, slots and generators over the site's providers.

Every operation the library, the CLI and the Ansible plugins offer goes through `Store`.
No method returns a generated secret; `get` is the one plaintext read, and its callers
(the lookup, the delivery action, `get --to-file`, `get --print` to a terminal) are the
only plaintext exits; `fundament person` reads and shows setup codes by `get --print`'s rules.
"""

from __future__ import annotations

import os
import stat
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
    SecretPlanted,
    SettingsError,
    SlotPinned,
    StoreDenied,
    StoreLocked,
    StoreUnreachable,
)
from .generators import Public, generator
from .kinds import decode, normalise
from .owner import require
from .provider import Provider, Scoped, Status, Unpushed, outside_sandbox, provider_class
from .refs import PARTS, Ref, entity_check, parse_prefix, parse_ref, under
from .settings import load_settings
from .settings import settings_path as default_settings
from .site import PUBLIC, SiteView, load_view
from .slots import DerivedSlot, Slot

PUBLIC_DIR = PUBLIC
# The rotation procedure of a pinned slot, where the product has one (doc/linux.md,
# rotating the automation key).
_ROTATION = {
    "site/automation-key": (
        "To rotate: add the new public key to /etc/ssh/admin_keys/root on every host while "
        "the old key still logs in, then `fundament secret rm site/automation-key` and "
        "import the new private key with fundament secret put for site/automation-key, its "
        "--from-file naming that key's file; commit public/ and converge. rm then put or init "
        "without that first step locks the runner out"),
}
# A run names a file here; each `get` appends the ref it read, never a value, so the run can
# look for those values in its own record (the converge's end-of-run record check). Ansible's
# workers read through their own stores, so the file, not a set in memory, is the one place.
RESOLVED_ENV = "FUNDAMENT_RESOLVED_REFS"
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
    def __init__(self, view: SiteView, providers: Mapping[str, Provider],
                 public_root: Path | None = None) -> None:
        if view.config is None:
            raise SettingsError(f"site {view.name}: site.yml has no secrets: {{type}}")
        self.view = view
        # Where public halves are written, checked and walked: the site's `public/` unless
        # the caller loads the view from elsewhere (the converge's snapshot of the commit);
        # a part's lie in its own directory below it, as its refs lie behind its prefix.
        base = Path(public_root) if public_root is not None else view.site_dir / PUBLIC_DIR
        self.public_root = base if view.part is None else base / PARTS / view.part
        if os.path.realpath(self.public_root) != os.path.abspath(self.public_root):
            raise StoreDenied(f"{self.public_root} is not its own real path "
                              f"({os.path.realpath(self.public_root)}); the public root and "
                              "the way to it hold no links")
        # A part is handed its scope of each provider and nothing else of the site's store.
        self.providers = dict(providers) if view.part is None else {
            t: Scoped(p, view.part) for t, p in providers.items()}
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

    def owner(self, ref: str) -> str:
        """The ref a read of `ref` is served from: the owner of a pointing ref (a slot a
        `shared_slots` points elsewhere has no value of its own), any other ref itself. A write
        names the owner and never a pointer, so only the reading plugins call this."""
        return str(self.view.shared.get(str(parse_ref(ref)), ref))

    def derived(self, ref: str) -> Slot:
        """The ref's slot; a ref no slot derives is refused, with no kind to name instead."""
        slot = self._slots.get(ref)
        if slot is None:
            raise RefError(f"{ref}: no slot derives this ref")
        return slot

    def provider(self, ref: str) -> Provider:
        return self.providers[self.view.config.provider_for(ref)]

    @staticmethod
    def _own(refs: Iterable[Any]) -> list[Any]:
        """The refs of this store among what a provider names: a site's provider names its
        parts' too (`parts/...`), which are not the site's to list, check or read; a part's
        provider (`Scoped`) names the part's alone."""
        return [ref for ref in refs if str(ref).split("/", 1)[0] != PARTS]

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
        that is unconfigured on this controller never blocks a write elsewhere. A write's
        check: the provider first repairs what an interrupted write left, which its list, a
        read, would refuse."""
        first = "/".join(ref.parts[:2])
        provider = self.provider(ref)
        provider.prepare_write()
        for other in self._own(provider.list(first)):
            if other != ref and (under(other, ref) or under(ref, other)):
                raise RefError(f"{ref}: collides with {other}; a ref cannot be a prefix of "
                               "another")

    def public_path(self, ref: str) -> Path:
        return self.public_root / f"{ref}.pub"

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
        value = decode(kind, self.provider(ref).get(ref), ref=ref)
        if (log := os.environ.get(RESOLVED_ENV)):
            # One short append is atomic: the workers of a run write to the file at once.
            fd = os.open(log, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            try:
                os.write(fd, f"{ref}\n".encode())
            finally:
                os.close(fd)
        return value

    def exists(self, ref: str) -> bool:
        ref = self._ref(ref)
        return self.provider(ref).exists(ref)

    def init(self, ref: str) -> Public:
        """Create-only: run the slot's generator, write its secret, return only its public part.

        Only a `generate` slot is filled this way, by the generator and parameters it
        declares (decisions 14, 34): a `stop` slot is the operator's import and a `mint` slot
        the target's, so a random value there would satisfy its gate with a wrong secret. A
        ref no slot derives is refused: a value created before its slot exists would later
        satisfy that slot's gate whatever the slot asks for.
        """
        ref = self._ref(ref)
        slot = self.derived(ref)
        if slot.gate != "generate":
            how = "imported by the operator" if slot.gate == "stop" else "written by its target"
            raise GeneratorError(f"{ref}: the slot's gate is {slot.gate}; it is {how}, "
                                 "never generated")
        gen = generator(slot.generator)
        if gen.kind != slot.kind:
            raise KindError(f"{ref}: generator {gen.name} stores {gen.kind}, the slot is "
                            f"{slot.kind}")
        self._collision(ref)
        if self.provider(ref).exists(ref):
            raise SecretExists(f"{ref}: exists; init is create-only")
        public_file = self.public_path(ref)
        if public_file.exists():
            raise SecretExists(f"{ref}: {public_file} exists without its private ref; "
                               "remove it or import the private half")
        secret, public = gen.generate(slot.params)
        self._limits(ref, slot.kind, len(secret))
        self._put_with_public(ref, secret, public.public_half, replace=False, fresh=True)
        return public

    def _put_with_public(self, ref: Ref, secret: bytes, half: bytes | None, *,
                         replace: bool, fresh: bool = False) -> bool:
        """Store `secret`, its public half (if any) written first: a put that fails after
        its commit (NotPushed) or a public file that appears meanwhile would otherwise
        leave a private key nobody can pair. A half already in place and equal stays; a
        different one is replaced only with `replace`. `fresh` (init, which checked the
        file absent): the exclusive write alone decides. The half is read, removed and
        written through descriptors walked from `/`, never through a link; whatever fails
        after the old half was touched puts it back, unless the new private value is
        verifiably stored, which keeps the new pair (review N4)."""
        provider = self.provider(ref)
        public_file = self.public_path(ref)
        old: bytes | None = None
        removed = wrote = False
        try:
            if half is not None:
                want = half.rstrip(b"\n") + b"\n"
                present = None if fresh else self.read_public(public_file)
                if present is not None and self.same_public(ref, present, want):
                    half = None  # in place already: nothing written, nothing to undo
                elif present is not None and not replace:
                    raise SecretExists(f"{ref}: {public_file} holds another public key; "
                                       "nothing stored (put --replace replaces both)")
                else:
                    if present is not None:
                        old = present
                        self.unlink_public(public_file)
                        removed = True
                    self.write_public(public_file, half)
                    wrote = True
            return provider.put(ref, secret, replace=replace)
        except BaseException:
            if (removed or wrote) and not self._stored(provider, ref, secret):
                if wrote:
                    self.unlink_public(public_file)
                if old is not None:
                    self.write_public(public_file, old)
            raise

    def same_public(self, ref: Ref, a: bytes, b: bytes) -> bool:
        """Whether two public halves are one key, as the slot's generator judges; bytewise
        for a slot without one."""
        slot = self.slot(ref)
        if slot is None or not slot.generator:
            return a == b
        return generator(slot.generator).same_public(a, b)

    @staticmethod
    def _stored(provider: Provider, ref: Ref, secret: bytes) -> bool:
        """Whether this put's private value is the one in the store (another writer's
        value that won a race is not); unknown counts as stored: an orphan public file is a
        check finding, a lost one is not. A planted one is known not to be: what a put stored
        is encrypted in its commit."""
        try:
            return provider.exists(ref) and provider.get(ref) == secret
        except SecretPlanted:
            return False
        except Exception:
            return True

    def read_public(self, path: Path) -> bytes | None:
        """The public half's bytes, read below a descriptor-walked parent with O_NOFOLLOW;
        None when absent."""
        try:
            fd = open_dir(path.parent)
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise StoreDenied(f"{path}: component {os.path.basename(exc.filename or '?')} is "
                              f"not a directory of its own ({exc.strerror}); nothing read "
                              "or removed") from None
        try:
            # O_NONBLOCK: a FIFO planted as the half must not hang the put.
            leaf = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise StoreDenied(f"{path}: {exc.strerror}; a public half is a regular file, "
                              "never a link") from None
        finally:
            os.close(fd)
        with os.fdopen(leaf, "rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise StoreDenied(f"{path}: not a regular file; nothing read or removed")
            return handle.read()

    def unlink_public(self, path: Path) -> None:
        """Remove the public half below a descriptor-walked parent; a link is refused."""
        try:
            fd = open_dir(path.parent)
        except FileNotFoundError:
            return
        except OSError as exc:
            raise StoreDenied(f"{path}: component {os.path.basename(exc.filename or '?')} is "
                              f"not a directory of its own ({exc.strerror}); nothing "
                              "removed") from None
        try:
            try:
                mode = os.stat(path.name, dir_fd=fd, follow_symlinks=False).st_mode
            except FileNotFoundError:
                return
            if not stat.S_ISREG(mode):
                raise StoreDenied(f"{path}: not a regular file; nothing removed")
            os.unlink(path.name, dir_fd=fd)
        finally:
            os.close(fd)

    def put(self, ref: str, data: bytes, kind: str | None = None, *,
            replace: bool = False) -> bool:
        """A value from outside the store (an import, a minted credential), kind-checked.

        False when `replace` met the identical value and nothing changed.
        """
        ref = self._ref(ref)
        if replace:
            self.refuse_pinned(ref)
        kind = self.kind_of(ref, kind)
        data = normalise(kind, data, ref=ref)
        slot = self.slot(ref)
        if slot is not None and slot.generator:
            data = generator(slot.generator).stored(data)
        self._limits(ref, kind, len(data))
        self._collision(ref)
        return self._put_with_public(ref, data, self.public_half(ref, data), replace=replace)

    def refuse_pinned(self, ref: str) -> None:
        """A replace of a pinned slot's value is refused: others trust the stored public
        half, and one swap leaves a key they do not accept. The message names the slot's
        rotation procedure where the product has one. Rotation with an overlap slot is
        not built."""
        slot = self.slot(ref)
        if slot is not None and slot.pinned:
            raise SlotPinned(
                f"{ref}: pinned, --replace refused: what trusts its public half would not "
                "accept a value replaced in one step. "
                + _ROTATION.get(str(ref), "The product has no rotation procedure for this "
                                "slot; rm then put or init is the same break"))

    def public_half(self, ref: Ref, data: bytes) -> bytes | None:
        """The public half the slot's pair generator derives from an imported value, the
        same `public_of` `init` uses on a generated one; None for a slot without a pair.
        A value that is not of the generator's kind refuses the put, naming the ref; one
        whose half differs from the one in place is `_put_with_public`'s to refuse."""
        slot = self.slot(ref)
        if slot is None or not slot.generator or not generator(slot.generator).pair:
            return None
        try:
            return generator(slot.generator).public_of(data, slot.params).public_half
        except GeneratorError as exc:
            raise GeneratorError(f"{ref}: the value is not what the slot's generator "
                                 f"{slot.generator} makes ({exc}); nothing stored") from None

    def mintable(self, ref: str, *, replace: bool = False) -> Slot:
        """The slot a play may write `ref` into (`secret_put`, decision 34), or the rule.

        Only a `mint` slot: a `stop` slot is the operator's import through the CLI and a
        `generate` slot its generator's. `replace` only where the slot declares it.
        """
        slot = self.derived(self._ref(ref))
        if slot.gate != "mint":
            raise GeneratorError(f"{ref}: the slot's gate is {slot.gate}; a play writes only "
                                 "a mint slot (stop is the operator's import, generate its "
                                 "generator's)")
        if replace and not slot.replace:
            raise SecretExists(f"{ref}: the slot does not declare replace; a play writes it "
                               "create-only")
        return slot

    def put_minted(self, ref: str, data: bytes, *, replace: bool = False,
                   half: bytes | None = None) -> bool:
        """A value a target minted, written back from a play under `mintable`'s rule;
        `half`, a public half the minter derived (a mint slot has no generator to)."""
        slot = self.mintable(ref, replace=replace)
        if half is None:
            return self.put(ref, data, slot.kind, replace=replace)
        ref = self._ref(ref)
        data = normalise(slot.kind, data, ref=ref)
        self._limits(ref, slot.kind, len(data))
        self._collision(ref)
        return self._put_with_public(ref, data, half, replace=replace)

    def list(self, prefix: str = "") -> list[Ref]:
        if prefix:
            parse_prefix(prefix)
        refs: set[Ref] = set()
        for provider in self.providers.values():
            refs.update(r for r in self._own(provider.list(prefix)) if under(r, prefix))
        return sorted(refs)

    def delete(self, ref: str) -> bool:
        """Remove the ref and its public file; True when a public file was removed too."""
        ref = self._ref(ref)
        self.provider(ref).delete(ref)
        public_file = self.public_path(ref)
        present = self.read_public(public_file) is not None
        self.unlink_public(public_file)
        return present

    def status(self, *, remote: bool = False) -> dict[str, Status]:
        return {t: p.status(remote=remote) for t, p in self.providers.items()}

    def hold(self) -> None:
        """Every provider opens now and stays open until `release` (`Provider.hold`)."""
        for provider in self.providers.values():
            provider.hold()

    def at_rest(self) -> list[str]:
        """How each provider's store lies after `release` (`Provider.at_rest`)."""
        return [line for provider in self.providers.values() if (line := provider.at_rest())]

    def release(self) -> None:
        """Every provider lets go of what it holds open (`Provider.release`); a command that
        needs the store for a part of its run calls it when that part is done."""
        for provider in self.providers.values():
            provider.release()

    def refresh(self) -> dict[str, str]:
        """Each provider with a copy of its own brought to its remote's tip
        (`Provider.refresh`): type -> what was done."""
        return {t: line for t, p in sorted(self.providers.items())
                if (line := p.refresh()) is not None}

    def unpushed(self) -> dict[str, Unpushed]:
        """Each provider whose copy holds writes its remote lacks (`Provider.unpushed`)."""
        return {t: found for t, p in sorted(self.providers.items())
                if (found := p.unpushed()) is not None}

    def push(self, type_: str) -> int:
        return self.providers[type_].push()

    # -- check and gate -----------------------------------------------------------------

    def boundary(self) -> list[Finding]:
        """Every local store path outside a `secrets` segment: the agent boundary is the
        sandbox's path rule, so a store elsewhere is readable by every agent on this
        controller."""
        findings = []
        for type_, provider in sorted(self.providers.items()):
            for path in provider.paths():
                problem = outside_sandbox(path)
                if problem:
                    findings.append(Finding(f"{type_}:", problem))
        return findings

    def walk_warnings(self) -> list[str]:
        """Each provider at or past half a bound that would refuse it (the git-crypt git
        dir walk); `check` and the converge pre-flight print them, neither fails on them."""
        return [w for _t, p in sorted(self.providers.items()) if (w := p.walk_warning())]

    def check(self) -> list[Finding]:
        findings: list[Finding] = []
        stored: dict[str, str] = {}
        planted: dict[str, str] = {}
        for type_, provider in self.providers.items():
            found = provider.planted()
            planted |= {ref: found[ref] for ref in self._own(found)}
            for ref in self._own(provider.list("")):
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
                    waiting = sorted(parse_ref(p).entity for p, o in self.view.shared.items()
                                     if o == ref and parse_ref(p).namespace == "host")
                    by = f"; hosts that wait on it: {', '.join(waiting)}" if waiting else ""
                    findings.append(Finding(ref, f"required ({slot.gate}) and missing{by}"))
                continue
            if slot.gate == "generate" and generator(slot.generator).pair \
                    and not self.public_path(ref).is_file():
                findings.append(Finding(ref, f"private without public: "
                                        f"{self.public_path(ref)} is missing; derive it from "
                                        "the private half, or rm the ref and init it again"))
            if ref in planted:
                continue  # found below, with the planted refs of no slot
            try:
                decode(slot.kind, self.provider(ref).get(ref), ref=ref)
            except KindError as exc:
                findings.append(Finding(ref, str(exc)))
            except SecretError as exc:
                findings.append(Finding(ref, f"unreadable: {exc}"))
        findings += [Finding(ref, problem) for ref, problem in sorted(planted.items())]
        for ref in sorted(stored):
            try:
                parsed = parse_ref(ref)
            except RefError as exc:
                findings.append(Finding(ref, str(exc)))
                continue
            problem = self._entity(parsed)
            if problem:
                findings.append(Finding(ref, problem))
            if ref in self.view.shared:
                findings.append(Finding(ref, f"orphan: points at {self.view.shared[ref]}, "
                                        f"which holds the value; nothing reads this one, "
                                        f"`fundament secret rm {ref}` removes it"))
            elif ref not in self._slots:
                findings.append(Finding(ref, "orphan: no slot derives it"))
        public_root = self.public_root
        for path, link in self._public_walk():
            name = path.relative_to(public_root).as_posix()
            if link:
                findings.append(Finding(name, f"{path} is a link; the public root holds "
                                        "none, remove it"))
                continue
            ref = name[:-len(".pub")]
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

        A gate with a `generate` slot may write, which it cannot know before it reads: a
        read refused on a provider such a slot routes to is retried once after the
        provider's `prepare_write`, as `init` would have done. A gate with none stays a read.
        """
        slots = list(self.view.slots if slots is None else slots)
        result = GateResult()
        writes = {self.view.config.provider_for(d.ref) for d in slots if d.slot.gate == "generate"}

        def present(ref: str) -> bool:
            try:
                return self.exists(ref)
            except StoreDenied:
                type_ = self.view.config.provider_for(ref)
                if type_ not in writes:
                    raise
                self.providers[type_].prepare_write()
                return self.exists(ref)

        absent = [d for d in slots if not present(d.ref)]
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

    def _public_walk(self) -> list[tuple[Path, bool]]:
        """(path, is a link) of every `*.pub` file and every link under the public root;
        a link is never followed (decision 48, ruling 5)."""
        out = []
        for root, dirs, files in os.walk(self.public_root, followlinks=False):
            if self.view.part is None and Path(root) == self.public_root and PARTS in dirs:
                dirs.remove(PARTS)  # the parts' halves are theirs: each part's store walks its own
            dirs.sort()
            for name in sorted(dirs + files):
                path = Path(root) / name
                if path.is_symlink():
                    out.append((path, True))
                elif name in files and name.endswith(".pub"):
                    out.append((path, False))
        return out

    def write_public(self, path: Path, data: bytes) -> None:
        """Descend from `/` by descriptor, never following a link, creating what is
        missing, and create the leaf exclusively: a link at any component is refused, with
        no window between a check and the write (decision 48 ruling 5, review L3)."""
        try:
            fd = open_dir(path.parent, create=True)
        except OSError as exc:
            raise StoreDenied(f"{path}: component {os.path.basename(exc.filename or '?')} is "
                              f"not a directory of its own ({exc.strerror}); a public half "
                              "is written under the public root only, through no link"
                              ) from None
        try:
            leaf = os.open(path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                           0o644, dir_fd=fd)
        except FileExistsError:
            raise SecretExists(f"{path}: appeared meanwhile; nothing stored") from None
        finally:
            os.close(fd)
        with os.fdopen(leaf, "wb") as handle:
            os.fchmod(handle.fileno(), 0o644)
            handle.write(data.rstrip(b"\n") + b"\n")


def open_dir(path: str | os.PathLike, *, create: bool = False) -> int:
    """A descriptor of the directory at `path`, opened from `/` one component at a time
    with O_NOFOLLOW, so what was checked is what is used; `create` makes the missing
    components. Raises OSError (ELOOP or ENOTDIR on a link or a non-directory component,
    `filename` naming it; FileNotFoundError on a missing one without `create`)."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    full = os.path.abspath(path)
    fd = os.open("/", flags)
    here = "/"
    try:
        for part in [p for p in full.split("/") if p]:
            here = os.path.join(here, part)
            if create:
                try:
                    os.mkdir(part, dir_fd=fd)
                except FileExistsError:
                    pass
            try:
                inner = os.open(part, flags, dir_fd=fd)
            except OSError as exc:
                raise type(exc)(exc.errno, exc.strerror, here) from None
            os.close(fd)
            fd = inner
    except BaseException:
        os.close(fd)
        raise
    return fd


def open_store(site_dir: str | os.PathLike, *, settings_path: str | os.PathLike | None = None,
               env: Mapping[str, str] = os.environ,
               public_root: str | os.PathLike | None = None,
               view: SiteView | None = None,
               checkout: str | os.PathLike | None = None) -> Store:
    """The site's store: its view from the model, its providers from this controller's
    settings; public halves under `public_root` (default `<site_dir>/public`). A caller that
    holds the model loaded passes the `view` it derived, which saves a second load. A caller
    whose `site_dir` is a snapshot names the site directory it was taken from, `checkout`: the
    store opens for the repository it belongs to (`owner`), and a snapshot lies in none."""
    view = load_view(site_dir) if view is None else view
    if view.config is None:
        raise SettingsError(f"site {view.name}: site.yml has no secrets: {{type}}")
    classes = {t: provider_class(t) for t in view.config.types}
    file = default_settings(view.key) if settings_path is None else Path(settings_path)
    settings = load_settings(view.key, path=file, env=env)
    providers = {t: cls(view.name, settings.get(t, {}), key=view.key)
                 for t, cls in classes.items()}
    require(view, file, providers, Path(view.site_dir if checkout is None else checkout), env)
    return Store(view, providers, None if public_root is None else Path(public_root))
