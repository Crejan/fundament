from __future__ import annotations

DOCUMENTATION = r"""
module: seat_probe
author: fundament
short_description: Say whether the DCV seat of this host is in use
description:
  - Returns C(seat), the reason the seat is busy, or an empty string when it is idle.
    Never changes the host.
  - C(variant=workstation) counts a reservation record with a user, then a live DCV
    session whose owner is a real user (uid at or above C(uid_min)). A reservation counts
    here because a reboot breaks it even with no session attached.
  - C(variant=cloud-node) counts only the live session, and only once
    C(personalized_marker) exists. Reservations never expire, so an abandoned one would
    read busy forever; a builder has no marker, and its sessions belong to the build.
  - Absent or unreadable seat machinery reads as idle (no dcv program, no reservation, a
    malformed record, an unknown owner), since the probe runs on every host of a play and must
    never fail closed.
options:
  variant:
    description: Which signals count.
    type: str
    choices: [workstation, cloud-node]
    default: workstation
  reservation_file:
    description: The reservation record the seat helpers write.
    type: path
    default: /run/fundament/reservation.json
  personalized_marker:
    description: The file a booked node's first boot writes.
    type: path
    default: /etc/cloud-node/personalized
  uid_min:
    description: The lowest uid of a real user.
    type: int
    default: 1000
"""

EXAMPLES = r"""
- name: Ask whether the seat is busy
  fundament.workstation.seat_probe:
    variant: workstation
  register: seat
"""

RETURN = r"""
seat:
  description: Why the seat is busy, empty when it is idle.
  type: str
  returned: always
"""

# Ansible's module layout: the documentation strings come first.
import json  # noqa: E402
import os  # noqa: E402
import pwd  # noqa: E402
import re  # noqa: E402

from ansible.module_utils.basic import AnsibleModule  # noqa: E402

OWNER = re.compile(r"owner:\s*(\S+)")


def reserved(path):
    """The reservation's reason, empty when there is none or it cannot be read."""
    try:
        with open(path, encoding="utf-8") as handle:
            record = json.load(handle)
    except (OSError, ValueError):
        return ""
    if not isinstance(record, dict):
        return ""
    user = record.get("user") if isinstance(record.get("user"), str) else ""
    name = record.get("name") if isinstance(record.get("name"), str) else ""
    if user and name:
        return f"reserved by {name} ({user})"
    return f"reserved by {user}" if user else ""


def session_owner(listing, uid_min):
    """The first session's owner when a real user, else empty."""
    match = OWNER.search(listing)
    if not match:
        return ""
    try:
        uid = pwd.getpwnam(match.group(1)).pw_uid
    except KeyError:
        return ""
    return match.group(1) if uid >= uid_min else ""


def probe(module):
    p = module.params
    if p["variant"] == "cloud-node" and not os.path.exists(p["personalized_marker"]):
        return ""
    if p["variant"] == "workstation":
        busy = reserved(p["reservation_file"])
        if busy:
            return busy
    dcv = module.get_bin_path("dcv")
    if not dcv:
        return ""
    _, out, _ = module.run_command([dcv, "list-sessions"])
    owner = session_owner(out, p["uid_min"])
    return f"live DCV session owned by {owner}" if owner else ""


def main():
    module = AnsibleModule(argument_spec={
        "variant": {"type": "str", "choices": ["workstation", "cloud-node"],
                    "default": "workstation"},
        "reservation_file": {"type": "path", "default": "/run/fundament/reservation.json"},
        "personalized_marker": {"type": "path", "default": "/etc/cloud-node/personalized"},
        "uid_min": {"type": "int", "default": 1000},
    }, supports_check_mode=True)
    module.exit_json(changed=False, seat=probe(module))


if __name__ == "__main__":
    main()
