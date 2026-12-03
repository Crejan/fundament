"""The camera clock probe, run as the process it is against a stand-in sample.

It drives a vendor binary through a pty and reads ptp4l through pmc, so
everything here that can be a process is one: a sample that prompts and
prints frames, a pmc that prints datasets, and the probe between them.

Neither stand-in has a PHC behind it, so a whole run ends with the host side
unhealthy and exit 1; the cases read the lines, not that code.
"""

import json
import os
import pty
import signal
import subprocess
import sys
import time

import pytest

from fundament_host import ptpprobe as PROBE

SOURCE = PROBE.__file__
RUN = "import sys; from fundament_host.ptpprobe import main; sys.exit(main())"

# The sample as the probe meets it: a device list with the same camera offered
# by two producers, a prompt without a newline, a second one, then frames.
SAMPLE = '''#!PYTHON
import os, sys, time
print('0: GV-5280 (IDS GigE Vision @ "lab1" [192.0.2.2]; Proxy layer)')
print('1: GV-5280 (IDS GigE Vision @ "lab1" [192.0.2.2]; GEV producer)')
print('2: GV-5280 (IDS GigE Vision @ "lab2" [198.51.100.2]; GEV producer)')
sys.stdout.write("Select camera index: ")
sys.stdout.flush()
index = sys.stdin.readline().strip()
sys.stdout.write("Enter number of images: ")
sys.stdout.flush()
count = int(sys.stdin.readline())
open(os.environ["FAKE_SAMPLE_LOG"], "w").write(index + " " + str(count))
for n in range(count):
    print(f"[Frame Data] Id: {n} Timestamp: {time.time_ns()}", flush=True)
    time.sleep(0.05)
'''.replace("PYTHON", sys.executable)

PMC = '''#!PYTHON
import sys, time
dataset = sys.argv[-1].split()[-1]
print("sending: GET " + dataset)
print("\\taaaaaa.fffe.000001-1 seq 0 RESPONSE MANAGEMENT " + dataset)
rows = {
    "PORT_DATA_SET": {"portIdentity": "aaaaaa.fffe.000001-1", "portState": "MASTER"},
    "PORT_STATS_NP": {"tx_Sync": int(time.time() * 100), "rx_Delay_Req": int(time.time() * 100)},
    "TIME_STATUS_NP": {"gmIdentity": "aaaaaa.fffe.000001", "master_offset": 0},
}[dataset]
for key, value in rows.items():
    print(f"\\t\\t{key:<24}{value}")
'''.replace("PYTHON", sys.executable)


def _a_pty_can_be_opened():
    try:
        for fd in pty.openpty():
            os.close(fd)
    except OSError:
        return False
    return True


# The sample is answered through a pty, and a sandbox that hands out none
# cannot run those cases; everything the pty is not needed for runs anyway.
needs_pty = pytest.mark.skipif(not _a_pty_can_be_opened(), reason="no pty in this environment")


def _executable(path, text):
    path.write_text(text)
    path.chmod(0o755)
    return str(path)


def probe(tmp_path, *arguments, settings=None, sample=True, **environment):
    """One run of the probe: (exit status, stdout, stderr, what the sample was told)."""
    table = {"pmc_command": _executable(tmp_path / "pmc", PMC)}
    table.update(settings or {})
    (tmp_path / "settings.json").write_text(json.dumps(table))
    env = {"PATH": os.environ["PATH"], "PYTHONPATH": os.pathsep.join(sys.path),
           "HOME": os.environ["HOME"], "FAKE_SAMPLE_LOG": str(tmp_path / "told")}
    env.update(environment)
    argv = [sys.executable, "-c", RUN,
            "--settings", str(tmp_path / "settings.json")]
    if sample:
        argv += ["-c", _executable(tmp_path / "sample", SAMPLE)]
    done = subprocess.run(argv + list(arguments), capture_output=True, text=True,
                          env=env, timeout=60)
    told = (tmp_path / "told").read_text() if (tmp_path / "told").exists() else None
    return done.returncode, done.stdout, done.stderr, told


