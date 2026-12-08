"""The git-crypt provider against a temporary store: two clones of a local bare remote.

Clones keep their git dir beside the tree (a sandbox may refuse writes to */.git/config).
"""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest
from stand_in import stand_in

from fundament_cli import controller
from fundament_cli.converge import boundary
from fundament_secrets import (
    LockBusy,
    NotPushed,
    SecretError,
    SecretExists,
    SecretMissing,
    SettingsError,
    StoreDenied,
    StoreLocked,
    TransactionConflict,
    gitcrypt,
    parse_ref,
)
from fundament_secrets.gitcrypt import HEADER, LOCK, GitCrypt
from fundament_secrets.provider import provider_class

pytestmark = pytest.mark.skipif(shutil.which("git-crypt") is None,
                                reason="git-crypt is not installed")

ATTRIBUTES = """\
** filter=git-crypt diff=git-crypt
.gitattributes !filter !diff
README !filter !diff
site/plain/** !filter !diff
"""
R = parse_ref
KEY = "example.example.org"


class World:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.remote = root / "remote.git"

    def git(self, cwd: Path, *args: str, check=True) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                              check=check)

    def clone(self, name: str) -> Path:
        path = self.root / name
        self.git(self.root, "clone", "-q", f"--separate-git-dir={path}.gitdir",
                 str(self.remote), str(path))
        path.chmod(0o700)
        return path

    def tip(self) -> str:
        return self.git(self.root, "--git-dir", str(self.remote), "rev-parse",
                        "main").stdout.strip()

    def log(self) -> list[str]:
        return self.git(self.root, "--git-dir", str(self.remote), "log", "--format=%s",
                        "main").stdout.splitlines()

    def provider(self, clone: Path, **settings) -> GitCrypt:
        return GitCrypt("example", {"checkout": str(clone), **settings}, key=KEY)


