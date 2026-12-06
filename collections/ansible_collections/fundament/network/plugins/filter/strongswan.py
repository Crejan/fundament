"""What the controller reads of strongSwan's world: `swanctl --list-sas` for the sessions of a
person, and the online signer's revocation list before it reaches a daemon."""

from __future__ import annotations

import re
from datetime import UTC, datetime

from ansible.errors import AnsibleFilterError
from cryptography import x509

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


def vpn_crl_refusal(content, signer_pem):
    """Why strongSwan would ignore this revocation list, or "" where it takes it. The daemon
    matches a list to its authority by the authority key identifier and verifies the signature
    with that authority's key; a list it cannot match, or that lapsed, names nothing, and under
    `revocation = relaxed` a revoked certificate then gets in without a word. `signer_pem` is the
    online signer's certificate, the issuer of the list."""
    try:
        crl = x509.load_pem_x509_crl(str(content).encode())
    except ValueError:
        return "answered no PEM CRL"
    try:
        signer = x509.load_pem_x509_certificate(str(signer_pem).encode())
        wanted = signer.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value.digest
    except (ValueError, x509.ExtensionNotFound):
        return ("cannot be checked: the online signer's certificate is not held, or has no "
                "subject key identifier")
    try:
        found = crl.extensions.get_extension_for_class(x509.AuthorityKeyIdentifier)
        named = found.value.key_identifier
    except x509.ExtensionNotFound:
        named = None
    if named is None:
        return ("carries no authority key identifier: strongSwan matches a list to its authority "
                "by it, so the daemon would ignore the list and a revoked certificate would be "
                "admitted")
    if named != wanted:
        return ("names another authority key identifier than the online signer's: strongSwan would "
                "match it to no authority and ignore it")
    if not crl.is_signature_valid(signer.public_key()):
        return "is not signed by the online signer's key: strongSwan would ignore it"
    if crl.next_update_utc and crl.next_update_utc <= datetime.now(UTC):
        return (f"lapsed on {crl.next_update_utc:%Y-%m-%d %H:%M} UTC: a list past its next "
                "update names nothing")
    return ""


class FilterModule:
    def filters(self):
        return {"swanctl_sessions": swanctl_sessions, "vpn_crl_refusal": vpn_crl_refusal}
