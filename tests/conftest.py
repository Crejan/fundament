"""Fixtures of the tool tests (the tools are run as programs, never imported)."""

from __future__ import annotations

import itertools
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import home_guard
import pytest
from fixture_release import can_unix_socket

from fundament_cli.utf8 import utf8_env

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
FIXTURES = ROOT / "tests" / "model" / "fixtures"
# Before any test module is imported: one may look as it is collected.
HOME = tempfile.mkdtemp(prefix="home-")
home_guard.arm(HOME)
# The tests that start Ansible themselves, as the product does: under a locale it accepts.
os.environ.update(utf8_env(os.environ))


def pytest_runtest_logstart(nodeid, location):
    """The landing tool asks when the first test of a run started and on how many workers: the
    time before it is the fixed cost of the run, the rest is the tests' own."""
    mark = os.environ.get("LANDING_FIRST_TEST")
    if mark:
        try:
            with open(mark, "x") as handle:
                handle.write(f"{time.time()} {os.environ.get('PYTEST_XDIST_WORKER_COUNT', '1')}")
        except FileExistsError:
            pass


def pytest_collection_modifyitems(items):
    """A landing run (tools/landing.py names the files of the slow groups) starts its slow tests
    spread over the workers. xdist gives each worker one slice of equal size of the collection
    and lets an idle one steal from the end of another's queue; with the slow tests where they
    fall by the names of their files, one worker holds most of them and a play of twenty seconds
    that is stolen late ends the run twenty seconds after the others have finished. Here each
    slice starts with its share of the slow tests, the first of the list first."""
    named = os.environ.get("LANDING_SLOW_FIRST", "").split()
    rank = {path: number for number, path in enumerate(named)}

    def slow_rank(item):
        return rank.get(item.path.relative_to(ROOT).as_posix())

    slow = sorted((item for item in items if slow_rank(item) is not None), key=slow_rank)
    rest = iter([item for item in items if slow_rank(item) is None])
    workers = int(os.environ.get("PYTEST_XDIST_WORKER_COUNT", "1"))
    ordered, left = [], len(items)
    for number in range(workers):
        size, share = left // (workers - number), slow[number::workers]
        left -= size
        ordered += share + list(itertools.islice(rest, max(0, size - len(share))))
    items[:] = [*ordered, *rest]


def pytest_unconfigure():
    shutil.rmtree(HOME, ignore_errors=True)


@pytest.fixture
def tmp_path(tmp_path: Path):
    """A run's snapshot is read-only, and pytest drops a passed test's directory without
    opening such a tree: it would stay, and say nothing."""
    yield tmp_path
    for folder, _dirs, _files in os.walk(tmp_path):
        os.chmod(folder, 0o700)


@pytest.fixture(autouse=True)
def the_source_tree_is_the_release_a_site_pins():
    """A run from the checkout is no release, so no fixture site could pin it; here it is the
    release of its own version, and a pin of another version differs as it does for a build.
    The tests of the pin itself put the real check back (`release.why_not_release` as imported
    by their module)."""
    from fundament_cli.converge import release

    real = release.why_not_release

    def tree(wanted=None):
        if wanted is None:
            return real()
        return [] if wanted == release.installed() else [f"another release than {wanted}"]

    # Its own patcher: a test that calls `monkeypatch.undo()` leaves this one in place.
    with pytest.MonkeyPatch.context() as patcher:
        patcher.setattr(release, "why_not_release", tree)
        yield


@pytest.fixture(autouse=True)
def no_test_looks_below_the_operators_secrets():
    """The look itself raises; this fails the test that swallowed it."""
    home_guard.reached.clear()
    yield
    if home_guard.reached:
        pytest.fail(f"reached the operator's secrets: {home_guard.reached}", pytrace=False)


@pytest.fixture
def short_home(request) -> Path:
    """A directory short enough for a run's sockets (the run's socket directory under it must
    fit sun_path, 103 bytes) where unix sockets bind: under the temp directory, else under
    /tmp/claude, the one socket directory an agent sandbox allows. Its removal is registered
    before anything else can fail."""
    for base in (None, "/tmp/claude"):
        if base is not None and not os.path.isdir(base):
            continue
        try:
            top = Path(os.path.realpath(tempfile.mkdtemp(prefix="f", dir=base)))
        except OSError:
            continue
        request.addfinalizer(lambda top=top: shutil.rmtree(top, ignore_errors=True))
        if len(str(top)) <= 29 and can_unix_socket(top):
            return top
    pytest.skip("no short directory takes a unix socket (can_unix_socket); run unsandboxed: "
                "make test")


def _run_tool(name: str, *args: str, stdin: str = "", env: dict | None = None,
              cwd: Path | None = None) -> subprocess.CompletedProcess:
    full = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **(env or {})}
    return subprocess.run([sys.executable, str(TOOLS / name), *args], input=stdin,
                          capture_output=True, text=True, env=full,
                          cwd=str(cwd or ROOT), check=False)


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True,
                          text=True, check=True).stdout.strip()


@pytest.fixture
def root() -> Path:
    return ROOT


@pytest.fixture
def run_tool():
    return _run_tool


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repository with one commit on main, the root checkout on agent/main
    and one linked worktree on agent/task (from agent/main)."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "test@example.org")
    _git(root, "config", "user.name", "Test")
    (root / "README.md").write_text("fixture\n")
    _git(root, "add", "README.md")
    _git(root, "commit", "-q", "-m", "fixture")
    _git(root, "switch", "-q", "-c", "agent/main")
    wt = root / ".claude" / "worktrees" / "task"
    _git(root, "worktree", "add", "-q", str(wt), "-b", "agent/task", "agent/main")
    return root


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    """A captured section with a lone surrogate (a test feeds one to a program that logs it)
    cannot cross to the xdist controller, whose channel encodes UTF-8 strictly: the worker
    died on it. Escaped, the section still says what was logged."""
    report = yield
    report.sections = [(title, text.encode("utf-8", "backslashreplace").decode("utf-8"))
                       for title, text in report.sections]
    return report