@pytest.fixture
def world(tmp_path: Path, monkeypatch):
    from secret_fakes import sandboxed

    # Home stays the temp directory when a test undoes its own monkeypatch.
    pinned = pytest.MonkeyPatch()
    # The provider refuses a checkout outside the rule.
    tmp_path = sandboxed(tmp_path, pinned, "world")
    template = tmp_path / "template"
    template.mkdir()
    gitconfig = tmp_path / "gitconfig"
    gitconfig.write_text("[user]\n\tname = Test\n\temail = test@example.org\n"
                         f"[init]\n\tdefaultBranch = main\n\ttemplateDir = {template}\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconfig))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    # A normal shell sets neither; a harness may, and must not change what is tested.
    monkeypatch.delenv("GIT_SSH_COMMAND", raising=False)
    monkeypatch.delenv("GIT_SSH", raising=False)
    w = World(tmp_path)
    w.git(tmp_path, "init", "-q", "--bare", str(w.remote))
    w.git(tmp_path, "--git-dir", str(w.remote), "config", "receive.denyNonFastForwards", "true")
    a = w.clone("a")
    subprocess.run(["git-crypt", "init"], cwd=a, check=True, capture_output=True)
    (a / ".gitattributes").write_text(ATTRIBUTES)
    (a / "README").write_text("store\n")
    (a / ".fundament-store").write_text(json.dumps({"format": 1, "site": "example"}))
    w.git(a, "add", ".")
    w.git(a, "commit", "-q", "-m", "store: init")
    w.git(a, "push", "-q", "-u", "origin", "HEAD:main")
    w.key = tmp_path / "store.key"
    subprocess.run(["git-crypt", "export-key", str(w.key)], cwd=a, check=True)
    b = w.clone("b")
    subprocess.run(["git-crypt", "unlock", str(w.key)], cwd=b, check=True, capture_output=True)
    w.a, w.b = a, b
    yield w
    pinned.undo()


def test_registered_as_a_provider():
    assert provider_class("git-crypt") is GitCrypt


def test_every_operation(world):
    a = world.provider(world.a)
    assert a.status().state == "usable"
    a.put(R("host/h1/bmc-login"), b'{"a": "b"}')
    path = world.a / "host/h1/bmc-login"
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert a.get(R("host/h1/bmc-login")) == b'{"a": "b"}'
    assert a.exists(R("host/h1/bmc-login")) and not a.exists(R("host/h1/other"))
    assert a.list() == ["host/h1/bmc-login"]
    with pytest.raises(SecretExists):
        a.put(R("host/h1/bmc-login"), b"x")
    a.put(R("host/h1/bmc-login"), b'{"c": "d"}', replace=True)
    assert a.get(R("host/h1/bmc-login")) == b'{"c": "d"}'
    a.delete(R("host/h1/bmc-login"))
    with pytest.raises(SecretMissing):
        a.get(R("host/h1/bmc-login"))
    with pytest.raises(SecretMissing):
        a.delete(R("host/h1/bmc-login"))
    assert world.log()[:3] == ["secret: delete host/h1/bmc-login",
                               "secret: replace host/h1/bmc-login",
                               "secret: put host/h1/bmc-login"]
    blob = subprocess.run(["git", "cat-file", "blob", "HEAD~1:host/h1/bmc-login"],
                          cwd=world.a, capture_output=True, check=True).stdout
    assert blob.startswith(HEADER)


def test_remote_holds_ciphertext_only(world):
    world.provider(world.a).put(R("site/token"), b"plain-value")
    raw = subprocess.run(["git", "--git-dir", str(world.remote), "cat-file", "blob",
                          "main:site/token"], capture_output=True, check=True).stdout
    assert raw.startswith(HEADER) and b"plain-value" not in raw


def test_case_a_different_refs_both_land(world, monkeypatch):
    a, b = world.provider(world.a), world.provider(world.b)
    old = world.tip()
    push = a._push
    monkeypatch.setattr(a, "_push", lambda git, branch: (
        b.put(R("host/h2/key"), b"b"), push(git, branch))[1])
    a.put(R("host/h1/key"), b"a")
    assert set(world.log()[:2]) == {"secret: put host/h1/key", "secret: put host/h2/key"}
    assert world.git(world.root, "--git-dir", str(world.remote), "merge-base", "--is-ancestor",
                     old, "main", check=False).returncode == 0
    # The push rebased a: what it wrote and what the rebase brought are both read.
    assert (a.get(R("host/h1/key")), a.get(R("host/h2/key"))) == (b"a", b"b")


def test_case_b_same_ref_one_wins_loser_clean(world, monkeypatch):
    a, b = world.provider(world.a), world.provider(world.b)
    push = a._push
    monkeypatch.setattr(a, "_push", lambda git, branch: (
        b.put(R("host/h1/key"), b"from-b"), push(git, branch))[1])
    with pytest.raises(TransactionConflict, match="dropped"):
        a.put(R("host/h1/key"), b"from-a")
    assert world.git(world.a, "status", "--porcelain").stdout == ""
    assert world.git(world.a, "rev-parse", "HEAD").stdout.strip() == world.tip()
    assert a.get(R("host/h1/key")) == b"from-b"


def test_case_c_remote_down_is_unreachable(world):
    a = world.provider(world.a)
    world.remote.rename(world.root / "down.git")
    assert a.status().state == "usable"
    assert a.status(remote=True).state == "unreachable"


def test_case_d_committed_not_pushed_then_pushed_first(world, monkeypatch):
    a = world.provider(world.a)
    push = a._push
    down = world.root / "down.git"
    monkeypatch.setattr(a, "_push", lambda git, branch: (world.remote.rename(down),
                                                         push(git, branch))[1])
    with pytest.raises(NotPushed, match="committed, not pushed"):
        a.put(R("host/h1/minted"), b"m")
    monkeypatch.undo()
    down.rename(world.remote)
    assert a.exists(R("host/h1/minted"))
    a.put(R("host/h1/next"), b"n")
    assert world.log()[:2] == ["secret: put host/h1/next", "secret: put host/h1/minted"]


def test_case_e_keyless_clone_is_locked_everywhere(world):
    c = world.provider(world.clone("c"))
    tip = world.tip()
    assert c.status().state == "locked"
    for call in (lambda: c.get(R("site/x")), lambda: c.exists(R("site/x")),
                 lambda: c.put(R("site/x"), b"plain"), lambda: c.delete(R("site/x")),
                 lambda: c.list()):
        with pytest.raises(StoreLocked):
            call()
    assert world.tip() == tip


def test_case_f_outside_coverage_is_refused_before_commit(world):
    a = world.provider(world.a)
    head = world.git(world.a, "rev-parse", "HEAD").stdout
    with pytest.raises(StoreDenied, match="outside git-crypt coverage"):
        a.put(R("site/plain/token"), b"x")
    assert world.git(world.a, "rev-parse", "HEAD").stdout == head
    assert not (world.a / "site/plain").exists()


def test_plaintext_blob_is_caught_after_commit(world, monkeypatch):
    """The third guard alone: with the attribute check bypassed, a plaintext commit is undone."""
    b = world.provider(world.b)
    monkeypatch.setattr(b, "_covered", lambda git, ref: None)
    tip = world.tip()
    head = world.git(world.b, "rev-parse", "HEAD").stdout
    with pytest.raises(StoreDenied, match="not encrypted"):
        b.put(R("site/plain/token"), b"plain")
    assert world.tip() == tip
    assert world.git(world.b, "rev-parse", "HEAD").stdout == head
    assert world.git(world.b, "status", "--porcelain").stdout == ""


def test_another_sites_store_and_bad_settings(world):
    assert GitCrypt("other", {"checkout": str(world.a)}, key=KEY).status().state == "denied"
    # cli-iface: the default checkout, not made yet, is no store and no boundary finding.
    assert GitCrypt("example", {}, key=KEY).status().state == "unconfigured"
    assert "init-store" in GitCrypt("example", {}, key=KEY).status().detail
    assert GitCrypt("example", {}, key=KEY).paths() == ()
    assert GitCrypt("example", {"checkout": "relative"}, key=KEY).status().state == "unconfigured"
    assert GitCrypt("example", {"checkout": str(world.a / "host")}, key=KEY).status().state == \
        "unconfigured"
    with pytest.raises(SettingsError):
        GitCrypt("example", {}, key=KEY).get(R("site/x"))


def test_dirty_tree_and_busy_lock(world):
    a = world.provider(world.a, lock_wait_sec=0)
    gitdir = Path(world.git(world.a, "rev-parse", "--absolute-git-dir").stdout.strip())
    with open(gitdir / LOCK, "a+") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        held.write("pid 1 on elsewhere: put site/y\n")
        held.flush()
        with pytest.raises(LockBusy, match="elsewhere"):
            a.put(R("site/x"), b"x")
    (world.a / "README").write_text("changed\n")
    with pytest.raises(TransactionConflict, match="not clean"):
        a.put(R("site/x"), b"x")


def test_store_over_git_crypt(world, tmp_path):
    from secret_fakes import SLOTS

    from fundament_secrets import SiteView, Store, StoreConfig

    view = SiteView("example", tmp_path / "site", StoreConfig("git-crypt"), "example.org",
                    {"host": frozenset({"h1"}), "service": frozenset({"idp"})}, SLOTS)
    store = Store(view, {"git-crypt": world.provider(world.a)})
    public = store.init("host/h1/ssh-host-key")
    assert store.public_path("host/h1/ssh-host-key").read_bytes() == public.public_half + b"\n"
    store.put("host/h1/bmc-login", b'{"user": "u", "password": "p"}\n')
    assert store.get("host/h1/bmc-login") == {"user": "u", "password": "p"}
    result = store.gate()
    assert set(result.generated) == {"service/idp/admin-password"}
    assert len(store.get("service/idp/admin-password")) == 32  # read right after its write
    assert result.to_mint == ["account/svc-a/keytab"]
    assert {f.ref for f in store.check() if "missing" in f.problem} == {"account/svc-a/keytab"}


def test_a_run_on_another_clone_sees_what_was_written_through_the_first(world, tmp_path):
    """G5: the refresh a run makes before its gate brings clone B to the remote's tip, so a
    value replaced through A and a mint slot A filled are what B's gate sees. Read with
    `exists` and the commit that wrote the ref, never the value."""
    from secret_fakes import derived

    from fundament_secrets import SiteView, Store, StoreConfig

    ref, minted = "host/h1/bmc-login", "account/svc-a/keytab"
    view = SiteView("example", tmp_path / "site", StoreConfig("git-crypt"), "example.org",
                    {"host": frozenset({"h1"}), "account": None},
                    (derived(ref, "record", "stop"), derived(minted, "blob", "mint")))
    a = world.provider(world.a)
    b = Store(view, {"git-crypt": world.provider(world.b)})
    a.put(R(ref), b'{"v": "1"}')
    b.refresh()
    a.put(R(ref), b'{"v": "2"}', replace=True)
    a.put(R(minted), b"k")

    def wrote(clone: Path) -> str:
        return world.git(clone, "log", "-1", "--format=%H", "--", ref).stdout.strip()

    assert wrote(world.b) != wrote(world.a)
    assert b.gate().to_mint == [minted]  # stale: B's play would mint a second credential
    assert "fast-forwarded" in b.refresh()["git-crypt"]
    assert wrote(world.b) == wrote(world.a) and b.exists(ref)
    assert b.gate().to_mint == []


def test_a_clone_only_ahead_passes_the_refresh_and_a_diverged_one_is_refused(world,
                                                                            monkeypatch):
    """A write whose push failed leaves clone B ahead: it holds all the remote has, so the
    refresh passes and leaves the commit for the next write to push. Once A wrote too, the
    two diverged: refused naming both commits, nothing changed."""
    b = world.provider(world.b)
    push, down = b._push, world.root / "down.git"
    monkeypatch.setattr(b, "_push", lambda git, branch: (world.remote.rename(down),
                                                         push(git, branch))[1])
    with pytest.raises(NotPushed, match="committed, not pushed"):
        b.put(R("host/h1/minted"), b"m")
    monkeypatch.undo()
    down.rename(world.remote)
    head = world.git(world.b, "rev-parse", "HEAD").stdout.strip()
    assert b.refresh() == ("the clone holds 1 commit(s) its remote lacks; the next store "
                           "write pushes them")
    assert world.tip() != head  # the refresh pushes nothing
    world.provider(world.a).put(R("host/h1/bmc-login"), b'{"a": "b"}')
    with pytest.raises(TransactionConflict,
                       match=f"HEAD {head} and origin/main {world.tip()} have diverged"):
        b.refresh()
    assert world.git(world.b, "rev-parse", "HEAD").stdout.strip() == head


def test_unpushed_writes_are_named_and_pushed_on_request(world, monkeypatch):
    """What a run's end reads and sends: the commits the remote lacks by their subjects,
    offline too; a push that cannot reach the remote keeps them."""
    a = world.provider(world.a)
    assert a.unpushed() is None
    push, down = a._push, world.root / "down.git"
    monkeypatch.setattr(a, "_push", lambda git, branch: (world.remote.rename(down),
                                                         push(git, branch))[1])
    with pytest.raises(NotPushed, match="committed, not pushed"):
        a.put(R("host/h1/minted"), b"m")
    monkeypatch.undo()
    held = a.unpushed()  # the remote is still gone: nothing is fetched
    assert held.remote == "origin" and held.copy == str(world.a)
    assert [line.split(" ", 1)[1] for line in held.commits] == ["secret: put host/h1/minted"]
    with pytest.raises(NotPushed, match="not pushed"):
        a.push()
    down.rename(world.remote)
    assert a.push() == 1 and a.unpushed() is None
    assert world.log()[0] == "secret: put host/h1/minted"


def test_a_put_after_an_interrupted_write_repairs_and_stores(world, tmp_path):
    """Each state a dead write leaves that a write repairs (the store's own rebase, a
    marker without a rebase, a commit not pushed), then a write through the Store: put,
    init and put_minted each repair it and land, where a read is still refused."""
    from secret_fakes import SLOTS

    from fundament_secrets import SiteView, Store, StoreConfig

    view = SiteView("example", tmp_path / "site", StoreConfig("git-crypt"), "example.org",
                    {"host": frozenset({"h1"}), "service": frozenset({"idp"}),
                     "account": None}, SLOTS)
    provider = world.provider(world.a)
    store = Store(view, {"git-crypt": provider})
    gitdir = Path(f"{world.a}.gitdir")

    def dead_rebase() -> None:
        kill_in_rebase(world, tmp_path)
        with pytest.raises(StoreDenied, match="the next write"):
            store.list()

    def stale_marker() -> None:
        gitcrypt._mark(gitcrypt._Git(world.a))

    def unpushed() -> None:
        """A run whose push failed after its commit (the remote went down meanwhile)."""
        down = world.root / "down.git"
        ref = R(f"site/pending-{len(world.log())}")
        push = provider._push
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(provider, "_push", lambda git, branch: (world.remote.rename(down),
                                                                  push(git, branch))[1])
            with pytest.raises(NotPushed, match="committed, not pushed"):
                provider.put(ref, b"p")
        down.rename(world.remote)

    writes = {
        "put": lambda: store.put("host/h1/bmc-login", b'{"user": "u", "password": "p"}\n',
                                 replace=True),
        "init": lambda: store.init("host/h1/ssh-host-key"),
        "put_minted": lambda: store.put_minted("account/svc-a/keytab", b"k", replace=False),
    }
    for state in (dead_rebase, stale_marker, unpushed):
        for name, write in writes.items():
            state()
            write()
            assert not (gitdir / "rebase-merge").exists(), (state.__name__, name)
            assert not (gitdir / gitcrypt.REBASING).exists(), (state.__name__, name)
            assert clean(world, world.a) and head(world, world.a) == world.tip(), \
                (state.__name__, name)
            if name != "put":
                store.delete({"init": "host/h1/ssh-host-key",
                              "put_minted": "account/svc-a/keytab"}[name])
    tree = world.git(world.root, "--git-dir", str(world.remote), "ls-tree", "-r",
                     "--name-only", "main").stdout.split()
    for ref in (p for p in tree if p.startswith(("host/", "site/", "account/"))):
        blob = subprocess.run(["git", "--git-dir", str(world.remote), "cat-file", "blob",
                               f"main:{ref}"], capture_output=True, check=True).stdout
        assert blob[:len(HEADER)] == HEADER, ref


def kill_in_rebase(world, tmp_path: Path) -> None:
    """A run killed inside its rebase: marker, nonce in the state directory, stopped."""
    editor = tmp_path / "killed-editor"
    stand_in(editor, "#!/bin/sh\nprintf '%s\\n' \"$NONCE\" > \"$STATE\"\n"
             "printf 'break\\n' > \"$1\"\n")
    world.provider(world.b).put(R(f"site/other-{len(world.log())}"), b"o")
    world.git(world.a, "fetch", "-q")
    nonce = gitcrypt._mark(gitcrypt._Git(world.a))
    subprocess.run(["git", "rebase", "-q", "-i", "@{upstream}"], cwd=world.a, check=True,
                   capture_output=True,
                   env={**os.environ, "GIT_SEQUENCE_EDITOR": str(editor), "NONCE": nonce,
                        "STATE": str(Path(f"{world.a}.gitdir") / "rebase-merge" / gitcrypt.NONCE)})
    assert world.provider(world.a)._interrupted(gitcrypt._Git(world.a)) == "ours"


def test_a_gate_after_an_interrupted_write_repairs_and_generates(world, tmp_path):
    """The gate is a write when it has a slot to generate: the store's own dead rebase is
    repaired before its reads and the slot is created. A gate that cannot generate stays a
    read and is refused as any read is."""
    from secret_fakes import SLOTS

    from fundament_secrets import SiteView, Store, StoreConfig

    view = SiteView("example", tmp_path / "site", StoreConfig("git-crypt"), "example.org",
                    {"host": frozenset({"h1"}), "service": frozenset({"idp"}),
                     "account": None}, SLOTS)
    store = Store(view, {"git-crypt": world.provider(world.a)})
    key, login = (next(d for d in SLOTS if d.ref == ref)
                  for ref in ("host/h1/ssh-host-key", "host/h1/bmc-login"))
    gitdir = Path(f"{world.a}.gitdir")
    store.put("host/h1/bmc-login", b'{"user": "u", "password": "p"}\n')

    kill_in_rebase(world, tmp_path)
    with pytest.raises(StoreDenied, match="the next write"):
        store.gate([login])
    assert (gitdir / "rebase-merge").exists()

    result = store.gate([key, login])
    assert list(result.generated) == ["host/h1/ssh-host-key"] and not result.missing
    assert not (gitdir / "rebase-merge").exists()
    assert not (gitdir / gitcrypt.REBASING).exists()
    assert clean(world, world.a) and head(world, world.a) == world.tip()


def head(world, clone: Path) -> str:
    return world.git(clone, "rev-parse", "HEAD").stdout.strip()


def clean(world, clone: Path) -> bool:
    return world.git(clone, "status", "--porcelain", "--ignored").stdout == ""


def global_config(world, tmp_path: Path, monkeypatch, extra: str, user=True) -> None:
    config = tmp_path / "gitconfig-extra"
    ident = "[user]\n\tname = Test\n\temail = test@example.org\n" if user else \
        "[user]\n\tuseConfigOnly = true\n"
    config.write_text(ident + "[init]\n\tdefaultBranch = main\n" + extra)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    for name in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME",
                 "GIT_COMMITTER_EMAIL", "EMAIL"):
        monkeypatch.delenv(name, raising=False)


