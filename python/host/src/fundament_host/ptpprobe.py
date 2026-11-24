"""Measure each camera's PTP clock against this host's, and the host's own state.

Drives the vendor SDK's `remote_device_events` sample once per camera and stamps
every frame with the host's CLOCK_TAI as the line arrives. Two numbers come out
of one run: the offset, and the rate at which it is moving, from a least-squares
fit through the frames. The rate is the diagnosis - a disciplined slave holds
well under a ppm, and a camera drifting by thousands is not being steered at
all, whatever it reports about itself.

Around each camera run the port's own PTP state is read too: ptp4l's port state
and grandmaster over the read-only management socket, the message counters
before and after - so the rate is the one that held while the camera was
measured - and the PHC against CLOCK_TAI, which is what phc2sys steers. A
camera that sends no Delay_Req is not slaving, and a master whose PHC is off is
the reason every camera below it is wrong.

The offset is read at the last frame, where the fit is best anchored. It runs
slightly negative: the host stamp is taken when the line surfaces, always after
the frame was taken, and that transport delay never works the other way.

A timestamp below 1e15 ns is not a date at all - the camera never took the
master's time and is counting from its own start.

Exits 2 when a camera holds no master time, 1 when only the host side is
unhealthy, 0 when everything is in range, and 3 when nothing could be measured
at all - no port named, or the SDK sample not found.

Run by hand, as root, on a camera host; the role renders the settings file that
names this host's camera ports, so the default is the host's own list. The flags
stay because a run by hand is the only run there is. The sample is the one child
the library's runner cannot start: it prompts, and is answered through a pty.
"""

from __future__ import annotations

import argparse
import math
import os
import pty
import re
import select
import shutil
import signal
import sys
import time

from .process import run, which
from .settings import SettingsError, load_settings

SETTINGS = "/etc/fundament/ptp-offset.json"
SCHEMA = {
    "ports": (list, []),
    "sample_command": (str, "ids_remote_device_events_cpp"),
    "pmc_command": (str, "/usr/sbin/pmc"),
}
PMC_SECONDS = 5
REAP_SECONDS = 5  # for the sample to go after SIGTERM, before it is killed

DEVICE_RE = re.compile(r"^\s*(\d+):\s*(\S+)\s*\(IDS GigE Vision @ \"([^\"]+)\".*?;\s*([^)]*)\)")
FRAME_RE = re.compile(r"\[Frame Data\].*?Timestamp:\s*(\d+)")
INDEX_PROMPT = "Select camera index"
COUNT_PROMPT = "Enter number of images"
ABSOLUTE_MIN_NS = 10**15  # below this the value is an uptime counter, not a date

# phc2sys holds the PHC to tens of nanoseconds once it is locked, so anything
# near this means it is not steering the clock at all.
PHC_LIMIT_NS = 100_000
# A locked PTP slave sits far below this; it is loose enough that a short run's
# own noise does not trip it.
RATE_LIMIT_PPM = 10.0
# TAI - UTC has been 37 s since 2017. Any other value here and the baseline this
# script measures against is wrong by the difference.
EXPECTED_TAI_OFFSET = 37

# The camera stamps in the PTP time scale, which on Linux is CLOCK_TAI. Anywhere
# without it every reading is short by the UTC offset, and main() says so.
HOST_CLOCK = getattr(time, "CLOCK_TAI", time.CLOCK_REALTIME)
HAVE_TAI = hasattr(time, "CLOCK_TAI")


def run_sample(command, port, frames, timeout):
    """Return (samples, note) for the camera on `port`, one (host_ns, camera_ns) per read."""
    pid, fd = pty.fork()
    if pid == 0:
        try:
            os.execv(command[0], command)
        finally:
            # Still the child: without this it would go on as a second copy of
            # the measurement, printing into the pty its parent is reading.
            os._exit(127)

    buf, samples, note, seen = "", [], None, 0
    index_sent = count_sent = False
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            if not select.select([fd], [], [], 0.5)[0]:
                continue
            try:
                chunk = os.read(fd, 4096)
            except OSError:  # the child closed the pty
                break
            if not chunk:
                break
            host = time.clock_gettime_ns(HOST_CLOCK)

            # Several frames can surface in one read, and they would all get this
            # one host stamp - a spread that looks like drift and is not. Only the
            # last of a batch is kept, because its stamp is the honest one.
            batch, buf = take_frames(buf + chunk.decode("utf-8", "replace"))
            if batch:
                seen += len(batch)
                samples.append((host, int(batch[-1])))

            if not index_sent and INDEX_PROMPT in buf:
                index = pick_index(buf, port)
                if index is None:
                    note = "no GigE Vision device on this port"
                    break
                os.write(fd, f"{index}\n".encode())
                index_sent = True
            elif index_sent and not count_sent and COUNT_PROMPT in buf:
                os.write(fd, f"{frames}\n".encode())
                count_sent = True
            elif seen >= frames:
                break
        else:
            note = f"timed out after {timeout}s"
    finally:
        # Leaving the sample running would keep the camera open, and an open
        # control channel is what disturbs the camera's own PTP state machine.
        os.close(fd)
        reap(pid)
    return samples, note


