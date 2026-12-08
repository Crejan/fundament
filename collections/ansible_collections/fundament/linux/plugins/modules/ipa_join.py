from __future__ import annotations

DOCUMENTATION = r"""
module: ipa_join
author: fundament
short_description: Join the host to the realm once, with its one-time join password
description:
  - Runs C(ipa-client-install) in one-time-password mode against an entry the directory
    created and armed with this host's join password (decision 55). The argv is built here
    from checked parameters, one C(--server) per server; no C(--hostname), C(--principal),
    C(--force-join) or C(--mkhomedir) can be asked for.
  - The installer takes the one-time password only on its command line (it hands it on to
    C(ipa-join -w)); it is visible in the process list for the seconds of the install and is
    never written to disk but masked in the installer's log (decision 56, C-Q1).
  - Refuses to run while C(/etc/ipa/default.conf) exists; the role unenrols first.
  - Runs once and never retries. Success is a ticket for the host principal from the new
    keytab (C(kinit -k) into a memory cache), never the installer's exit code alone.
  - >-
    A failure names the boundary: the directory's entry is missing, unarmed, already holds a
    keytab, or its password was consumed by an earlier or a concurrent join; the entry is
    re-armed on the directory, never from here.
  - Check mode reports a change and runs nothing.
options:
  realm:
    description: The Kerberos realm.
    type: str
    required: true
  domain:
    description: The realm's DNS domain.
    type: str
    required: true
  servers:
    description: The directory's servers by FQDN, at least one.
    type: list
    elements: str
    required: true
  fqdn:
    description: The host's FQDN, the name the entry carries.
    type: str
    required: true
  host:
    description: The host's model name, for the slot the message names.
    type: str
    required: true
  password:
    description: The host's one-time join password.
    type: str
    required: true
    no_log: true
  ca_cert_file:
    description: The realm CA's certificates, the only CA the join trusts.
    type: path
    required: true
"""

EXAMPLES = r"""
- name: Join the realm
  fundament.linux.ipa_join:
    realm: EXAMPLE.ORG
    domain: example.org
    servers: [dir1.example.org]
    fqdn: desk1.office.example.org
    host: desk1
    password: "{{ identity_client_join_password }}"
    ca_cert_file: /etc/fundament/realm-ca.pem
  no_log: true
"""

RETURN = r"""
argv:
  description: The installer's argv with the password masked.
  type: list
  returned: always
"""

# Ansible's module layout: the documentation strings come first.
import os  # noqa: E402
import re  # noqa: E402

from ansible.module_utils.basic import AnsibleModule  # noqa: E402
from ansible_collections.fundament.linux.plugins.module_utils.krb5_host import (  # noqa: E402
    KEYTAB,
    skew_msg,
    skewed,
    unreachable,
    unreachable_msg,
)
from ansible_collections.fundament.linux.plugins.module_utils.krb5_host import (  # noqa: E402
    verify_argv as host_verify_argv,
)

INSTALLER = "/usr/sbin/ipa-client-install"
CONFIG = "/etc/ipa/default.conf"
LOG = "/var/log/ipaclient-install.log"
# The model's patterns (identity_client's vars repeat them for the role guard).
REALM = re.compile(r"[A-Z0-9]([A-Z0-9-]*[A-Z0-9])?(\.[A-Z0-9]([A-Z0-9-]*[A-Z0-9])?)+")
DOTTED = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*")
HOST = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?")
PATH = re.compile(r"(/(?![.]{1,2}(/|\Z))[A-Za-z0-9._+-]+)+")
MASK = "********"
TAIL = 20


def check(p):
    """The problems of the parameters, one line each."""
    out = []
    if not REALM.fullmatch(p["realm"]):
        out.append(f"realm {p['realm']!r} is no realm name")
    for key in ("domain", "fqdn"):
        if not DOTTED.fullmatch(p[key]):
            out.append(f"{key} {p[key]!r} is no lowercase DNS name")
    if not HOST.fullmatch(p["host"]):
        out.append(f"host {p['host']!r} is no host name")
    if not p["servers"]:
        out.append("servers: at least one")
    out += [f"server {s!r} is no lowercase DNS name" for s in p["servers"]
            if not DOTTED.fullmatch(s)]
    if not PATH.fullmatch(p["ca_cert_file"]):
        out.append(f"ca_cert_file {p['ca_cert_file']!r} is no canonical absolute path")
    if not p["password"] or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in p["password"]):
        out.append("password: empty or holds a control character")
    return out


