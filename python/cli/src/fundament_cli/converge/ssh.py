"""SSH of the run (runner design note 7; decision 36 C1, C2; projection 3.4, traps 2, 5, 13).

The automation key lives in a run-scoped agent that the runner starts and stops; it is
read from the store into memory and piped into `ssh-add`, never written. Every ssh the run
makes reads the run's `ssh_config` through `-F`, so neither the operator's nor the system's
blocks apply. Play targets are strict from their host-key slot; managed hosts are trust on
first use against the carried `known_hosts` until host keys are delivered (C3).
"""

from __future__ import annotations

import base64
import binascii
import os
import shlex
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from fundament_secrets.generators import public_line

from .ansible_cfg import AGENT, SSH_CONFIG
from .errors import ConvergeError, Refused
from .settings import path_refusal, remove_run_dir, socket_dir

AUTOMATION_KEY = "site/automation-key"
KNOWN_HOSTS = "known_hosts"
STRICT_HOSTS = "known_hosts.strict"
AGENT_PID = "agent.pid"
# How long the agent may take to create its socket, and to exit on TERM.
AGENT_START_SEC = 5.0
AGENT_STOP_SEC = 5.0
TOOLS = ("ssh", "ssh-agent", "ssh-add", "ssh-keygen")
# Options every connection of the run takes; host blocks come first, so theirs win.
COMMON = (
    ("IdentitiesOnly", "yes"),  # one identity offered: MaxAuthTries (trap 13)
    ("ForwardAgent", "no"),
    ("StrictHostKeyChecking", "accept-new"),
    ("GlobalKnownHostsFile", "/dev/null"),
    ("UpdateHostKeys", "no"),  # a host never rewrites the run's files
    ("HashKnownHosts", "no"),  # the merge reads aliases
    ("CheckHostIP", "no"),  # the alias is the identity, not the address
    ("BatchMode", "yes"),  # never a prompt
    ("PasswordAuthentication", "no"),
    ("KbdInteractiveAuthentication", "no"),
    ("CanonicalizeHostname", "no"),
    ("ProxyCommand", "none"),  # only a host block names a jump
)


def resolve_tools(path: str | None = None) -> dict[str, str]:
    """The absolute path of every ssh program, resolved on PATH once (reported)."""
    out, missing = {}, []
    for name in TOOLS:
        found = shutil.which(name, path=path)
        if found is None:
            missing.append(name)
        elif problem := path_refusal(os.path.abspath(found)):
            raise Refused(f"{name}: {problem}")
        else:
            out[name] = os.path.abspath(found)
    if missing:
        raise Refused(f"{', '.join(missing)} not found on PATH; the converge needs OpenSSH")
    return out


def play_targets(site, managed: tuple[str, ...]) -> frozenset[str]:
    """Hosts with a login that the converge does not manage (decision 36 C5)."""
    return frozenset(h for h, host in site.hosts.items()
                     if host.login is not None and h not in managed and not host.parked)


def _ssh_hosts(inv) -> dict[str, dict]:
    """The hosts ssh connects to: an address and no other connection plugin."""
    return {h: v for h, v in inv.hosts.items()
            if v.get("ansible_host") and not v.get("ansible_connection")}


def _q(path: Path) -> str:
    """A path as one ssh_config argument (path_refusal keeps `"` and `%` out)."""
    return f'"{path}"'


def ssh_config(run: Path, inv, site_dir: Path, ssh: str, strict: frozenset[str]) -> str:
    """One block per ssh host keyed by its address (`ansible_host`), aliased to the model
    host; a jump as a ProxyCommand through the same file; then the run's defaults."""
    hosts = _ssh_hosts(inv)
    by_address: dict[str, str] = {}
    for host, variables in sorted(hosts.items()):
        other = by_address.setdefault(variables["ansible_host"], host)
        if other != host:
            raise Refused(f"ssh hosts {other} and {host} share the address "
                          f"{variables['ansible_host']}; one ssh_config block cannot tell "
                          "their host keys apart")
    config = run / SSH_CONFIG
    blocks = []
    for address, host in sorted(by_address.items()):
        lines = [f"Host {address}", f"  HostKeyAlias {host}"]
        if host in strict:
            lines += ["  StrictHostKeyChecking yes",
                      f"  UserKnownHostsFile {_q(run / STRICT_HOSTS)}"]
        jump = hosts[host].get("fundament_jump")
        if jump:
            # [%h]: -W takes host:port, and an IPv6 address needs the brackets.
            lines.append(f"  ProxyCommand {shlex.quote(ssh)} -F {shlex.quote(str(config))} "
                         f"-l {jump['user']} -W [%h]:%p {jump['address']}")
        blocks.append("\n".join(lines))
    common = [("IdentityFile", _q(site_dir / "public" / f"{AUTOMATION_KEY}.pub")),
              ("IdentityAgent", _q(socket_dir(run) / AGENT)), *COMMON[:2],
              ("UserKnownHostsFile", _q(run / KNOWN_HOSTS)), *COMMON[2:]]
    blocks.append("Host *\n" + "\n".join(f"  {k} {v}" for k, v in common))
    return "# Written by fundament converge for one run.\n\n" + "\n\n".join(blocks) + "\n"


