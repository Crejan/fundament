from __future__ import annotations

DOCUMENTATION = r"""
module: site_ca_sign
author: fundament
short_description: Sign a certificate with the site CA or a named SSH CA, on the controller
description:
  - Signs an X.509 certificate from a CSR with C(site/ca/x509), an SSH host certificate
    for a public key with C(site/ca/ssh), or an SSH user certificate with the CA slot
    C(ca) names. The CA key is read from the store into the controller process and never
    leaves it; only the certificate and the CA's public half are returned.
  - An SSH certificate carries no critical option and no extension (a user certificate
    lacks even ssh-keygen's default C(permit-pty)).
  - Idempotent. C(current), the certificate the target holds, is kept while it is the CA's,
    for the same key, names, key id and usage, and valid for more than C(renew_days);
    otherwise a new one is signed and C(changed) is true.
  - A slot no rule derives is refused. The site CA's slots are derived where site.yml has
    C(site_ca); C(ssh_user) needs only the slot it names.
  - C(intermediate) (a C(ca) service, step-ca) keeps the online signer's key and certificate
    in C(site/ca/intermediate), path length 0, signed by the root; its key is made once and a
    renewal re-signs it. Its certificate lands in C(public/site/ca/intermediate.pub).
  - C(root) re-issues a root made with path length 0 with its own key, subject and expiry and
    path length 1, so it can sign the intermediate; a root that can already is left alone.
  - An action plugin; this module only documents it.
options:
  kind:
    description: C(x509) signs C(csr), C(ssh) signs C(public_key) as a host certificate,
      C(ssh_user) as a user certificate with C(ca), C(intermediate) mints or renews the
      online signer, C(root) re-issues the root.
    required: true
    type: str
    choices: [x509, ssh, ssh_user, intermediate, root]
  ca:
    description: ssh_user only, required, the store ref of the SSH CA key (a blob slot). It
      must be a ref under C(site/ca/), not C(site/ca/ssh); any other ref is refused before
      the store is read.
    type: str
    default: ""
  key_id:
    description: The SSH certificate's key id; empty is the first of C(names).
    type: str
    default: ""
  with_key:
    description: intermediate only, also return the signer's private key (the CA host's
      role installs it); refused on any host but the ca service's.
    type: bool
    default: false
  csr:
    description: The PEM certificate signing request (x509).
    type: str
    default: ""
  public_key:
    description: The OpenSSH public key line to certify (ssh, ssh_user).
    type: str
    default: ""
  current:
    description: The certificate the target holds now, PEM or an OpenSSH certificate line;
      empty for none.
    type: str
    default: ""
  names:
    description: x509, the subject alternative names (an address, a mail address with C(@),
      else a DNS name); ssh and ssh_user, the principals. Required unless C(person) is given.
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
    description: The x509 subject's common name; empty is the first of C(names), for an
      intermediate the root's name with C(online).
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
key:
  description: The intermediate's private key, PEM.
  type: str
  returned: kind intermediate with with_key
"""

from ansible.module_utils.basic import AnsibleModule  # noqa: E402


def main() -> None:
    AnsibleModule(argument_spec={}).fail_json(msg="site_ca_sign runs on the controller as an "
                                                  "action plugin; the module only documents it")


if __name__ == "__main__":
    main()
