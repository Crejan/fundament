"""The operator's release script (tools/probe/release.py) against throwaway clones of a made-up
product with a bare repository as their remote. No test reaches a real remote, and none sets a tag
anywhere else: the clones lie under the test's own directory and `HOME` is a directory of its own.

What is not modelled is the build: the throwaway `make wheels` writes the record the wheel's build
hook writes (commit, changed files, the tag's commit) and a stand-in `uv` prints the real
`release.identity()` of it. What a build on a Mac does (uv, the wheels, the interpreter) is the
script's first run there.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from hand_mac import Mac
from stand_in import stand_in

TOOLS = Path(__file__).resolve().parents[1] / "tools" / "probe"

MAKEFILE = """DIST ?= dist
VERSION := $(shell sed -n 's/^version = "\\(.*\\)"$$/\\1/p' pyproject.toml)
wheels:
\tpython3 build_info.py $(DIST) $(VERSION)
"""

# What the wheel's build hook records (python/cli/hatch_build.py), beside a wheel of the version.
BUILD_INFO = '''import json, subprocess, sys
from pathlib import Path

dist, version = Path(sys.argv[1]), sys.argv[2]


def git(*args):
    done = subprocess.run(["git", *args], capture_output=True, text=True)
    return done.stdout.strip() if done.returncode == 0 else ""


dist.mkdir(parents=True)
(dist / f"fundament_cli-{version}-py3-none-any.whl").write_text("")
(dist / "constraints.txt").write_text("")
(dist / "build-info.json").write_text(json.dumps({
    "commit": git("rev-parse", "HEAD"), "dirty": bool(git("status", "--porcelain")),
    "tag_commit": git("rev-parse", "--verify", "--quiet", f"refs/tags/v{version}^{{commit}}")
    or None}))
'''

# `uv tool run ... --from <wheel> fundament --version`, the line the real tool prints for that
# build record. FAKE_MUTATE changes the checkout once, while the candidate is shown.
UV = f'''#!{sys.executable}
import os, subprocess, sys
from pathlib import Path

args = sys.argv[1:]
assert args[:2] == ["tool", "run"], args
wheel = Path(args[args.index("--from") + 1])
version = wheel.name.split("-")[1]
from fundament_cli.converge import release

release.BUILD_INFO = wheel.parent / "build-info.json"
release.installed = lambda: version
print(release.identity())
repo, mutate = os.environ["FAKE_REPO"], os.environ.get("FAKE_MUTATE")
once = wheel.parent.parent / "once"
if mutate and not once.exists():
    once.touch()
    if mutate == "dirty":
        (Path(repo) / "README.md").write_text("changed after the build\\n")
    else:
        subprocess.run(["git", "-C", repo, "branch", "-f", "agent/main", os.environ["FAKE_OTHER"]],
                       check=True)
'''


class Product:
    """A bare remote holding main (an older commit) and agent/main (the candidate), and a clone
    of it as the operator's Mac holds one, detached at agent/main."""

    def __init__(self, mac: Mac):
        self.mac = mac
        base = mac.base
        self.remote = base / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.remote)], check=True)
        seed = base / "seed"
        subprocess.run(["git", "clone", "-q", str(self.remote), str(seed)], check=True,
                       capture_output=True)
        self.git(seed, "switch", "-q", "-c", "main")
        self.write(seed, "pyproject.toml", '[project]\nname = "fundament-workspace"\n'
                   'version = "0.6.0"\n')
        self.write(seed, "python/cli/pyproject.toml", "")
        self.write(seed, ".python-version", "3.14\n")
        self.write(seed, "README.md", "product\n")
        self.write(seed, "Makefile", MAKEFILE)
        self.write(seed, "build_info.py", BUILD_INFO)
        self.git(seed, "add", ".")
        self.git(seed, "commit", "-q", "-m", "an older main")
        self.older = self.git(seed, "rev-parse", "HEAD")
        self.git(seed, "push", "-q", "origin", "main")
        self.git(seed, "switch", "-q", "-c", "agent/main")
        self.write(seed, "pyproject.toml", '[project]\nname = "fundament-workspace"\n'
                   'version = "0.7.0"\n')
        for name in ("release.py", "handlib.py"):
            self.write(seed, f"tools/probe/{name}", (TOOLS / name).read_text())
        self.git(seed, "add", ".")
        self.git(seed, "commit", "-q", "-m", "the candidate")
        self.candidate = self.git(seed, "rev-parse", "HEAD")
        self.git(seed, "push", "-q", "origin", "agent/main")
        self.seed = seed
        self.product = base / "product"
        subprocess.run(["git", "clone", "-q", str(self.remote), str(self.product)], check=True,
                       capture_output=True)
        self.git(self.product, "branch", "agent/main", "origin/agent/main")
        self.git(self.product, "switch", "-q", "--detach", "agent/main")
        self.bin = base / "release-bin"
        stand_in(self.bin / "uv", UV)
        (base / "home").mkdir()

    def git(self, where: Path, *args: str) -> str:
        return self.mac.git(where, *args)

    def write(self, where: Path, name: str, text: str) -> None:
        (where / name).parent.mkdir(parents=True, exist_ok=True)
        (where / name).write_text(text)

    def run(self, *answers: str, mutate: str = "") -> tuple[int, str, str]:
        mac = self.mac
        code, out, shown = mac.run(
            self.product / "tools" / "probe" / "release.py", "--log-dir", str(mac.log_dir),
            answers=list(answers), timeout=60,
            env={"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(mac.base / "home"),
                 "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
                 "FAKE_REPO": str(self.product), "FAKE_OTHER": self.older,
                 "FAKE_MUTATE": mutate})
        log = max(mac.log_dir.glob("release-*.log"), key=lambda p: p.stat().st_mtime_ns)
        return code, log.read_text(), out

    def at_remote(self, ref: str) -> str:
        done = subprocess.run(["git", "-C", str(self.remote), "rev-parse", "--verify", "--quiet",
                               f"{ref}^{{commit}}"], capture_output=True, text=True)
        return done.stdout.strip()


