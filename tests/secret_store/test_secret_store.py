"""The store over an in-memory provider: kinds, create-only, public files, limits, check, gate."""

import os
import stat

import pytest
from secret_fakes import SLOTS, derived

from fundament_secrets import (
    GeneratorError,
    KindError,
    LimitExceeded,
    RefError,
    SecretExists,
    StoreUnreachable,
)
from fundament_secrets.provider import Status


def mem(store, type_="memory"):
    return store.providers[type_]


def test_init_returns_public_only_and_writes_the_public_file(store):
    public = store.init("host/h1/ssh-host-key")
    secret = mem(store).data["host/h1/ssh-host-key"]
    assert secret.startswith(b"-----BEGIN OPENSSH PRIVATE KEY-----")
    assert secret not in repr(public).encode()
    path = store.public_path("host/h1/ssh-host-key")
    assert path.read_bytes() == public.public_half + b"\n"
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o644


def test_init_uses_the_slot_params_and_is_create_only(store):
    public = store.init("service/idp/admin-password")
    assert public.fields["length"] == "32"
    with pytest.raises(SecretExists):
        store.init("service/idp/admin-password")


def test_init_refuses_a_present_public_file_without_private(store):
    path = store.public_path("host/h1/ssh-host-key")
    path.parent.mkdir(parents=True)
    path.write_text("ssh-ed25519 AAAA old\n")
    with pytest.raises(SecretExists, match="without its private"):
        store.init("host/h1/ssh-host-key")
    assert "host/h1/ssh-host-key" not in mem(store).data
    assert path.read_text() == "ssh-ed25519 AAAA old\n"


def test_init_refusals(store):
    with pytest.raises(GeneratorError, match="gate is mint"):
        store.init("account/svc-a/keytab")
    with pytest.raises(GeneratorError, match="gate is stop"):
        store.init("host/h1/bmc-login")
    with pytest.raises(GeneratorError, match="names ssh-key, not password"):
        store.init("host/h1/ssh-host-key", "password")
    with pytest.raises(GeneratorError, match="no slot derives"):
        store.init("site/other-token")
    assert store.init("site/other-token", "token").fields["bytes"] == "32"


def test_an_agent_cannot_satisfy_an_import_gate_with_a_generator(make_store):
    """Review finding 1: a stop slot is imported only; init must not fill it."""
    store = make_store(slots=[derived("site/licence", "blob", "stop"),
                              derived("site/provider-token", "text", "stop")])
    with pytest.raises(GeneratorError, match="gate is stop"):
        store.init("site/licence", "ssh-key")
    with pytest.raises(GeneratorError, match="gate is stop"):
        store.init("site/provider-token", "token")
    assert mem(store).data == {}
    assert store.gate().missing == ["site/licence", "site/provider-token"]


def test_put_and_get_with_the_slot_kind(store):
    store.put("host/h1/bmc-login", b'{"user": "admin", "password": "x"}')
    assert store.get("host/h1/bmc-login") == {"user": "admin", "password": "x"}
    with pytest.raises(KindError, match="slot's kind is record"):
        store.get("host/h1/bmc-login", "text")
    with pytest.raises(SecretExists):
        store.put("host/h1/bmc-login", b'{"a": "b"}')
    store.put("host/h1/bmc-login", b'{"a": "b"}', replace=True)
    assert store.get("host/h1/bmc-login") == {"a": "b"}


def test_put_without_slot_needs_a_kind_and_normalises(store):
    with pytest.raises(KindError, match="name its kind"):
        store.put("site/vendor-token", b"abc\n")
    store.put("site/vendor-token", b"abc\n", "text")
    assert mem(store).data["site/vendor-token"] == b"abc"
    with pytest.raises(KindError):
        store.put("site/x", b"a\nb", "text")


def test_unknown_entity_is_refused(store):
    with pytest.raises(RefError, match="not in the model"):
        store.put("host/h9/key", b"x", "text")
    store.put("person/p1/onboarding-password", b"x", "text")  # not modelled: accepted


def test_routes_choose_by_ref_and_limits_refuse(make_store):
    store = make_store(routes=[("site/licence", "files"), ("host", "keys")])
    store.put("site/licence", b"L", "blob")
    store.put("host/h1/bmc-login", b'{"a": "b"}')
    store.put("site/other", b"x", "text")
    assert set(mem(store, "files").data) == {"site/licence"}
    assert set(mem(store, "keys").data) == {"host/h1/bmc-login"}
    assert set(mem(store).data) == {"site/other"}
    mem(store).settings["max_bytes"] = 4
    with pytest.raises(LimitExceeded, match="route the prefix"):
        store.put("site/big", b"12345", "text")
    mem(store).refused = frozenset({"blob"})
    with pytest.raises(LimitExceeded, match="refuses kind blob"):
        store.put("site/small", b"1", "blob")
    assert "site/big" not in mem(store).data and "site/small" not in mem(store).data


def test_list_over_every_provider_by_whole_segments(make_store):
    store = make_store(routes=[("host", "keys")])
    store.put("host/h1/bmc-login", b'{"a": "b"}')
    store.put("site/other", b"x", "text")
    assert store.list() == ["host/h1/bmc-login", "site/other"]
    assert store.list("host/h1") == ["host/h1/bmc-login"]
    assert store.list("host/h") == []