def test_a_failed_commit_rolls_back_and_the_next_write_works(world, tmp_path, monkeypatch):
    """A failed commit; the checkout returns to its start. No identity no longer
    fails it (the store's identity is fixed), so the failure is injected."""
    a = world.provider(world.a)
    start = head(world, world.a)
    global_config(world, tmp_path, monkeypatch, "", user=False)
    interrupt_at(monkeypatch, "commit", StoreDenied("git commit: failed"))
    with pytest.raises(StoreDenied, match="git commit"):
        a.put(R("site/new"), b"value")
    assert head(world, world.a) == start and clean(world, world.a)
    assert not (world.a / "site/new").exists()
    monkeypatch.undo()
    a.put(R("site/new"), b"value")
    assert world.log()[0] == "secret: put site/new"


def test_user_hooks_and_signing_never_run_on_the_store(world, tmp_path, monkeypatch):
    """A failing (or printing) hook and gpgsign without an agent."""
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    for name in ("pre-commit", "commit-msg", "pre-push"):
        stand_in(hooks / name, "#!/bin/sh\necho HOOK-RAN >&2\nexit 1\n")
    global_config(world, tmp_path, monkeypatch,
                  f"[core]\n\thooksPath = {hooks}\n[commit]\n\tgpgsign = true\n"
                  "[gpg]\n\tprogram = /usr/bin/false\n")
    a = world.provider(world.a)
    a.put(R("site/hooked"), b"value")
    assert world.log()[0] == "secret: put site/hooked"