def take_frames(buf):
    """(the time stamps of the frames in `buf`, what is left of it).

    Whole lines only. A read can end inside a time stamp, and its first
    digits alone are a number below ABSOLUTE_MIN_NS: a camera reported as
    holding no master time, and exit 2, for a read boundary. The open line
    waits for its end; a prompt has none, so it stays in what is left, where
    the prompts are looked for.
    """
    whole, newline, open_line = buf.rpartition("\n")
    return FRAME_RE.findall(whole), FRAME_RE.sub("", whole) + newline + open_line


def reap(pid, seconds=REAP_SECONDS):
    """End the sample and collect it. SIGTERM first, so it closes the camera;
    then SIGKILL, because a vendor binary stuck in its SDK ignores the first
    and a wait without a deadline is this instrument hung on one port."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            pass
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                if os.waitpid(pid, os.WNOHANG)[0]:
                    return
            except ChildProcessError:
                return
            time.sleep(0.05)
    os.waitpid(pid, 0)  # after SIGKILL the kernel owes us the status


def pick_index(text, port):
    """The sample renumbers its list on every run, so the index is read, never assumed."""
    for line in text.splitlines():
        match = DEVICE_RE.match(line)
        # Two producers offer the same camera; the proxy layer is the slower path.
        if match and match.group(3) == port and "Proxy" not in match.group(4):
            return int(match.group(1))
    return None


def trend(samples):
    """Offset at the last frame, its drift in ppm, that drift's standard error, span."""
    base = samples[0][0]
    xs = [(host - base) / 1e9 for host, _ in samples]
    ys = [float(camera - host) for host, camera in samples]
    span = xs[-1]
    if len(samples) < 3 or span <= 0:
        return ys[-1], None, None, span

    mean_x, mean_y = sum(xs) / len(xs), sum(ys) / len(ys)
    sxx = sum((x - mean_x) ** 2 for x in xs)
    if sxx == 0:
        return ys[-1], None, None, span
    slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True)) / sxx
    intercept = mean_y - slope * mean_x

    residuals = sum((y - intercept - slope * x) ** 2 for x, y in zip(xs, ys, strict=True))
    # The slope only means something against its own scatter; a five-frame run
    # over a second can carry hundreds of ppm of pure noise.
    error = math.sqrt(residuals / (len(xs) - 2) / sxx) if residuals > 0 else 0.0
    return intercept + slope * span, slope / 1e3, error / 1e3, span


PMC = ""  # bound in main(), where the settings are read
SILENT = set()  # ports whose ptp4l has already been reported as not answering


def pmc_get(port, dataset):
    """Read one management dataset from this port's ptp4l, or None if it is not there."""
    result = run([PMC, "-u", "-b", "0", "-s", f"/var/run/ptp4lro-{port}", f"GET {dataset}"],
                 timeout=PMC_SECONDS)
    if not result.ok:
        # Said once per port and not swallowed: "ptp4l does not answer" reads
        # the same for a stopped instance and for a host without linuxptp.
        if port not in SILENT:
            SILENT.add(port)
            if not result.started:
                why = f"{PMC} could not be started"
            elif result.timed_out:
                why = f"{PMC} did not answer within {PMC_SECONDS}s"
            else:
                why = result.stderr.strip() or f"{PMC} exited {result.returncode}"
            print(f"{port}: {why}", file=sys.stderr)
        return None
    values = {}
    for fields in (line.split() for line in result.stdout.splitlines()):
        if len(fields) == 2 and fields[0] != "sending:":
            values[fields[0]] = fields[1]
    return values or None


