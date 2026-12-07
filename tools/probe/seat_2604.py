#!/usr/bin/env python3
"""Hand test of a 26.04 seat: GNOME Flashback on LightDM under DCV's console session.

Stdlib only; run as root on the one workstation with the seat's GPU, after a boot. Steps 0 to 7 of
doc/adr/ubuntu-26-04-seats-run-gnome-flashback-on-xorg.md, in order, each under its own heading in
ONE log file: the step's number, every command with its output, and "as expected" or the differing
line. A step that differs stops the run and names what to try next. A person answers what only a
screen shows; the answers are logged. No secret is printed: connect tokens, passwords and tickets
are cut from every line, the license is never read, and `dcv.conf` is not dumped.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import os
import pwd
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

SESSION = "gnome-flashback-metacity"
SEAT_CONF = Path("/etc/fundament/seat.conf")
RESERVATION = Path("/run/fundament/reservation.json")
BUNDLE = Path("/tmp/dcv/dcv.tgz")
TAIL = 200

PACKAGES = [
    "lightdm",
    "lightdm-gtk-greeter",
    "gnome-session-flashback",
    "gnome-flashback",
    "metacity",
    "gnome-panel",
    "gnome-session-bin",
    "gnome-settings-daemon",
    "xserver-xorg-core",
    "nice-dcv-server",
    "nice-dcv-web-viewer",
    "nice-dcv-gnome-shell-extension",
    "nice-dcv-simple-external-authenticator",
]
LOGS = [
    "/var/log/lightdm/lightdm.log",
    "/var/log/lightdm/x-0.log",
    "/var/log/lightdm/seat0-greeter.log",
    "/var/log/Xorg.0.log",
    "/var/log/dcv/server.log",
    "/var/log/dcv/sessionlauncher.log",
]

CUTS = [
    (
        re.compile(
            r"""((?:auth)?token|password|passwd|secret|ticket|krb5ccname)(["']?\s*[:=]\s*["']?)[^"'\s,&}]+""",
            re.I,
        ),
        r"\1\2[cut]",
    ),
    (re.compile(r"\b[0-9a-f]{64}\b"), "[cut]"),
]
# What differs and what to try, per step (the record's table).
NEXT = {
    "0": "driver: another pin; bundle: the ubuntu2404 one "
    "(dcv_server_package_url, dcv_server_package_sha256)",
    "1": "SDDM instead of LightDM",
    "2": "Cinnamon on the same display manager; after it MATE, Xfce, Plasma",
    "3": "the other bundle if not yet tried; then SDDM; as a control GDM 50 with automatic "
    "login into the same session",
    "4": "as step 3",
    "5": "a fault of the helpers is mended; under SDDM the preselection is built first",
    "6": "not a question of the desktop: mended in storage",
    "7": "the site's judgement, whether the next desktop is tried",
}


class Stop(Exception):
    """A step differs from what it must show."""


class Log:
    def __init__(self, path: Path):
        self.file = path.open("a", buffering=1)

    def write(self, text: str = "") -> None:
        for old, new in CUTS:
            text = old.sub(new, text)
        self.file.write(text + "\n")
        print(text, flush=True)

    def raw(self, text: str) -> None:
        """A line that is no secret by construction (a bundle's checksum)."""
        self.file.write(text + "\n")
        print(text, flush=True)


LOG: Log


def run(
    argv: list[str],
    *,
    user: str | None = None,
    env: dict[str, str] | None = None,
    show: bool = True,
    timeout: int = 180,
) -> subprocess.CompletedProcess:
    if user:
        argv = ["runuser", "-u", user, "--", *argv]
        # runuser keeps root's HOME; the user's X authority and files live under their own.
        env = {"HOME": pwd.getpwnam(user).pw_dir, **(env or {})}
    if show:
        LOG.write("$ " + " ".join(argv))
    try:
        done = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            env={**os.environ, **(env or {})},
            check=False,
        )
    except FileNotFoundError:
        done = subprocess.CompletedProcess(argv, 127, "", f"{argv[0]}: not found")
    except subprocess.TimeoutExpired:
        done = subprocess.CompletedProcess(argv, 124, "", f"timed out after {timeout} s")
    if show:
        for line in (done.stdout + done.stderr).splitlines():
            if "license-file" not in line:
                LOG.write("  " + line)
        LOG.write(f"  [exit {done.returncode}]")
    return done