def test_delete_removes_the_public_file(store):
    store.init("host/h1/ssh-host-key")
    assert store.delete("host/h1/ssh-host-key") is True
    assert not store.public_path("host/h1/ssh-host-key").exists()
    assert not store.exists("host/h1/ssh-host-key")


def test_check_reports_every_finding(make_store):
    store = make_store(shared={"service/chat/oidc": "service/idp/oidc-client-secret"},
                       routes=[("site/licence", "files")])
    mem(store).data["host/h1/bmc-login"] = b'{"a": 1}'
    mem(store).data["host/h1/retired-key"] = b"x"
    mem(store).data["host/h7/key"] = b"x"
    mem(store).data["site/licence"] = b"x"  # in the primary, routed to files
    pub = store.public_path("host/h2/ssh-host-key")
    pub.parent.mkdir(parents=True)
    pub.write_text("ssh-ed25519 AAAA\n")
    found = {(f.ref, f.problem.split(":")[0].split(" ")[0]) for f in store.check()}
    problems = " | ".join(f"{f.ref} {f.problem}" for f in store.check())
    assert "host/h1/ssh-host-key required (generate) and missing" in problems
    assert "host/h1/bmc-login host/h1/bmc-login: record" in problems
    assert "host/h1/retired-key orphan" in problems
    assert "host 'h7' is not in the model" in problems
    assert "site/licence stored in memory, routed to files" in problems
    assert "host/h2/ssh-host-key public file" in problems
    assert "service/chat/oidc points at service/idp/oidc-client-secret" in problems
    assert "account/ namespace not modelled yet" in problems
    assert "site/licence required" not in problems  # optional
    assert found


def test_gate_names_every_missing_stop_ref_and_changes_nothing(store):
    result = store.gate()
    assert result.missing == ["host/h1/bmc-login"]
    assert result.generated == {} and mem(store).data == {}


def test_gate_generates_lists_mint_and_disabled(store):
    store.put("host/h1/bmc-login", b'{"a": "b"}')
    result = store.gate()
    assert result.ok
    assert set(result.generated) == {"host/h1/ssh-host-key", "service/idp/admin-password"}
    assert result.to_mint == ["account/svc-a/keytab"]
    assert result.disabled == ["site/licence"]
    assert mem(store).remote_checks == 1
    assert store.gate().generated == {}


def test_gate_names_missing_stop_refs_before_any_remote_check(store):
    mem(store).state = Status("unreachable", "ls-remote failed")
    result = store.gate()
    assert result.missing == ["host/h1/bmc-login"]
    assert mem(store).remote_checks == 0 and mem(store).data == {}


def test_gate_checks_the_remote_before_an_optional_generate(make_store):
    store = make_store(slots=[derived("site/extra", "text", "generate", required=False,
                                      generator="token")])
    mem(store).state = Status("unreachable", "ls-remote failed")
    with pytest.raises(StoreUnreachable):
        store.gate()
    assert mem(store).data == {}
    mem(store).state = Status("usable")
    assert set(store.gate().generated) == {"site/extra"}
    assert mem(store).remote_checks == 2


def test_gate_stops_when_the_remote_is_down(store):
    store.put("host/h1/bmc-login", b'{"a": "b"}')
    mem(store).state = Status("unreachable", "ls-remote failed")
    with pytest.raises(StoreUnreachable, match="before any change"):
        store.gate()
    assert set(mem(store).data) == {"host/h1/bmc-login"}


def test_gate_without_absent_generate_needs_no_remote(make_store):
    store = make_store(slots=[SLOTS[1], derived("site/x", "text", "stop", required=False)])
    store.put("host/h1/bmc-login", b'{"a": "b"}')
    mem(store).state = Status("unreachable")
    assert store.gate().disabled == ["site/x"]


@pytest.mark.parametrize("first, second", [("site/a", "site/a/b"), ("site/a/b", "site/a")])
def test_a_ref_cannot_be_a_prefix_of_another(store, first, second):
    store.put(first, b"x", "text")
    with pytest.raises(RefError, match=f"collides with {first}"):
        store.put(second, b"y", "text")
    with pytest.raises(RefError, match="collides"):
        store.init(second, "token")
    assert set(mem(store).data) == {first}
    store.put("site/ab", b"z", "text")  # a shared prefix on a segment is no collision


def test_put_reports_whether_it_changed(store):
    assert store.put("site/x", b"v\n", "text") is True
    assert store.put("site/x", b"v", "text", replace=True) is False  # normalised: identical


def test_a_slot_fixes_its_generator_parameters(store):
    """Round 2 finding 3: a caller may not weaken a slot's value through params."""
    with pytest.raises(GeneratorError, match="slot fixes"):
        store.init("service/idp/admin-password", params={"length": 12})
    with pytest.raises(GeneratorError, match="slot fixes"):
        store.init("host/h1/ssh-host-key", params={"type": "rsa"})
    assert mem(store).data == {}
    assert store.init("service/idp/admin-password").fields["length"] == "32"
    assert store.init("site/free", "password", {"length": "16"}).fields["length"] == "16"
