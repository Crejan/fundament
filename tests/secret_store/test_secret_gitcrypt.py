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
        path.chmod(0o700)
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
    from secret_fakes import sandboxed

    tmp_path = sandboxed(tmp_path, "world")  # the provider refuses a checkout outside one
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


def test_a_missing_checkout_is_unconfigured(world):
    """Round 2 finding 2: the ssh probe ran git in a directory that does not exist."""
    gone = GitCrypt("example", {"checkout": str(world.root / "nowhere")})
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


# -- review 1, findings 7-11 and 13-15 ---------------------------------------------------


def head(world, clone: Path) -> str:
    return world.git(clone, "rev-parse", "HEAD").stdout.strip()


def clean(world, clone: Path) -> bool:
    return world.git(clone, "status", "--porcelain", "--ignored").stdout == ""


def test_pulled_files_stay_private_behind_the_checkout_root(world):
    """Finding 7: git checks a pulled ref out at the umask's mode; the root must be 0700."""
    a, b = world.provider(world.a), world.provider(world.b)
    b.put(R("site/from-b"), b"value")
    a.put(R("site/from-a"), b"other")  # the pull brings site/from-b
    pulled = os.stat(world.a / "site/from-b")
    assert stat.S_IMODE(pulled.st_mode) & 0o044  # git's mode, not the provider's 0600
    assert stat.S_IMODE(os.stat(world.a).st_mode) == 0o700
    world.a.chmod(0o750)
    assert a.status().state == "denied" and "must be 0700" in a.status().detail
    for call in (lambda: a.get(R("site/from-b")), lambda: a.put(R("site/z"), b"z")):
        with pytest.raises(StoreDenied, match="must be 0700"):
            call()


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
    """Finding 8: no identity fails the commit; the checkout returns to its start."""
    a = world.provider(world.a)
    start = head(world, world.a)
    global_config(world, tmp_path, monkeypatch, "", user=False)
    with pytest.raises(StoreDenied, match="git commit"):
        a.put(R("site/new"), b"value")
    assert head(world, world.a) == start and clean(world, world.a)
    assert not (world.a / "site/new").exists()
    monkeypatch.undo()
    a.put(R("site/new"), b"value")
    assert world.log()[0] == "secret: put site/new"


@pytest.mark.parametrize("step", ["add", "commit"])
def test_an_interrupt_after_the_write_rolls_back(world, monkeypatch, step):
    """Finding 8: SIGINT (KeyboardInterrupt) between the write and the commit."""
    from fundament_secrets import gitcrypt

    a = world.provider(world.a)
    a.put(R("site/old"), b"old")
    start = head(world, world.a)
    real = gitcrypt._Git.run

    def run(self, *args, **kwargs):
        if args[0] == step:
            raise KeyboardInterrupt
        return real(self, *args, **kwargs)

    monkeypatch.setattr(gitcrypt._Git, "run", run)
    for ref, replace in (("site/new", False), ("site/old", True)):
        with pytest.raises(KeyboardInterrupt):
            a.put(R(ref), b"interrupted", replace=replace)
        assert head(world, world.a) == start and clean(world, world.a)
    monkeypatch.undo()
    assert not (world.a / "site/new").exists() and a.get(R("site/old")) == b"old"
    assert not list((world.a / "site").glob(".*tmp-*"))
    a.put(R("site/new"), b"value")


def test_user_hooks_and_signing_never_run_on_the_store(world, tmp_path, monkeypatch):
    """Finding 15: a failing (or printing) hook and gpgsign without an agent."""
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    for name in ("pre-commit", "commit-msg", "pre-push"):
        hook = hooks / name
        hook.write_text("#!/bin/sh\necho HOOK-RAN >&2\nexit 1\n")
        hook.chmod(0o755)
    global_config(world, tmp_path, monkeypatch,
                  f"[core]\n\thooksPath = {hooks}\n[commit]\n\tgpgsign = true\n"
                  "[gpg]\n\tprogram = /usr/bin/false\n")
    a = world.provider(world.a)
    a.put(R("site/hooked"), b"value")
    assert world.log()[0] == "secret: put site/hooked"


