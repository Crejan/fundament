from __future__ import annotations

DOCUMENTATION = r"""
module: site_ca_sign
author: fundament
short_description: Sign a certificate with one of the site's CAs, on the controller
description:
  - Signs an X.509 certificate from a CSR with C(site/ca/x509), a person's VPN certificate
    (C(person)) with the VPN CA C(site/ca/vpn), an SSH host certificate for a public key with
    C(site/ca/ssh), or an SSH user certificate with the CA slot C(ca) names. The CA key is
    read from the store into the controller process and never leaves it; only the certificate
    and the CA's public half are returned.
  - A person's VPN certificate names the person's mail and one identity per vpn segment that
    admits them, C(<login>@<segment>.vpn.<base domain>), client usage only. Off a local site
    the admission is C(member_of), the answer of the site's directory asked in this run, and
    without it nothing is signed; with an online signer (a C(ca) service) the controller
    signs no person's certificate at all.
  - C(crl) signs the site CA's CRL of the host certificates the site has revoked
    (C(public/site/ca/revoked.txt), what C(fundament ca revoke --host) writes), with the same
    key as the certificates, so a relying party that trusts the site CA verifies it. Idempotent
    in the same way, as the held list is kept while it names the same serials and is valid for
    more than C(renew_days).
  - An SSH certificate carries no critical option and no extension (a user certificate
    lacks even ssh-keygen's default C(permit-pty)).
  - Idempotent. C(current), the certificate the target holds, is kept while it is the CA's,
    for the same key, names, key id and usage, and valid for more than C(renew_days);
    otherwise a new one is signed and C(changed) is true.
  - A slot no rule derives is refused. The site CA's slots derive on every site, the VPN CA's
    where a vpn segment takes certificates or the site has a C(ca) service; C(ssh_user) needs
    only the slot it names.
  - C(intermediate) (a C(ca) service, step-ca) keeps the online signer's key and certificate
    in C(site/ca/intermediate), path length 0, signed by the VPN CA; its key is made once and
    a renewal re-signs it. The VPN CA's key is read only where a certificate is signed. Its
    certificate lands in C(public/site/ca/intermediate.pub).
  - An action plugin; this module only documents it.
options:
  kind:
    description: C(x509) signs C(csr), C(ssh) signs C(public_key) as a host certificate,
      C(ssh_user) as a user certificate with C(ca), C(intermediate) mints or renews the
      online signer, C(crl) signs the site CA's list of revoked host certificates.
    required: true
    type: str
    choices: [x509, ssh, ssh_user, intermediate, crl]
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
  revoked:
    description: crl only, the revoked host certificates, each the decimal C(serial) and the
      C(at) time of the revocation, UTC, C(YYYY-MM-DDTHH:MM:SSZ). Empty makes a list that
      names none.
    type: list
    elements: dict
    default: []
    suboptions:
      serial:
        description: The serial, decimal.
        type: str
        required: true
      at:
        description: When it was revoked.
        type: str
        required: true
  max_bytes:
    description: crl only, the most DER bytes a list may have, for a reader that takes no
      more (the approval broker's, 16384); a longer list is refused and the held one stays.
      0 sets none.
    type: int
    default: 0
  with_key:
    description: intermediate only, also return the signer's private key (the CA host's
      role installs it); refused on any host but the ca service's.
    type: bool
    default: false
  handed_over:
    description: intermediate only, a call of its own (no C(with_key)), made by the CA host's
      role after the signer's key is installed and right before the unit is started. Writes
      into the slot, once, the moment the key first lies on a signer's host (C(handed)), and
      only for a key that has C(made); in a check run it writes nothing. Refused on any host
      but the ca service's.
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
    description: The certificate (for crl, the list) the target holds now, PEM or an OpenSSH
      certificate line; empty for none.
    type: str
    default: ""
  names:
    description: x509, the subject alternative names (an address, a mail address with C(@),
      else a DNS name); ssh and ssh_user, the principals. Required unless C(person) is given.
    type: list
    elements: str
    default: []
  person:
    description: x509 only, a person's login, for a VPN certificate under the VPN CA. The
      model gives the subject (the login) and the names, and refuses anyone but an enabled
      person a vpn segment that takes certificates admits. C(usage) is client alone.
    type: str
    default: ""
  member_of:
    description: With C(person), the groups of the person at the site's directory or at
      Google, as read in this run (network.vpn_client_cert reads them). Required off a local
      site, refused on a local one, where persons.yml answers.
    type: list
    elements: str
  dest:
    description: With C(person), where the certificate is written on the controller, with
      the site CA's certificate as C(site-ca.pem) beside it. Empty writes nothing.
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
    description: Validity of a new certificate or list.
    type: int
    default: 365
  renew_days:
    description: A certificate or list with fewer days left is renewed.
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
  returned: success except kind crl
ca:
  description: The CA's public half, the PEM certificate or the SSH CA key line.
  type: str
  returned: success
server_ca:
  description: The site CA's certificate, by which the device verifies the VPN server.
  type: str
  returned: with person
segments:
  description: The vpn segments the certificate names an identity of.
  type: list
  returned: with person
crl:
  description: The site CA's CRL, PEM.
  type: str
  returned: kind crl
key:
  description: The intermediate's private key, PEM.
  type: str
  returned: kind intermediate with with_key
handed:
  description: When the intermediate's key first lay on the signer's host, UTC
    C(YYYY-MM-DDTHH:MM:SSZ), kept through every renewal; empty where it is not recorded (a key
    made before the slot carried C(made), or one handed over before the record). The signer's
    host reads it to tell a young signer's whole journal from a rebuilt host's.
  type: str
  returned: kind intermediate with with_key or handed_over
"""

from ansible.module_utils.basic import AnsibleModule  # noqa: E402


def main() -> None:
    AnsibleModule(argument_spec={}).fail_json(msg="site_ca_sign runs on the controller as an "
                                                  "action plugin; the module only documents it")


if __name__ == "__main__":
    main()
