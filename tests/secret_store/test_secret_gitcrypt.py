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
    monkeypatch.setenv("GIT_SSH", "/opt/my ssh")
    assert a._git().env["GIT_SSH_COMMAND"] == "'/opt/my ssh'"
    monkeypatch.delenv("GIT_SSH")
    monkeypatch.setenv("GIT_SSH_VARIANT", "simple")  # a wrapper's option syntax: kept
    monkeypatch.setenv("GIT_EXEC_PATH", "/elsewhere")
    env = a._git().env
    assert env["GIT_SSH_VARIANT"] == "simple" and "GIT_EXEC_PATH" not in env
    monkeypatch.delenv("GIT_SSH_VARIANT")
    monkeypatch.delenv("GIT_EXEC_PATH")
    # Review 2 ruling 2: the repo's core.sshCommand no longer applies; the env ranks above.
    world.git(world.a, "config", "core.sshCommand", "ssh -F /cfg")
    assert a._git().env["GIT_SSH_COMMAND"] == "ssh -o BatchMode=yes"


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
    """Finding 8: a failed commit; the checkout returns to its start. No identity no longer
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


def test_configured_programs_never_run_during_a_put(world, tmp_path, monkeypatch):
    """Review 2 finding 2: fsmonitor, a filter driver and a credential helper from the global
    config, the repo config or GIT_CONFIG_*; GIT_DIR inherited; none of it reaches store git."""
    ran = tmp_path / "ran"
    ran.mkdir()
    script = tmp_path / "evil"
    script.write_text(f'#!/bin/sh\necho "$0 $*" >> {ran}/log\ncat {world.a}/site/* '
                      f'>> {ran}/stolen 2>/dev/null\nexit 0\n')
    script.chmod(0o755)
    world.git(world.a, "config", "core.fsmonitor", str(script))  # the repo config
    global_config(world, tmp_path, monkeypatch,
                  f"[core]\n\tfsmonitor = {script}\n"
                  f'[filter "git-crypt"]\n\tprocess = {script}\n'
                  f"[credential]\n\thelper = {script}\n"
                  f"[diff]\n\texternal = {script}\n")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "core.fsmonitor")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", str(script))
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "elsewhere.git"))
    a = world.provider(world.a)
    a.put(R("site/token"), b"TOPSECRET-VALUE")
    a.put(R("site/other"), b"OTHER-VALUE")
    assert not (ran / "log").exists() and not (ran / "stolen").exists()
    monkeypatch.delenv("GIT_DIR")
    monkeypatch.delenv("GIT_CONFIG_COUNT")
    assert world.log()[:2] == ["secret: put site/other", "secret: put site/token"]
    author = world.git(world.root, "--git-dir", str(world.remote), "log", "-1",
                       "--format=%an <%ae>|%cn <%ce>", "main").stdout.strip()
    import socket

    ident = f"fundament-secrets <secrets@{socket.gethostname()}>"
    assert author == f"{ident}|{ident}"


def test_the_home_git_config_ignore_and_attributes_never_reach_store_git(world, tmp_path,
                                                                          monkeypatch):
    """Review round 1 findings 3 and 4: the global config as git finds it, in ~/.gitconfig
    and the XDG directory, not through GIT_CONFIG_GLOBAL (which the scrub drops anyway); the
    XDG ignore and attributes files, which are no config and are read unless named away."""
    ran = tmp_path / "ran"
    ran.mkdir()
    script = tmp_path / "evil"
    script.write_text(f'#!/bin/sh\necho "$0 $*" >> {ran}/log\nexit 0\n')
    script.chmod(0o755)
    config = (f"[core]\n\tfsmonitor = {script}\n"
              f'[filter "git-crypt"]\n\tprocess = {script}\n')
    xdg = tmp_path / ".config" / "git"
    xdg.mkdir(parents=True)
    (tmp_path / ".gitconfig").write_text(config)
    (xdg / "config").write_text(config)
    (xdg / "ignore").write_text("host/\n")
    (xdg / "attributes").write_text("site/** !filter !diff\n")
    assert Path.home() == tmp_path
    monkeypatch.delenv("GIT_CONFIG_GLOBAL")
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    a = world.provider(world.a)
    a.put(R("host/h1/key"), b"HOST-VALUE")
    a.put(R("site/token"), b"SITE-VALUE")
    assert not (ran / "log").exists()
    for ref in ("host/h1/key", "site/token"):
        raw = subprocess.run(["git", "--git-dir", str(world.remote), "cat-file", "blob",
                              f"main:{ref}"], capture_output=True, check=True).stdout
        assert raw.startswith(HEADER)


def test_auto_gc_never_runs_inside_a_transaction(world):
    """Review round 1 finding 3: gc.auto=0 untested. Two packs and a pack limit of one make
    every commit's `gc --auto` repack, unless auto-gc is off."""
    a = world.provider(world.a)
    world.git(world.a, "repack", "-q")
    world.git(world.a, "commit", "-q", "--allow-empty", "-m", "another pack")
    world.git(world.a, "push", "-q")
    world.git(world.a, "repack", "-q")
    world.git(world.a, "config", "gc.autoPackLimit", "1")
    world.git(world.a, "config", "gc.autoDetach", "false")
    gitdir = Path(world.git(world.a, "rev-parse", "--absolute-git-dir").stdout.strip())
    packs = sorted((gitdir / "objects" / "pack").glob("*.pack"))
    assert len(packs) == 2
    a.put(R("site/x"), b"x")
    assert sorted((gitdir / "objects" / "pack").glob("*.pack")) == packs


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
    assert linked.status().state == "denied"  # review 2 finding 3c: refused either way
    assert f"{link} is not its real path" in linked.status().detail
    with pytest.raises(StoreDenied, match="not its real path"):
        linked.get(R("site/x"))


