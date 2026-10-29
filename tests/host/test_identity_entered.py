"""The three programs a caller enters with `python -I -m` (host-core entry 13): the gate
and the session hook under pam_exec as root, the user step as the user. Each runs isolated
from a planted module on PYTHONPATH and from a planted .pth in the user site, which root's
interpreter would otherwise execute at start."""

from __future__ import annotations

import os
import subprocess
import sys
import sysconfig

import pytest

PROGRAMS = ["fundament_host.identity.gate", "fundament_host.identity.kick",
            "fundament_host.identity.step"]


def _plant(tmp_path):
    marker = tmp_path / "pwned"
    planted = tmp_path / "path" / "fundament_host"
    planted.mkdir(parents=True)
    (planted / "__init__.py").write_text("raise SystemExit(99)\n")
    userbase = tmp_path / "userbase"
    site = userbase / os.path.relpath(sysconfig.get_path("purelib", "posix_user",
                                                          {"userbase": str(userbase)}),
                                      str(userbase))
    site.mkdir(parents=True)
    (site / "evil.pth").write_text(f"import pathlib; pathlib.Path({str(marker)!r}).touch()\n")
    env = {"PATH": "/usr/bin:/bin", "PYTHONPATH": str(tmp_path / "path"),
           "PYTHONUSERBASE": str(userbase), "PAM_TYPE": "open_session", "PAM_SERVICE": "cron",
           "HOME": str(tmp_path)}
    return env, marker


@pytest.mark.parametrize("program", PROGRAMS)
def test_an_entered_program_runs_isolated(tmp_path, program):
    env, marker = _plant(tmp_path)
    hijacked = subprocess.run([sys.executable, "-m", program], env=env, capture_output=True,
                              text=True, timeout=60)
    assert hijacked.returncode == 99  # the plant works without -I
    isolated = subprocess.run([sys.executable, "-I", "-m", program, *(
        ["--settings", str(tmp_path / "none.json")] if program.endswith("step") else [])],
                              env=env, capture_output=True, text=True, timeout=60)
    assert isolated.returncode != 99, isolated.stderr
    assert not marker.exists()
    # gate declines without PAM_USER, the hook exits 0 always, the step finds no realm
    assert isolated.returncode == {"gate": 1, "kick": 0, "step": 1}[program.rpartition(".")[2]]


def test_the_user_site_plant_runs_without_isolation(tmp_path):
    """The control: the .pth is a real plant where the interpreter has a user site. A venv
    (the kit's, and the test environment's) has none, which is a second wall."""
    env, marker = _plant(tmp_path)
    del env["PYTHONPATH"]
    probe = subprocess.run([sys.executable, "-c", "import site; print(site.ENABLE_USER_SITE)"],
                           env=env, capture_output=True, text=True, check=True, timeout=60)
    if probe.stdout.strip() != "True":
        pytest.skip("this interpreter is a venv without a user site; the PYTHONPATH plant "
                    "above is the control that runs here")
    subprocess.run([sys.executable, "-c", "pass"], env=env, check=True, timeout=60)
    assert marker.exists()
