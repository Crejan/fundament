"""Fakes of the secret store tests: an in-memory provider and derived slots without a model."""

from __future__ import annotations

import functools
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

from fundament_secrets import (
    DerivedSlot,
    Limits,
    Provider,
    SecretExists,
    SecretMissing,
    SiteView,
    Slot,
    Status,
    Store,
    StoreConfig,
    parse_ref,
)
from fundament_secrets.refs import parse_stored


class MemoryProvider(Provider):
    """Bytes in a dict; `state` and `limits_` let a test put the provider in any state."""

    type = "memory"
    settings_schema = {"max_bytes": (int, 0)}

    def __init__(self, site="example", settings=None, type_="memory", *,
                 key="example.example.org"):
        super().__init__(site, settings or {}, key=key)
        self.type = type_
        self.data: dict[str, bytes] = {}
        self.state = Status("usable")
        self.remote_checks = 0
        self.refused: frozenset[str] = frozenset()

    @property
    def limits(self):
        return Limits(self.settings["max_bytes"] or None, self.refused)

    def status(self, *, remote=False):
        self.remote_checks += remote
        return self.state

    def get(self, ref):
        if ref not in self.data:
            raise SecretMissing(ref)
        return self.data[ref]

    def exists(self, ref):
        return ref in self.data

    def put(self, ref, data, *, replace=False):
        if ref in self.data and not replace:
            raise SecretExists(ref)
        if self.data.get(ref) == bytes(data):
            return False
        self.data[ref] = bytes(data)
        return True

    def list(self, prefix=""):
        return sorted(parse_stored(r) for r in self.data)

    def delete(self, ref):
        if ref not in self.data:
            raise SecretMissing(ref)
        del self.data[ref]


def home_at(monkeypatch, path: Path) -> None:
    """The caller's home is `path`: `$HOME` and the passwd entry the path rule anchors at."""
    monkeypatch.setenv("HOME", str(path))
    monkeypatch.setattr("fundament_secrets.provider._passwd_home", lambda: str(path))


def sandboxed(tmp_path: Path, monkeypatch, name: str = "store") -> Path:
    """A directory under a `secrets` segment below the caller's home (the store's path rule):
    home is the test's temp directory, since the product tree may hold no
    directory of that name and a real home is not the test's to write."""
    home_at(monkeypatch, tmp_path)
    path = tmp_path / "secrets" / name
    try:
        path.mkdir(parents=True)
        (path / ".probe").write_bytes(b"x")
        (path / ".probe").read_bytes()
        (path / ".probe").unlink()
    except PermissionError:
        pytest.skip("the sandbox denies a secrets segment in the temp directory too "
                    "(a deny wider than the product's ~/**/secrets/**)")
    return path


def derived(ref: str, kind: str, gate: str, required=True, generator=None, params=None,
            replace=False, pinned=False):
    key = ref.split("/", 1)[1] if ref.startswith("site/") else ref.split("/", 2)[2]
    return DerivedSlot(parse_ref(ref), Slot(key, kind, gate, required, generator, params or {},
                                            replace, pinned))


SLOTS = (
    derived("host/h1/ssh-host-key", "blob", "generate", generator="ssh-key"),
    derived("host/h1/bmc-login", "record", "stop"),
    derived("service/idp/admin-password", "text", "generate", generator="password",
            params={"length": 32}),
    derived("account/svc-a/keytab", "blob", "mint"),
    derived("site/licence", "blob", "stop", required=False),
)


def build_store(site_dir: Path, slots=SLOTS, routes=(), entities=None, shared=None,
                part=None, providers=None) -> Store:
    """A store over memory providers; `part` makes it a part's of the site, `providers` the
    ones another store of the same site holds, as a site and its part share one store."""
    from fundament_secrets.routes import Route

    view = SiteView(
        name="example", site_dir=site_dir, base_domain="example.org",
        config=StoreConfig("memory", tuple(Route(p, t) for p, t in routes)),
        entities=entities if entities is not None else {
            "host": frozenset({"h1"}), "service": frozenset({"idp"}), "account": None,
            "person": None},
        slots=tuple(slots), shared=shared or {}, part=part)
    site_dir.mkdir(exist_ok=True)
    if providers is None:
        providers = {"memory": MemoryProvider()}
        for _p, t in routes:
            providers[t] = MemoryProvider(type_=t)
    return Store(view, providers)


@functools.cache
def ssh_key(seed: bytes) -> tuple[bytes, str]:
    """An unencrypted OpenSSH ed25519 private key of a fixed 32-byte seed and its public line;
    one value per seed (the serialisation's check bytes are random)."""
    key = ed25519.Ed25519PrivateKey.from_private_bytes(seed)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH,
                            serialization.NoEncryption())
    line = key.public_key().public_bytes(serialization.Encoding.OpenSSH,
                                         serialization.PublicFormat.OpenSSH).decode()
    return pem, line