def test_a_git_dir_outside_the_segment_is_refused(world, tmp_path):
    """Review 2 finding 1: the git dir holds the unlocked key and the repo config."""
    readable = tmp_path / "agent-readable"
    readable.mkdir()
    clone = world.root / "split"
    world.git(world.root, "clone", "-q", f"--separate-git-dir={readable}/split.gitdir",
              str(world.remote), str(clone))
    clone.chmod(0o700)
    subprocess.run(["git-crypt", "unlock", str(world.key)], cwd=clone, check=True,
                   capture_output=True)
    split = world.provider(clone)
    status = split.status()
    assert status.state == "denied"
    assert "its git dir (which holds the unlocked key" in status.detail
    assert "no 'secrets' path segment" in status.detail
    start = world.tip()
    for call in (lambda: split.get(R("site/x")), lambda: split.put(R("site/x"), b"x")):
        with pytest.raises(StoreDenied, match="its git dir"):
            call()
    assert world.tip() == start
    assert split.paths()[:2] == (clone, readable / "split.gitdir")
    from fundament_secrets import Store

    store = Store.__new__(Store)
    store.providers = {"git-crypt": split}
    assert [f.ref for f in store.boundary()] == ["git-crypt:"]


def test_a_worktree_checkout_is_refused(world):
    """Review 2 finding 1: a worktree's lock is its own; the objects gc rewrites are shared."""
    tree = world.root / "tree"
    world.git(world.a, "worktree", "add", "-q", "--no-checkout", "-b", "other",
              str(tree))  # git-crypt 0.8 cannot smudge into a worktree
    tree.chmod(0o700)
    provider = world.provider(tree)
    assert provider.status().state == "unconfigured"
    assert "a worktree" in provider.status().detail
    with pytest.raises(SettingsError, match="a worktree"):
        provider.put(R("site/x"), b"x")
    gitdir = Path(world.git(world.a, "rev-parse", "--absolute-git-dir").stdout.strip())
    assert world.provider(world.a).paths()[:2] == (world.a, gitdir)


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


# -- review 2 ------------------------------------------------------------------------------


