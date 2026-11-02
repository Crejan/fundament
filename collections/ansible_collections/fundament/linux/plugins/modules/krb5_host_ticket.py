from __future__ import annotations

DOCUMENTATION = r"""
module: krb5_host_ticket
author: fundament
short_description: Prove the host's keytab yields a ticket for its host principal
description:
  - Runs C(kinit -k) for C(host/<fqdn>@<realm>) from C(/etc/krb5.keytab) into a memory cache
    that dies with kinit; nothing is written, so check mode runs it too.
  - Run on every converge of an enrolled host, so a key the KDC stopped accepting is found
    on the next run, not only by the join that wrote it.
  - A KDC that does not answer, and a clock skew past the KDC's limit, fail with their own
    messages, which leave the enrolment in place and name no re-arm; a refused key names
    the re-arm on the directory.
options:
  realm:
    description: The Kerberos realm.
    type: str
    required: true
  fqdn:
    description: The host's FQDN, its host principal's name.
    type: str
    required: true
  host:
    description: The host's model name, for the slot the message names.
    type: str
    required: true
"""

EXAMPLES = r"""
- name: Prove the keytab
  fundament.linux.krb5_host_ticket:
    realm: EXAMPLE.ORG
    fqdn: desk1.office.example.org
    host: desk1
"""

RETURN = r"""
unreachable:
  description: Whether the failure was that no KDC answered.
  type: bool
  returned: always
"""

# Ansible's module layout: the documentation strings come first.
import re  # noqa: E402

from ansible.module_utils.basic import AnsibleModule  # noqa: E402
from ansible_collections.fundament.linux.plugins.module_utils.krb5_host import (  # noqa: E402
    KEYTAB,
    skew_msg,
    skewed,
    unreachable,
    unreachable_msg,
    verify_argv,
)

REALM = re.compile(r"[A-Z0-9]([A-Z0-9-]*[A-Z0-9])?(\.[A-Z0-9]([A-Z0-9-]*[A-Z0-9])?)+")
DOTTED = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*")
HOST = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?")
TAIL = 20


def prove(p, run):
    """{changed: False, unreachable} on a ticket; {failed, msg, unreachable} otherwise."""
    if not REALM.fullmatch(p["realm"]) or not DOTTED.fullmatch(p["fqdn"]) \
            or not HOST.fullmatch(p["host"]):
        return {"failed": True, "unreachable": False,
                "msg": "krb5_host_ticket: realm, fqdn or host is no name of the model's"}
    rc, _out, err = run(verify_argv(p["fqdn"], p["realm"]))
    if rc == 0:
        return {"changed": False, "unreachable": False}
    tail = "\n".join(err.strip().splitlines()[-TAIL:])
    if unreachable(err):
        return {"failed": True, "unreachable": True,
                "msg": f"krb5_host_ticket: {unreachable_msg(p['fqdn'], p['realm'], rc)}\n{tail}"}
    if skewed(err):
        return {"failed": True, "unreachable": False,
                "msg": f"krb5_host_ticket: {skew_msg(p['fqdn'], p['realm'], rc)}\n{tail}"}
    return {"failed": True, "unreachable": False,
            "msg": f"krb5_host_ticket: the KDC gives no ticket for host/{p['fqdn']}@{p['realm']} "
                   f"from {KEYTAB} (kinit -k exited {rc}): the entry was re-keyed or disabled "
                   "on the directory, or the keytab is stale. The role never unenrols a host "
                   f"its principal is in the keytab of: disable the entry (`ipa host-disable "
                   f"{p['fqdn']}`) and re-arm it with the value of `fundament secret get "
                   f"host/{p['host']}/join-password --to-file FILE`, run `ipa-client-install "
                   "--uninstall --unattended` on the host, and converge again: the role "
                   f"joins\n{tail}"}


def main():
    module = AnsibleModule(argument_spec={
        "realm": {"type": "str", "required": True},
        "fqdn": {"type": "str", "required": True},
        "host": {"type": "str", "required": True},
    }, supports_check_mode=True)

    def run(argv):
        return module.run_command(argv, check_rc=False, environ_update={"LC_ALL": "C"})

    result = prove(module.params, run)
    if result.pop("failed", False):
        module.fail_json(**result)
    module.exit_json(**result)


if __name__ == "__main__":
    main()