def out(argv: list[str], **kw) -> str:
    return run(argv, **kw).stdout.strip()


def expect(ok: bool, what: str, differing: str = "") -> None:
    if ok:
        LOG.write(f"as expected: {what}")
        return
    LOG.write(f"DIFFERS: {what}" + (f": {differing}" if differing else ""))
    raise Stop(what)


def confirm(question: str) -> None:
    """A person at the screen or the client answers; anything but y/yes differs."""
    LOG.write(f"ask: {question} (y/n, or n and a note; never type a password here)")
    answer = input("> ").strip()
    LOG.write(f"answer: {answer}")
    expect(answer.lower() in ("y", "yes"), question, answer)


def pause(text: str) -> None:
    LOG.write(f"ask: {text} (Enter when done)")
    input("> ")


def sessions() -> list[dict[str, str]]:
    found = []
    for line in out(["loginctl", "list-sessions", "--no-legend"], show=False).splitlines():
        sid = line.split()[0]
        props = out(
            [
                "loginctl",
                "show-session",
                sid,
                "-p",
                "Id",
                "-p",
                "Name",
                "-p",
                "Type",
                "-p",
                "Class",
                "-p",
                "State",
                "-p",
                "Seat",
                "-p",
                "Display",
            ],
            show=False,
        )
        found.append(dict(p.split("=", 1) for p in props.splitlines() if "=" in p))
    return found


def xauth() -> str | None:
    for line in out(["pgrep", "-a", "Xorg"], show=False).splitlines():
        if match := re.search(r"-auth (\S+)", line):
            return match.group(1)
    return None


def xhost_lines() -> list[str]:
    auth = xauth()
    if not auth:
        return []
    return out(["xhost"], env={"DISPLAY": ":0", "XAUTHORITY": auth}, show=False).splitlines()


def snapshot(step: str) -> None:
    LOG.write(f"-- state after step {step}")
    for s in sessions():
        LOG.write("  loginctl session: " + " ".join(f"{k}={v}" for k, v in s.items()))
    run(["dcv", "list-sessions"])
    LOG.write("  xhost: " + "; ".join(xhost_lines()))
    # The 26.04 bundle starts DCV's agent for a console session from this user unit, in the user
    # manager of whoever owns the screen, the greeter's account included.
    for name in sorted({s.get("Name", "") for s in sessions()} - {""}):
        state = run(
            [
                "systemctl",
                f"--machine={name}@.host",
                "--user",
                "is-active",
                "dcvagentlauncher.service",
                "graphical-session.target",
            ],
            show=False,
        )
        LOG.write(f"  user manager of {name}: " + " ".join(state.stdout.split() or ["none"]))


def tail(path: str) -> None:
    file = Path(path)
    if not file.is_file():
        LOG.write(f"[{path}: absent]")
        return
    LOG.write(f"[{path}: last {TAIL} lines]")
    for line in file.read_text(errors="replace").splitlines()[-TAIL:]:
        if "license-file" not in line:
            LOG.write("  " + line)


def seat_mode() -> str:
    for line in SEAT_CONF.read_text().splitlines():
        if line.startswith("FUNDAMENT_LOGIN_MODE="):
            return line.split("=", 1)[1]
    return ""


def user_session(user: str) -> dict[str, str] | None:
    return next((s for s in sessions() if s.get("Name") == user and s.get("Class") == "user"), None)


def wait_for(check, seconds: int = 60):
    for _ in range(seconds):
        if result := check():
            return result
        time.sleep(1)
    return None


# --- the steps ---------------------------------------------------------------------------------