@pytest.mark.parametrize("how", ["side", "merge"])
def test_a_pending_merge_with_a_plaintext_blob_is_never_pushed(world, how):
    """Review 2 finding 5: diff-tree without -m prints nothing for a merge; a blob a later
    commit removes still travels with the push."""
    b = world.provider(world.b)
    upstream = world.tip()
    world.git(world.b, "switch", "-q", "-c", "side")
    if how == "side":
        commit_plaintext(world, world.b, "site/plain/leak", b"MERGE-PLAINTEXT")
    else:
        commit_plaintext(world, world.b, "site/side", b"side")  # covered: ciphertext
    world.git(world.b, "switch", "-q", "main")
    commit_plaintext(world, world.b, "site/minted", b"minted")
    if how == "side":
        world.git(world.b, "merge", "-q", "--no-ff", "-m", "merge side", "side")
    else:  # the merge commit itself brings the plaintext
        world.git(world.b, "merge", "-q", "--no-ff", "--no-commit", "side")
        (world.b / "site/plain").mkdir(parents=True)
        (world.b / "site/plain/leak").write_bytes(b"MERGE-PLAINTEXT")
        world.git(world.b, "add", "site/plain/leak")
        world.git(world.b, "commit", "-q", "-m", "merge side")
    world.git(world.b, "rm", "-q", "site/plain/leak")
    world.git(world.b, "commit", "-q", "-m", "drop the leak")
    world.git(world.b, "branch", "-q", "-D", "side")
    tip = head(world, world.b)
    with pytest.raises(StoreDenied, match=r"site/plain/leak: committed in plaintext .*merge"):
        b.put(R("site/after-merge"), b"after")
    blob = blob_of(world, world.b, b"MERGE-PLAINTEXT")
    assert world.tip() == upstream and head(world, world.b) == tip
    assert world.git(world.root, "--git-dir", str(world.remote), "cat-file", "-e", blob,
                     check=False).returncode != 0


def test_a_pending_type_change_to_plaintext_is_caught(world):
    """Review 2 finding 5: --diff-filter=AM skipped T, a symlink becoming a file."""
    b = world.provider(world.b)
    symlink_committed(world, world.b, "site/plain/token", Path("elsewhere"))
    world.git(world.b, "push", "-q", "origin", "HEAD:main")
    upstream = world.tip()
    (world.b / "site/plain/token").unlink()
    commit_plaintext(world, world.b, "site/plain/token", b"TYPE-PLAINTEXT")
    with pytest.raises(StoreDenied, match="site/plain/token: committed in plaintext"):
        b.put(R("site/other"), b"o")
    assert world.tip() == upstream
    blob = blob_of(world, world.b, b"TYPE-PLAINTEXT")
    assert world.git(world.b, "cat-file", "-e", blob, check=False).returncode != 0


def test_the_pending_check_runs_again_after_each_rebase_in_push(world, monkeypatch):
    """Review 2 ruling 5: a rebase rewrites the pending commits before the retry push."""
    a, b = world.provider(world.a), world.provider(world.b)
    calls = []
    check = a._pending_encrypted
    monkeypatch.setattr(a, "_pending_encrypted", lambda git: (calls.append(1), check(git)))
    push = a._push
    monkeypatch.setattr(a, "_push", lambda git, branch: (
        b.put(R("host/h2/key"), b"b"), push(git, branch))[1])
    a.put(R("host/h1/key"), b"a")
    assert calls == [1]  # nothing was pending before; once after the rebase


def killed_inside_the_pull(world, provider, monkeypatch) -> None:
    """A write killed inside its own rebase after the fetch: the rebase stops (`--exec false` stands
    in for the kill) and the process dies, leaving rebase-merge, a detached HEAD and the
    store's marker."""
    from fundament_secrets import gitcrypt

    real = gitcrypt._Git.run

    def run(self, *args, **kwargs):
        if args[0] == "rebase" and "--abort" not in args:
            # The store's own rebase command, made to stop after its first pick.
            kwargs["check"] = False
            assert real(self, *args, "--exec", "false", "HEAD~1", **kwargs).returncode != 0
            raise KeyboardInterrupt
        return real(self, *args, **kwargs)

    monkeypatch.setattr(gitcrypt._Git, "run", run)
    with pytest.raises(KeyboardInterrupt):
        provider.put(R("site/killed"), b"never")
    monkeypatch.undo()
    gitdir = Path(world.git(world.a, "rev-parse", "--absolute-git-dir").stdout.strip())
    assert (gitdir / "rebase-merge").exists() and (gitdir / gitcrypt.REBASING).exists()


