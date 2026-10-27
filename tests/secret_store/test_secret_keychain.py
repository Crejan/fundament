"""The keychain provider on a fake transport; the real transport only reads an absent item."""

from __future__ import annotations

import sys

import pytest

from fundament_secrets import (
    SecretError,
    SecretExists,
    SecretMissing,
    SettingsError,
    StoreDenied,
    StoreUnreachable,
    parse_ref,
)
from fundament_secrets.keychain import Keychain
from fundament_secrets.keychain_transport import NAMES
from fundament_secrets.provider import provider_class

R = parse_ref


class FakeTransport:
    """Items per (service, account, group); `force` makes every call return one status."""

    def __init__(self):
        self.items: dict[tuple[str, str, str | None], bytes] = {}
        self.force: int | None = None
        self.calls: list[tuple] = []

    def add(self, service, account, data, group):
        self.calls.append(("add", service, account, group))
        if self.force is not None:
            return self.force
        if (service, account, group) in self.items:
            return -25299
        self.items[service, account, group] = data
        return 0

    def update(self, service, account, data, group):
        if self.force is not None:
            return self.force
        if (service, account, group) not in self.items:
            return -25300
        self.items[service, account, group] = data
        return 0

    def copy(self, service, account, group):
        if self.force is not None:
            return self.force, None
        data = self.items.get((service, account, group))
        return (0, data) if data is not None else (-25300, None)

    def delete(self, service, account, group):
        if self.force is not None:
            return self.force
        return 0 if self.items.pop((service, account, group), None) is not None else -25300

    def accounts(self, service, group):
        if self.force is not None:
            return self.force, []
        names = [a for (s, a, g) in self.items if s == service and g == group]
        return (0, names) if names else (-25300, [])


@pytest.fixture
def fake():
    return FakeTransport()


@pytest.fixture
def chain(fake):
    return Keychain("example", {"max_bytes": 4096, "access_group": "TEAM.example.group"}, fake)


def test_registered_as_a_provider():
    assert provider_class("keychain") is Keychain


def test_operations_on_service_account_group(chain, fake):
    assert chain.status().state == "usable"
    chain.put(R("host/h1/key"), b"v1")
    assert ("add", "fundament/example", "host/h1/key", "TEAM.example.group") in fake.calls
    assert chain.get(R("host/h1/key")) == b"v1"
    assert chain.exists(R("host/h1/key")) and not chain.exists(R("host/h1/other"))
    with pytest.raises(SecretExists):
        chain.put(R("host/h1/key"), b"v2")
    chain.put(R("host/h1/key"), b"v2", replace=True)
    chain.put(R("host/h1/new"), b"n", replace=True)
    assert chain.get(R("host/h1/key")) == b"v2"
    fake.items["fundament/example", "not a ref", "TEAM.example.group"] = b"x"
    assert chain.list() == ["host/h1/key", "host/h1/new"]
    chain.delete(R("host/h1/key"))
    with pytest.raises(SecretMissing):
        chain.get(R("host/h1/key"))
    with pytest.raises(SecretMissing):
        chain.delete(R("host/h1/key"))
    assert chain.limits.max_bytes == 4096


@pytest.mark.parametrize("code", [-34018, -25308])
def test_denied_codes_name_the_probe(chain, fake, code):
    fake.force = code
    assert chain.status().state == "denied"
    for call in (lambda: chain.get(R("site/x")), lambda: chain.put(R("site/x"), b"x"),
                 lambda: chain.delete(R("site/x")), lambda: chain.list(),
                 lambda: chain.exists(R("site/x"))):
        with pytest.raises(StoreDenied, match="tools/probe/README.md"):
            call()


def test_other_codes(chain, fake):
    fake.force = -25291
    assert chain.status().state == "unreachable"
    with pytest.raises(StoreUnreachable):
        chain.get(R("site/x"))
    fake.force = -50
    with pytest.raises(SecretError, match="errSecParam"):
        chain.put(R("site/x"), b"x")
    fake.force = -99999
    with pytest.raises(SecretError, match="unmapped"):
        chain.get(R("site/x"))


def test_max_bytes_has_no_default(fake):
    chain = Keychain("example", {}, fake)
    assert chain.status().state == "unconfigured"
    with pytest.raises(SettingsError, match="max_bytes"):
        chain.get(R("site/x"))


def test_code_names_cover_the_probe_map():
    for code, name in {0: "errSecSuccess", -25300: "errSecItemNotFound",
                       -25299: "errSecDuplicateItem", -34018: "errSecMissingEntitlement",
                       -25293: "errSecAuthFailed", -25291: "errSecNotAvailable",
                       -25308: "errSecInteractionNotAllowed", -50: "errSecParam"}.items():
        assert NAMES[code] == name