# -- keys and fingerprints ----------------------------------------------------------------


def key_of(line: str) -> tuple[str, bytes] | None:
    """(type, blob) of a public key line, with or without a leading host field."""
    fields = line.split()
    for i in range(len(fields) - 1):
        try:
            blob = base64.b64decode(fields[i + 1], validate=True)
        except (binascii.Error, ValueError):
            continue
        if len(blob) > 4 and blob[4:4 + int.from_bytes(blob[:4], "big")] == \
                fields[i].encode():
            return fields[i], blob
    return None


def fingerprint(blob: bytes) -> str:
    return public_line(blob, "")[1]


def _public(site_dir: Path, ref: str) -> tuple[str, bytes] | None:
    path = site_dir / "public" / f"{ref}.pub"
    try:
        return key_of(path.read_text(encoding="utf-8"))
    except OSError:
        return None


@dataclass
class FirstContact:
    host: str
    fingerprint: str
    matches_public: bool | None  # None: no public half to compare with


@dataclass
class KnownHosts:
    """The carried file of managed hosts and the strict file of play targets."""

    run: Path
    state: Path
    carried: dict[str, list[str]] = field(default_factory=dict)

    def prepare(self, strict_lines: list[str]) -> None:
        source = self.state / KNOWN_HOSTS
        text = source.read_text(encoding="utf-8") if source.is_file() else ""
        self.carried = _by_alias(text)
        _write(self.run / KNOWN_HOSTS, text)
        _write(self.run / STRICT_HOSTS, "".join(f"{line}\n" for line in strict_lines))

    def merge_back(self, model_hosts: set[str], keys: dict, site_dir: Path
                   ) -> list[FirstContact]:
        """Write the model hosts' lines of the run's file into the carried file
        (atomically) and name each alias seen for the first time."""
        path = self.run / KNOWN_HOSTS
        seen = _by_alias(path.read_text(encoding="utf-8")) if path.is_file() else {}
        merged = {a: lines for a, lines in self.carried.items() if a not in model_hosts}
        merged.update({a: lines for a, lines in seen.items() if a in model_hosts})
        target = self.state / KNOWN_HOSTS
        tmp = target.with_name(f".{KNOWN_HOSTS}.{os.getpid()}")
        _write(tmp, "".join(f"{line}\n" for a in sorted(merged) for line in merged[a]))
        os.replace(tmp, target)
        contacts = []
        for alias in sorted(set(seen) - set(self.carried)):
            if alias not in model_hosts:
                continue
            for line in seen[alias]:
                found = key_of(line)
                if found is None:
                    continue
                key = keys.get(alias)  # a generated key's public half is a site file
                public = _public(site_dir, key.ref) if key is not None and key.public \
                    else None
                contacts.append(FirstContact(alias, fingerprint(found[1]),
                                             None if public is None else public == found))
        return contacts