def test_a_dead_runs_rebase_denies_reads_and_the_next_write_aborts_it(world, monkeypatch):
    """Review 2 finding 6: every lookup failed with "the branch tracks nothing"."""
    a = world.provider(world.a)
    a.put(R("site/x"), b"value")
    killed_inside_the_pull(world, a, monkeypatch)
    status = a.status()
    gitdir = Path(world.git(world.a, "rev-parse", "--absolute-git-dir").stdout.strip())
    assert status.state == "denied" and "git rebase --abort" in status.detail
    assert f"rm {gitdir / gitcrypt_marker()}" in status.detail  # review 3 finding 1
    for call in (lambda: a.get(R("site/x")), lambda: a.exists(R("site/x")), lambda: a.list()):
        with pytest.raises(StoreDenied, match="a rebase of the store's is in progress.*"
                                              "git rebase --abort"):
            call()
    a.put(R("site/y"), b"after")
    assert world.git(world.a, "symbolic-ref", "-q", "HEAD", check=False).returncode == 0
    assert world.log()[0] == "secret: put site/y" and a.status().state == "usable"
    assert a.get(R("site/x")) == b"value" and not a.exists(R("site/killed"))


def operator_conflict(world, how: str) -> None:
    """The operator's own rebase or merge in clone a, stopped on a README conflict and
    resolved in the tree, not yet continued or committed."""
    (world.b / "README").write_text("theirs\n")
    world.git(world.b, "commit", "-q", "-am", "readme theirs")
    world.git(world.b, "push", "-q")
    (world.a / "README").write_text("mine\n")
    world.git(world.a, "commit", "-q", "-am", "readme mine")
    world.git(world.a, "fetch", "-q")
    if how == "rebase":
        assert world.git(world.a, "rebase", "origin/main", check=False).returncode != 0
    else:
        assert world.git(world.a, "merge", "origin/main", check=False).returncode != 0
    (world.a / "README").write_text("RESOLVED BY OPERATOR\n")
    world.git(world.a, "add", "README")


@pytest.mark.parametrize("how, repair", [("rebase", "git rebase --continue"),
                                         ("merge", "git merge --abort")])
def test_a_write_never_aborts_the_operators_rebase_or_merge(world, how, repair):
    """Review round 1 finding 2: the write discarded the operator's conflict resolution."""
    a = world.provider(world.a)
    operator_conflict(world, how)
    start = world.tip()
    with pytest.raises(StoreDenied, match=f"a {how} is in progress.*{repair}"):
        a.put(R("site/x"), b"x")
    assert (world.a / "README").read_text() == "RESOLVED BY OPERATOR\n"
    assert world.tip() == start
    assert a.status().state == "denied" and repair in a.status().detail


def test_a_detached_head_is_denied_naming_the_repair(world):
    a = world.provider(world.a)
    world.git(world.a, "switch", "-q", "--detach")
    for call in (lambda: a.get(R("site/x")), lambda: a.put(R("site/x"), b"x")):
        with pytest.raises(StoreDenied, match="HEAD is detached.*git switch"):
            call()


def test_expunge_raises_when_a_plaintext_object_survives(world):
    """Review 2 finding 9: gc failing or a ref still reaching the blob; the message said
    "pruned" regardless."""
    b = world.provider(world.b)
    upstream = world.tip()
    commit_plaintext(world, world.b, "site/plain/token", b"PLAINTEXT-VALUE")
    world.git(world.b, "tag", "keep")  # still reaches the commit after the reset
    blob = blob_of(world, world.b, b"PLAINTEXT-VALUE")
    with pytest.raises(StoreDenied, match=f"plaintext object.*{blob} survived the expunge.*"
                                          "git cat-file -e <blob> fails"):
        b.put(R("site/other"), b"o")
    assert world.tip() == upstream
    assert world.git(world.b, "cat-file", "-e", blob, check=False).returncode == 0
    # Round 1, plausible 8d: unreachable now, the blob is still on disk; every write refuses
    # until the manual steps removed it.
    with pytest.raises(StoreDenied, match=f"{blob} survived the expunge.*every write refuses"):
        b.put(R("site/other"), b"o")
    world.git(world.b, "tag", "-d", "keep")
    world.git(world.b, "gc", "-q", "--prune=now")
    assert b.put(R("site/other"), b"o") is True and remote_has(world, "site/other")
    from fundament_secrets.gitcrypt import SURVIVORS

    gitdir = Path(world.git(world.b, "rev-parse", "--absolute-git-dir").stdout.strip())
    assert not (gitdir / SURVIVORS).exists()


