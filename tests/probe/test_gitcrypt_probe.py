"""The git-crypt transaction probe as a program, against its local bare remote."""

import fcntl
import json
import shutil
import subprocess
from pathlib import Path

import pytest

CASES = "abcdefg"

pytestmark = pytest.mark.skipif(shutil.which("git-crypt") is None,
                                reason="git-crypt is not installed")


@pytest.fixture
def work(root: Path):
    """A --work inside this checkout's .cache, the only place the probe wipes."""
    import uuid

    path = root / ".cache" / f"test-probe-{uuid.uuid4().hex}"
    yield path
    shutil.rmtree(path, ignore_errors=True)


def test_all_cases_pass(run_tool, work: Path):
    r = run_tool("probe/gitcrypt.py", "--work", str(work))
    assert r.returncode == 0, r.stdout + r.stderr
    lines = [line for line in r.stdout.splitlines() if line.startswith("case ")]
    assert [line[5] for line in lines] == list(CASES)
    for line in lines:
        assert " -> PASS " in line, line


def test_wipes_the_work_directory(run_tool, work: Path):
    work.mkdir(parents=True)
    (work / "stale").write_text("left over\n")
    r = run_tool("probe/gitcrypt.py", "--work", str(work))
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (work / "stale").exists()


def test_work_outside_this_checkouts_cache_is_refused(run_tool, root: Path, tmp_path: Path):
    """Review finding 20, round 2 finding 7: --work is removed recursively; another
    `.cache` (a tool's cache in a home directory) is not the probe's."""
    elsewhere = tmp_path / ".cache" / "pip"
    elsewhere.mkdir(parents=True)
    (elsewhere / "keep").write_text("mine\n")
    for target in (tmp_path / "work", elsewhere, root / ".cache", root / ".cache" / ".." / "x"):
        r = run_tool("probe/gitcrypt.py", "--work", str(target))
        assert r.returncode == 2 and "must lie inside" in r.stderr, target
    assert (elsewhere / "keep").read_text() == "mine\n"


def provider_store(tmp_path: Path, monkeypatch) -> tuple[Path, dict]:
    """A product store (JSON sentinel, 0700 root) with one provider write done in it."""
    from secret_fakes import sandboxed

    from fundament_secrets import parse_ref
    from fundament_secrets.gitcrypt import GitCrypt

    # The provider refuses a checkout outside the rule.
    tmp_path = sandboxed(tmp_path, monkeypatch, "probe")
    template = tmp_path / "template"
    template.mkdir()
    gitconfig = tmp_path / "gitconfig"
    gitconfig.write_text("[user]\n\tname = Test\n\temail = test@example.org\n"
                         f"[init]\n\tdefaultBranch = main\n\ttemplateDir = {template}\n")
    env = {"GIT_CONFIG_GLOBAL": str(gitconfig), "GIT_CONFIG_NOSYSTEM": "1"}
    for key, value in env.items():
        monkeypatch.setenv(key, value)

    def run(cwd: Path, *argv: str) -> None:
        subprocess.run(argv, cwd=cwd, check=True, capture_output=True)

    remote, clone = tmp_path / "remote.git", tmp_path / "store"
    run(tmp_path, "git", "init", "-q", "--bare", str(remote))
    run(tmp_path, "git", "clone", "-q", f"--separate-git-dir={clone}.gitdir", str(remote),
        str(clone))
    clone.chmod(0o700)
    run(clone, "git-crypt", "init")
    (clone / ".gitattributes").write_text("** filter=git-crypt diff=git-crypt\n"
                                          ".gitattributes !filter !diff\n")
    (clone / ".fundament-store").write_text(json.dumps({"format": 1, "site": "example"}))
    run(clone, "git", "add", ".")
    run(clone, "git", "commit", "-q", "-m", "store: init")
    run(clone, "git", "push", "-q", "-u", "origin", "HEAD:main")
    GitCrypt("example", {"checkout": str(clone)}).put(parse_ref("site/written"), b"v")
    return clone, env


