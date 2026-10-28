"""The store over an in-memory provider: kinds, create-only, public files, limits, check, gate."""

import os
import stat

import pytest
from secret_fakes import SLOTS, derived, home_at

from fundament_secrets import (
    GeneratorError,
    KindError,
    LimitExceeded,
    RefError,
    SecretExists,
    Store,
    StoreDenied,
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
    with pytest.raises(RefError, match="no slot derives this ref"):
        store.init("site/other-token")
    assert mem(store).data == {}


def test_an_agent_cannot_satisfy_an_import_gate_with_a_generator(make_store):
    """Review finding 1: a stop slot is imported only; init must not fill it."""
    store = make_store(slots=[derived("site/licence", "blob", "stop"),
                              derived("site/provider-token", "text", "stop")])
    with pytest.raises(GeneratorError, match="gate is stop"):
        store.init("site/licence")
    with pytest.raises(GeneratorError, match="gate is stop"):
        store.init("site/provider-token")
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
def test_a_ref_cannot_be_a_prefix_of_another(make_store, first, second):
    store = make_store(slots=[derived(second, "text", "generate", generator="token")])
    store.put(first, b"x", "text")
    with pytest.raises(RefError, match=f"collides with {first}"):
        store.put(second, b"y", "text")
    with pytest.raises(RefError, match="collides"):
        store.init(second)
    assert set(mem(store).data) == {first}
    store.put("site/ab", b"z", "text")  # a shared prefix on a segment is no collision


def test_put_reports_whether_it_changed(store):
    assert store.put("site/x", b"v\n", "text") is True
    assert store.put("site/x", b"v", "text", replace=True) is False  # normalised: identical


def test_a_slot_fixes_its_generator_and_parameters(store):
    """Round 2 finding 3, review 1 finding 12: the slot's generator and parameters only."""
    assert store.init("service/idp/admin-password").fields["length"] == "32"
    with pytest.raises(TypeError):
        store.init("host/h1/ssh-host-key", "password")
    with pytest.raises(RefError, match="no slot derives this ref"):
        store.init("site/free")


def test_a_play_writes_only_a_mint_slot(make_store):
    """Review finding 3, decision 34: secret_put's rule lives in the store."""
    store = make_store(slots=[*SLOTS, derived("account/svc-b/keytab", "blob", "mint",
                                              replace=True)])
    with pytest.raises(GeneratorError, match="gate is stop; a play writes only a mint slot"):
        store.put_minted("host/h1/bmc-login", b'{"a": "b"}')
    with pytest.raises(GeneratorError, match="gate is generate"):
        store.put_minted("service/idp/admin-password", b"pw")
    with pytest.raises(RefError, match="no slot derives this ref"):
        store.put_minted("site/free", b"x")
    assert store.put_minted("account/svc-a/keytab", b"KT") is True
    with pytest.raises(SecretExists, match="does not declare replace"):
        store.put_minted("account/svc-a/keytab", b"KT2", replace=True)
    with pytest.raises(SecretExists):
        store.put_minted("account/svc-a/keytab", b"KT2")
    store.put_minted("account/svc-b/keytab", b"one")
    assert store.put_minted("account/svc-b/keytab", b"two", replace=True) is True
    assert mem(store).data["account/svc-a/keytab"] == b"KT"
    assert mem(store).data["account/svc-b/keytab"] == b"two"
    assert "site/free" not in mem(store).data and "host/h1/bmc-login" not in mem(store).data


def test_check_holds_store_paths_to_the_path_rule(store, tmp_path, monkeypatch):
    """Decision 34: a store path outside a secrets segment is a boundary finding."""
    from secret_fakes import sandboxed

    inside = sandboxed(tmp_path, monkeypatch)
    assert store.boundary() == []
    mem(store).paths = lambda: (tmp_path / "store",)
    found = store.boundary()
    assert [f.ref for f in found] == ["memory:"] and "no 'secrets' path segment" in found[0].problem
    mem(store).paths = lambda: (inside,)
    assert store.boundary() == []


@pytest.mark.parametrize("where, problem", [
    ("outside-home", "the caller's home"),
    ("relative", "not an absolute path"),
    ("dotdot", "not its real path"),
    ("case", "on disk"),
    ("intermediate-case", "'X' here and 'x' on disk"),
])
def test_the_path_rule_is_exact(tmp_path, monkeypatch, where, problem):
    """Review 2 finding 3: the rule is never wider than the deny it relies on."""
    from fundament_secrets.provider import outside_sandbox

    home = tmp_path / "home"
    home.mkdir()
    home_at(monkeypatch, home)
    (home / "secrets" / "store").mkdir(parents=True)
    assert outside_sandbox(home / "secrets" / "store") is None
    if where == "outside-home":
        (tmp_path / "secrets" / "store").mkdir(parents=True)
        path = tmp_path / "secrets" / "store"
    elif where == "relative":
        path = "secrets/store"
    elif where == "dotdot":
        path = f"{home}/secrets/../secrets/store"
    elif where == "case":
        (home / "x" / "Secrets").mkdir(parents=True)
        if not (home / "x" / "secrets").exists():
            pytest.skip("a case-sensitive file system: no case variant resolves")
        path = home / "x" / "secrets"
    else:  # review 3 finding 9: a component above the segment
        (home / "x" / "secrets" / "store").mkdir(parents=True)
        path = home / "X" / "secrets" / "store"
        if not path.exists():
            pytest.skip("a case-sensitive file system: no case variant resolves")
    assert problem in outside_sandbox(path)


def test_home_is_the_passwd_entry_and_a_disagreeing_home_variable_is_refused(tmp_path,
                                                                            monkeypatch):
    """Review 3 finding 3: the rule anchored at $HOME, the agent harness's deny at the
    passwd home; a wrapper's HOME made any directory below it pass."""
    import pwd

    from fundament_secrets import StoreDenied, load_settings
    from fundament_secrets.provider import outside_sandbox

    passwd = os.path.realpath(pwd.getpwuid(os.getuid()).pw_dir)
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "secrets" / "store").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(elsewhere))
    problem = outside_sandbox(elsewhere / "secrets" / "store")
    assert problem and f"$HOME is {elsewhere}" in problem and passwd in problem
    with pytest.raises(StoreDenied, match=f"passwd home of uid {os.getuid()} is {passwd}"):
        load_settings("example", env={}, types=["memory"])