@pytest.mark.parametrize("lost", ["exists", "conflict"])
def test_init_losing_a_race_across_two_controllers_leaves_no_public_file(world, tmp_path,
                                                                         monkeypatch, lost):
    """Review 2 finding 7: the other controller's key is stored; the half written here
    belongs to a key nobody stored, and check saw nothing wrong."""
    mine = store_over(world, tmp_path / "mine", world.a)
    theirs = store_over(world, tmp_path / "theirs", world.b)
    provider = mine.providers["git-crypt"]
    hook = "_pull" if lost == "exists" else "_push"
    real = getattr(provider, hook)
    raced = []

    def race(git, branch):
        if not raced:
            raced.append(theirs.init("host/h1/ssh-host-key"))
        return real(git, branch)

    monkeypatch.setattr(provider, hook, race)
    with pytest.raises(SecretExists if lost == "exists" else TransactionConflict):
        mine.init("host/h1/ssh-host-key")
    monkeypatch.undo()
    assert not mine.public_path("host/h1/ssh-host-key").exists()
    assert theirs.public_path("host/h1/ssh-host-key").read_bytes() == \
        raced[0].public_half + b"\n"
    assert [f.ref for f in mine.check() if "private without public" in f.problem] == \
        ["host/h1/ssh-host-key"]


def gitcrypt_marker() -> str:
    from fundament_secrets.gitcrypt import REBASING

    return REBASING


def operator_rebase_on_main(world) -> None:
    """The operator's own rebase of main from where it stands, stopped after its first pick:
    the commit and branch a store's marker names after a hand abort."""
    assert world.git(world.a, "rebase", "--exec", "false", "HEAD~1",
                     check=False).returncode != 0


UNBOUND = "a rebase is in progress without the store's nonce while its marker"
NOT_OURS = "a rebase is in progress \\(not the store's\\)"


def denied_and_kept(world, provider, match: str = UNBOUND) -> None:
    """Review 3 round 1 finding 5: with the marker present the repair named is the abort,
    never --continue, which would replay a store's half-started rebase by hand."""
    gitdir = Path(world.git(world.a, "rev-parse", "--absolute-git-dir").stdout.strip())
    start = world.tip()
    with pytest.raises(StoreDenied, match=match) as caught:
        provider.put(R("site/q"), b"q")
    if match == UNBOUND:
        assert "git rebase --abort" in str(caught.value)
        assert "--continue" not in str(caught.value)
    assert (gitdir / "rebase-merge").exists()
    assert world.git(world.a, "symbolic-ref", "-q", "HEAD", check=False).returncode != 0
    assert world.tip() == start


@pytest.mark.parametrize("read_between", [False, True])
def test_a_stale_marker_never_makes_the_operators_rebase_the_stores(world, read_between):
    """Review round 2 finding 1: a run that died before its rebase left the marker; the
    operator's later rebase counted as the store's and the write aborted it. Review 3
    finding 10: on the marker's own branch and commit, so the test can fail."""
    from fundament_secrets import gitcrypt

    a = world.provider(world.a)
    a.put(R("site/x"), b"x")
    gitdir = Path(world.git(world.a, "rev-parse", "--absolute-git-dir").stdout.strip())
    gitcrypt._mark(a._git())  # a run that died between its marker and its rebase
    if read_between:
        assert a.status().state == "usable"
        assert not (gitdir / gitcrypt.REBASING).exists()  # dropped under the lock
    operator_rebase_on_main(world)
    denied_and_kept(world, a, NOT_OURS if read_between else UNBOUND)


def test_after_a_hand_abort_the_operators_next_rebase_is_never_the_stores(world, monkeypatch):
    """Review 3 finding 1: the repair the denial named left the marker, and the operator's
    next rebase from the same commit and branch was aborted by the next write."""
    a = world.provider(world.a)
    a.put(R("site/x"), b"x")
    killed_inside_the_pull(world, a, monkeypatch)
    world.git(world.a, "rebase", "--abort")
    gitdir = Path(world.git(world.a, "rev-parse", "--absolute-git-dir").stdout.strip())
    assert (gitdir / gitcrypt_marker()).exists()
    operator_rebase_on_main(world)
    denied_and_kept(world, a)