def join_argv(p):
    argv = [INSTALLER, "--unattended", "--no-ntp", "--realm", p["realm"], "--domain",
            p["domain"]]
    for server in p["servers"]:
        argv += ["--server", server]
    return argv + ["--ca-cert-file", p["ca_cert_file"], "--password", p["password"]]


def verify_argv(p):
    """A ticket for the host principal from the new keytab: the proof the join produced a
    working key."""
    return host_verify_argv(p["fqdn"], p["realm"])


def masked(argv, password):
    return [MASK if word == password else word for word in argv]


def rearm(p):
    """What the operator does when the join fails: the entry is re-armed on the directory,
    never from the host."""
    fqdn, host = p["fqdn"], p["host"]
    return (f"the directory has no entry for {fqdn} armed with this host's join password, the "
            "password was consumed by an earlier or a concurrent join, or the entry already "
            "holds a keytab; the role does not retry. Re-arm the entry on the directory: its "
            "hub step (server theme) creates and arms it; until then by hand, `ipa host-add "
            f"{fqdn} --password` (a new entry, then its hostgroups) or `ipa host-mod {fqdn} "
            "--password` (an entry without a keytab) with the value of `fundament secret get "
            f"host/{host}/join-password --to-file FILE`; after a lost keytab `ipa host-disable "
            f"{fqdn}` first, then re-arm")


def _tail(text):
    return "\n".join(text.strip().splitlines()[-TAIL:])


def join(p, run, exists=os.path.exists, check_mode=False):
    """The join as one function over an injected runner `run(argv) -> (rc, out, err)`:
    {changed, argv} on success, {failed, msg, argv} otherwise."""
    problems = check(p)
    shown = masked(join_argv(p), p["password"]) if not problems else []
    if problems:
        return {"failed": True, "msg": "ipa_join: " + "; ".join(problems), "argv": shown}
    if check_mode:  # the unenrol before it did not run either
        return {"changed": True, "argv": shown}
    if exists(CONFIG):
        return {"failed": True, "argv": shown,
                "msg": f"ipa_join: {CONFIG} exists; the host is enrolled or half-enrolled, "
                       "and the role unenrols before a join"}
    rc, _out, err = run(join_argv(p))
    if rc != 0:
        return {"failed": True, "argv": shown,
                "msg": f"ipa_join: ipa-client-install exited {rc} (see {LOG}): {rearm(p)}\n"
                       f"{_tail(err)}"}
    rc, _out, err = run(verify_argv(p))
    if rc != 0 and skewed(err):
        return {"failed": True, "argv": shown,
                "msg": f"ipa_join: the installer reported success, but "
                       f"{skew_msg(p['fqdn'], p['realm'], rc)}\n{_tail(err)}"}
    if rc != 0 and unreachable(err):
        return {"failed": True, "argv": shown,
                "msg": f"ipa_join: the installer reported success, but "
                       f"{unreachable_msg(p['fqdn'], p['realm'], rc)}\n{_tail(err)}"}
    if rc != 0:
        return {"failed": True, "argv": shown,
                "msg": f"ipa_join: the installer reported success, but no ticket for "
                       f"host/{p['fqdn']}@{p['realm']} comes from {KEYTAB} (kinit -k exited "
                       f"{rc}): {rearm(p)}\n{_tail(err)}"}
    return {"changed": True, "argv": shown}


def main():
    module = AnsibleModule(argument_spec={
        "realm": {"type": "str", "required": True},
        "domain": {"type": "str", "required": True},
        "servers": {"type": "list", "elements": "str", "required": True},
        "fqdn": {"type": "str", "required": True},
        "host": {"type": "str", "required": True},
        "password": {"type": "str", "required": True, "no_log": True},
        "ca_cert_file": {"type": "path", "required": True},
    }, supports_check_mode=True)

    def run(argv):
        return module.run_command(argv, check_rc=False, environ_update={"LC_ALL": "C"})

    result = join(module.params, run, check_mode=module.check_mode)
    if result.pop("failed", False):
        module.fail_json(**result)
    module.exit_json(**result)


if __name__ == "__main__":
    main()