def test_many_forks_queue_on_the_lock_and_all_land(world):
    """One write per host from parallel forks, the documented wait."""
    from concurrent.futures import ThreadPoolExecutor

    refs = [f"host/h{n}/key" for n in range(8)]

    def put(ref):
        return world.provider(world.a).put(R(ref), ref.encode())

    with ThreadPoolExecutor(len(refs)) as pool:
        assert list(pool.map(put, refs)) == [True] * len(refs)
    assert {f"secret: put {ref}" for ref in refs} <= set(world.log())
    assert clean(world, world.a)


def test_a_checkout_outside_a_secrets_segment_is_refused(world, tmp_path):
    """The path rule is mechanical in the provider, not only in check."""
    import shutil

    from fundament_secrets import Store

    plain = tmp_path / "plain"
    shutil.copytree(world.a, plain, symlinks=True)
    shutil.copytree(f"{world.a}.gitdir", f"{plain}.gitdir", symlinks=True)
    (plain / ".git").write_text(f"gitdir: {plain}.gitdir\n")
    outside = world.provider(plain)
    assert outside.status().state == "denied"
    assert "no 'secrets' path segment" in outside.status().detail
    for call in (lambda: outside.get(R("site/x")), lambda: outside.exists(R("site/x")),
                 lambda: outside.put(R("site/x"), b"x"), lambda: outside.delete(R("site/x")),
                 lambda: outside.list()):
        with pytest.raises(StoreDenied, match="git-crypt.checkout .* no 'secrets' path segment"):
            call()
    store = Store.__new__(Store)
    store.providers = {"git-crypt": outside}
    assert [f.ref for f in store.boundary()] == ["git-crypt:"]
    link = world.root / "link"
    link.symlink_to(world.a)
    linked = world.provider(link)
    assert linked.status().state == "denied"  # refused either way
    assert f"{link} is not its real path" in linked.status().detail
    with pytest.raises(StoreDenied, match="not its real path"):
        linked.get(R("site/x"))