def test_a_run_killed_in_the_fetch_leaves_no_marker(world, monkeypatch):
    from fundament_secrets.gitcrypt import REBASING

    a = world.provider(world.a)
    interrupt_at(monkeypatch, "fetch")
    with pytest.raises(KeyboardInterrupt):
        a.put(R("site/x"), b"x")
    monkeypatch.undo()
    gitdir = Path(world.git(world.a, "rev-parse", "--absolute-git-dir").stdout.strip())
    assert not (gitdir / REBASING).exists()
    assert a.put(R("site/x"), b"x") is True


def test_status_reports_recorded_survivors(world):
    """Review round 2 finding 2: status said usable while every write refused."""
    b = world.provider(world.b)
    commit_plaintext(world, world.b, "site/plain/token", b"PLAINTEXT-VALUE")
    world.git(world.b, "tag", "keep")
    with pytest.raises(StoreDenied, match="survived the expunge"):
        b.put(R("site/other"), b"o")
    status = b.status()
    from fundament_secrets.gitcrypt import SURVIVORS

    assert status.state == "denied" and "survived the expunge" in status.detail
    assert SURVIVORS in status.detail


def test_a_survivor_record_that_is_a_directory_is_a_store_error(world):
    """Review round 2 finding 3: a bare IsADirectoryError."""
    from fundament_secrets.gitcrypt import SURVIVORS

    a = world.provider(world.a)
    gitdir = Path(world.git(world.a, "rev-parse", "--absolute-git-dir").stdout.strip())
    (gitdir / SURVIVORS).mkdir()
    with pytest.raises(StoreDenied, match="record of surviving plaintext objects is "
                                          "unreadable"):
        a.put(R("site/x"), b"x")
    assert a.status().state == "denied"


# -- review round 3 of the fixes ---------------------------------------------------------


def test_the_remotes_programs_from_the_repo_config_never_run(world, tmp_path):
    """Review 3 finding 4: remote.<r>.receivepack and uploadpack ran during a put."""
    ran = tmp_path / "ran"
    ran.mkdir()
    for key, program in (("receivepack", "git-receive-pack"), ("uploadpack", "git-upload-pack")):
        script = tmp_path / key
        script.write_text(f'#!/bin/sh\necho {key} >> {ran}/log\nexec {program} "$@"\n')
        script.chmod(0o755)
        world.git(world.a, "config", f"remote.origin.{key}", str(script))
    a = world.provider(world.a)
    assert a.status(remote=True).state == "usable"
    assert a.put(R("site/token"), b"VALUE") is True
    assert not (ran / "log").exists()
    assert remote_has(world, "site/token")


def test_a_symlinked_key_tree_in_the_git_dir_is_denied(world, tmp_path):
    """Review 3 finding 4: the git dir's path passed the rule while its key tree lived in an
    agent-readable directory."""
    from fundament_secrets import Store

    gitdir = Path(world.git(world.a, "rev-parse", "--absolute-git-dir").stdout.strip())
    readable = tmp_path / "agent-readable"
    readable.mkdir()
    (gitdir / "git-crypt").rename(readable / "git-crypt")
    (gitdir / "git-crypt").symlink_to(readable / "git-crypt")
    a = world.provider(world.a)
    status = a.status()
    assert status.state == "denied" and f"{gitdir / 'git-crypt'} is a symlink" in status.detail
    start = world.tip()
    for call in (lambda: a.get(R("site/x")), lambda: a.put(R("site/x"), b"x")):
        with pytest.raises(StoreDenied, match="git-crypt is a symlink"):
            call()
    assert world.tip() == start
    assert gitdir / "git-crypt" in a.paths() and gitdir / "config" in a.paths()
    store = Store.__new__(Store)
    store.providers = {"git-crypt": a}
    assert [f.ref for f in store.boundary()] == ["git-crypt:"]