@pytest.mark.skipif(sys.platform != "darwin", reason="the SecItem transport is macOS only")
def test_real_transport_reads_an_absent_item_and_maps_its_status():
    """Read-only: no item is written, so this is safe on any Mac and in a sandbox."""
    from fundament_secrets.keychain_transport import SecItem

    transport = SecItem()
    code, data = transport.copy("fundament/test-absent", "site/absent", None)
    assert data is None
    assert code in (-25300, -34018, -25308), NAMES.get(code, code)
    chain = Keychain("test-absent", {"max_bytes": 1}, transport)
    expected = "usable" if code == -25300 else "denied"
    assert chain.status().state == expected
    with pytest.raises(SecretMissing if code == -25300 else StoreDenied):
        chain.get(R("site/absent"))


def test_replace_with_identical_bytes_is_no_change(chain):
    assert chain.put(R("site/x"), b"v") is True
    assert chain.put(R("site/x"), b"v", replace=True) is False
    assert chain.put(R("site/x"), b"w", replace=True) is True


@pytest.mark.skipif(sys.platform != "darwin", reason="CoreFoundation is macOS only")
def test_account_strings_of_any_length_convert_or_raise(monkeypatch):
    """Review finding 13: a fixed 1024-byte buffer dropped long refs from list."""
    from fundament_secrets.keychain_transport import UTF8, SecItem

    transport = SecItem()
    long_ref = "site/" + "/".join(["a" * 200] * 8)
    cf = transport.cf.CFStringCreateWithCString(None, long_ref.encode(), UTF8)
    try:
        assert transport._string(cf) == long_ref
        monkeypatch.setattr(transport.cf, "CFStringGetCString", lambda *a: False)
        with pytest.raises(SecretError, match="not convert"):
            transport._string(cf)
    finally:
        transport.cf.CFRelease(cf)


# -- the SecItem layer on a fake CoreFoundation and Security (review 1, finding 18) -------


class FakeCF:
    """Hands out integer handles, records every release; `null` names a call returning NULL."""

    def __init__(self, null: str | None = None):
        self.null = null
        self.live: set[int] = set()
        self.made = 0
        self.dicts: dict[int, dict] = {}

    def _new(self, name):
        if name == self.null:
            return None
        self.made += 1
        handle = 1000 + self.made
        self.live.add(handle)
        return handle

    def CFDictionaryCreateMutable(self, *args):
        d = self._new("CFDictionaryCreateMutable")
        if d:
            self.dicts[d] = {}
        return d

    def CFStringCreateWithCString(self, _alloc, value, _enc):
        return self._new("CFStringCreateWithCString")

    def CFDataCreate(self, _alloc, value, _n):
        return self._new("CFDataCreate")

    def CFDictionarySetValue(self, d, key, value):
        assert d and key and value, "CFDictionarySetValue with NULL crashes"
        self.dicts[d][key] = value

    def CFRelease(self, handle):
        assert handle in self.live, f"release of {handle} not owned"
        self.live.remove(handle)


class FakeSec:
    def __init__(self):
        self.calls: list[str] = []

    def SecItemAdd(self, d, _out):
        self.calls.append("add")
        return 0

    def SecItemUpdate(self, q, u):
        self.calls.append("update")
        return 0

    def SecItemDelete(self, d):
        self.calls.append("delete")
        return 0

    def SecItemCopyMatching(self, d, _out):
        self.calls.append("copy")
        return -25300


def fake_secitem(null=None):
    from fundament_secrets.keychain_transport import SecItem

    item = SecItem.__new__(SecItem)
    item.cf, item.sec, item.true, item.key_cb, item.val_cb = FakeCF(null), FakeSec(), 1, 2, 3
    item._const = lambda name: hash(name) & 0xFFFF or 1
    return item


@pytest.mark.parametrize("op", ["add", "update", "delete", "copy", "accounts"])
def test_every_secitem_operation_releases_what_it_creates(op):
    item = fake_secitem()
    args = {"add": ("svc", "site/x", b"v", "grp"), "update": ("svc", "site/x", b"v", None),
            "delete": ("svc", "site/x", None), "copy": ("svc", "site/x", "grp"),
            "accounts": ("svc", None)}[op]
    getattr(item, op)(*args)
    assert item.sec.calls == [op if op != "accounts" else "copy"]
    assert item.cf.made and item.cf.live == set()


@pytest.mark.parametrize("null", ["CFDictionaryCreateMutable", "CFStringCreateWithCString",
                                  "CFDataCreate"])
@pytest.mark.parametrize("op", ["add", "update"])
def test_a_null_from_cf_raises_and_releases(null, op):
    item = fake_secitem(null)
    with pytest.raises(SecretError, match=f"{null} returned NULL"):
        getattr(item, op)("svc", "site/x", b"v", "grp")
    assert item.sec.calls == [] and item.cf.live == set()


def test_a_missing_security_constant_raises_and_releases():
    item = fake_secitem()

    def const(name):
        if name == "kSecAttrAccount":
            raise SecretError("keychain: Security.framework has no kSecAttrAccount")
        return 7

    item._const = const
    with pytest.raises(SecretError, match="no kSecAttrAccount"):
        item.add("svc", "site/x", b"v", None)
    assert item.sec.calls == [] and item.cf.live == set()
