"""What a change of a site's base domain moves of a store, and how it is copied and proved.

`fundament controller rename-site` (doc/adr/a-change-of-base-domain-moves-the-store-by-one-
product-command.md) moves what goes by the site's key: this module is the store's part of it,
the converge's is in `fundament_cli.converge.settings`. Nothing here deletes: a copy is made
beside its original, proved, and the original is put aside by the caller under `MOVED`.
A value is read only to be compared (a keychain item) and never shown.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from .errors import SecretError
from .gitcrypt import GitCrypt
from .keychain import Keychain
from .keychain_transport import ITEM_NOT_FOUND, SUCCESS
from .store import Store

MOVED = ".moved"
# Names a git-crypt clone's checkout in the environment (`settings.ENV_PREFIX`).
CHECKOUT_ENV = "FUNDAMENT_SECRETS_GIT_CRYPT_CHECKOUT"


@dataclass(frozen=True)
class Item:
    """A file or directory that goes by the site's key: where it lies and where it goes."""
    what: str
    old: Path
    new: Path
    # Top-level names left out of the copy (a run state's dead runs and sessions).
    skip: tuple[str, ...] = ()

    @property
    def aside(self) -> Path:
        return self.old.with_name(self.old.name + MOVED)


def copy(item: Item, staged: Path) -> None:
    """The item's copy at `staged`, modes and links as they are."""
    if item.old.is_dir():
        shutil.copytree(item.old, staged, symlinks=True,
                        ignore=lambda folder, names: [
                            n for n in names if n in item.skip and Path(folder) == item.old])
    else:
        shutil.copy2(item.old, staged)


def remove(path: Path) -> None:
    """A copy of the command's own, whatever its modes (a run's snapshot is read-only)."""
    if not os.path.lexists(path):
        return
    if path.is_dir() and not path.is_symlink():
        for folder, _dirs, _files in os.walk(path):
            if not os.path.islink(folder):
                os.chmod(folder, 0o700)
        shutil.rmtree(path)
    else:
        path.unlink()


def refs(store: Store) -> dict[str, list[str]]:
    """What each provider of the store holds, by ref; no value is read."""
    return {type_: [str(ref) for ref in provider.list()]
            for type_, provider in sorted(store.providers.items())}


def clones(store: Store) -> list[GitCrypt]:
    return [p for p in store.providers.values() if isinstance(p, GitCrypt)]


def keychains(store: Store) -> list[Keychain]:
    return [p for p in store.providers.values() if isinstance(p, Keychain)]


def accounts(provider: Keychain, service: str | None = None) -> list[str]:
    """The accounts under `service` (default: the provider's own), every item and not only
    those a ref names."""
    service = service or provider.service
    code, names = provider.transport.accounts(service, provider.group)
    if code == ITEM_NOT_FOUND:
        return []
    if code != SUCCESS:
        raise provider._fail(code, f"list {service}")
    return sorted(names)


def copy_keychain(old: Keychain, new: Keychain) -> list[str]:
    """Every item of the old service added under the new, and read back byte for byte. A
    failure removes what this call added, and nothing of the old service is touched."""
    names = accounts(old)
    added: list[str] = []
    try:
        for name in names:
            code, data = old.transport.copy(old.service, name, old.group)
            if code != SUCCESS or data is None:
                raise old._fail(code, f"read {name} of {old.service}")
            code = new.transport.add(new.service, name, data, new.group)
            if code != SUCCESS:
                raise new._fail(code, f"add {name} to {new.service}")
            added.append(name)
            code, back = new.transport.copy(new.service, name, new.group)
            if code != SUCCESS or back != data:
                raise SecretError(f"{new.service}: the item {name} read back differs from "
                                  f"the one of {old.service}")
    except BaseException:
        for name in added:
            new.transport.delete(new.service, name, new.group)
        raise
    return names