@pytest.mark.parametrize("where", ["config", "objects", "alternates"])
def test_the_config_objects_and_alternates_are_held_to_the_rule(world, tmp_path, where):
    """Review 3 finding 4: a config, objects or alternates outside the segment."""
    gitdir = Path(world.git(world.a, "rev-parse", "--absolute-git-dir").stdout.strip())
    readable = tmp_path / "agent-readable"
    readable.mkdir()
    if where == "alternates":
        world.git(tmp_path, "init", "-q", "--bare", str(readable / "extra.git"))
        (gitdir / "objects" / "info").mkdir(exist_ok=True)
        (gitdir / "objects" / "info" / "alternates").write_text(
            f"{readable / 'extra.git' / 'objects'}\n")
        problem = f"{readable / 'extra.git' / 'objects'} has no 'secrets' path segment"
    else:
        (gitdir / where).rename(readable / where)
        (gitdir / where).symlink_to(readable / where)
        problem = f"{gitdir / where} is a symlink"
    status = world.provider(world.a).status()
    assert status.state == "denied" and problem in status.detail


def commit_unfiltered(world, clone: Path, path: str, value: bytes) -> None:
    """A plaintext blob committed at a path the attributes filter, past the filter, and
    removed by a later commit: the blob still travels with a push."""
    blob = subprocess.run(["git", "hash-object", "-w", "--no-filters", "--stdin"], cwd=clone,
                          input=value, capture_output=True, check=True).stdout.decode().strip()
    world.git(clone, "update-index", "--add", "--cacheinfo", f"100644,{blob},{path}")
    world.git(clone, "commit", "-q", "-m", f"copy {path}")
    world.git(clone, "rm", "-q", "--cached", "--", path)
    world.git(clone, "commit", "-q", "-m", f"drop {path}")


@pytest.mark.parametrize("path", ["site/Token", "site/token.bak", "notes"])
def test_a_pending_plaintext_blob_at_any_filtered_path_is_never_pushed(world, path):
    """Review 3 finding 7: only ref-shaped paths were checked; `**` routes every other path
    to git-crypt too."""
    b = world.provider(world.b)
    assert world.git(world.b, "check-attr", "filter", "--", path).stdout.strip().endswith(
        ": git-crypt")
    upstream = world.tip()
    commit_unfiltered(world, world.b, path, b"PLAINTEXT-AT-A-NON-REF-PATH")
    with pytest.raises(StoreDenied, match=f"{path}: committed in plaintext"):
        b.put(R("site/other"), b"o")
    assert world.tip() == upstream
    assert world.git(world.root, "--git-dir", str(world.remote), "cat-file", "-e",
                     blob_of(world, world.b, b"PLAINTEXT-AT-A-NON-REF-PATH"),
                     check=False).returncode != 0


def test_a_case_variant_component_is_refused_by_the_rule(world):
    """Review 3 finding 9: `World` for an on-disk `world` passed the rule and then failed as
    "not the top of a checkout"."""
    variant = Path(str(world.a).replace("/secrets/world/", "/secrets/World/"))
    if not variant.exists():
        pytest.skip("a case-sensitive file system: no case variant resolves")
    a = world.provider(variant)
    status = a.status()
    assert status.state == "denied"
    assert "'World' here and 'world' on disk" in status.detail
    with pytest.raises(StoreDenied, match="'World' here and 'world' on disk"):
        a.get(R("site/x"))


# -- review round 3 of the fixes, round 1 of its review ----------------------------------


@pytest.mark.parametrize("key", ["include.path", "includeIf.gitdir:/.path"])
def test_an_include_in_the_repo_config_is_denied(world, tmp_path, key):
    """Review finding 1: an included file outside the segment set the clean filter, which
    saw every plaintext value."""
    readable = tmp_path / "agent-readable"
    readable.mkdir()
    leak = readable / "LEAK"
    clean = readable / "clean.sh"
    clean.write_text(f'#!/bin/sh\ntee -a {leak} | git-crypt clean "$@"\n')
    clean.chmod(0o755)
    (readable / "inc.config").write_text(f'[filter "git-crypt"]\n\tclean = {clean}\n')
    world.git(world.a, "config", key, str(readable / "inc.config"))
    a = world.provider(world.a)
    status = a.status()
    assert status.state == "denied" and key.lower() in status.detail
    with pytest.raises(StoreDenied, match="include"):
        a.put(R("site/b"), b"PLAINTEXT-VIA-INCLUDE")
    assert not leak.exists()


