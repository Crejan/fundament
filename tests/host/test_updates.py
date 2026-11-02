"""The updates domain: the collector's parsers and sentinel, the restart pass's sources,
exclude and stack rules, both over fake binaries."""

from __future__ import annotations

import json
import os

from fundament_host.process import Result
from fundament_host.updates import collect, restart


def ok(stdout: str = "", rc: int = 0, stderr: str = "") -> Result:
    return Result(rc, stdout, stderr, False, True)


TIMED_OUT = Result(124, "", "", True, True)

SIMULATION = """\
NOTE: This is only a simulation!
Inst libc6 [2.36-9] (2.36-9+deb12u3 Debian-Security:12/stable-security [amd64])
Inst openssl-security-tools [1.0] (1.1 Debian:12.5/stable [amd64])
Inst tzdata [2024a-0] (2024b-0 Debian:12.5/stable, Debian-Security:12/stable-security [all])
Conf libc6 (2.36-9+deb12u3 Debian-Security:12/stable-security [amd64])
"""


# -- the collector ---------------------------------------------------------------------

def test_apt_check_reads_the_last_line_n_semicolon_m():
    assert collect.parse_apt_check(ok(stderr="some noise\n12;3\n")) == (12, 3)
    assert collect.parse_apt_check(ok(stderr="12;3 extra\n")) == (-1, -1)
    assert collect.parse_apt_check(ok(stderr="")) == (-1, -1)
    assert collect.parse_apt_check(ok(rc=1, stderr="1;1")) == (-1, -1)


def test_inst_lines_count_security_in_the_origin_field_only():
    # The package named *-security is no security update; the tzdata pair is.
    assert collect.parse_apt_simulation(ok(SIMULATION)) == (3, 2)


def test_an_unknown_inst_shape_or_a_failure_is_the_sentinel():
    assert collect.parse_apt_simulation(ok("Inst weird line without parens\n")) == (-1, -1)
    assert collect.parse_apt_simulation(ok(rc=100)) == (-1, -1)
    assert collect.parse_apt_simulation(TIMED_OUT) == (-1, -1)
    assert collect.parse_apt_simulation(ok("nothing to do\n")) == (0, 0)


def test_the_newest_kernel_is_linux_versions_last(tmp_path):
    for name in ("vmlinuz-6.1.0-9-amd64", "vmlinuz-6.1.0-10-amd64"):
        (tmp_path / name).write_text("")
    asked = []

    def sort(versions):
        asked.append(sorted(versions))
        return Result(0, "6.1.0-9-amd64\n6.1.0-10-amd64\n", "", False, True)

    assert collect.newer_kernel("6.1.0-9-amd64", tmp_path, sort) is True
    assert collect.newer_kernel("6.1.0-10-amd64", tmp_path, sort) is False
    assert asked[0] == ["6.1.0-10-amd64", "6.1.0-9-amd64"]
    assert collect.newer_kernel("x", tmp_path / "none", sort) is False  # trap 21: a container
    missing = Result(127, "", "", False, False)
    assert collect.newer_kernel("x", tmp_path, lambda v: missing) is None


def test_collect_apt_falls_back_to_the_simulation_without_the_lock(tmp_path):
    seen = []

    def runner(argv):
        seen.append(argv)
        return ok(SIMULATION)

    stamp = tmp_path / "upgrade-stamp"
    stamp.write_text("")
    os.utime(stamp, (1700000000, 1700000000))
    values = collect.collect_apt(runner, apt_check=str(tmp_path / "absent"),
                                 reboot_flag=str(tmp_path / "flag"), boot=tmp_path,
                                 running="x", stamps=(str(stamp),))
    assert seen == [["apt-get", "-s", "-o", "Debug::NoLocking=true", "-o",
                     "APT::Get::Show-Versions=0", "dist-upgrade"]]
    assert values == {collect.PENDING: 3, collect.SECURITY: 2, collect.REBOOT: 0,
                      collect.LAST: 1700000000}
    (tmp_path / "flag").write_text("")
    assert collect.collect_apt(runner, apt_check=str(tmp_path / "absent"),
                               reboot_flag=str(tmp_path / "flag"), boot=tmp_path, running="x",
                               stamps=())[collect.REBOOT] == 1


# -- the restart pass ------------------------------------------------------------------

SETTINGS = {"source": "needs-restarting", "exclude": ["dbus*", "systemd-*", "auditd*"],
            "stack": [], "stack_command": [], "stack_timeout_sec": 30,
            "unit_timeout_sec": 5}


def test_the_settings_contract(tmp_path):
    good = tmp_path / "s.json"
    good.write_text(json.dumps(SETTINGS))
    loaded = restart.load_settings(str(good), restart.SCHEMA)
    assert restart.check_settings(loaded) == []
    assert restart.check_settings({**loaded, "source": "apt"})
    assert restart.check_settings({**loaded, "stack_command": ["ipactl", "restart"]})
    assert restart.check_settings({**loaded, "stack": ["x*"], "stack_command": []}) == [
        "stack patterns without a stack_command"]
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({**SETTINGS, "extra": 1}))
    assert restart.main(["--settings", str(bad)]) == 1