def symlink_committed(world, clone: Path, rel: str, target: Path) -> None:
    link = clone / rel
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(target)
    world.git(clone, "add", "--", rel)
    world.git(clone, "commit", "-q", "-m", f"link {rel}")


def test_a_symlink_as_the_ref_is_refused(world, tmp_path):
    """Finding 9: a committed symlink at a ref would ship any controller file."""
    outside = tmp_path / "controller-file"
    outside.write_bytes(b"OUTSIDE")
    symlink_committed(world, world.a, "site/link", outside)
    a = world.provider(world.a)
    for call in (lambda: a.get(R("site/link")), lambda: a.exists(R("site/link")),
                 lambda: a.put(R("site/link"), b"x", replace=True),
                 lambda: a.put(R("site/link"), b"x")):
        with pytest.raises(StoreDenied, match="not a regular file"):
            call()
    assert outside.read_bytes() == b"OUTSIDE"


def test_a_symlink_as_the_parent_is_refused(world, tmp_path):
    """Finding 9: a symlinked directory would put plaintext outside the checkout."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "x").write_bytes(b"OUTSIDE")
    symlink_committed(world, world.a, "site/dir", outside)
    a = world.provider(world.a)
    for call in (lambda: a.get(R("site/dir/x")), lambda: a.exists(R("site/dir/x")),
                 lambda: a.put(R("site/dir/y"), b"plain"),
                 lambda: a.put(R("site/dir/sub/y"), b"plain")):
        with pytest.raises(StoreDenied, match="symlink"):
            call()
    assert sorted(p.name for p in outside.iterdir()) == ["x"]


def test_reads_wait_for_a_transaction_and_share_with_each_other(world):
    """Finding 10: a read during a pull or reset could see a file rewritten in place."""
    a = world.provider(world.a, lock_wait_sec=0)
    a.put(R("site/x"), b"value")
    gitdir = Path(world.git(world.a, "rev-parse", "--absolute-git-dir").stdout.strip())
    with open(gitdir / LOCK, "a+") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        for call in (lambda: a.get(R("site/x")), lambda: a.exists(R("site/x"))):
            with pytest.raises(LockBusy):
                call()
    with open(gitdir / LOCK, "a+") as held:
        fcntl.flock(held, fcntl.LOCK_SH)
        assert a.get(R("site/x")) == b"value" and a.exists(R("site/x"))


def test_a_read_concurrent_with_a_pull_sees_the_whole_value(world, monkeypatch):
    import threading
    import time

    a, b = world.provider(world.a), world.provider(world.b)
    reader = world.provider(world.a, lock_wait_sec=10)
    b.put(R("site/x"), b"v" * 4096)
    seen, blocked = [], []
    pull = a._pull

    def slow_pull(git, branch):
        thread = threading.Thread(target=lambda: seen.append(reader.get(R("site/x"))))
        thread.start()
        time.sleep(0.5)
        blocked.append(thread.is_alive())
        ok = pull(git, branch)
        world.git(world.a, "reset", "-q", "--hard")  # rewrites tracked files in place
        seen.append(thread)
        return ok

    monkeypatch.setattr(a, "_pull", slow_pull)
    a.put(R("site/y"), b"y")
    seen.pop().join(10)
    assert blocked == [True] and seen == [b"v" * 4096]


def test_many_forks_queue_on_the_lock_and_all_land(world):
    """Finding 11: one write per host from parallel forks, the documented wait."""
    from concurrent.futures import ThreadPoolExecutor

    refs = [f"host/h{n}/key" for n in range(8)]

    def put(ref):
        return world.provider(world.a).put(R(ref), ref.encode())

    with ThreadPoolExecutor(len(refs)) as pool:
        assert list(pool.map(put, refs)) == [True] * len(refs)
    assert {f"secret: put {ref}" for ref in refs} <= set(world.log())
    assert clean(world, world.a)


def test_coverage_is_checked_again_after_the_pull(world):
    """Finding 13: a pulled .gitattributes change is seen before the write."""
    attributes = world.b / ".gitattributes"
    attributes.write_text(ATTRIBUTES + "site/later/** !filter !diff\n")
    world.git(world.b, "commit", "-q", "-am", "uncover site/later")
    world.git(world.b, "push", "-q")
    a = world.provider(world.a)
    start = world.tip()
    with pytest.raises(StoreDenied, match="outside git-crypt coverage"):
        a.put(R("site/later/token"), b"plain")
    assert world.tip() == start and clean(world, world.a)
    assert not (world.a / "site/later").exists()


def test_a_caught_plaintext_blob_is_pruned(world, monkeypatch):
    """Finding 14: after the reset no reflog and no object of this clone holds it."""
    b = world.provider(world.b)
    monkeypatch.setattr(b, "_covered", lambda git, ref: None)
    with pytest.raises(StoreDenied, match="pruned"):
        b.put(R("site/plain/token"), b"plaintext-value")
    blob = subprocess.run(["git", "hash-object", "--no-filters", "--stdin"], cwd=world.b,
                          input=b"plaintext-value", capture_output=True,
                          check=True).stdout.decode().strip()
    assert world.git(world.b, "cat-file", "-e", blob, check=False).returncode != 0
    reflog = world.git(world.b, "reflog", "--all", "--format=%gs").stdout
    assert "secret: put site/plain/token" not in reflog


def test_a_checkout_outside_a_secrets_segment_is_refused(world, tmp_path):
    """Decision 34: the path rule is mechanical in the provider, not only in check."""
    import shutil

    from fundament_secrets import Store

    plain = tmp_path / "plain"
    shutil.copytree(world.a, plain, symlinks=True)
    shutil.copytree(f"{world.a}.gitdir", f"{plain}.gitdir", symlinks=True)
    (plain / ".git").write_text(f"gitdir: {plain}.gitdir\n")
    outside = world.provider(plain)
    assert outside.status().state == "unconfigured"
    assert "no 'secrets' path segment" in outside.status().detail
    for call in (lambda: outside.get(R("site/x")), lambda: outside.exists(R("site/x")),
                 lambda: outside.put(R("site/x"), b"x"), lambda: outside.delete(R("site/x")),
                 lambda: outside.list()):
        with pytest.raises(SettingsError, match="git-crypt.checkout .* no 'secrets' path segment"):
            call()
    store = Store.__new__(Store)
    store.providers = {"git-crypt": outside}
    assert [f.ref for f in store.boundary()] == ["git-crypt:"]
    link = tmp_path / "link"
    link.symlink_to(world.a)
    assert world.provider(link).status().state == "usable"  # the real path counts


# -- review round 2 of the fixes ---------------------------------------------------------


def test_a_caught_plaintext_blob_spares_the_operators_stashes(world, monkeypatch):
    """Round 2 finding 4: only HEAD's and the branch's reflogs are expired."""
    for n in range(3):
        (world.b / "README").write_text(f"draft {n}\n")
        world.git(world.b, "stash", "-q")
    b = world.provider(world.b)
    monkeypatch.setattr(b, "_covered", lambda git, ref: None)
    with pytest.raises(StoreDenied, match="pruned"):
        b.put(R("site/plain/token"), b"plaintext-value")
    stashes = world.git(world.b, "stash", "list").stdout.splitlines()
    assert len(stashes) == 3
    world.git(world.b, "stash", "pop", "-q")
    assert (world.b / "README").read_text() == "draft 2\n"


def interrupt_at(monkeypatch, step: str, exc=KeyboardInterrupt) -> None:
    from fundament_secrets import gitcrypt

    real = gitcrypt._Git.run

    def run(self, *args, **kwargs):
        if args[0] == step:
            raise exc() if isinstance(exc, type) else exc
        return real(self, *args, **kwargs)

    monkeypatch.setattr(gitcrypt._Git, "run", run)


def remote_has(world, path: str) -> bool:
    return world.git(world.root, "--git-dir", str(world.remote), "cat-file", "-e",
                     f"main:{path}", check=False).returncode == 0


def blob_of(world, clone: Path, data: bytes) -> str:
    return subprocess.run(["git", "hash-object", "--no-filters", "--stdin"], cwd=clone,
                          input=data, capture_output=True, check=True).stdout.decode().strip()


@pytest.mark.parametrize("failure", [KeyboardInterrupt, StoreDenied("git cat-file: failed")])
def test_a_failure_before_the_blob_check_rolls_the_commit_back(world, monkeypatch, failure):
    """Round 2 finding 2, the reviewer's case: plaintext committed with the coverage check
    bypassed, interrupted at cat-file; the next write must not push it."""
    b = world.provider(world.b)
    start = head(world, world.b)
    monkeypatch.setattr(b, "_covered", lambda git, ref: None)
    interrupt_at(monkeypatch, "cat-file", failure)
    with pytest.raises(type(failure) if not isinstance(failure, type) else failure):
        b.put(R("site/plain/token"), b"PLAINTEXT-VALUE")
    monkeypatch.undo()
    assert head(world, world.b) == start and clean(world, world.b)
    blob = blob_of(world, world.b, b"PLAINTEXT-VALUE")
    assert world.git(world.b, "cat-file", "-e", blob, check=False).returncode != 0
    assert b.put(R("site/other"), b"o") is True
    assert remote_has(world, "site/other") and not remote_has(world, "site/plain/token")


def commit_plaintext(world, clone: Path, ref: str, value: bytes) -> None:
    """What a process killed between its commit and its header check leaves behind."""
    (clone / ref).parent.mkdir(parents=True, exist_ok=True)
    (clone / ref).write_bytes(value)
    world.git(clone, "add", "--", ref)
    world.git(clone, "commit", "-q", "-m", f"secret: put {ref}")


def test_a_pending_plaintext_commit_is_never_pushed(world):
    """Round 2 finding 2: every pending blob is header-checked before the push."""
    b = world.provider(world.b)
    upstream = world.tip()
    commit_plaintext(world, world.b, "site/plain/token", b"PLAINTEXT-VALUE")
    with pytest.raises(StoreDenied, match=r"site/plain/token: committed in plaintext and "
                                          r"never pushed.*dropped and pruned"):
        b.put(R("site/other"), b"o")
    assert world.tip() == upstream and not remote_has(world, "site/plain/token")
    assert head(world, world.b) == upstream and clean(world, world.b)
    blob = blob_of(world, world.b, b"PLAINTEXT-VALUE")
    assert world.git(world.b, "cat-file", "-e", blob, check=False).returncode != 0
    assert b.put(R("site/other"), b"o") is True and remote_has(world, "site/other")


def test_a_pending_plaintext_commit_under_a_sound_one_stops_every_write(world):
    b = world.provider(world.b)
    upstream = world.tip()
    commit_plaintext(world, world.b, "site/plain/token", b"PLAINTEXT-VALUE")
    commit_plaintext(world, world.b, "site/minted", b"minted")  # covered: encrypted
    tip = head(world, world.b)
    bad = world.git(world.b, "rev-parse", "HEAD~1").stdout.strip()
    with pytest.raises(StoreDenied, match="under later unpushed commits") as exc:
        b.put(R("site/other"), b"o")
    assert world.tip() == upstream and head(world, world.b) == tip
    message = str(exc.value)
    assert f"in {bad} under" in message and f"git rebase --onto {bad}^ {bad}" in message
    assert "git reflog expire --expire=now HEAD refs/heads/" in message
    blob = blob_of(world, world.b, b"PLAINTEXT-VALUE")
    assert message.endswith(f"git gc --prune=now; then git cat-file -e <blob> fails for each "
                            f"of {blob}")
    # The procedure the message gives, run as written, leaves a store the next write uses.
    world.git(world.b, "rebase", "-q", "--onto", f"{bad}^", bad)
    local = world.git(world.b, "symbolic-ref", "-q", "HEAD").stdout.strip()
    world.git(world.b, "reflog", "expire", "--expire=now", "HEAD", local)
    world.git(world.b, "repack", "-q", "-a", "-d")  # as an automatic gc may have done
    world.git(world.b, "gc", "-q", "--prune=now")
    assert world.git(world.b, "cat-file", "-e", blob, check=False).returncode != 0
    assert b.put(R("site/other"), b"o") is True
    assert remote_has(world, "site/minted") and not remote_has(world, "site/plain/token")


def store_over(world, tmp_path, clone):
    from secret_fakes import SLOTS

    from fundament_secrets import SiteView, Store, StoreConfig

    view = SiteView("example", tmp_path / "site", StoreConfig("git-crypt"),
                    {"host": frozenset({"h1"}), "service": frozenset({"idp"})}, SLOTS)
    return Store(view, {"git-crypt": world.provider(clone)})


def test_init_drops_the_public_half_when_the_commit_is_rolled_back(world, tmp_path,
                                                                  monkeypatch):
    """Round 2 finding 6: a failure after the commit rolls back, so nothing is committed."""
    store = store_over(world, tmp_path, world.a)
    start = head(world, world.a)
    interrupt_at(monkeypatch, "cat-file")
    with pytest.raises(KeyboardInterrupt):
        store.init("host/h1/ssh-host-key")
    monkeypatch.undo()
    assert head(world, world.a) == start and not store.exists("host/h1/ssh-host-key")
    assert not store.public_path("host/h1/ssh-host-key").exists()
    assert not [f for f in store.check() if "private without public" in f.problem]


def test_init_keeps_the_public_half_when_committed_not_pushed(world, tmp_path, monkeypatch):
    store = store_over(world, tmp_path, world.a)
    provider = store.providers["git-crypt"]
    push, down = provider._push, world.root / "down.git"
    monkeypatch.setattr(provider, "_push", lambda git, branch: (world.remote.rename(down),
                                                                push(git, branch))[1])
    from fundament_secrets import NotPushed

    with pytest.raises(NotPushed) as exc:
        store.init("host/h1/ssh-host-key")
    assert exc.value.committed is True
    monkeypatch.undo()
    down.rename(world.remote)
    assert store.exists("host/h1/ssh-host-key")
    assert store.public_path("host/h1/ssh-host-key").read_text().startswith("ssh-ed25519 ")


@pytest.mark.parametrize("pulled", [False, True])
def test_an_ignored_ref_is_refused_before_the_write(world, pulled):
    """Round 2 finding 3: an ignored file survives every rollback and get would serve it."""
    clone = world.b if pulled else world.a
    (clone / ".gitignore").write_text("site/ignored\n")
    world.git(clone, "add", ".gitignore")
    world.git(clone, "commit", "-q", "-m", "ignore site/ignored")
    world.git(clone, "push", "-q", "origin", "HEAD:main")
    a = world.provider(world.a)
    if not pulled:
        world.git(world.a, "pull", "-q", "--rebase")
    start = world.tip()
    with pytest.raises(StoreDenied, match="ignored by the store's .gitignore"):
        a.put(R("site/ignored"), b"PLAINTEXT-VALUE")
    assert not os.path.lexists(world.a / "site/ignored") and not a.exists(R("site/ignored"))
    assert world.tip() == start and clean(world, world.a)


def test_init_keeps_the_public_half_when_interrupted_after_the_push(world, tmp_path,
                                                                    monkeypatch):
    """Round 2 finding 6 residual: the value reached the remote; the put still raised."""
    store = store_over(world, tmp_path, world.a)
    provider = store.providers["git-crypt"]
    push = provider._push

    def push_then_interrupt(git, branch):
        push(git, branch)
        raise KeyboardInterrupt

    monkeypatch.setattr(provider, "_push", push_then_interrupt)
    with pytest.raises(KeyboardInterrupt):
        store.init("host/h1/ssh-host-key")
    monkeypatch.undo()
    assert remote_has(world, "host/h1/ssh-host-key") and store.exists("host/h1/ssh-host-key")
    assert store.public_path("host/h1/ssh-host-key").read_text().startswith("ssh-ed25519 ")
    assert not [f for f in store.check() if "private without public" in f.problem]


def test_expunge_removes_a_plaintext_blob_already_packed(world):
    """An automatic gc may pack the plaintext commit before the expunge; prune alone keeps
    a packed object, gc --prune=now repacks without it."""
    b = world.provider(world.b)
    commit_plaintext(world, world.b, "site/plain/token", b"PLAINTEXT-VALUE")
    world.git(world.b, "repack", "-q", "-a", "-d")
    blob = blob_of(world, world.b, b"PLAINTEXT-VALUE")
    assert world.git(world.b, "cat-file", "-e", blob, check=False).returncode == 0
    with pytest.raises(StoreDenied, match="dropped and pruned"):
        b.put(R("site/other"), b"o")
    assert world.git(world.b, "cat-file", "-e", blob, check=False).returncode != 0
