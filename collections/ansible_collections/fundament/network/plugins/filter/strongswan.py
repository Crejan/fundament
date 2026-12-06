"""strongSwan's `swanctl --list-sas`, read for the sessions of a person."""

from __future__ import annotations

import re

from ansible.errors import AnsibleFilterError

# `<connection>: #<unique id>, ESTABLISHED, IKEv2, ...` opens a session; its `remote '<id>' @ ...`
# line names the peer's identity.
_HEAD = re.compile(r"^(?P<connection>\S+): #(?P<id>\d+),")
_REMOTE = re.compile(r"^\s+remote '(?P<peer>[^']*)'")


def swanctl_sessions(status, identities):
    """The IKE SAs whose peer is one of `identities`, of what `swanctl --list-sas` prints:
    [{id, peer, connection}], the shape `opnsense_ipsec_sessions` gives. An answer that holds
    text and no session, or a session without its peer, fails: no session found has to mean none
    is there."""
    wanted = {name.lower() for name in identities}
    found = []
    for line in status.splitlines():
        if head := _HEAD.match(line):
            found.append({"id": head["id"], "peer": None, "connection": head["connection"]})
        elif (remote := _REMOTE.match(line)) and found and found[-1]["peer"] is None:
            found[-1]["peer"] = remote["peer"]
    if status.strip() and not found:
        raise AnsibleFilterError("swanctl --list-sas answered text and no session")
    if any(sa["peer"] is None for sa in found):
        raise AnsibleFilterError("a session of swanctl --list-sas names no remote identity")
    return [sa for sa in found if sa["peer"].lower() in wanted]


class FilterModule:
    def filters(self):
        return {"swanctl_sessions": swanctl_sessions}