# -- review 1, findings 4 and 21: the public half --------------------------------------


@pytest.mark.parametrize("committed", [True, False])
def test_init_keeps_the_public_half_exactly_when_the_private_is_committed(store, monkeypatch,
                                                                          committed):
    from fundament_secrets import NotPushed

    def put(ref, data, *, replace=False):
        if committed:
            mem(store).data[ref] = data
        raise NotPushed("push failed", committed=committed)

    monkeypatch.setattr(mem(store), "put", put)
    with pytest.raises(NotPushed):
        store.init("host/h1/ssh-host-key")
    path = store.public_path("host/h1/ssh-host-key")
    assert path.is_file() is committed
    if committed:
        assert path.read_text().startswith("ssh-ed25519 ")
        assert not [f for f in store.check() if "private without public" in f.problem]


def test_init_removes_the_public_half_when_the_put_fails(store, monkeypatch):
    def put(ref, data, *, replace=False):
        raise SecretExists(f"{ref}: appeared meanwhile")

    monkeypatch.setattr(mem(store), "put", put)
    with pytest.raises(SecretExists):
        store.init("host/h1/ssh-host-key")
    assert not store.public_path("host/h1/ssh-host-key").exists()


def test_a_public_file_that_appears_meanwhile_stops_init_before_the_put(store, monkeypatch):
    path = store.public_path("host/h1/ssh-host-key")
    real = type(path).exists

    def exists_then_appear(self):
        found = real(self)
        if self == path and not found:
            self.parent.mkdir(parents=True, exist_ok=True)
            self.write_text("ssh-ed25519 AAAA other\n")
        return found

    monkeypatch.setattr(type(path), "exists", exists_then_appear)
    with pytest.raises(SecretExists, match="appeared meanwhile; nothing stored"):
        store.init("host/h1/ssh-host-key")
    assert mem(store).data == {} and path.read_text() == "ssh-ed25519 AAAA other\n"


