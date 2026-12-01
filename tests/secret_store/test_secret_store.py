"""The store over an in-memory provider: kinds, create-only, public files, limits, check, gate."""

import os
import stat

import pytest
from secret_fakes import SLOTS, build_store, derived, home_at

from fundament_secrets import (
    GeneratorError,
    KindError,
    LimitExceeded,
    RefError,
    SecretExists,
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


def test_init_refusals(store):
    with pytest.raises(GeneratorError, match="gate is mint"):
        store.init("account/svc-a/keytab")
    with pytest.raises(GeneratorError, match="gate is stop"):
        store.init("host/h1/bmc-login")
    with pytest.raises(RefError, match="no slot derives this ref"):
        store.init("site/other-token")
    assert mem(store).data == {}


def test_an_agent_cannot_satisfy_an_import_gate_with_a_generator(make_store):
    """A stop slot is imported only; init must not fill it."""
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


def test_a_slot_fixes_its_generator_and_parameters(store):
    """The slot's generator and parameters only."""
    assert store.init("service/idp/admin-password").fields["length"] == "32"
    with pytest.raises(TypeError):
        store.init("host/h1/ssh-host-key", "password")
    with pytest.raises(RefError, match="no slot derives this ref"):
        store.init("site/free")


def test_a_play_writes_only_a_mint_slot(make_store):
    """Secret_put's rule lives in the store."""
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
    """A store path outside a secrets segment is a boundary finding."""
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
    """The rule is never wider than the deny it relies on."""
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
    else:  # a component above the segment
        (home / "x" / "secrets" / "store").mkdir(parents=True)
        path = home / "X" / "secrets" / "store"
        if not path.exists():
            pytest.skip("a case-sensitive file system: no case variant resolves")
    assert problem in outside_sandbox(path)


def test_home_is_the_passwd_entry_and_a_disagreeing_home_variable_is_refused(tmp_path,
                                                                            monkeypatch):
    """The rule anchored at $HOME, the agent harness's deny at the
    passwd home; a wrapper's HOME made any directory below it pass."""
    import pwd

    from fundament_secrets import load_settings
    from fundament_secrets.provider import outside_sandbox

    passwd = os.path.realpath(pwd.getpwuid(os.getuid()).pw_dir)
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "secrets" / "store").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(elsewhere))
    problem = outside_sandbox(elsewhere / "secrets" / "store")
    assert problem and f"$HOME is {elsewhere}" in problem and passwd in problem
    with pytest.raises(StoreDenied, match=f"passwd home of uid {os.getuid()} is {passwd}"):
        load_settings("example", env={}, types=["memory"])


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




def test_a_parts_store_resolves_nothing_outside_its_prefix(tmp_path):
    """A part's slots lie in its site's store behind `parts/<part>/`, and what a run of the
    part is handed resolves nothing else: the site's value under a ref is not the part's, a
    name that would leave the prefix is no ref, and a public half lies in the part's own
    directory."""
    site = build_store(tmp_path / "site")
    part = build_store(tmp_path / "site", part="away", providers=site.providers)
    site.put("site/licence", b"SITE")
    assert not part.exists("site/licence")
    part.put("site/licence", b"PART")
    assert mem(site).data == {"site/licence": b"SITE", "parts/away/site/licence": b"PART"}
    assert (site.get("site/licence"), part.get("site/licence")) == (b"SITE", b"PART")
    handed = part.provider("site/licence")
    assert handed.get("site/licence") == b"PART" and handed.list() == ["site/licence"]
    for outside in ("../site/licence", "site/../licence", "/site/licence",
                    "parts/other/site/licence", "parts/away/site/licence"):
        with pytest.raises(RefError):
            handed.get(outside)
    part.init("host/h1/ssh-host-key")
    half = tmp_path / "site" / "public" / "parts" / "away" / "host" / "h1" / "ssh-host-key.pub"
    assert part.public_path("host/h1/ssh-host-key") == half and half.is_file()
    assert not site.public_path("host/h1/ssh-host-key").exists()


def test_a_sites_store_reads_nothing_below_parts(tmp_path):
    """A site's store lists, checks and reads none of what its parts keep in it: a part's
    name is no ref of the site, and a part's slots and public halves are no finding of the
    site's check."""
    known = {"host": frozenset({"h1"}), "service": frozenset(), "account": frozenset(),
             "person": frozenset()}
    site = build_store(tmp_path / "site", slots=(), entities=known)
    part = build_store(tmp_path / "site", part="away", providers=site.providers)
    part.init("host/h1/ssh-host-key")
    part.put("site/licence", b"PART")
    assert sorted(mem(site).data) == ["parts/away/host/h1/ssh-host-key",
                                      "parts/away/site/licence"]
    assert site.list() == [] and site.check() == []
    for ref in ("parts/away/site/licence", "parts/away/host/h1/ssh-host-key"):
        for read in (site.get, site.exists, site.delete):
            with pytest.raises(RefError):
                read(ref)
    assert part.list() == ["host/h1/ssh-host-key", "site/licence"]
