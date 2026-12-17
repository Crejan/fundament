"""The read-only pull: rsync over ssh into a far side whose key runs `rrsync -ro <dir>`.

The far side serves one directory and runs no code of ours (fundament.observability.
pull_source); this side builds the rsync it dials with. Two callers: the log mirror
(fundament-log-pull) and the vulnerability scan's inventory pull (fundament-vuln-scan).

A job is a mapping: `user`, `host`, `port`, `remote` (the path below the served directory),
`dest`, `key`, `known_hosts`, `connect_timeout`, `io_timeout`, and optionally
`host_key_alias` (the name the host's line carries in `known_hosts`, instead of its address),
`jump` (the {host, port, user} the connection goes through, and its `name` as the alias),
`include` (an allow-list), `exclude` (refused first), `inplace`, `owner` and `group` (`--chown`),
`dir_mode` and `file_mode`.
"""

from __future__ import annotations

import shlex
from collections.abc import Mapping
from typing import Any

SSH = "/usr/bin/ssh"


def _ssh(job: Mapping[str, Any], ssh: str, port: Any, alias: str | None) -> list[str]:
    return [
        ssh,
        "-F", "none",
        "-i", job["key"],
        "-p", str(port),
        "-o", "IdentitiesOnly=yes",
        "-o", "BatchMode=yes",
        "-o", "StrictHostKeyChecking=yes",
        *(["-o", f"HostKeyAlias={alias}"] if alias else []),
        "-o", f"UserKnownHostsFile={job['known_hosts']}",
        "-o", "GlobalKnownHostsFile=/dev/null",
        "-o", f"ConnectTimeout={int(job.get('connect_timeout', 15))}",
        "-o", "ServerAliveInterval=15",
        "-o", "ServerAliveCountMax=4",
    ]


def ssh_command(job: Mapping[str, Any], ssh: str = SSH) -> str:
    """rsync's `-e`. BatchMode so a prompt is an error, the job's own known_hosts so a changed
    host key stops the pull, IdentitiesOnly so no agent or default key is tried instead. `-F none`
    and no global known hosts leave the committed half the only key trusted: a realm member's
    /etc/ssh/ssh_config.d, a global known_hosts line or a KnownHostsCommand add none. A
    `jump` ({host, port, user}) is a ProxyCommand with the same key and options, `ssh -W` to
    the far side: ProxyJump hands its hop neither -i nor -o. rsync keeps a double-quoted word
    whole, and the shell ssh runs the command with reads the quoted words."""
    argv = _ssh(job, ssh, job.get("port", 22), job.get("host_key_alias"))
    if job.get("jump"):
        hop = job["jump"]
        inner = [*_ssh(job, ssh, hop.get("port", 22), hop.get("name")), "-W", "%h:%p",
                 f"{hop['user']}@{hop['host']}"]
        argv += ["-o", '"ProxyCommand=' + " ".join(shlex.quote(w) for w in inner) + '"']
    return " ".join(argv)


def rsync_args(job: Mapping[str, Any], ssh: str = SSH) -> list[str]:
    """The pull. No -a: the far side's uid and modes mean nothing here, so this side's are
    forced. --safe-links refuses a symlink out of the served directory. `include` is an
    ALLOW-LIST - rsync takes the first rule that matches, so `exclude` comes first and the
    includes precede the catch-all exclude. Without `inplace` rsync writes beside and renames,
    so a reader never sees half a file; the log mirror needs `inplace` (a reader tails the
    inode), and never --append beside it: its source truncates a live file on rotation."""
    rules = [f"--exclude={pattern}" for pattern in job.get("exclude") or []]
    rules += [f"--include={pattern}" for pattern in job.get("include") or []]
    if job.get("include"):
        rules.append("--exclude=*")
    owner = [f"--chown={job['owner']}:{job['group']}"] if job.get("owner") else []
    return [
        "--recursive",
        "--times",
        "--links",
        "--safe-links",
        *(["--inplace"] if job.get("inplace") else []),
        "--perms",
        f"--chmod=D{job.get('dir_mode', '0755')},F{job.get('file_mode', '0644')}",
        *owner,
        f"--timeout={int(job.get('io_timeout', 300))}",
        "--itemize-changes",
        *rules,
        "-e", ssh_command(job, ssh),
        f"{job['user']}@{job['host']}:{job.get('remote', '/')}",
        job["dest"].rstrip("/") + "/",
    ]