def test_check_reports_a_private_key_without_its_public_half(store):
    store.init("host/h1/ssh-host-key")
    store.init("service/idp/admin-password")
    assert not [f for f in store.check() if "private without public" in f.problem]
    store.public_path("host/h1/ssh-host-key").unlink()
    found = [f for f in store.check() if "private without public" in f.problem]
    assert [f.ref for f in found] == ["host/h1/ssh-host-key"]


def test_pair_generators_and_only_they_return_a_public_half():
    from fundament_secrets import generator

    for name in ("password", "token", "wireguard", "ssh-key"):
        gen = generator(name)
        assert (gen.generate({})[1].public_half is not None) is gen.pair, name


def test_an_empty_home_variable_is_named_as_empty(tmp_path, monkeypatch):
    """Review 3 round 1 finding 5: "$HOME is , ..."."""
    from fundament_secrets.provider import outside_sandbox

    monkeypatch.setenv("HOME", "")
    assert "$HOME is empty, the passwd home" in outside_sandbox(tmp_path / "secrets" / "s")


def test_a_uid_without_a_passwd_entry_is_denied(tmp_path, monkeypatch):
    """Review 3 round 1 finding 4: a container's uid with no passwd entry raised a bare
    KeyError through status and the gate."""
    from fundament_secrets import StoreDenied
    from fundament_secrets.gitcrypt import GitCrypt
    from fundament_secrets.settings import settings_path

    def missing(uid):
        raise KeyError(f"getpwuid(): uid not found: {uid}")

    monkeypatch.setattr("pwd.getpwuid", missing)
    monkeypatch.delenv("HOME", raising=False)
    status = GitCrypt("example", {"checkout": str(tmp_path / "secrets" / "s")}).status()
    assert status.state == "denied" and "has no passwd entry" in status.detail
    with pytest.raises(StoreDenied, match="has no passwd entry"):
        settings_path("example")


def test_walk_warnings_collects_every_provider(store, monkeypatch):
    assert store.walk_warnings() == []
    monkeypatch.setattr(store.providers["memory"], "walk_warning", lambda: "near the bound",
                        raising=False)
    assert store.walk_warnings() == ["near the bound"]


def test_a_public_root_apart_from_the_view_takes_the_halves(store, tmp_path):
    """The converge loads the view from its snapshot and writes halves into the checkout."""
    root = tmp_path / "checkout" / "public"
    apart = Store(store.view, store.providers, root)
    apart.init("host/h1/ssh-host-key")
    assert (root / "host" / "h1" / "ssh-host-key.pub").is_file()
    assert not (store.view.site_dir / "public").exists()
    assert not [f for f in apart.check() if "public" in f.problem]


def test_a_public_half_is_never_written_through_a_link(store, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (store.view.site_dir / "public").mkdir()
    os.symlink(elsewhere, store.view.site_dir / "public" / "host")
    with pytest.raises(StoreDenied, match="component host is not a directory of its own"):
        store.init("host/h1/ssh-host-key")
    assert not list(elsewhere.rglob("*"))


def test_the_store_git_never_reads_replace_objects():
    from fundament_secrets.gitcrypt import GIT_ENV, git_env

    assert GIT_ENV["GIT_NO_REPLACE_OBJECTS"] == "1"
    assert git_env({"GIT_NO_REPLACE_OBJECTS": "0"})["GIT_NO_REPLACE_OBJECTS"] == "1"