def interrupt_at(monkeypatch, step: str, exc=KeyboardInterrupt) -> None:
    from fundament_secrets import gitcrypt

    real = gitcrypt._Git.run

    def run(self, *args, **kwargs):
        if args[0] == step:
            raise exc() if isinstance(exc, type) else exc
        return real(self, *args, **kwargs)

    monkeypatch.setattr(gitcrypt._Git, "run", run)




# -- a controller's default checkout and init-store (cli-iface) ----------------------


def test_the_checkout_defaults_beside_the_settings_file(tmp_path, monkeypatch):
    from secret_fakes import home_at

    home_at(monkeypatch, tmp_path)
    default = GitCrypt("example", {}, key=KEY)
    assert default.root == tmp_path / ".config" / "fundament" / "secrets" / KEY
    named = GitCrypt("example", {"checkout": str(tmp_path / "secrets" / "s")}, key=KEY)
    assert named.root == tmp_path / "secrets" / "s"
    assert GitCrypt("example", {}, key=KEY).unconfigured() is None


def test_init_store_creates_a_store_the_provider_opens(world, tmp_path):
    """Without a remote the store is committed and waits for one; with it, usable at once.
    The world's home is the temp directory, so the default lies under it."""
    provider = GitCrypt("example", {}, key=KEY)
    root = provider.root
    assert root == tmp_path / ".config" / "fundament" / "secrets" / KEY
    outcome = provider.init_store()
    assert outcome.startswith(f"created {root} without a remote")
    assert "push -u origin main" in outcome
    assert stat.S_IMODE(os.stat(root).st_mode) == 0o700
    assert (root / ".gitattributes").read_text() == \
        "** filter=git-crypt diff=git-crypt\n.gitattributes !filter !diff\n"
    assert json.loads((root / ".fundament-store").read_text()) == {"format": 1, "site": "example"}
    blob = subprocess.run(["git", "cat-file", "blob", "HEAD:.fundament-store"], cwd=root,
                          capture_output=True, check=True).stdout
    assert blob.startswith(HEADER)
    assert (root / ".git" / "git-crypt" / "keys").is_dir()
    status = provider.status()
    assert status.state == "unconfigured" and "tracks nothing" in status.detail
    with pytest.raises(SettingsError, match="exists and is not empty"):
        provider.init_store()
    shutil.rmtree(root)
    assert "no such directory; `fundament secret init-store`" in \
        provider.status().detail
    remote = tmp_path / "store.git"
    world.git(tmp_path, "init", "-q", "--bare", str(remote))
    assert provider.init_store(str(remote)).startswith(f"created {root}, pushed to origin")
    assert provider.status().state == "usable"
    provider.put(R("host/h1/bmc-login"), b'{"a": "b"}')
    log = world.git(tmp_path, "--git-dir", str(remote), "log", "--format=%s", "main").stdout
    assert log.splitlines() == ["secret: put host/h1/bmc-login", "store: init example"]
    assert GitCrypt("other", {"checkout": str(root)}, key=KEY).status().state == "denied"


def test_init_store_refuses_a_path_off_the_rule_and_a_missing_git_crypt(world, tmp_path,
                                                                        monkeypatch):
    off = GitCrypt("example", {"checkout": str(tmp_path / "plain")}, key=KEY)
    with pytest.raises(SettingsError, match="has no 'secrets' path segment"):
        off.init_store()
    assert not (tmp_path / "plain").exists()
    monkeypatch.setattr("fundament_secrets.gitcrypt.shutil.which", lambda name: None)
    with pytest.raises(SettingsError, match="install the package git-crypt"):
        GitCrypt("example", {}, key=KEY).init_store()
    assert not GitCrypt("example", {}, key=KEY).root.exists()


# -- a value planted by whoever may push, without the key ----------------------------


