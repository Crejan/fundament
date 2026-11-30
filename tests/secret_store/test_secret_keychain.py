"""The keychain provider on a fake transport; the real transport only reads an absent item."""

from __future__ import annotations

import pytest

from fundament_secrets import (
    SecretError,
    SecretExists,
    SecretMissing,
    StoreDenied,
    StoreUnreachable,
    parse_ref,
)
from fundament_secrets.keychain import Keychain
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
    return Keychain("example", {"max_bytes": 4096, "access_group": "TEAM.example.group"}, fake,
                    key="example.example.org")


def test_registered_as_a_provider():
    assert provider_class("keychain") is Keychain


def test_operations_on_service_account_group(chain, fake):
    assert chain.service == "fundament/example.example.org"
    assert chain.status().state == "usable"
    chain.put(R("host/h1/key"), b"v1")
    assert ("add", chain.service, "host/h1/key", "TEAM.example.group") in fake.calls
    assert chain.get(R("host/h1/key")) == b"v1"
    assert chain.exists(R("host/h1/key")) and not chain.exists(R("host/h1/other"))
    with pytest.raises(SecretExists):
        chain.put(R("host/h1/key"), b"v2")
    chain.put(R("host/h1/key"), b"v2", replace=True)
    chain.put(R("host/h1/new"), b"n", replace=True)
    assert chain.get(R("host/h1/key")) == b"v2"
    fake.items["fundament/example.example.org", "not a ref", "TEAM.example.group"] = b"x"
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


# -- the SecItem layer on a fake CoreFoundation and Security -------