def step0(a: argparse.Namespace) -> None:
    """Install: the driver builds against the kernel and loads; the bundle installs."""
    run(["uname", "-r"])
    run(["dkms", "status"])
    run(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"])
    loaded = run(["lsmod"], show=False).stdout
    expect(re.search(r"^nvidia\s", loaded, re.M) is not None, "the nvidia module is loaded")
    vermagic = out(["modinfo", "-F", "vermagic", "nvidia"])
    expect(
        vermagic.split()[:1] == [out(["uname", "-r"], show=False)],
        "the module is built for the running kernel",
        vermagic,
    )
    query = run(
        [
            "dpkg-query",
            "-W",
            "-f=${binary:Package} ${Version} ${db:Status-Abbrev}\\n",
            "nice-dcv-server",
        ]
    )
    expect(query.returncode == 0 and " ii" in query.stdout, "nice-dcv-server is installed")
    expect(out(["systemctl", "is-active", "dcvserver"]) == "active", "dcvserver is active")
    # The bundle's postinst does this from 26.04 on; nothing else starts the console agent.
    expect(
        out(["systemctl", "--global", "is-enabled", "dcvagentlauncher.service"]) == "enabled",
        "dcvagentlauncher.service is enabled for every user manager",
    )
    if BUNDLE.is_file():
        LOG.raw(
            "bundle sha256 (the file the role downloaded): "
            + out(["sha256sum", str(BUNDLE)], show=False).split()[0]
        )
    # Only a count: the license itself is never read or printed.
    lines = out(["journalctl", "-u", "dcvserver", "-b", "--no-pager"], show=False).splitlines()
    bad = [
        x
        for x in lines
        if re.search(r"licen[cs]e", x, re.I)
        and re.search(r"fail|error|invalid|denied|-17", x, re.I)
    ]
    LOG.write(f"  dcvserver journal lines about a failing license: {len(bad)}")
    expect(not bad, "the server states no license fault at its start")


def step1(a: argparse.Namespace) -> None:
    """Xorg: LightDM is the display manager, an Xorg server on :0 with the NVIDIA module."""
    run(["uptime", "-s"])
    expect(
        Path("/etc/X11/default-display-manager").read_text().strip() == "/usr/sbin/lightdm",
        "/etc/X11/default-display-manager names lightdm",
    )
    expect(
        os.path.realpath("/etc/systemd/system/display-manager.service").endswith(
            "/lightdm.service"
        ),
        "display-manager.service is lightdm.service",
        os.path.realpath("/etc/systemd/system/display-manager.service"),
    )
    expect(out(["systemctl", "is-active", "lightdm"]) == "active", "lightdm is active")
    expect(out(["systemctl", "is-active", "gdm3"]) != "active", "gdm3 is not running")
    ps = out(["pgrep", "-a", "Xorg"])
    expect(" :0" in ps, "an Xorg server runs on :0", ps)
    xlog = "\n".join(
        Path(p).read_text(errors="replace")
        for p in ("/var/log/Xorg.0.log", "/var/log/lightdm/x-0.log")
        if Path(p).is_file()
    )
    expect(
        re.search(r'LoadModule: "nvidia"|Loading .*nvidia_drv', xlog) is not None,
        "the server loaded the NVIDIA module",
    )
    greeters = [s for s in sessions() if s.get("Class") == "greeter"]
    expect(
        any(s.get("Type") == "x11" for s in greeters),
        "the greeter is a session of type x11",
        str([(s.get("Id"), s.get("Type")) for s in greeters]),
    )
    config = out(["lightdm", "--show-config"])
    expect("greeter-hide-users=true" in config, "the user list is hidden")
    sessions_dir = next((x for x in config.splitlines() if "sessions-directory=" in x), "")
    expect(
        "wayland-sessions" not in sessions_dir and "/usr/share/xsessions" in sessions_dir,
        "the sessions directory names X sessions only",
        sessions_dir,
    )
    expect(Path(f"/usr/share/xsessions/{a.session}.desktop").is_file(), f"{a.session} is offered")
    expect(
        not list(Path("/usr/share/wayland-sessions").glob("*"))
        or "wayland-sessions" not in sessions_dir,
        "no Wayland session is offered at the greeter",
    )


def step2(a: argparse.Namespace) -> None:
    """Desktop: a login at the local greeter gives an x11 Flashback session on the NVIDIA GPU."""
    pause(f"At the local greeter type {a.user}, choose the session {a.session} and log in")
    session = wait_for(lambda: user_session(a.user), 30)
    expect(
        session is not None and session.get("Type") == "x11",
        f"{a.user} has a session of type x11",
        str(session),
    )
    ps = out(["ps", "-u", a.user, "-o", "comm="], show=False)
    for program in ("metacity", "gnome-panel", "gnome-flashback"):
        expect(program in ps.split(), f"{program} runs in the session")
    glx = run(["glxinfo", "-B"], user=a.user, env={"DISPLAY": ":0"})
    expect(
        glx.returncode == 0
        and "NVIDIA" in glx.stdout.split("OpenGL renderer string:")[-1].split("\n")[0],
        "OpenGL renders on the NVIDIA GPU (glxinfo -B, package mesa-utils)",
    )
    confirm("Lock the screen and unlock it with the password: both worked")
    snapshot("2")


def step3(a: argparse.Namespace) -> None:
    """Console session: DCV captures :0; the dcv user has access; greeter, login, logout."""
    pause(f"Log {a.user} out at the seat so the greeter shows")
    wait_for(lambda: user_session(a.user) is None, 30)
    run(["dcv", "close-session", "console"])
    made = run(["dcv", "create-session", "console", f"--owner={a.user}", "--type=console"])
    expect(
        made.returncode == 0,
        "dcv create-session --type=console succeeds",
        (made.stderr or made.stdout).strip()[-200:],
    )
    expect(
        f"owner:{a.user}" in out(["dcv", "list-sessions"]), "the console session lists its owner"
    )
    expect(any("SI:localuser:dcv" in x for x in xhost_lines()), "xhost lists SI:localuser:dcv")
    confirm("From a DCV client: you see the greeter")
    confirm(f"Log in as {a.user} through it: you see the desktop")
    confirm("Log out: you see the greeter again")
    snapshot("3")


def step4(a: argparse.Namespace) -> None:
    """Capture and encoding: NVENC while a client is connected."""
    if f"owner:{a.user}" not in out(["dcv", "list-sessions"], show=False):
        run(["dcv", "create-session", "console", f"--owner={a.user}", "--type=console"])
    pause(
        "Connect a DCV client, log in, and start a GPU program in the session "
        "(glxgears, for example)"
    )
    query = run(
        [
            "nvidia-smi",
            "--query-gpu=utilization.gpu,utilization.encoder,encoder.stats.sessionCount,"
            "encoder.stats.averageFps",
            "--format=csv,noheader,nounits",
        ]
    )
    fields = [x.strip() for x in query.stdout.split(",")]
    expect(
        query.returncode == 0 and len(fields) == 4 and fields[2].isdigit() and int(fields[2]) >= 1,
        "nvidia-smi shows an NVENC session while the client is connected",
        query.stdout.strip(),
    )
    server_log = Path("/var/log/dcv/server.log")
    hits = (
        [
            x
            for x in server_log.read_text(errors="replace").splitlines()
            if re.search(r"nvenc|nvfbc", x, re.I)
        ]
        if server_log.is_file()
        else []
    )
    LOG.write(f"  server log lines naming NVENC or NVFBC: {len(hits)}")
    for line in hits[-5:]:
        LOG.write("  " + line)
    expect(bool(hits), "the server's log shows the NVIDIA capture and encoder")
    confirm("The GPU program renders in the client's view")
    snapshot("4")


@contextlib.contextmanager
def login_mode(mode: str | None):
    """Run a cycle in another login mode: seat.conf is put back afterwards, whatever happens."""
    if not mode:
        yield
        return
    saved = SEAT_CONF.read_text()
    LOG.write(f"-- seat.conf's login mode set to {mode} for this cycle, restored afterwards")
    SEAT_CONF.write_text(
        re.sub(r"^FUNDAMENT_LOGIN_MODE=.*$", f"FUNDAMENT_LOGIN_MODE={mode}", saved, flags=re.M)
    )
    try:
        yield
    finally:
        SEAT_CONF.write_text(saved)
        LOG.write("-- seat.conf restored")


def server_helper(a: argparse.Namespace, helper: str, *args: str) -> subprocess.CompletedProcess:
    return run(
        ["sudo", "-n", f"/usr/local/sbin/_fundament-server-{helper}-helper", *args], user=a.manager
    )


def cycle(a: argparse.Namespace, mode: str | None) -> None:
    with login_mode(mode):
        mode = seat_mode()
        LOG.write(f"-- claim and release in the mode {mode}")
        expect(mode in ("password_greeter", "autologin"), "seat.conf names a login mode", mode)
        claim = server_helper(a, "claim", "--user", a.user, "--session", a.session)
        expect(
            claim.returncode == 0 and '"user"' in claim.stdout,
            "the claim with --session succeeds",
            claim.stderr.strip()[-200:],
        )
        preselected = out(
            [
                "busctl",
                "--system",
                "get-property",
                "org.freedesktop.Accounts",
                out(
                    [
                        "busctl",
                        "call",
                        "org.freedesktop.Accounts",
                        "/org/freedesktop/Accounts",
                        "org.freedesktop.Accounts",
                        "FindUserByName",
                        "s",
                        a.user,
                    ],
                    show=False,
                ).split('"')[1],
                "org.freedesktop.Accounts.User",
                "XSession",
            ]
        )
        expect(
            a.session in preselected,
            "AccountsService holds the claim's session for the user",
            preselected,
        )
        expect(
            f"owner:{a.user}" in out(["dcv", "list-sessions"]), "the console session is the user's"
        )
        if mode == "autologin":
            session = wait_for(lambda: user_session(a.user), 60)
            expect(
                session is not None and session.get("Type") == "x11",
                "the user's x11 session is up without a password",
            )
            confirm("A DCV client shows the user's desktop without a login")
        else:
            confirm(
                f"At the greeter type {a.user}: the session {a.session} is preselected; "
                "log in with the password"
            )
            if a.ticket:
                ticket = run(["klist", "-s"], user=a.user, show=False)
                LOG.write(f"  the user has a ticket: {'yes' if ticket.returncode == 0 else 'no'}")
                expect(ticket.returncode == 0, "the login yields a ticket")
        other = server_helper(a, "claim", "--user", a.second_user)
        expect(
            other.returncode != 0 and "reserved by" in other.stderr,
            "a second user's claim is refused",
            other.stderr.strip()[-200:],
        )
        confirm(
            "While a client is connected the local screen is blank; "
            "after it leaves the screen is locked"
        )
        released = server_helper(a, "release")
        expect(released.returncode == 0 and "released" in released.stdout, "the release succeeds")
        expect(not RESERVATION.exists(), "the reservation is gone")
        expect(f"owner:{a.user}" not in out(["dcv", "list-sessions"]), "the DCV session ended")
        expect(
            wait_for(lambda: user_session(a.user) is None, 30) is True, "the user's desktop ended"
        )
        expect(
            wait_for(lambda: any(s.get("Class") == "greeter" for s in sessions()), 30) is True,
            "the greeter is back",
        )
        snapshot("5")


def step5(a: argparse.Namespace) -> None:
    """Claim and release in the seat's login mode; 5a in the other, 5r after a reboot."""
    cycle(a, None)


def step5a(a: argparse.Namespace) -> None:
    cycle(a, "autologin" if seat_mode() == "password_greeter" else "password_greeter")


def step5r(a: argparse.Namespace) -> None:
    pause("This run follows a reboot of the workstation")
    cycle(a, None)


def step6(a: argparse.Namespace) -> None:
    """NFS home over TLS: mounted with xprtsec=mtls; the session starts on it and writes into it."""
    home = out(["getent", "passwd", a.user], show=False).split(":")[5]
    mount = out(["findmnt", "-T", home, "-n", "-o", "TARGET,FSTYPE,OPTIONS"])
    expect(
        "nfs" in mount and "xprtsec=mtls" in mount,
        "the home is an NFS mount with xprtsec=mtls",
        mount,
    )
    if a.nfs_sec:
        expect(f"sec={a.nfs_sec}" in mount, f"the mount's security flavour is {a.nfs_sec}", mount)
    mark = Path(home) / ".fundament-seat-hand-test"
    wrote = run(["touch", str(mark)], user=a.user)
    expect(wrote.returncode == 0, "the user writes into the home")
    run(["rm", "-f", str(mark)], user=a.user)


def step7(a: argparse.Namespace) -> None:
    """The site's applications: the site's own program, or left open."""
    if not a.site_step:
        LOG.write(
            "NOT RUN: step 7 is the site's (--site-step PROGRAM): a GPU program of its own "
            "and the camera SDK's viewer"
        )
        return
    done = run([a.site_step], user=a.user, timeout=3600)
    expect(done.returncode == 0, "the site's step ends with exit 0")


STEPS = {
    "0": step0,
    "1": step1,
    "2": step2,
    "3": step3,
    "4": step4,
    "5": step5,
    "5a": step5a,
    "5r": step5r,
    "6": step6,
    "7": step7,
}
DEFAULT = ["0", "1", "2", "3", "4", "5", "5a", "6", "7"]


def header(a: argparse.Namespace) -> None:
    LOG.write(
        f"# seat hand test, {datetime.datetime.now().astimezone().isoformat(timespec='seconds')}"
    )
    LOG.write(f"product commit: {a.commit}")
    LOG.write(f"bundle URL: {a.bundle_url or '(not given)'}")
    run(["cat", "/etc/os-release"])
    run(["uname", "-a"])
    run(["dpkg-query", "-W", "-f=${binary:Package} ${Version} ${db:Status-Abbrev}\\n", *PACKAGES])
    LOG.write("$ Xorg -version")
    for line in run(["Xorg", "-version"], show=False).stderr.splitlines():
        LOG.write("  " + line)
    run(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"])


def trailer(a: argparse.Namespace) -> None:
    LOG.write("# logs")
    for unit in ("lightdm", "dcvserver"):
        LOG.write(f"[journal of {unit}, this boot, last {TAIL} lines]")
        for line in out(
            ["journalctl", "-b", "-u", unit, "--no-pager", "-n", str(TAIL)], show=False
        ).splitlines():
            LOG.write("  " + line)
    uid = out(["id", "-u", a.user], show=False)
    LOG.write(f"[journal of the session units of {a.user}, this boot, last {TAIL} lines]")
    for line in out(
        ["journalctl", "-b", "-u", f"user@{uid}.service", "--no-pager", "-n", str(TAIL)], show=False
    ).splitlines():
        LOG.write("  " + line)
    for path in LOGS:
        tail(path)
    for path in sorted(Path("/var/log/dcv").glob("agent*.log")):
        tail(str(path))


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--user", required=True, help="the account that logs in and claims the seat"
    )
    parser.add_argument(
        "--second-user", help="another seat user, whose claim must be refused (step 5)"
    )
    parser.add_argument(
        "--manager", help="the seat manager's account on this host (dcv_server_manager_account)"
    )
    parser.add_argument("--commit", required=True, help="the product commit the site is pinned to")
    parser.add_argument("--bundle-url", help="the DCV bundle URL the converge used")
    parser.add_argument(
        "--session", default=SESSION, help=f"the desktop session (default {SESSION})"
    )
    parser.add_argument(
        "--ticket", action="store_true", help="step 5: the seat's users are realm members"
    )
    parser.add_argument("--nfs-sec", help="step 6: the security flavour the mount must show")
    parser.add_argument("--site-step", help="step 7: the site's program, run as the user")
    parser.add_argument(
        "--steps",
        default=",".join(DEFAULT),
        help="comma list; 5a is the other login mode, "
        "5r the claim cycle after a reboot (default %(default)s)",
    )
    parser.add_argument(
        "--log",
        type=Path,
        default=Path(f"seat-2604-{os.uname().nodename}.log"),
        help="the one log file, appended to (default %(default)s)",
    )
    a = parser.parse_args()
    if os.geteuid() != 0:
        sys.exit(f"run as root: {shlex.join(['sudo', 'python3', *sys.argv])}")
    wanted = a.steps.split(",")
    if unknown := [s for s in wanted if s not in STEPS]:
        sys.exit(f"unknown steps: {unknown}")
    if any(s.startswith("5") for s in wanted) and not (a.manager and a.second_user):
        sys.exit("steps 5, 5a and 5r need --manager and --second-user")
    missing = [
        p for p in ("glxinfo", "xhost", "nvidia-smi", "dcv", "busctl") if shutil.which(p) is None
    ]
    if missing:
        sys.exit(
            f"missing programs: {missing} (glxinfo is package mesa-utils, xhost x11-xserver-utils)"
        )
    global LOG
    LOG = Log(a.log)
    header(a)
    code = 0
    try:
        for name in wanted:
            LOG.write(f"\n## step {name}: {(STEPS[name].__doc__ or '').strip()}")
            STEPS[name](a)
            LOG.write(f"step {name}: as expected")
    except Stop:
        LOG.write(f"STOPPED at step {name}. Next: {NEXT[name[0]]}")
        code = 1
    finally:
        run(["dcv", "close-session", "console"])
        trailer(a)
        print(f"\nthe log: {a.log.resolve()}")
    return code


if __name__ == "__main__":
    sys.exit(main())