def plant(world, files: dict[str, bytes]) -> str:
    """A commit of blobs as they are, pushed from a clone that never had the key."""
    c = world.root / "pusher"
    if not c.exists():
        world.clone("pusher")
    world.git(c, "fetch", "-q")
    world.git(c, "read-tree", "origin/main")
    for path, data in files.items():
        blob = subprocess.run(["git", "hash-object", "-w", "--no-filters", "--stdin"], cwd=c,
                              input=data, capture_output=True, check=True).stdout.decode().strip()
        world.git(c, "update-index", "--add", "--cacheinfo", f"100644,{blob},{path}")
    tree = world.git(c, "write-tree").stdout.strip()
    commit = world.git(c, "commit-tree", tree, "-p", "origin/main", "-m", "x").stdout.strip()
    world.git(c, "push", "-q", "origin", f"{commit}:main")
    return commit


def unlocked(world, name: str) -> Path:
    path = world.clone(name)
    subprocess.run(["git-crypt", "unlock", str(world.key)], cwd=path, capture_output=True,
                   check=True)
    return path


def state(world, clone: Path) -> tuple:
    files = {p.relative_to(clone): p.read_bytes() for p in clone.rglob("*") if p.is_file()}
    return head(world, clone), world.git(clone, "ls-files", "-s").stdout, files


KEY_REF, NEW_REF = R("host/h1/key"), R("host/h1/new")
# Longer than git-crypt's header and nonce: 0.7.0 checks a shorter file in the clear out empty.
PLANTED = b"chosen by whoever may push, in the clear"
ENCODING = "host/h1/key working-tree-encoding=UTF-7\n"


@pytest.mark.parametrize("ref, files, opens", [
    (KEY_REF, {KEY_REF: PLANTED}, True),
    (NEW_REF, {NEW_REF: PLANTED}, True),
    # The blob has git-crypt's header; git recodes it before the filter, which then finds none.
    # A fresh clone is dirty with it, and git-crypt refuses to unlock one.
    (KEY_REF, {KEY_REF: HEADER + PLANTED, ".gitattributes": (ATTRIBUTES + ENCODING).encode()},
     False),
], ids=["over a ref", "a new ref", "an encoding"])
def test_a_value_is_read_only_from_a_blob_that_was_encrypted_in_the_commit(world, ref, files,
                                                                           opens):
    """In the clone that pulled it by hand and in a fresh one, the planted text is in the
    unlocked checkout and no value."""
    a, b = world.provider(world.a), world.provider(world.b)
    a.put(KEY_REF, b"right")
    b.refresh()
    commit = plant(world, files)
    world.git(world.b, "pull", "-q", "--ff-only")
    for clone in (world.b, *([unlocked(world, "fresh")] if opens else [])):
        assert b"chosen" in (clone / ref).read_bytes() and head(world, clone) == commit
        with pytest.raises(StoreDenied, match=f"{ref} .*{commit}"):
            world.provider(clone).get(ref)


def test_a_blob_with_less_than_header_and_nonce_is_no_value(world):
    """git-crypt 0.7.0 smudges one to an empty file and exits 0: an empty value planted
    without the key."""
    a, b = world.provider(world.a), world.provider(world.b)
    a.put(KEY_REF, b"right")
    b.refresh()
    commit = plant(world, {KEY_REF: HEADER})
    with pytest.raises(StoreDenied, match=f"{KEY_REF} .*{commit}"):
        b.refresh()
    world.git(world.b, "pull", "-q", "--ff-only")
    with pytest.raises(SecretError):
        b.get(KEY_REF)
    assert list(b.planted()) == [KEY_REF]


@pytest.mark.parametrize("path, held", [("host/h1/KEY", True), ("host/h1/\u212aey", False)])
def test_a_path_the_file_system_takes_for_a_ref_is_not_read_as_it(world, path, held):
    """Where the file system folds case, the planted path is the ref's own file while the
    ref's blob stays as it was: over a ref the clone held, or written after one that comes
    with it. Where it does not, the ref reads as before."""
    a, b = world.provider(world.a), world.provider(world.b)
    a.put(KEY_REF, b"right")
    if held:
        b.refresh()
    plant(world, {path: PLANTED})
    world.git(world.b, "pull", "-q", "--ff-only")  # no ref of its own: only the read sees it
    if (world.b / KEY_REF).read_bytes() == PLANTED:
        with pytest.raises(StoreDenied, match=f"{KEY_REF} .commit .*: the file in the checkout"):
            b.get(KEY_REF)
    else:
        assert b.get(KEY_REF) == b"right"


def test_a_refresh_brings_no_ref_that_is_not_encrypted(world):
    """Refused with the refs and the commit before anything of the checkout changes, and
    after a hand pull brought them; a repair by hand passes it again."""
    a, b = world.provider(world.a), world.provider(world.b)
    a.put(KEY_REF, b"right")
    b.refresh()
    good, before = head(world, world.b), state(world, world.b)
    commit = plant(world, {KEY_REF: b"chosen", NEW_REF: b"chosen"})
    both = rf"{KEY_REF} \(commit {commit}\), {NEW_REF} \(commit {commit}\)"
    with pytest.raises(StoreDenied, match=f"{both}: not encrypted in {commit}"):
        b.refresh()
    assert state(world, world.b) == before
    assert b.get(KEY_REF) == b"right" and not b.exists(NEW_REF)

    world.git(world.b, "pull", "-q", "--ff-only")
    with pytest.raises(StoreDenied, match=f"{both}: not encrypted in HEAD"):
        b.refresh()
    assert b.status().state == "denied" and NEW_REF in b.status().detail

    world.git(world.b, "checkout", "-q", good, "--", KEY_REF)
    world.git(world.b, "rm", "-q", "-f", "--", NEW_REF)
    world.git(world.b, "commit", "-q", "-m", "restore")
    assert "the next store write pushes them" in b.refresh()
    assert b.get(KEY_REF) == b"right" and b.status().state == "usable"


