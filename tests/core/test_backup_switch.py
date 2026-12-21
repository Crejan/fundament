"""after_the_switch_no_unit_of_the_kit_is_left_when_preserves_first_run_starts

The role's switch tasks under the real ansible-playbook, against a stand-in `systemctl` that
keeps a unit's state in files and logs each call. What it does not show is systemd itself: the
trial machine does.

In the sandbox ansible-playbook starts only with TMPDIR under /tmp/claude."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "collections/ansible_collections/fundament/storage/roles/backup"

KIT = "[Service]\nExecStart=/usr/local/sbin/fundament-backup {} {}\n"
PRESERVE = "[Service]\nExecStart=/usr/local/bin/preserve run --config /etc/fundament/{}.toml\n"
UNITS = ["backup-tank", "backup-tank-prune", "backup-tank-check"]

# Answers `show` as systemd does for a loaded unit, and fails `stop` of a service named in FAIL.
STAND_IN = r'''#!/usr/bin/env python3
import os, sys
from pathlib import Path
state = Path(os.environ["STATE"])
args = [a for a in sys.argv[1:] if not a.startswith("-")]
with open(state / "calls", "a") as log:
    log.write(" ".join(sys.argv[1:]) + "\n")
verb = args[0] if args else ""
unit = args[-1] if args else ""
if verb == "show":
    active = "active" if (state / "active" / unit).exists() else "inactive"
    enabled = "enabled" if (state / "enabled" / unit).exists() else "disabled"
    print(f"Id={unit}\nLoadState=loaded\nActiveState={active}\nSubState=x\n"
          f"UnitFileState={enabled}\nFragmentPath=/x\nMainPID=0")
elif verb == "is-enabled":
    sys.exit(0 if (state / "enabled" / unit).exists() else 1)
elif verb == "stop":
    if unit in os.environ.get("FAIL", "").split():
        print("stop failed", file=sys.stderr)
        sys.exit(1)
    (state / "active" / unit).unlink(missing_ok=True)
elif verb == "disable":
    (state / "enabled" / unit).unlink(missing_ok=True)
'''


def _converge(tmp: Path, fail: str = "") -> subprocess.CompletedProcess:
    tmp.mkdir(exist_ok=True)
    role = tmp / "roles" / "backup"
    if not role.exists():
        role.parent.mkdir(exist_ok=True)
        shutil.copytree(ROLE, role)
    (tmp / "home").mkdir(exist_ok=True)
    program = tmp / "bin" / "systemctl"
    program.parent.mkdir(exist_ok=True)
    program.write_text(STAND_IN)
    program.chmod(0o755)
    play = tmp / "play.yml"
    play.write_text(yaml.safe_dump([{
        "hosts": "localhost", "connection": "local", "gather_facts": False,
        "environment": {"STATE": str(tmp / "state"), "FAIL": fail},
        "vars": {
            "backup_metrics_dir": str(tmp / "textfile"),
            "backup_kit_ledger_dir": str(tmp / "ledgers"),
            "backup_preserve": {"tank": {}, "other": {}},
            "backup_kit_unit_names": [f"backup-{e}{s}" for e in ("tank", "other")
                                      for s in ("", "-prune", "-check", "-verify")]},
        "tasks": [{"ansible.builtin.include_role": {"name": "backup", "tasks_from": "switch"}}]}]))
    # The role's own variable outranks the play's: only an extra variable moves the directory.
    (tmp / "extra.yml").write_text(yaml.safe_dump({"_backup_unit_dir": str(tmp / "units")}))
    env = {**os.environ, "HOME": str(tmp / "home"), "ANSIBLE_NOCOLOR": "1",
           "ANSIBLE_ROLES_PATH": str(tmp / "roles"), "ANSIBLE_LOCALHOST_WARNING": "False",
           "PATH": f"{program.parent}{os.pathsep}{os.environ['PATH']}"}
    done = subprocess.run(
        [str(Path(sys.executable).parent / "ansible-playbook"), str(play),
         "-e", f"@{tmp / 'extra.yml'}"],
        cwd=tmp, capture_output=True, text=True, env=env, check=False)
    if "Local RPC server did not start" in done.stdout + done.stderr:
        pytest.skip("ansible-playbook cannot start in the sandbox; TMPDIR under /tmp/claude "
                    "lets it")
    return done


def _host(tmp: Path) -> None:
    """The host as the kit left it: units of an entry that is preserve's now, a ledger, and one
    unit of an entry that already is preserve's."""
    for sub in ("units", "textfile", "state/active", "state/enabled"):
        (tmp / sub).mkdir(parents=True, exist_ok=True)
    for unit in UNITS:
        (tmp / "units" / f"{unit}.service").write_text(KIT.format("run", unit))
        (tmp / "units" / f"{unit}.timer").write_text("[Timer]\n")
        (tmp / "state/enabled" / f"{unit}.timer").write_text("")
        (tmp / "state/active" / f"{unit}.timer").write_text("")
    (tmp / "state/active" / "backup-tank.service").write_text("")
    (tmp / "textfile/fundament_backup_tank.prom").write_text("kit ledger\n")
    (tmp / "units/backup-other.service").write_text(PRESERVE.format("other"))
    (tmp / "units/backup-other.timer").write_text("[Timer]\n")


def _left(tmp: Path) -> list[str]:
    return sorted(p.name for p in (tmp / "units").iterdir())


def test_after_the_switch_no_unit_of_the_kit_is_left_when_preserves_first_run_starts(tmp_path):
    _host(tmp_path)
    done = _converge(tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    assert _left(tmp_path) == ["backup-other.service", "backup-other.timer"]
    assert not (tmp_path / "textfile/fundament_backup_tank.prom").exists()
    assert (tmp_path / "ledgers/tank.prom").read_text() == "kit ledger\n"
    calls = (tmp_path / "state/calls").read_text().splitlines()
    stops = [c.split()[-1] for c in calls if c.startswith("stop")]
    assert stops.index("backup-tank-check.timer") < stops.index("backup-tank.service")
    again = _converge(tmp_path)
    assert again.returncode == 0 and "changed=0" in again.stdout, again.stdout


def test_a_switch_that_fails_leaves_the_kits_units_for_the_next_converge(tmp_path):
    _host(tmp_path)
    failed = _converge(tmp_path, fail="backup-tank.service")
    assert failed.returncode != 0
    assert "backup-tank.service" in _left(tmp_path)
    assert not (tmp_path / "state/enabled/backup-tank.timer").exists()
    assert (tmp_path / "textfile/fundament_backup_tank.prom").exists()
    done = _converge(tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    assert _left(tmp_path) == ["backup-other.service", "backup-other.timer"]
    assert (tmp_path / "ledgers/tank.prom").exists()
