from __future__ import annotations

DOCUMENTATION = r"""
module: sshd_service
author: fundament
short_description: Test sshd's configuration, keep sshd on its service and reload it
description:
  - The one way a product role makes sshd load a changed configuration, as a handler or a task;
    the profile row of C(fundament.linux.sshd) runs it with C(reload=false) to fix the form alone.
  - C(/usr/sbin/sshd -t) runs before anything is stopped, moved or reloaded; a configuration it
    refuses fails the task and leaves sshd as it runs.
  - On Debian an enabled or active C(ssh.socket) moves to C(ssh.service), the form Debian's package
    installs. There systemd hands the socket to the service, and a reload's re-exec loses it
    (openssh 10.0, Debian bug 1128329). The socket is disabled and stopped, the service enabled and
    restarted, and it binds the port itself; open sessions stay (C(KillMode=process)). The move is
    changed and named in a warning; a failed step puts the socket back and fails.
  - Where nothing moved, C(reload=true) runs C(systemctl reload-or-restart) on C(ssh.service)
    (Debian family) or C(sshd.service) (others), which starts a stopped service. Ubuntu keeps its
    package's socket activation; the RHEL family's C(sshd.socket) is off in its presets and is not
    read.
  - Nothing to move and C(reload=false) is a no-op, the test included.
  - Check mode reads the socket's state and reports what the real run does; it tests nothing and
    changes nothing.
options:
  reload:
    description: Reload sshd where it did not move.
    type: bool
    default: true
"""

EXAMPLES = r"""
- name: "example: check and reload sshd"
  fundament.linux.sshd_service:
    reload: true
"""

RETURN = r"""
moved:
  description: Whether sshd moved (or, in check mode, would move) from the socket to its service.
  type: bool
  returned: always
service:
  description: sshd's service unit on this host.
  type: str
  returned: always
"""

# Ansible's module layout: the documentation strings come first.
from ansible.module_utils import distro  # noqa: E402
from ansible.module_utils.basic import AnsibleModule  # noqa: E402

SSHD = "/usr/sbin/sshd"
# os-release ID -> the socket unit sshd moves off. Debian's package enables only ssh.service; an
# image whose first boot applied systemd's default preset (enable *) has ssh.socket on as well.
MOVES = {"debian": "ssh.socket"}


class Refused(Exception):
    pass


def units(os_id: str, like: tuple[str, ...]) -> tuple[str, str | None]:
    """(sshd's service, the socket it moves off or None) for an os-release ID and ID_LIKE."""
    service = "ssh.service" if "debian" in (os_id, *like) else "sshd.service"
    return service, MOVES.get(os_id)


def _run(run, argv: list[str]) -> str:
    rc, out, err = run(argv)
    if rc != 0:
        raise Refused(f"{' '.join(argv)} exited {rc}: {(err or out).strip()}")
    return out


def _state(run, unit: str) -> dict[str, str]:
    out = _run(run, ["systemctl", "show", "--property=ActiveState", "--property=UnitFileState",
                     unit])
    return dict(line.split("=", 1) for line in out.splitlines() if "=" in line)


def _held(state: dict[str, str]) -> bool:
    return state.get("UnitFileState", "").startswith("enabled") \
        or state.get("ActiveState") == "active"


def _move(run, socket: str, service: str) -> None:
    """Socket off, service on; a failed step puts the socket back so the port keeps a listener."""
    try:
        for argv in (["systemctl", "disable", "--now", socket], ["systemctl", "enable", service],
                     ["systemctl", "restart", service]):
            _run(run, argv)
    except Refused as exc:
        rc, out, err = run(["systemctl", "enable", "--now", socket])
        back = "put back" if rc == 0 else f"not put back ({(err or out).strip()})"
        raise Refused(f"sshd did not move from {socket} to {service}: {exc}; {socket} {back}") \
            from exc
    if _state(run, socket).get("ActiveState") == "active":
        raise Refused(f"{socket} is active again after the move, so sshd still runs on it: a "
                      f"unit or drop-in requires it (systemctl list-dependencies --reverse "
                      f"{socket})")


def converge(run, os_id: str, like: tuple[str, ...], reload: bool, check: bool) -> dict:
    """The module's result for one host; `run(argv)` -> (rc, out, err). Raises Refused."""
    service, socket = units(os_id, like)
    moving = socket is not None and _held(_state(run, socket))
    result = {"changed": moving or reload, "moved": moving, "service": service, "warnings": []}
    if not result["changed"]:
        return result
    if check:
        if moving:
            result["warnings"].append(f"check mode: the real run moves sshd from {socket} to "
                                      f"{service}")
        return result
    rc, out, err = run([SSHD, "-t"])
    if rc != 0:
        raise Refused(f"{SSHD} -t refuses the configuration, so sshd was neither moved nor "
                      f"reloaded and runs as it did: {(err or out).strip()}")
    if moving:
        _move(run, socket, service)
        result["warnings"].append(f"sshd moved from socket activation ({socket}) to {service}: "
                                  f"{socket} disabled and stopped, {service} enabled and "
                                  "restarted; a reload no longer loses its socket")
    else:
        _run(run, ["systemctl", "reload-or-restart", service])
    return result


def main():
    module = AnsibleModule(argument_spec={"reload": {"type": "bool", "default": True}},
                           supports_check_mode=True)
    try:
        result = converge(module.run_command, distro.id(),
                          tuple(distro.like().split()), module.params["reload"],
                          module.check_mode)
    except Refused as exc:
        module.fail_json(msg=str(exc))
    for warning in result.pop("warnings"):
        module.warn(warning)
    module.exit_json(**result)


if __name__ == "__main__":
    main()