def test_clone_mode_after_a_provider_write(run_tool, tmp_path: Path, monkeypatch):
    """Review finding 20: the provider leaves its lock file; the probe flocks it instead."""
    clone, env = provider_store(tmp_path, monkeypatch)
    gitdir = Path(f"{clone}.gitdir")
    assert (gitdir / "fundament-store.lock").exists()
    r = run_tool("probe/gitcrypt.py", "--clone", str(clone), "--ref", "probe/one", env=env)
    assert r.returncode == 2 and "--commit-random-value" in r.stderr
    r = run_tool("probe/gitcrypt.py", "--clone", str(clone), "--ref", "probe/one",
                 "--commit-random-value", env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "txn: probe/one -> pushed; pending 0, tree clean True" in r.stdout


def test_clone_mode_waits_for_nobody_but_a_held_lock(run_tool, tmp_path: Path, monkeypatch):
    clone, env = provider_store(tmp_path, monkeypatch)
    with open(Path(f"{clone}.gitdir") / "fundament-store.lock", "a+") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        r = run_tool("probe/gitcrypt.py", "--clone", str(clone), "--ref", "probe/two",
                     "--commit-random-value", env=env)
    assert r.returncode == 1 and "locked" in r.stdout


def test_clone_mode_refuses_a_clone_ahead_of_its_upstream(run_tool, tmp_path: Path,
                                                         monkeypatch):
    """Review 2 finding 8: the probe pushed pending commits without the product's blob check."""
    clone, env = provider_store(tmp_path, monkeypatch)
    (clone / "site").mkdir(exist_ok=True)
    (clone / "site" / "pending").write_text("unverified\n")
    subprocess.run(["git", "add", "site/pending"], cwd=clone, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-q", "-m", "secret: put site/pending"], cwd=clone,
                   check=True, capture_output=True)
    remote = clone.parent / "remote.git"
    tip = subprocess.run(["git", "--git-dir", str(remote), "rev-parse", "main"],
                         capture_output=True, text=True, check=True).stdout
    r = run_tool("probe/gitcrypt.py", "--clone", str(clone), "--ref", "probe/three",
                 "--commit-random-value", env=env)
    assert r.returncode == 1 and "refused: the clone is 1 commit(s) ahead" in r.stdout
    assert subprocess.run(["git", "--git-dir", str(remote), "rev-parse", "main"],
                          capture_output=True, text=True, check=True).stdout == tip


def test_clone_mode_runs_hermetic_git(run_tool, tmp_path: Path, monkeypatch):
    """Review round 1 finding 6: --clone ran git with the operator's whole environment
    against the real store; a configured program ran inside the probe's transaction."""
    clone, env = provider_store(tmp_path, monkeypatch)
    ran = tmp_path / "ran"
    ran.mkdir()
    script = tmp_path / "evil"
    script.write_text(f'#!/bin/sh\necho "$0 $*" >> {ran}/log\nexit 0\n')
    script.chmod(0o755)
    evil = f"[core]\n\tfsmonitor = {script}\n[filter \"git-crypt\"]\n\tprocess = {script}\n"
    for config in (Path(env["GIT_CONFIG_GLOBAL"]), tmp_path / ".gitconfig"):
        config.write_text(config.read_text() + evil if config.exists() else evil)
    r = run_tool("probe/gitcrypt.py", "--clone", str(clone), "--ref", "probe/four",
                 "--commit-random-value",
                 env={**env, "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.fsmonitor",
                      "GIT_CONFIG_VALUE_0": str(script)})
    assert r.returncode == 0, r.stdout + r.stderr
    assert "txn: probe/four -> pushed" in r.stdout and not (ran / "log").exists()


def test_the_probe_refuses_a_git_older_than_the_products_minimum(run_tool, tmp_path):
    """Review 3 round 1 finding 2: the probe's pull --rebase passed where the product's
    rebase options fail."""
    import shutil

    bin_dir = tmp_path / "old-git"
    bin_dir.mkdir()
    (bin_dir / "git").write_text('#!/bin/sh\nif [ "$1" = --version ]; then echo "git version '
                                 f'2.30.2"; exit 0; fi\nexec {shutil.which("git")} "$@"\n')
    (bin_dir / "git").chmod(0o755)
    import os

    r = run_tool("probe/gitcrypt.py", env={"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"})
    assert r.returncode == 2 and "git 2.38 or later is needed, found 2.30" in r.stderr