def phc_offset_ns(port):
    """The port's PHC minus CLOCK_TAI, with the bracket width the reading is good to."""
    try:
        devices = sorted(os.listdir(f"/sys/class/net/{port}/device/ptp"))
        fd = os.open(f"/dev/{devices[0]}", os.O_RDONLY)
    except (OSError, IndexError):
        return None, None
    try:
        # The kernel turns a /dev/ptpN descriptor into a clock id this way; it is
        # the same arithmetic phc2sys uses, and it needs no extra tool.
        clkid = (~fd << 3) | 3
        before = time.clock_gettime_ns(HOST_CLOCK)
        phc = time.clock_gettime_ns(clkid)
        after = time.clock_gettime_ns(HOST_CLOCK)
    except OSError:
        return None, None
    finally:
        os.close(fd)
    return phc - (before + after) // 2, after - before


def snapshot(port):
    """What this port's PTP looks like right now, or None if ptp4l does not answer."""
    port_ds = pmc_get(port, "PORT_DATA_SET")
    if port_ds is None:
        return None
    phc, bracket = phc_offset_ns(port)
    return {
        "at": time.monotonic(),
        "state": port_ds.get("portState", "?"),
        "identity": port_ds.get("portIdentity", "").rsplit("-", 1)[0],
        "counters": pmc_get(port, "PORT_STATS_NP") or {},
        "time": pmc_get(port, "TIME_STATUS_NP") or {},
        "phc": phc,
        "bracket": bracket,
    }


def rate(before, after, name):
    """Messages per second over the window the camera was measured in."""
    try:
        delta = int(after["counters"][name]) - int(before["counters"][name])
    except (KeyError, ValueError, TypeError):
        return None
    span = after["at"] - before["at"]
    return delta / span if span > 0 else None


def host_line(port, before, after):
    """Return (text, healthy) for the host side of one port."""
    if before is None or after is None:
        return "ptp4l does not answer on this port", False

    healthy = True
    parts = [after["state"]]

    grandmaster = after["time"].get("gmIdentity")
    if grandmaster:
        parts.append(f"gm={grandmaster}")
        # A camera that wins the BMCA takes the port's time base with it; that is
        # the grandmaster flapping we chased, and it is visible only from here.
        if after["state"] == "MASTER" and grandmaster != after["identity"]:
            healthy = False
            parts.append("! the grandmaster is not this port")

    if after["phc"] is None:
        parts.append("no PHC")
        healthy = False
    else:
        parts.append(f"phc-tai {after['phc'] / 1e3:+.1f} us (+-{after['bracket'] / 1e3:.1f})")
        if abs(after["phc"]) > PHC_LIMIT_NS:
            healthy = False
            parts.append("! phc2sys is not steering this clock")

    # On a master the camera's Delay_Req is the only proof it is really slaving;
    # on a slave port it is our own Sync that has to arrive.
    if after["state"] == "MASTER":
        watched, must_flow = ["tx_Sync", "rx_Delay_Req"], "rx_Delay_Req"
    else:
        watched, must_flow = ["rx_Sync", "tx_Delay_Req"], "rx_Sync"
    for name in watched:
        value = rate(before, after, name)
        if value is not None:
            parts.append(f"{name} {value:.1f}/s")
            if name == must_flow and value == 0:
                healthy = False
                parts.append("! nothing is exchanging time on this port")

    if after["state"] in ("SLAVE", "UNCALIBRATED"):
        offset = after["time"].get("master_offset")
        if offset is not None:
            parts.append(f"master_offset {int(offset) / 1e3:+.1f} us")

    if before["state"] != after["state"]:
        healthy = False
        parts.append(f"! state changed from {before['state']} during the measurement")

    return "  ".join(parts), healthy