def test_a_file_its_commit_does_not_hold_is_no_value(world):
    a = world.provider(world.a)
    (world.a / "host/h1").mkdir(parents=True)
    (world.a / NEW_REF).write_bytes(b"chosen")
    commit = head(world, world.a)
    with pytest.raises(StoreDenied, match=f"{NEW_REF}: .*{commit} has none .untracked"):
        a.get(NEW_REF)
    world.git(world.a, "add", "--", NEW_REF)
    with pytest.raises(StoreDenied, match=f"{NEW_REF}: .*{commit} has none .untracked"):
        a.get(NEW_REF)
    world.git(world.a, "rm", "-q", "-f", "--", NEW_REF)
    a.put(KEY_REF, b"right")
    (world.a / KEY_REF).write_bytes(b"edited")
    with pytest.raises(StoreDenied, match=f"{KEY_REF} .commit {head(world, world.a)}.: the file"):
        a.get(KEY_REF)
    with pytest.raises(SecretMissing):
        a.get(R("host/h1/absent"))


def test_check_names_a_planted_ref_once_and_a_failed_put_leaves_no_public_half(world, tmp_path):
    """A planted value is none of this put's: the half it wrote goes, as for any other."""
    from secret_fakes import SLOTS, ssh_key

    from fundament_secrets import SiteView, Store, StoreConfig

    view = SiteView("example", tmp_path / "site", StoreConfig("git-crypt"), "example.org",
                    {"host": frozenset({"h1"}), "service": frozenset({"idp"}),
                     "account": None}, SLOTS)
    store = Store(view, {"git-crypt": world.provider(world.a)})
    slot, orphan = "host/h1/ssh-host-key", "site/of-no-slot"
    commit = plant(world, {slot: b"chosen", orphan: b"chosen"})
    world.git(world.a, "pull", "-q", "--ff-only")
    for ref in (slot, orphan):
        found = [f.problem for f in store.check() if f.ref == ref and commit in f.problem]
        assert len(found) == 1, (ref, found)
    with pytest.raises(SecretError):
        store.put(slot, ssh_key(b"s" * 32)[0])
    assert not store.public_path(slot).exists()
    with pytest.raises(SecretMissing):
        store.get("account/svc-a/keytab")


def test_a_store_with_a_named_key_is_read_with_that_key(world, tmp_path):
    root = tmp_path / "secrets" / "named"
    remote = tmp_path / "named.git"
    world.git(tmp_path, "init", "-q", "--bare", str(remote))
    named = world.provider(root, key_name="ops")
    named.init_store(str(remote))
    named.put(KEY_REF, b"right")
    assert named.get(KEY_REF) == b"right"
    with pytest.raises(SettingsError, match="key_name ''"):
        world.provider(root).get(KEY_REF)


# A run as a process of its own: it opens the store by its first operation, says so, and
# ends as `how` says. The unlock command logs each time it is run and prints the key.
RUN = r"""
import os, signal, sys
from fundament_secrets import provider
provider._passwd_home = lambda: os.environ["HOME"]
from fundament_secrets.gitcrypt import GitCrypt
checkout, key, log, how = sys.argv[1:5]
unlock = ["sh", "-c", 'echo unlocked >> "$0"; cat "$1"', log, key]
store = GitCrypt("example", {"checkout": checkout, "unlock": unlock, "lock_wait_sec": 20},
                 key="example.org")
assert store.status().state == "usable", store.status()
print("open", flush=True)
if how == "wait":
    sys.stdin.readline()
elif how == "fail":
    raise RuntimeError("the run fails")
elif how == "term":
    os.kill(os.getpid(), signal.SIGTERM)
    signal.pause()
elif how == "kill":
    os.kill(os.getpid(), signal.SIGKILL)
"""


