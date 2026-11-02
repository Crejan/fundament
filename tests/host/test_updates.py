"""The updates domain: the collector's parsers and sentinel, the restart pass's sources,
exclude and stack rules, both over fake binaries."""

from __future__ import annotations

import json
import os
import stat
import time

import pytest

from fundament_host.metrics import parse_metrics
from fundament_host.process import Result
from fundament_host.updates import collect, restart


def ok(stdout: str = "", rc: int = 0, stderr: str = "") -> Result:
    return Result(rc, stdout, stderr, False, True)


NOT_RUN = Result(127, "", "not installed", False, False)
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


def test_dnf_rc_100_lists_and_the_obsoletes_section_stops_the_count():
    out = ("\nkernel.x86_64     5.14.0-427.el9    baseos\n"
           "openssl.x86_64    1:3.0.7-27.el9    baseos\n"
           "Obsoleting Packages\n"
           "grub2-tools.x86_64  1:2.06-80.el9  baseos\n")
    assert collect.parse_dnf(ok(out, rc=100)) == 2
    assert collect.parse_dnf(ok("", rc=0)) == 0
    assert collect.parse_dnf(ok("Error: cache missing", rc=1)) == -1  # rc other than 0/100
    assert collect.parse_dnf(ok("garbage only", rc=100)) == -1  # rc 100, nothing parsed
    assert collect.parse_dnf(NOT_RUN) == -1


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


def test_an_unordered_kernel_set_is_an_unknown_reboot(tmp_path, monkeypatch):
    monkeypatch.setattr(collect, "newer_kernel", lambda running, boot: None)
    values = collect.collect_apt(lambda argv: ok(""), apt_check=str(tmp_path / "absent"),
                                 reboot_flag=str(tmp_path / "flag"), running="x", stamps=())
    assert values[collect.REBOOT] == collect.UNKNOWN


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


def test_collect_dnf_sentinels_and_reboot():
    answers = {"check-update": ok("a.x86_64 1 baseos\n", rc=100)}

    def runner(argv):
        if argv[0] == "needs-restarting":
            return ok(rc=1)
        return answers["check-update"] if "--security" not in argv else ok(rc=7)

    values = collect.collect_dnf(runner, log="/nonexistent")
    assert values == {collect.PENDING: 1, collect.SECURITY: -1, collect.REBOOT: 1,
                      collect.LAST: -1}


def test_the_gauges_are_written_atomically_0644_and_only_on_change(tmp_path, umask_077):
    out = tmp_path / "fundament_updates.prom"
    values = {collect.PENDING: 3, collect.SECURITY: -1, collect.REBOOT: 0, collect.LAST: -1}
    assert collect.write(str(out), values)
    assert stat.S_IMODE(out.stat().st_mode) == 0o644
    parsed = {m.name: m.value for m in parse_metrics(out.read_text())}
    assert parsed == {collect.PENDING: 3, collect.SECURITY: -1, collect.REBOOT: 0,
                      collect.LAST: -1}
    assert not collect.write(str(out), values)
    assert [p.name for p in tmp_path.iterdir()] == [out.name]  # no temp file left


def test_the_family_is_detected_from_exactly_one_mark(tmp_path, capsys):
    dpkg = tmp_path / "dpkg"
    dpkg.write_text("")
    assert collect.detect_family({"apt": str(dpkg), "dnf": str(tmp_path / "rpm")}) == "apt"
    (tmp_path / "rpm").write_text("")
    assert collect.detect_family({"apt": str(dpkg), "dnf": str(tmp_path / "rpm")}) is None


