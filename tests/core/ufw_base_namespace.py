"""Run inside `unshare --user --map-root-user --net --mount`: the role `ufw_base` against the ufw
and iptables of the guest, with ufw's own files in a private copy.

`python ufw_base_namespace.py <plan.json>`; the plan holds `ansible_playbook`, `scratch` and the
playbooks `v1`, `v2`, `no_ssh` (the same role with other inputs). The host has an unmarked ssh rule
of an older release, two rules that are not the role's, and then the role runs in the order the
test needs. Prints JSON: per step ufw's own list of what it holds (`show added`), the live chain
the rules reach, and the play's output.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

SHARE = Path("/usr/share/ufw")


def sh(*argv: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, text=True, env=env)


def held() -> list[str]:
    out = sh("ufw", "show", "added").stdout
    return [line for line in out.splitlines() if line.startswith("ufw ")]


def live() -> list[str]:
    return sh("iptables", "-S", "ufw-user-input").stdout.splitlines()


def main() -> None:
    plan = json.loads(Path(sys.argv[1]).read_text())
    scratch = Path(plan["scratch"])
    etc, default = scratch / "etc-ufw", scratch / "etc-default"
    etc.mkdir()
    default.mkdir()
    for name in ("before.rules", "before6.rules", "after.rules", "after6.rules", "user.rules",
                 "user6.rules"):
        shutil.copy(SHARE / "iptables" / name, etc / name)
    for name in ("before.init", "after.init"):
        shutil.copy(SHARE / name, etc / name)
    shutil.copy("/etc/ufw/sysctl.conf", etc / "sysctl.conf")
    shutil.copytree("/etc/ufw/applications.d", etc / "applications.d")
    # A host that has not enabled ufw yet: its first converge is the one that enables it.
    (etc / "ufw.conf").write_text("ENABLED=no\nLOGLEVEL=low\n")
    shutil.copy("/etc/default/ufw", default / "ufw")
    sh("mount", "--bind", str(etc), "/etc/ufw")
    sh("mount", "--bind", str(default), "/etc/default")
    sh("mount", "-t", "tmpfs", "tmpfs", "/run")
    sh("ip", "link", "set", "lo", "up")

    env = {**os.environ, "ANSIBLE_LOCAL_TEMP": str(scratch), "ANSIBLE_HOME": str(scratch)}

    def play(name: str, *flags: str) -> subprocess.CompletedProcess:
        return sh(plan["ansible_playbook"], *flags, plan[name], env=env)

    # What an older release wrote, without the mark, and what an operator added.
    sh("ufw", "allow", "in", "proto", "tcp", "from", "192.0.2.1", "to", "any", "port", "22")
    sh("ufw", "allow", "in", "proto", "tcp", "from", "192.0.2.99", "to", "any", "port", "9999",
       "comment", "operators own")
    sh("ufw", "allow", "in", "proto", "tcp", "from", "192.0.2.98", "to", "any", "port", "9998")
    seeded = held()

    first = play("v1")
    after_first = {"held": held(), "live": live(), "failed": first.returncode}
    again = play("v1")
    dry = play("v2", "--check")
    after_dry = {"held": held(), "out": dry.stdout, "failed": dry.returncode}
    second = play("v2")
    after_second = {"held": held(), "live": live(), "out": second.stdout,
                    "failed": second.returncode}
    third = play("v2")
    refused = play("no_ssh")
    print(json.dumps({
        "seeded": seeded, "first": after_first,
        "again_changed": int(re.findall(r"changed=(\d+)", again.stdout)[0]),
        "dry": after_dry, "second": after_second,
        "third_changed": int(re.findall(r"changed=(\d+)", third.stdout)[0]),
        "refused": {"failed": refused.returncode, "held": held()}}))


main()
