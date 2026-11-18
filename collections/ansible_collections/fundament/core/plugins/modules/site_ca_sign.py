from __future__ import annotations

DOCUMENTATION = r"""
module: site_ca_sign
author: fundament
short_description: Sign a certificate with the site CA, on the controller
description:
  - Signs an X.509 certificate from a CSR with C(site/ca/x509), or an SSH host certificate
    for a public key with C(site/ca/ssh). The CA key is read from the store into the
    controller process and never leaves it; only the certificate and the CA's public half
    are returned.
  - Idempotent. C(current), the certificate the target holds, is kept while it is the CA's,
    for the same key, names and usage, and valid for more than C(renew_days); otherwise a
    new one is signed and C(changed) is true.
  - The site CA must be on (site.yml C(site_ca)); a site without it derives no CA slot and
    the action is refused.
  - An action plugin; this module only documents it.
options:
  kind:
    description: C(x509) signs C(csr), C(ssh) signs C(public_key) as a host certificate.
    required: true
    type: str
    choices: [x509, ssh]
  csr:
    description: The PEM certificate signing request (x509).
    type: str
    default: ""
  public_key:
    description: The OpenSSH public key line to certify (ssh).
    type: str
    default: ""
  current:
    description: The certificate the target holds now, PEM or an OpenSSH certificate line;
      empty for none.
    type: str
    default: ""
  names:
    description: x509, the subject alternative names (an address, a mail address with C(@),
      else a DNS name); ssh, the principals. Required unless C(person) is given.
    type: list
    elements: str
    default: []
  person:
    description: x509 only, a person's login. The model gives the subject (the login) and
      the name (the person's mail), and refuses anyone but an enabled person a vpn
      segment admits.
    type: str
    default: ""
  common_name:
    description: The x509 subject's common name; empty is the first of C(names).
    type: str
    default: ""
  usage:
    description: The x509 extended key usages.
    type: list
    elements: str
    choices: [server, client]
    default: [server, client]
  days:
    description: Validity of a new certificate.
    type: int
    default: 365
  renew_days:
    description: A certificate with fewer days left is renewed.
    type: int
    default: 30
"""

EXAMPLES = r"""
- name: Sign the host's TLS certificate
  fundament.core.site_ca_sign:
    kind: x509
    csr: "{{ csr.csr }}"
    current: "{{ held.content | default('') | b64decode }}"
    names: [host.example.org]
  register: signed
"""

RETURN = r"""
certificate:
  description: The certificate to install, PEM or an OpenSSH certificate line.
  type: str
  returned: success
ca:
  description: The CA's public half, the PEM certificate or the SSH CA key line.
  type: str
  returned: success
"""

from ansible.module_utils.basic import AnsibleModule  # noqa: E402


def main() -> None:
    AnsibleModule(argument_spec={}).fail_json(msg="site_ca_sign runs on the controller as an "
                                                  "action plugin; the module only documents it")


if __name__ == "__main__":
    main()