def test_main_without_a_family_exits_2_naming_the_marks(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(collect, "FAMILY_MARKS", {"apt": str(tmp_path / "a"),
                                                  "dnf": str(tmp_path / "b")})
    monkeypatch.setattr(collect.detect_family, "__defaults__", (collect.FAMILY_MARKS,))
    assert collect.main(["--out", str(tmp_path / "x.prom")]) == 2
    assert str(tmp_path / "a") in capsys.readouterr().err


# -- the restart pass ------------------------------------------------------------------

SETTINGS = {"source": "needs-restarting", "exclude": ["dbus*", "systemd-*", "auditd*"],
            "stack": [], "stack_command": [], "stack_timeout_sec": 30,
            "unit_timeout_sec": 5}


@pytest.fixture
def systemctl(script, tmp_path):
    """A systemctl that logs its calls; units named inactive-* are inactive, broken-* fail."""
    log = tmp_path / "calls"
    path = script("systemctl", f'echo "$@" >> {log}\n'
                  'case "$1:$3" in\n'
                  '  is-active:*inactive-*) exit 3 ;;\n'
                  'esac\n'
                  'case "$1:$2" in restart:broken-*) exit 1 ;; esac\n'
                  'exit 0\n')
    return path, log


def _calls(log):
    return log.read_text().splitlines() if log.exists() else []


def test_needs_restarting_both_forms_and_no_header(script, systemctl):
    path, log = systemctl
    forms = ("Updating Subscription Management repositories.\n"
             "httpd.service\n"
             " * sshd.service - OpenSSH server daemon\n"
             "dbus-broker.service\n"
             "inactive-cups.service\n"
             "httpd.service\n")
    nr = script("needs-restarting", f"cat <<'X'\n{forms}X\nexit 1\n")
    rc = restart.restart(SETTINGS, restart.Pass({"systemctl": path, "needs-restarting": nr}))
    assert rc == 0
    calls = _calls(log)
    assert "restart httpd.service" in calls and "restart sshd.service" in calls
    assert calls.count("restart httpd.service") == 1  # deduplicated
    assert not any("dbus" in c and c.startswith("restart") for c in calls)  # excluded
    assert "restart inactive-cups.service" not in calls  # restart would start it


def test_needrestart_batch_lines(script, systemctl):
    path, log = systemctl
    nr = script("needrestart", "printf 'NEEDRESTART-VER: 3.6\\nNEEDRESTART-KCUR: x\\n"
                "NEEDRESTART-SVC: nginx.service\\nNEEDRESTART-SVC: systemd-logind.service\\n'\n")
    rc = restart.restart({**SETTINGS, "source": "needrestart"},
                         restart.Pass({"systemctl": path, "needrestart": nr}))
    assert rc == 0
    assert [c for c in _calls(log) if c.startswith("restart")] == ["restart nginx.service"]


def test_the_stack_restarts_as_one_and_a_failed_restart_exits_1(script, systemctl, tmp_path):
    path, log = systemctl
    stack_log = tmp_path / "stack"
    stack = script("ipactl", f'echo "$@" >> {stack_log}\n')
    nr = script("needs-restarting",
                "printf 'ipa-dnskeysyncd.service\\npki-tomcatd@pki-tomcat.service\\n"
                "broken-app.service\\n'\n")
    settings = {**SETTINGS, "stack": ["ipa*", "pki-tomcatd@*"],
                "stack_command": [stack, "restart"]}
    rc = restart.restart(settings, restart.Pass({"systemctl": path, "needs-restarting": nr}))
    assert rc == 1  # broken-app failed
    assert stack_log.read_text().splitlines() == ["restart"]  # once for both stack units
    assert not any("ipa" in c and c.startswith("restart") for c in _calls(log))


def test_a_source_that_answers_nothing_parseable_cannot_tell(script, systemctl):
    path, _ = systemctl
    nr = script("needs-restarting", "echo 'Error: no permission' >&2\nexit 2\n")
    assert restart.restart(SETTINGS, restart.Pass(
        {"systemctl": path, "needs-restarting": nr})) == 1
    empty = script("needs-restarting", "exit 0\n")
    assert restart.restart(SETTINGS, restart.Pass(
        {"systemctl": path, "needs-restarting": empty})) == 0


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


def test_the_role_renders_the_settings_the_program_reads():
    """The schema's keys are the keys the role's settings template writes."""
    from pathlib import Path

    template = (Path(__file__).resolve().parents[2] / "collections" / "ansible_collections"
                / "fundament" / "linux" / "roles" / "unattended_updates" / "templates"
                / "restart-pass.json.j2").read_text()
    for key in restart.SCHEMA:
        assert f"'{key}'" in template, key


def test_the_pass_never_waits_on_a_slow_unit_forever(script, systemctl):
    path, _ = systemctl
    nr = script("needs-restarting", "printf 'slow.service\\n'\n")
    slow = script("systemctl", 'case "$1" in restart) sleep 5 ;; esac\nexit 0\n')
    start = time.monotonic()
    rc = restart.restart({**SETTINGS, "unit_timeout_sec": 1},
                         restart.Pass({"systemctl": slow, "needs-restarting": nr}))
    assert rc == 1 and time.monotonic() - start < 4


def test_the_floor_holds_with_an_empty_exclude(script, systemctl):
    """Decision 53 (review finding 5): a settings file without the floor still never
    restarts dbus, systemd's units, auditd, the updaters or the pass itself."""
    path, log = systemctl
    nr = script("needs-restarting",
                "printf 'dbus.service\\nsystemd-journald.service\\nauditd.service\\n"
                "apt-daily-upgrade.service\\nunattended-upgrades.service\\n"
                "dnf-automatic.service\\nfundament-restart-pass.service\\nnginx.service\\n'\n")
    rc = restart.restart({**SETTINGS, "exclude": []},
                         restart.Pass({"systemctl": path, "needs-restarting": nr}))
    assert rc == 0
    assert [c for c in _calls(log) if c.startswith("restart")] == ["restart nginx.service"]