# --- one run, end to end -------------------------------------------------------


@needs_pty
def test_a_camera_is_picked_by_its_port_measured_and_the_port_is_read_around_it(tmp_path):
    """The index is read off the list, never assumed, and of the two producers
    offering the camera the proxy is passed over. The host line is ptp4l's
    own state, asked before and after."""
    rc, out, err, told = probe(tmp_path, "-n", "4", "lab1")
    assert told == "1 4"
    camera = next(line for line in out.splitlines() if line.startswith("lab1   camera"))
    assert "offset" in camera and "no absolute time" not in camera and "no frames" not in camera
    host = next(line for line in out.splitlines() if line.split()[:1] == ["host"])
    assert host.split()[1] == "MASTER" and "gm=aaaaaa.fffe.000001" in host
    assert "tx_Sync" in host and "rx_Delay_Req" in host
    # No PHC behind a stand-in, so the host side is what fails this run.
    assert "no PHC" in host and rc == 1


@needs_pty
def test_a_port_without_a_camera_says_so(tmp_path):
    rc, out, _err, told = probe(tmp_path, "-n", "1", "lab0")
    assert told is None
    assert "lab0   camera  no GigE Vision device on this port" in out
    assert rc == 2  # nobody on the port holds the master's time


# --- what the first reading with the library in mind found -----------------------


def test_a_time_stamp_cut_in_two_by_a_read_waits_for_its_other_half():
    """The frames were matched in whatever the read returned. A read that
    ended inside the number kept its first digits - 17 where 1759... was
    coming - and anything below 1e15 is `no absolute time`: the camera was
    reported as counting from its own start, and the run exited 2."""
    first = "[Frame Data] Id: 0 Timestamp: 1759000000000000001\r\n[Frame Data] Id: 1 Timestamp: 17"
    stamps, rest = PROBE.take_frames(first)
    assert stamps == ["1759000000000000001"]
    assert rest.endswith("[Frame Data] Id: 1 Timestamp: 17")
    stamps, rest = PROBE.take_frames(rest + "59000000000000002\r\nSelect camera index: ")
    assert stamps == ["1759000000000000002"]
    # a prompt ends in no newline and has to stay where the loop looks for it
    assert rest.endswith("Select camera index: ") and "Frame Data" not in rest
    assert PROBE.take_frames("Enter number of images: ") == ([], "Enter number of images: ")
    assert all(int(s) >= PROBE.ABSOLUTE_MIN_NS for s in ("1759000000000000001",
                                                         "1759000000000000002"))


def test_a_sample_that_is_not_installed_is_said_before_any_port_is_asked(tmp_path):
    """The child's failed exec raised INSIDE the forked copy, which printed a
    traceback into the pty and died; the parent read `no frames` on every port
    and exited 2 - a verdict about cameras for a missing SDK binary."""
    rc, out, err, _told = probe(tmp_path, "-c", "ids-no-such-sample", "lab1", sample=False)
    assert rc == 3 and out == ""
    assert "ids-no-such-sample is not on PATH" in err and "--host-only" in err


def test_the_host_alone_can_be_read_without_the_sdk(tmp_path):
    rc, out, _err, told = probe(tmp_path, "-c", "ids-no-such-sample", "--host-only", "-w", "0.1",
                                "lab1", sample=False)
    assert told is None and "lab1   camera  not measured" in out
    assert "MASTER" in out and rc == 1


def test_the_ports_are_this_hosts_own_and_not_another_hosts_literal(tmp_path):
    """The default was `lab1 lab2 lab3`, host1's ports, in the program: on
    host2 it measured three ports that do not exist and never its one."""
    rc, out, _err, _told = probe(tmp_path, "--host-only", "-w", "0.1",
                                 settings={"ports": ["lab7", "lab8"]})
    assert [line.split()[0] for line in out.splitlines() if " camera " in line] == ["lab7", "lab8"]
    assert 'default=["lab1"' not in open(SOURCE).read()
    rc, out, err, _told = probe(tmp_path, "--host-only")
    assert rc == 3 and "no camera port" in err