def camera_line(samples, note):
    """Return (text, worst_ns) for the camera side of one port."""
    if note and not samples:
        return note, ABSOLUTE_MIN_NS
    if not samples:
        return "no frames", ABSOLUTE_MIN_NS
    if any(camera < ABSOLUTE_MIN_NS for _, camera in samples):
        return "no absolute time - the camera counts from its own start", ABSOLUTE_MIN_NS

    offset, drift, error, span = trend(samples)
    text = f"offset {offset / 1e3:+12.1f} us"
    if drift is None:
        text += f"   drift not measurable   {len(samples)} points over {span:.1f} s"
        return text + (f"   [{note}]" if note else ""), abs(offset)

    text += f"   drift {drift:+.1f} ppm (+-{error:.1f})"
    # Acquisition runs while the sample is still at its prompts, so the first
    # frames can be a backlog read faster than it grew - which tilts the fit
    # exactly like a fast clock. A backlog is finite and its tilt dies out; a
    # wrong tick rate does not. The late half is therefore the honest one.
    late = trend(samples[len(samples) // 2:]) if len(samples) >= 6 else None
    verdict = drift
    if late and late[1] is not None:
        text += f"   late {late[1]:+.1f} ppm"
        verdict = late[1]
        if abs(drift) > RATE_LIMIT_PPM and abs(verdict) < abs(drift) / 4:
            text += "   (the early frames were a backlog, not the clock)"
    text += f"   {len(samples)} points over {span:.1f} s"
    # Below three sigma the run is too short to call it, not evidence of lock.
    if abs(verdict) > RATE_LIMIT_PPM and abs(drift) > 3 * error:
        text += "   ! this clock is not being steered"
    if note:
        text += f"   [{note}]"
    return text, abs(offset)


def main(argv: list[str] | None = None) -> int:
    global PMC
    parser = argparse.ArgumentParser(
        prog="fundament-ptp-offset", description=__doc__.splitlines()[0])
    parser.add_argument("ports", nargs="*", help="camera ports to measure (default: this host's)")
    parser.add_argument("--settings", default=SETTINGS, help="the role's settings file")
    parser.add_argument("-n", "--frames", type=int, default=5,
                        help="frames per camera; the drift needs 30 or so to be worth reading")
    parser.add_argument("-t", "--timeout", type=int, default=60)
    parser.add_argument("-c", "--command",
                        help="the vendor SDK remote_device_events sample (default: the settings')")
    parser.add_argument("--host-only", action="store_true",
                        help="read the host's PTP state only, and leave the cameras closed")
    parser.add_argument("-w", "--window", type=float, default=5.0,
                        help="seconds to measure the message rates over with --host-only")
    args = parser.parse_args(argv)
    try:
        settings = load_settings(args.settings, SCHEMA)
    except SettingsError as exc:
        print(exc, file=sys.stderr)
        return 3
    ports = args.ports or settings["ports"]
    command = args.command or settings["sample_command"]

    if not ports:
        print(f"no camera port: none was named and {args.settings} lists none", file=sys.stderr)
        return 3
    PMC = settings["pmc_command"]
    if os.path.isabs(PMC):
        pass
    elif os.sep in PMC:
        print(f"{PMC} is neither an absolute path nor a bare name", file=sys.stderr)
        return 3
    elif which(PMC) is None:
        print(f"{PMC} is not installed", file=sys.stderr)
        return 3
    # Before the first port, and by name: a sample that is not there used to
    # surface as "no frames" on every port and exit 2, a verdict on cameras
    # nobody had asked. The caller's PATH on purpose, not the library's fixed
    # one: the SDK is unpacked by hand wherever the operator put it, and the
    # operator at this terminal is the caller. An absolute name passes through.
    sample = shutil.which(command)
    if sample is None and not args.host_only:
        print(f"{command} is not on PATH: the vendor SDK sample is installed by hand; name it "
              "with -c, or measure the host alone with --host-only", file=sys.stderr)
        return 3
    if not HAVE_TAI:
        print("warning: this system has no CLOCK_TAI, so every offset below is short "
              "by the UTC offset", file=sys.stderr)
    # Rounded, not floored: the two clocks are read microseconds apart, so the
    # true 37 s arrives here as 36.999998 and truncation would report 36.
    tai_offset = round((time.clock_gettime_ns(HOST_CLOCK)
                        - time.clock_gettime_ns(time.CLOCK_REALTIME)) / 10**9)
    print(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')}   host reference is UTC + {tai_offset} s")
    if HAVE_TAI and tai_offset != EXPECTED_TAI_OFFSET:
        print(f"warning: the kernel's TAI offset is {tai_offset} s, not "
              f"{EXPECTED_TAI_OFFSET} - every offset below is wrong by the difference, "
              "and so is anything phc2sys writes with -O", file=sys.stderr)
    print()

    worst, host_healthy = 0, True
    for port in ports:
        before = snapshot(port)
        if args.host_only:
            time.sleep(args.window)
            camera, contribution = "not measured", 0
        else:
            samples, note = run_sample([os.path.abspath(sample)], port, args.frames, args.timeout)
            camera, contribution = camera_line(samples, note)
        after = snapshot(port)
        worst = max(worst, contribution)

        text, healthy = host_line(port, before, after)
        host_healthy = host_healthy and healthy
        print(f"{port:6} camera  {camera}")
        print(f"{'':6} host    {text}")

    print()
    if not host_healthy:
        print("the host's own PTP is not healthy - fix it before reading the cameras")
    if worst >= ABSOLUTE_MIN_NS:
        print("at least one camera holds no master time")
        return 2
    if not host_healthy:
        return 1
    if not args.host_only:
        print(f"worst offset: {worst / 1e3:.1f} us")
    return 0
