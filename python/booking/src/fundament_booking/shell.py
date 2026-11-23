"""The node-side shell scripts, loaded from sh/ rather than embedded here.

A script kept as a Python string cannot be read by shellcheck, diffed usefully
or run by hand against a node while debugging - and every edit shows up as a
change to a .py file. These are real files; this module only finds them and
prepends whatever values they need as shell variables.

Values are passed as assignments rather than substituted into the text: the
script then stays a valid, standalone shell file, and shlex.quote decides what
is safe rather than the shape of the placeholder.
"""

from __future__ import annotations

import base64
import functools
import hashlib
import logging
import os
import re
import shlex
import subprocess

SH_DIR = os.path.join(os.path.dirname(__file__), "sh")

log = logging.getLogger("fundament-booking")


class Timeout(Exception):
    """A remote command did not finish. Deliberately not the booking layer's
    Stranded: what a timeout MEANS for a booking is that layer's decision."""


class Ssh:
    """Every SSH this service makes.

    Knows about keys, timeouts and hosts; knows nothing about bookings. The
    caller decides what a failure means - which is why a timeout raises Timeout
    here and becomes `stranded` one layer up.
    """

    def __init__(self, config) -> None:
        self.config = config

    def _run(self, cmd: list[str], timeout: int,
             stdin: str | None, what: str) -> subprocess.CompletedProcess:
        try:
            return subprocess.run(cmd, input=stdin, capture_output=True,
                                  text=True, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise Timeout(f"{what} did not finish within {timeout}s") from exc

    def node(self, ip: str, argv: list[str], timeout: int,
             stdin: str | None = None) -> subprocess.CompletedProcess:
        """One command on a booked instance.

        The host key is not checked and not kept: the instance did not exist a
        minute ago, so there is nothing to have pinned, and a remembered key
        would collide with the next instance on a recycled address. What
        travels is a startup script, which is public by the same rule that
        makes the node image public.
        """
        c = self.config
        cmd = [
            "ssh", "-n" if stdin is None else "-T",
            "-i", c.node_key, "-l", c.node_user,
            "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
            "-o", f"ConnectTimeout={c.ssh_connect_timeout}",
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null",
            "-o", "LogLevel=ERROR", ip, *argv,
        ]
        return self._run(cmd, timeout, stdin, f"`{' '.join(argv)}` on {ip}")

    def license(self, stdin: str) -> subprocess.CompletedProcess:
        """One exchange with the license VM. The key is bound to a forced
        command there, so the payload on stdin is all that travels - whatever
        argv says."""
        c = self.config
        cmd = [
            "ssh", "-T", "-i", c.license_mgmt_key, "-l", c.license_mgmt_user,
            "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
            "-o", f"ConnectTimeout={c.ssh_connect_timeout}",
            "-o", "StrictHostKeyChecking=accept-new",
            "-o", f"UserKnownHostsFile={c.state_file}.license_hostkey",
            "-o", "LogLevel=ERROR", c.license_mgmt_host, "true",
        ]
        return self._run(cmd, c.install_timeout, stdin,
                         "the license server peer update")


@functools.cache
def load(name: str) -> str:
    with open(os.path.join(SH_DIR, name)) as fh:
        return fh.read()


def _with(name: str, **values: str) -> str:
    prologue = "".join(f"{key.upper()}={shlex.quote(str(value))}\n"
                       for key, value in values.items())
    return prologue + load(name)


def wg_keypair() -> str:
    """Ensure the node's WireGuard keypair; prints its public key."""
    return load("wg-keypair.sh")


def wg_up(license_ip: str, node_ip: str) -> str:
    """Bring up the licensing tunnel the caller has just written a conf for."""
    return _with("wg-up.sh", license_ip=license_ip, node_ip=node_ip)


# Where the node keeps a booking's own data, and the runner that realises it.
NODE_STATE_DIR = "/var/lib/fundament-booking"
NODE_RUNNER = "/usr/local/sbin/fundament-booking-startup"

# The node-side runtime the SERVICE owns: pushed on every prepare and every
# `job update`, so a fix to one of these reaches a running node without an image
# rebuild. The booking role ships them here from the tree fundament.cloud's
# cloud_node_image bakes, so there is one copy and the baked file is only what a
# node boots on before its first push. The first-boot bootstrap is absent: it
# runs before any push can have happened, so it stays image-only.
NODE_ASSET_DIR = "/usr/share/fundament-booking/node"

# (source under NODE_ASSET_DIR, destination on the node, mode, unit name or "")
NODE_RUNTIME = (
    ("lib/fundament-booking-startup", NODE_RUNNER, "0755", ""),
    ("lib/fundament-nvidia-xorg", "/opt/fundament-node/central/lib/fundament-nvidia-xorg",
     "0755", ""),
    ("units/fundament-booking-startup.service",
     "/etc/systemd/system/fundament-booking-startup.service", "0644",
     "fundament-booking-startup.service"),
    ("units/fundament-nvidia-xorg.service",
     "/etc/systemd/system/fundament-nvidia-xorg.service", "0644",
     "fundament-nvidia-xorg.service"),
)


def _write_file(path: str, body: str, mode: str) -> str:
    """Shell that lands `body` at `path`. base64 so that nothing in a user's
    script - a quote, a heredoc marker, a NUL-free binary blob - can break out of
    the installer we are piping into a shell."""
    blob = base64.b64encode(body.encode()).decode()
    return (f"base64 -d >{path}.new <<'FUNDAMENTB64'\n{blob}\nFUNDAMENTB64\n"
            f"chmod {mode} {path}.new\nmv {path}.new {path}")


# A share carries no server field: Verda's mount_command is the only place the
# NFS host appears. Parse it into a source and options rather than running a
# string from the API as root.
_NFS_SOURCE = re.compile(
    r"^(?:[A-Za-z0-9]|[A-Za-z0-9][A-Za-z0-9.-]{0,251}[A-Za-z0-9]):/(?!/)\S*$")
_NFS_OPTIONS = re.compile(r"^[A-Za-z0-9_,=.:+-]+$")


def share_mount(mount_command: str) -> tuple[str, str]:
    """The `<server>:/<export>` source and the `-o` options of a Verda share
    mount line. `("", "")` when neither the token nor the options parse, which
    the caller turns into a skipped share."""
    tokens = mount_command.split()
    source = next((t for t in tokens if _NFS_SOURCE.match(t)), "")
    options = ""
    for i, token in enumerate(tokens):
        if token == "-o" and i + 1 < len(tokens):
            options = tokens[i + 1]
        elif token.startswith("-o") and len(token) > 2:
            options = token[2:]
    return source, (options if _NFS_OPTIONS.match(options) else "")


def _share_plan(mount_plan: list) -> str:
    lines = []
    for m in mount_plan:
        if m.kind != "share":
            continue
        source, options = share_mount(m.mount_command)
        if not source:
            log.warning("share=%s mount_point=%s reason=no-nfs-source-in-"
                        "mount-command", m.target_id, m.mount_point)
            continue
        lines.append(f"{source}\t{m.mount_point}\t{options}\n")
    return "".join(lines)


def _push_runtime_file(path: str, body: str, mode: str, unit: str) -> str:
    """Shell that lands `body` at `path` only when the sha differs. Content
    addressed so a re-push of an unchanged file writes nothing and reloads
    nothing; a changed unit adds its name to $units."""
    digest = hashlib.sha256(body.encode()).hexdigest()
    blob = base64.b64encode(body.encode()).decode()
    return "\n".join([
        f'if [ "$(sha256sum {path} 2>/dev/null | cut -d" " -f1)" != '
        f'"{digest}" ]; then',
        f"base64 -d >{path}.new <<'FUNDAMENTB64'\n{blob}\nFUNDAMENTB64",
        f"chmod {mode} {path}.new",
        f"mv {path}.new {path}",
        f'echo "installed {path}"',
        *([f'units="$units {unit}"'] if unit else []),
        "fi",
    ])


def node_runtime() -> str:
    """The node-side runtime push: the scripts and units the service owns.

    Read from NODE_ASSET_DIR at push time, so a deploy of the role is what
    changes them. An unreadable asset dir is logged and skipped rather than
    failing the prepare - the node then keeps running the copy its image baked.
    """
    parts = ['units=""']
    for rel, dest, mode, unit in NODE_RUNTIME:
        try:
            with open(os.path.join(NODE_ASSET_DIR, rel)) as fh:
                body = fh.read()
        except OSError as exc:
            log.error("node-runtime file=%s reason=%s", rel, exc)
            return ""
        parts.append(f"install -d -m0755 {os.path.dirname(dest)}")
        parts.append(_push_runtime_file(dest, body, mode, unit))
    # enable, never restart: fundament-nvidia-xorg rewrites xorg.conf, which is not
    # this booking's business under a live gdm. Both units act at the next boot,
    # and the runner is run explicitly right after this.
    parts += ['if [ -n "$units" ]; then',
              "systemctl daemon-reload",
              "systemctl enable $units",
              'echo "systemd reloaded, re-enabled:$units"',
              "fi"]
    return "\n".join(parts)


def installer(owner: str, job_id: str, script: str, mount_plan: list) -> str:
    """What the service pushes to a node, as one script for `sudo bash -s`.

    Two halves. The node-side RUNTIME (`node_runtime`), written only where its
    sha differs, so the node runs the service's current runner and units rather
    than whatever its image baked. And the per-booking DATA the runner reads:
    the startup script, the OWNER/JOB env, the volume mount plan (one
    `<volume-id>\\t<mount_point>` per line) and the share mount plan (one
    `<server:/export>\\t<mount_point>\\t<options>` per line) - two files,
    because the volume format predates shares and the runner reads each with
    its own loop.
    """
    body = script if script.endswith("\n") else script + "\n"
    plan = "".join(f"{m.target_id}\t{m.mount_point}\n"
                   for m in mount_plan if m.kind == "volume")
    return "\n".join([
        "set -euo pipefail",
        "umask 022",
        node_runtime(),
        f"install -d -m0755 {NODE_STATE_DIR}",
        _write_file(f"{NODE_STATE_DIR}/startup.sh", body, "0644"),
        _write_file(f"{NODE_STATE_DIR}/job.env",
                    f"OWNER={owner}\nJOB={job_id}\n", "0644"),
        _write_file(f"{NODE_STATE_DIR}/volumes", plan, "0644"),
        _write_file(f"{NODE_STATE_DIR}/shares", _share_plan(mount_plan), "0644"),
        "",
    ])


def identity_apply_sh(files: dict[str, str]) -> str:
    """Node-side install of the extrausers view the service pushes:
    passwd/group/shadow written atomically, the keys dir swapped in one
    rename. base64 so no key or gecos character can break out of the shell."""
    parts = ["set -euo pipefail", "umask 022",
             "d=/var/lib/extrausers", 'install -d -m0755 "$d" "$d/keys.new"']
    for path, body in files.items():
        blob = base64.b64encode(body.encode()).decode()
        mode = "0640" if path == "shadow" else "0644"
        dest = f'"$d/{path}"' if not path.startswith("keys/") \
            else f'"$d/keys.new/{path[5:]}"'
        parts.append(f"base64 -d >{dest}.tmp <<'B64'\n{blob}\nB64")
        parts.append(f"chmod {mode} {dest}.tmp && mv {dest}.tmp {dest}")
    parts += [
        'rm -rf "$d/keys.old"',
        'mv "$d/keys" "$d/keys.old" 2>/dev/null || true',
        'mv "$d/keys.new" "$d/keys"',
        'rm -rf "$d/keys.old"',
        'echo "identity applied: $(wc -l <"$d/passwd") users"',
    ]
    return "\n".join(parts) + "\n"