def test_a_host_without_linuxptp_is_told_apart_from_a_stopped_instance(tmp_path):
    """Both read `ptp4l does not answer on this port`; the reason is one line
    on stderr now, once per port."""
    rc, out, err, _told = probe(tmp_path, "--host-only", "-w", "0.1", "lab1",
                                settings={"pmc_command": "/usr/sbin/ids-no-such-pmc"})
    assert "ptp4l does not answer on this port" in out
    assert err.count("could not be started") == 1 and "lab1: /usr/sbin/ids-no-such-pmc" in err
    rc, _out, err, _told = probe(tmp_path, "--host-only", "lab1",
                                 settings={"pmc_command": "ids-no-such-pmc"})
    assert rc == 3 and "ids-no-such-pmc is not installed" in err
    rc, _out, err, _told = probe(tmp_path, "--host-only", "lab1",
                                 settings={"pmc_command": "sbin/pmc"})
    assert rc == 3 and "neither an absolute path nor a bare name" in err


def test_a_sample_that_ignores_sigterm_is_killed_inside_a_deadline():
    """`os.waitpid(pid, 0)` after one SIGTERM: a vendor binary stuck in its
    SDK held the instrument on that port for good."""
    child = subprocess.Popen([sys.executable, "-c",
                              "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
                              "print('ready', flush=True); time.sleep(600)"],
                             stdout=subprocess.PIPE)
    child.stdout.readline()
    began = time.monotonic()
    PROBE.reap(child.pid, seconds=0.3)
    assert time.monotonic() - began < 5
    with pytest.raises(ProcessLookupError):
        os.kill(child.pid, signal.SIGKILL)


@needs_pty
def test_a_sample_that_cannot_be_started_does_not_become_a_second_probe():
    began = time.monotonic()
    samples, note = PROBE.run_sample(["/usr/sbin/ids-no-such-sample"], "lab1", 1, 10)
    assert samples == [] and time.monotonic() - began < 8
    assert "os._exit(127)" in open(SOURCE).read()


# --- the arithmetic the lines rest on ---------------------------------------------


def test_the_drift_is_the_slope_of_the_offsets():
    """A camera 100 ppm fast gains 100 us per second of host time."""
    base = 1_759_000_000 * 10**9
    samples = [(base + n * 10**9, base + n * 10**9 + n * 100_000) for n in range(6)]
    offset, drift, error, span = PROBE.trend(samples)
    assert round(drift, 3) == 100.0 and span == 5.0 and round(offset) == 500_000
    assert PROBE.trend(samples[:2])[1] is None  # two points are a line, not a measurement


def test_a_camera_that_is_ahead_shows_by_how_much():
    """In microseconds, signed camera minus host: five seconds ahead."""
    base = 1_759_000_000 * 10**9
    text, worst = PROBE.camera_line([(base + n * 10**9, base + n * 10**9 + 5 * 10**9)
                                     for n in range(3)], None)
    assert float(text.split("offset")[1].split("us")[0]) == 5_000_000.0
    assert worst == 5 * 10**9 and "!" not in text


def test_an_uptime_counter_is_not_a_date():
    text, worst = PROBE.camera_line([(10**18, 5 * 10**9)], None)
    assert "no absolute time" in text and worst == PROBE.ABSOLUTE_MIN_NS


def test_a_camera_that_won_the_port_is_unhealthy_whatever_else_holds():
    port = {"at": 1.0, "state": "MASTER", "identity": "aaaaaa.fffe.000001",
            "counters": {"tx_Sync": "10", "rx_Delay_Req": "10"},
            "time": {"gmIdentity": "bbbbbb.fffe.000002"}, "phc": 20, "bracket": 400}
    later = dict(port, at=2.0, counters={"tx_Sync": "18", "rx_Delay_Req": "18"})
    text, healthy = PROBE.host_line("lab1", port, later)
    assert healthy is False and "the grandmaster is not this port" in text
    ours = dict(later, time={"gmIdentity": "aaaaaa.fffe.000001"})
    assert PROBE.host_line("lab1", dict(port, time=ours["time"]), ours)[1] is True