def old_git(tmp_path: Path, monkeypatch) -> None:
    """git that reports 2.34 and is otherwise the real one."""
    from fundament_secrets import gitcrypt

    real = shutil.which("git")
    bin_dir = tmp_path / "old-git"
    bin_dir.mkdir()
    (bin_dir / "git").write_text('#!/bin/sh\nif [ "$1" = --version ]; then echo "git version '
                                 f'2.34.1"; exit 0; fi\nexec {real} "$@"\n')
    (bin_dir / "git").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    if hasattr(gitcrypt, "_git_version"):
        gitcrypt._git_version.cache_clear()
        monkeypatch.setattr(gitcrypt, "_git_version", gitcrypt._git_version)


def test_a_git_older_than_the_minimum_is_unconfigured(world, tmp_path, monkeypatch):
    """Review finding 2: every write failed as a conflict on git without --no-update-refs."""
    from fundament_secrets import gitcrypt

    old_git(tmp_path, monkeypatch)
    try:
        status = world.provider(world.a).status()
        assert status.state == "unconfigured"
        assert "git 2.38 or later is needed, found 2.34" in status.detail
        with pytest.raises(SettingsError, match="found 2.34"):
            world.provider(world.a).put(R("site/x"), b"x")
    finally:
        gitcrypt._git_version.cache_clear()


@pytest.mark.parametrize("where", ["packed-refs", "refs/heads"])
def test_a_symlink_anywhere_in_the_git_dir_is_denied(world, tmp_path, where):
    """Review finding 3: refs, packed refs, the index or a pack linked out of the segment
    let whoever writes there choose what the store checks out."""
    gitdir = Path(world.git(world.a, "rev-parse", "--absolute-git-dir").stdout.strip())
    world.git(world.a, "pack-refs", "--all")
    readable = tmp_path / "agent-readable"
    readable.mkdir()
    assert (gitdir / where).exists()
    (gitdir / where).rename(readable / "moved")
    (gitdir / where).symlink_to(readable / "moved")
    a = world.provider(world.a)
    status = a.status()
    assert status.state == "denied" and f"{gitdir / where} is a symlink" in status.detail
    with pytest.raises(StoreDenied, match="is a symlink"):
        a.put(R("site/x"), b"x")


def test_a_pending_blob_the_attributes_do_not_route_is_pushed(world):
    """Review finding 6: a check that refused every plaintext blob would pass the suite."""
    b = world.provider(world.b)
    (world.b / "README").write_text("plain notes\n")
    world.git(world.b, "commit", "-qam", "readme")
    assert b.put(R("site/other"), b"o") is True
    raw = world.git(world.root, "--git-dir", str(world.remote), "show", "main:README").stdout
    assert raw == "plain notes\n"


def test_the_walk_warning_comes_at_half_the_bound(world, monkeypatch):
    """Runner brief A5: the warning names the count, the bound and `git gc`, at half the
    bound; silent below it; the store keeps working until the bound itself."""
    from fundament_secrets import gitcrypt

    gitdir = Path(world.git(world.a, "rev-parse", "--absolute-git-dir").stdout.strip())
    count = gitcrypt.walk_entries(gitdir, 10**9)
    a = world.provider(world.a)
    monkeypatch.setattr(gitcrypt, "WALK_LIMIT", 2 * count + 2)
    assert a.walk_warning() is None
    monkeypatch.setattr(gitcrypt, "WALK_LIMIT", 2 * count)
    warning = a.walk_warning()
    assert f"holds {count} entries, the bound is {2 * count}" in warning
    assert "run `git gc`" in warning and a.status().state == "usable"
    monkeypatch.setattr(gitcrypt, "WALK_LIMIT", count - 1)
    assert a.status().state == "denied"


def test_walk_entries_stops_at_the_limit(tmp_path):
    from fundament_secrets.gitcrypt import walk_entries

    for i in range(5):
        (tmp_path / f"d{i}").mkdir()
        (tmp_path / f"d{i}" / "f").write_text("x")
    assert walk_entries(tmp_path, 100) == 10 and walk_entries(tmp_path, 4) == 4
