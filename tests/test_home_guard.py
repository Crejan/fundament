"""The home guard (`home_guard`, armed in conftest) refuses every way a test may look at the
directory it watches, set to one of the test's here, so a broken guard looks at nothing real."""

from __future__ import annotations

import glob
import os
import pwd
import shutil
import subprocess
import sys
from pathlib import Path

import home_guard
import pytest

LOOKS = {
    "lexists": os.path.lexists, "exists": os.path.exists, "isdir": os.path.isdir,
    "realpath": os.path.realpath, "access": lambda p: os.access(p, os.R_OK),
    "readlink": os.readlink, "stat": os.stat, "Path.exists": lambda p: Path(p).exists(),
    "Path.is_file": lambda p: Path(p).is_file(), "open": open, "Path.read": lambda p: Path(
        p).read_bytes(), "os.open": lambda p: os.open(p, os.O_RDONLY), "listdir": os.listdir,
    "scandir": os.scandir, "iterdir": lambda p: list(Path(p).iterdir()),
    "walk": lambda p: list(os.walk(p)), "glob": lambda p: glob.glob(f"{p}/*"),
    "mkdir": os.mkdir, "rename": lambda p: os.rename(p, "/nowhere"), "remove": os.remove,
    "rmtree": shutil.rmtree, "copy": lambda p: shutil.copy(p, "/nowhere"), "chdir": os.chdir,
    "child argument": lambda p: subprocess.run(["true", p], check=False),
    "child directory": lambda p: subprocess.run(["true"], cwd=p, check=False),
    "shell child": lambda p: subprocess.run(f"true {p}", shell=True, check=False),
}


@pytest.fixture
def watched(tmp_path, monkeypatch):
    real = tmp_path / ".config" / "fundament" / "secrets"
    monkeypatch.setattr(home_guard, "REAL", str(real))
    yield real
    home_guard.reached.clear()


@pytest.mark.parametrize("look", LOOKS.values(), ids=LOOKS)
@pytest.mark.parametrize("spelled", ["{real}", "{real}/main.toml", "{real}/../secrets/main"])
def test_every_look_is_refused(watched, look, spelled):
    with pytest.raises(home_guard.Reached):
        look(spelled.format(real=watched))
    assert home_guard.reached


def test_a_python_child_starts_with_the_pinned_home_only(watched):
    for env in ({}, {"HOME": home_guard.REAL_HOME}):
        with pytest.raises(home_guard.Reached):
            subprocess.run([sys.executable, "-c", ""], env=env, check=False)
    assert subprocess.run([sys.executable, "-c", ""], check=False).returncode == 0


def test_a_child_under_the_guard_has_its_home_pinned(tmp_path):
    script = tmp_path / "script.py"
    script.write_text("import os, pwd, sys\n"
                      "print(os.environ['HOME'], pwd.getpwuid(os.getuid()).pw_dir, sys.argv)\n")
    done = subprocess.run(home_guard.under([str(script), "x"]), capture_output=True, text=True,
                          env={**os.environ, "HOME": str(tmp_path)}, check=True)
    home = os.path.realpath(tmp_path)
    assert done.stdout.strip() == f"{home} {home} {[str(script), 'x']}"


def test_the_home_of_the_suite_is_not_the_operators():
    from fundament_secrets.provider import caller_home

    assert str(caller_home()) == os.environ["HOME"] == pwd.getpwuid(os.getuid()).pw_dir
    assert os.environ["HOME"] != home_guard.REAL_HOME