def _by_alias(text: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for line in text.splitlines():
        if line.strip() and not line.startswith("#"):
            out.setdefault(line.split()[0], []).append(line.strip())
    return out


def _write(path: Path, text: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)


def strict_lines(host: str, value: bytes | str) -> list[str]:
    """`<host> <type> <key>` for every public key line of a host-key slot value."""
    text = value.decode() if isinstance(value, bytes) else str(value)
    out = []
    for line in text.splitlines():
        found = key_of(line)
        if found is not None:
            out.append(f"{host} {found[0]} {base64.b64encode(found[1]).decode()}")
    return out


def scan(run: Path, tools: dict[str, str], host: str, address: str,
         timeout: float = 30.0) -> list[str]:
    """The fingerprints a play target presents, read through its carrier with key exchange
    only (authentication fails after the key is recorded); the file is never trusted. The
    hop to the carrier is the block's ProxyCommand, which authenticates through the run's
    agent: the agent must hold the key before a scan."""
    scan_dir = run / "scan"
    scan_dir.mkdir(mode=0o700, exist_ok=True)
    file = scan_dir / host
    try:
        subprocess.run([tools["ssh"], "-F", str(run / SSH_CONFIG),
                        "-o", f"UserKnownHostsFile={file}",
                        "-o", "StrictHostKeyChecking=accept-new",
                        "-o", "PubkeyAuthentication=no",
                        "-o", f"IdentityAgent={socket_dir(run) / AGENT}", address, "true"],
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout,
                       check=False)
        text = file.read_text(encoding="utf-8") if file.is_file() else ""
        return [fingerprint(k[1]) for line in text.splitlines() if (k := key_of(line))]
    except subprocess.TimeoutExpired:
        return []
    finally:
        file.unlink(missing_ok=True)


# -- the agent ----------------------------------------------------------------------------


class Agent:
    """`ssh-agent -D -a <run>/a`, a child of the runner, holding the one automation key."""

    def __init__(self, run: Path, tools: dict[str, str]) -> None:
        self.run = run
        self.tools = tools
        self.socket = socket_dir(run) / AGENT
        self.process: subprocess.Popen | None = None

    def _env(self) -> dict[str, str]:
        return {"PATH": os.environ.get("PATH", ""), "SSH_AUTH_SOCK": str(self.socket)}

    def start(self) -> None:
        self.socket.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.process = subprocess.Popen(
            [self.tools["ssh-agent"], "-D", "-a", str(self.socket)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            env=self._env(), start_new_session=True)
        (self.run / AGENT_PID).write_text(f"{self.process.pid}\n")
        deadline = time.monotonic() + AGENT_START_SEC
        while not self.socket.exists():
            if self.process.poll() is not None:
                err = self.process.stderr.read().decode(errors="replace").strip()
                raise ConvergeError(f"ssh-agent exited: {err or self.process.returncode}")
            if time.monotonic() > deadline:
                raise ConvergeError(f"ssh-agent made no socket at {self.socket}")
            time.sleep(0.05)

    def add(self, key: bytes, lifetime: int) -> None:
        r = subprocess.run([self.tools["ssh-add"], "-q", "-t", str(lifetime), "-"],
                           input=key, capture_output=True, env=self._env(), check=False)
        if r.returncode != 0:
            raise ConvergeError("ssh-add refused the automation key: "
                                + r.stderr.decode(errors="replace").strip())

    def keys(self) -> list[str]:
        r = subprocess.run([self.tools["ssh-add"], "-L"], capture_output=True, text=True,
                           env=self._env(), check=False)
        return [line for line in r.stdout.splitlines() if line.strip()] \
            if r.returncode == 0 else []

    def verify(self, site_dir: Path) -> None:
        """The agent holds exactly the site's automation key."""
        held = [key_of(line) for line in self.keys()]
        public = _public(site_dir, AUTOMATION_KEY)
        if public is None:
            raise ConvergeError(f"{site_dir}/public/{AUTOMATION_KEY}.pub is missing or no "
                                "public key; the run's IdentityFile names it")
        if held != [public]:
            raise ConvergeError(f"the agent holds {len(held)} key(s), not exactly the "
                                f"public half {site_dir}/public/{AUTOMATION_KEY}.pub")

    def stop(self) -> None:
        if self.process is None:
            return
        subprocess.run([self.tools["ssh-add"], "-D"], capture_output=True, env=self._env(),
                       check=False)
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(AGENT_STOP_SEC)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.process = None


def _process_command(pid: int) -> str | None:
    """The command line of a process, or None when it is gone or cannot be read (no /proc,
    no ps, as in an agent sandbox)."""
    try:
        return Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(
            errors="replace").strip() or None
    except OSError:
        pass
    try:
        r = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True,
                           text=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return (r.stdout.strip() or None) if r.returncode == 0 else None


def clear_stale(run: Path, tools: dict[str, str]) -> None:
    """A dead runner's run directory: drop its agent's keys, stop the agent only when the
    pid file names an ssh-agent bound to the run's socket (a pid outlives a reboot and may
    be anyone's), then remove the run and socket directories."""
    socket = socket_dir(run) / AGENT
    if socket.exists():
        subprocess.run([tools["ssh-add"], "-D"], capture_output=True, check=False,
                       env={"PATH": os.environ.get("PATH", ""), "SSH_AUTH_SOCK": str(socket)})
        try:
            pid = int((run / AGENT_PID).read_text().strip())
        except (OSError, ValueError):
            pid = None  # no pid file
        command = _process_command(pid) if pid is not None else None
        if command is not None and "ssh-agent" in command and str(socket) in command:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass  # gone meanwhile
    remove_run_dir(run)
