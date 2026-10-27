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
from pathlib import Path

import pytest

from fundament_secrets import (
    LockBusy,
    NotPushed,
    SecretExists,
    SecretMissing,
    SettingsError,
    StoreDenied,
    StoreLocked,
    TransactionConflict,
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
        return path

    def tip(self) -> str:
        return self.git(self.root, "--git-dir", str(self.remote), "rev-parse",
                        "main").stdout.strip()

    def log(self) -> list[str]:
        return self.git(self.root, "--git-dir", str(self.remote), "log", "--format=%s",
                        "main").stdout.splitlines()

    def provider(self, clone: Path, **settings) -> GitCrypt:
        return GitCrypt("example", {"checkout": str(clone), **settings})


@pytest.fixture
def world(tmp_path: Path, monkeypatch) -> World:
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
    return w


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


def test_pending_commit_that_cannot_be_pushed_changes_nothing(world, monkeypatch):
    a = world.provider(world.a)
    push = a._push
    down = world.root / "down.git"
    monkeypatch.setattr(a, "_push", lambda git, branch: (world.remote.rename(down),
                                                         push(git, branch))[1])
    with pytest.raises(NotPushed):
        a.put(R("host/h1/minted"), b"m")
    monkeypatch.undo()
    head = world.git(world.a, "rev-parse", "HEAD").stdout
    with pytest.raises(NotPushed, match="nothing changed"):
        a.put(R("host/h1/next"), b"n")
    assert world.git(world.a, "rev-parse", "HEAD").stdout == head
    assert not (world.a / "host/h1/next").exists()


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
    assert GitCrypt("other", {"checkout": str(world.a)}).status().state == "denied"
    assert GitCrypt("example", {}).status().state == "unconfigured"
    assert GitCrypt("example", {"checkout": "relative"}).status().state == "unconfigured"
    assert GitCrypt("example", {"checkout": str(world.a / "host")}).status().state == \
        "unconfigured"
    with pytest.raises(SettingsError):
        GitCrypt("example", {}).get(R("site/x"))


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

    view = SiteView("example", tmp_path / "site", StoreConfig("git-crypt"),
                    {"host": frozenset({"h1"}), "service": frozenset({"idp"})}, SLOTS)
    store = Store(view, {"git-crypt": world.provider(world.a)})
    public = store.init("host/h1/ssh-host-key")
    assert store.public_path("host/h1/ssh-host-key").read_bytes() == public.public_half + b"\n"
    store.put("host/h1/bmc-login", b'{"user": "u", "password": "p"}\n')
    assert store.get("host/h1/bmc-login") == {"user": "u", "password": "p"}
    result = store.gate()
    assert set(result.generated) == {"service/idp/admin-password"}
    assert result.to_mint == ["account/svc-a/keytab"]
    assert {f.ref for f in store.check() if "missing" in f.problem} == {"account/svc-a/keytab"}


@pytest.mark.parametrize("first, second", [("site/a", "site/a/b"), ("site/a/b", "site/a")])
def test_file_and_directory_refs_collide_cleanly(world, first, second):
    from fundament_secrets import RefError

    a = world.provider(world.a)
    a.put(R(first), b"x")
    for replace in (False, True):
        with pytest.raises(RefError, match="collides"):
            a.put(R(second), b"y", replace=replace)
    assert world.git(world.a, "status", "--porcelain").stdout == ""
    assert a.list() == [first]


def _unpushed(world, provider, monkeypatch, ref: str, value: bytes) -> None:
    """Leave `ref` committed but not pushed in the provider's clone."""
    push = provider._push
    down = world.root / "down.git"
    monkeypatch.setattr(provider, "_push", lambda git, branch: (world.remote.rename(down),
                                                                push(git, branch))[1])
    with pytest.raises(NotPushed) as exc:
        provider.put(R(ref), value)
    assert exc.value.committed is True
    monkeypatch.undo()
    down.rename(world.remote)


def test_pending_commit_conflicting_with_the_remote_is_kept_and_named(world, monkeypatch):
    """Review finding 2, the reviewer's repro: a has unpushed site/x, b pushes site/x."""
    a, b = world.provider(world.a), world.provider(world.b)
    _unpushed(world, a, monkeypatch, "site/x", b"minted-a")
    b.put(R("site/x"), b"from-b")
    for ref in ("site/y", "site/z"):
        with pytest.raises(NotPushed, match=r"site/x.*by hand") as exc:
            a.put(R(ref), b"y")
        assert exc.value.committed is False
    assert world.git(world.a, "status", "--porcelain").stdout == ""
    assert world.git(world.a, "symbolic-ref", "-q", "HEAD", check=False).returncode == 0
    gitdir = Path(world.git(world.a, "rev-parse", "--absolute-git-dir").stdout.strip())
    assert not (gitdir / "rebase-merge").exists() and not (gitdir / "rebase-apply").exists()
    assert world.git(world.a, "rev-list", "--count", "@{upstream}..HEAD").stdout.strip() == "1"
    assert a.get(R("site/x")) == b"minted-a"
    assert a.exists(R("site/x")) and a.list() == ["site/x"]
    assert a.status().state == "usable"
    assert not (world.a / "site/y").exists()


def test_replace_with_identical_bytes_is_no_change(world):
    a = world.provider(world.a)
    assert a.put(R("site/x"), b"same") is True
    log = world.log()
    assert a.put(R("site/x"), b"same", replace=True) is False
    assert world.log() == log
    assert a.put(R("site/x"), b"other", replace=True) is True


def test_ssh_never_prompts(world, monkeypatch):
    a = world.provider(world.a)
    monkeypatch.delenv("GIT_SSH_COMMAND", raising=False)
    monkeypatch.delenv("GIT_SSH", raising=False)
    assert a._git().env["GIT_SSH_COMMAND"] == "ssh -o BatchMode=yes"
    monkeypatch.setenv("GIT_SSH_COMMAND", "ssh -i /k")
    assert a._git().env["GIT_SSH_COMMAND"] == "ssh -i /k"
    monkeypatch.delenv("GIT_SSH_COMMAND")
    world.git(world.a, "config", "core.sshCommand", "ssh -F /cfg")
    assert "GIT_SSH_COMMAND" not in a._git().env


def test_a_missing_checkout_is_unconfigured(world, tmp_path):
    """Round 2 finding 2: the ssh probe ran git in a directory that does not exist."""
    gone = GitCrypt("example", {"checkout": str(tmp_path / "nowhere")})
    assert gone.status().state == "unconfigured"
    with pytest.raises(SettingsError, match="no such directory"):
        gone.get(R("site/x"))
    with pytest.raises(SettingsError, match="no such directory"):
        gone.put(R("site/x"), b"x")


def test_an_unconfigured_routed_provider_does_not_block_other_writes(world, tmp_path):
    """Round 2 finding 1: a ref's provider depends on the ref alone."""
    from secret_fakes import SLOTS

    from fundament_secrets import SiteView, Store, StoreConfig
    from fundament_secrets.keychain import Keychain
    from fundament_secrets.routes import Route

    view = SiteView("example", tmp_path / "site",
                    StoreConfig("git-crypt", (Route("site/licences", "keychain"),)),
                    {"host": frozenset({"h1"}), "service": frozenset({"idp"})}, SLOTS)
    store = Store(view, {"git-crypt": world.provider(world.a),
                         "keychain": Keychain("example", {})})
    assert store.providers["keychain"].status().state == "unconfigured"
    store.init("service/idp/admin-password")
    store.put("host/h1/bmc-login", b'{"a": "b"}')
    assert store.exists("host/h1/bmc-login")
    with pytest.raises(SettingsError, match="max_bytes"):
        store.put("site/licences/vendor", b"L", "blob")