@pytest.fixture
def product(tmp_path: Path) -> Product:
    return Product(Mac(tmp_path))


def test_a_release_is_tagged_only_on_the_candidate_that_was_shown(product):
    code, log, out = product.run("v0.7.0")
    assert code == 0, log
    assert log.rstrip().splitlines()[-1] == "RESULT: PASS"
    assert out.rstrip().splitlines()[-1].startswith("the log: ")
    for line in ("version: 0.7.0", "tag: v0.7.0", f"commit: {product.candidate}"):
        assert line in out
    assert product.at_remote("refs/tags/v0.7.0") == product.candidate
    assert product.git(product.product, "rev-parse", "v0.7.0^{commit}") == product.candidate
    assert product.at_remote("main") == product.candidate
    assert product.git(product.product, "rev-parse", "main") == product.candidate
    tag = product.git(product.product, "rev-parse", "v0.7.0")
    code, log, _ = product.run()  # no answer: nothing is asked again
    assert code == 0, log
    assert "already" in log
    assert product.git(product.product, "rev-parse", "v0.7.0") == tag


@pytest.mark.parametrize("mutate", ["dirty", "move"])
def test_a_checkout_or_candidate_that_moved_after_the_build_is_no_release(product, mutate):
    code, log, _ = product.run("v0.7.0", mutate=mutate)
    assert code == 1
    assert log.rstrip().splitlines()[-1].startswith('RESULT: STOPPED at "main"')
    assert product.at_remote("refs/tags/v0.7.0") == ""
    assert product.git(product.product, "tag", "--list") == ""
    assert product.at_remote("main") == product.older


def test_a_tag_on_another_commit_at_the_remote_stops_the_run_before_anything_is_pushed(product):
    product.git(product.seed, "tag", "-a", "v0.7.0", product.older, "-m", "an earlier release")
    product.git(product.seed, "push", "-q", "origin", "v0.7.0")
    code, log, _ = product.run("v0.7.0")
    assert code == 1
    assert 'STOPPED at "candidate"' in log.rstrip().splitlines()[-1]
    assert product.at_remote("refs/tags/v0.7.0") == product.older
    assert product.at_remote("main") == product.older