class Run:
    def __init__(self, world, how: str, monkeypatch) -> None:
        monkeypatch.delenv("CLAUDECODE", raising=False)  # an agent's session never opens
        self.process = subprocess.Popen(
            [sys.executable, "-c", RUN, str(world.b), str(world.key), str(world.root / "unlocks"),
             how], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        assert self.process.stdout.readline() == "open\n"

    def end(self) -> None:
        self.process.stdin.write("\n")
        self.process.stdin.flush()
        assert self.process.wait(timeout=30) == 0


def closed(clone: Path) -> bool:
    return (clone / ".fundament-store").read_bytes().startswith(HEADER)


def closes_within(clone: Path, seconds: float = 20) -> bool:
    """The watcher closes a killed run's store after the process is gone: a moment."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if closed(clone):
            return True
        time.sleep(0.1)
    return closed(clone)


@pytest.fixture
def closing(world):
    """The store the second clone holds, closed as a controller leaves it between runs."""
    subprocess.run(["git-crypt", "lock"], cwd=world.b, check=True, capture_output=True)
    assert closed(world.b)
    return world


@pytest.mark.parametrize("how", ["fail", "term", "kill"])
def test_the_store_is_locked_after_a_run_that_fails_or_is_interrupted(closing, monkeypatch,
                                                                       how):
    run = Run(closing, how, monkeypatch)
    try:
        run.process.wait(timeout=30)
    finally:
        run.process.kill()
    assert closes_within(closing.b)
    # Closed again means closed for good: ciphertext in the checkout, no key left in the git dir.
    keys = Path(closing.git(closing.b, "rev-parse", "--absolute-git-dir").stdout.strip()
                ) / "git-crypt" / "keys"
    assert not keys.exists() or not any(keys.iterdir())


@pytest.mark.parametrize("first_to_end", ["opened", "joined"])
def test_two_runs_do_not_lock_the_store_under_each_other(closing, monkeypatch, first_to_end):
    opened = Run(closing, "wait", monkeypatch)
    joined = Run(closing, "wait", monkeypatch)
    try:
        assert (closing.root / "unlocks").read_text() == "unlocked\n"  # one unlock, not two
        assert not closed(closing.b)
        (opened if first_to_end == "opened" else joined).end()
        time.sleep(0.5)  # a wrong close would be done by now
        assert not closed(closing.b)
        assert closing.provider(closing.b).status().state == "usable"
        (joined if first_to_end == "opened" else opened).end()
    finally:
        opened.process.kill()
        joined.process.kill()
    assert closed(closing.b)


# What `ssh` does for a host name only the account knows: run the command beside the remote.
ALIAS_SSH = '''#!/bin/sh
for last; do :; done
echo "$@" >> "$0.calls"
cd "$(dirname "$0")" && exec sh -c "$last"
'''


def behind_an_alias(world, way: str) -> str:
    """Both clones name a URL nobody serves; only the account's git configuration leads from it
    to the remote (url.insteadOf, and its ssh command). Returns the URL it leads to."""
    named = "git@git.invalid:example/store.git"
    for clone in (world.a, world.b):
        world.git(clone, "remote", "set-url", "origin", named)
    if way == "a path":
        reached, extra = str(world.remote), ""
    else:
        ssh = Path(stand_in(world.remote.parent / "alias-ssh", ALIAS_SSH))
        reached = f"deploy-alias:{world.remote.name}"
        extra = f"[core]\n\tsshCommand = {ssh}\n[ssh]\n\tvariant = ssh\n"
    config = Path(os.environ["HOME"]) / ".gitconfig"
    config.write_text(f'[url "{reached}"]\n\tinsteadOf = {named}\n{extra}')
    return reached


WAYS = ["a path", "the account's ssh command"]


@pytest.mark.parametrize("way", WAYS)
def test_the_stores_git_reaches_its_remote_as_the_accounts_git_does(world, way):
    """A write, a converge's store refresh and the gate's look at the remote."""
    behind_an_alias(world, way)
    a, b = world.provider(world.a), world.provider(world.b)
    a.put(R("site/new"), b"value")
    assert "fast-forwarded" in b.refresh()
    assert head(world, world.b) == world.tip()
    assert a.status(remote=True).usable
    if way != "a path":
        calls = (world.remote.parent / "alias-ssh.calls").read_text()
        assert "deploy-alias git-upload-pack" in calls
        assert "deploy-alias git-receive-pack" in calls


@pytest.mark.parametrize("way", WAYS)
def test_controller_check_reaches_a_remote_as_the_accounts_git_does(world, way):
    """Its two lines: the store's clone and the site's checkout."""
    reached = behind_an_alias(world, way)
    a = world.provider(world.a)
    line = str(controller._clone(a, a.status(), None))
    assert line.startswith("ok: store clone:") and ", fresh," in line, line
    assert f"remote {reached}," in line  # the URL that is contacted
    text, fix = boundary.freshness(world.b)
    assert fix is None and "fresh (ls-remote)" in text, text


# The way age 1.3.2 asks (internal/term): /dev/tty, else standard input where that is a terminal.
# It prints the key where the typed line is the passphrase. Standard error says where it stood.
ASKING_AGE = '''#!/usr/bin/env python3
import os, sys
try:
    fd = os.open("/dev/tty", os.O_RDWR)
except OSError:
    if not os.isatty(0):
        sys.exit("age: error: standard input is not a terminal, and /dev/tty is not available")
    fd = 0
os.write(fd, b"Enter passphrase: ")
typed = b""
while not typed.endswith(b"\\n"):
    typed += os.read(fd, 1) or b"\\n"
if typed != b"made-up-words\\n":
    sys.exit("age: error: incorrect passphrase")
sys.stdout.buffer.write(open(sys.argv[1], "rb").read())
'''

# `fundament` as it starts after `sudo -u` where the account cannot open the caller's terminal: a
# session with no controlling terminal, the terminal only where it was handed on.
OPENS = r"""
import sys
from fundament_secrets import provider
provider._passwd_home = lambda: __import__("os").environ["HOME"]
from fundament_secrets.gitcrypt import GitCrypt
checkout, age, key = sys.argv[1:4]
settings = {"checkout": checkout, "unlock": ["false"], "unlock_fallback": [age, key]}
status = GitCrypt("example", settings, key="example.org").status()
print(status.state, status.detail, flush=True)
"""


def opens_without_dev_tty(world, stdin) -> subprocess.Popen:
    age = stand_in(world.root / "asking-age", ASKING_AGE)
    return subprocess.Popen([sys.executable, "-c", OPENS, str(world.b), age, str(world.key)],
                            stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            start_new_session=True)


def test_the_controllers_run_can_ask_the_passphrase_on_the_operators_terminal(closing,
                                                                              monkeypatch):
    monkeypatch.delenv("CLAUDECODE", raising=False)
    master, slave = os.openpty()
    try:
        run = opens_without_dev_tty(closing, slave)
        os.write(master, b"made-up-words\n")  # the line waits until age reads it
        out, err = run.communicate(timeout=60)
    finally:
        os.close(master)
        os.close(slave)
    assert out.decode().split()[0] == "usable", out.decode() + err.decode()
    assert b"made-up-words" not in out + err
    assert closed(closing.b)


def test_an_unlock_command_reads_nothing_a_run_was_given_on_a_pipe(closing, monkeypatch):
    monkeypatch.delenv("CLAUDECODE", raising=False)
    run = opens_without_dev_tty(closing, subprocess.PIPE)
    out, err = run.communicate(b"made-up-words\n", timeout=60)
    assert out.decode().split()[0] == "locked", err.decode()
    assert b"there is no terminal to type the passphrase on" in out
    assert closed(closing.b)
