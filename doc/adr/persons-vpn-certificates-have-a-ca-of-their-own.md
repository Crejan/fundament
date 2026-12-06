---
id: persons-vpn-certificates-have-a-ca-of-their-own
title: Persons' VPN certificates have a CA of their own, and a revocation reaches the appliance
date: 2026-12-06
status: accepted
---

# Persons' VPN certificates have a CA of their own, and a revocation reaches the appliance

## Context

Read before this was built: the appliance's IKEv2 responder took the site CA as its client
authority and checked neither a name nor a usage, while every host TLS certificate is signed
under that CA with client usage. Whoever held a host's key had the VPN, under the host's name,
until the certificate ended. On a directory site persons' VPN certificates came from the realm
CA, for connections made by hand. The online signer's revocation list reached the appliance at a
converge only, and a live tunnel stayed up.

Whom a certificate admits, which segments it names and what ends a renewal is
[vpn-segment-group-is-asked-at-issuance](vpn-segment-group-is-asked-at-issuance.md). This record
is about the authority, the life of a certificate and what a revocation reaches.

## Decision

The operator's answer of 2026-11-30 to the questions put, "Insel A, C1 ja, C2 V1 V2 V3 ja": each
a yes to what was put:

- **A root of its own** (C2). At every site with a VPN, persons' certificates are under a VPN CA
  in the secret store; the online signer is an intermediate under it, and the IKEv2 responder
  takes that root alone. The appliance's server certificate stays the site CA's. On a directory
  site the realm CA issues no VPN certificate any more; its certificate profiles keep their
  other uses.
- **The cutover**, in this order: people get their certificates, then the appliance's areas go
  on and the hand-made connection is removed in the same sitting.
- **The key is made on the person's machine** (V1). The signing request travels in the person's
  enrolment, `fundament person enrol` has the online signer sign it over SSH, and login, mail and
  admission come from the site project.
- **60 days, renewed at 40** (V2).
- **After a full expiry the person enrols again** (V3). Renewal by an approval at the broker
  comes later.

A conflict with the criterion of the 26.04 record,
`a_revoked_client_certificate_is_refused` ([ubuntu-26-04-server-joins-the-catalogue-beside-24-04](ubuntu-26-04-server-joins-the-catalogue-beside-24-04.md)),
was decided on 2026-12-06 by the mayor, under the operator's rule of that day (what works out
decisions already made is the mayor's, and the operator can object): both decisions stand. The
online signer sits under the VPN CA, so it signs for persons alone, and the CRL a 26.04 NFS server
checks is the site CA's, signed by the controller (below).

### What the build chose

- The VPN CA is a slot of its own, `site/ca/vpn`, on a site with a vpn segment that takes
  certificates or with a `ca` service. Its key is read by the controller when it signs and never
  reaches a host. The intermediate has path length 0.
- The signer serves persons only. Its ACME provisioner is gone: it would hand out a certificate
  the responder accepts with no group asked. A host's self-renewal at it is gone too, since what
  it signs chains to the VPN CA: a host renews its certificate at a converge, as the controller
  signs it, and no daemon renews it.
- **Host certificates have a CRL of the site CA.** The serials revoked in the site lie in
  `public/site/ca/revoked.txt`, which `fundament ca revoke --host <serial>` writes and nothing
  else does. The controller signs the site CA's CRL from that file at a run of `nfs_tls` (a
  converge of an NFS-over-TLS host, and the play `storage.nfs_crl` that `ca revoke --host` ends
  with, so a revocation does not wait for a full converge); the role writes it as `x509.crl` in
  tlshd's server section. The list covers every host certificate, also the ones the controller
  signed, which no list covered before. A CRL past its end alerts (`CrlStale`). What tlshd does
  with a CRL is per release ([../storage.md](../storage.md#nfs_tls)).
- Where a site has an online signer, the controller signs no person's certificate.
- `fundament ca revoke` and the offboarding take the revocation list to the appliance and end the
  person's tunnels on the box, each by its own number. The appliance's sessions interface names a
  connection and ends all of it, every other person's tunnel with it; so the sessions are read
  and ended over SSH, and an appliance that cannot be reached is named and fails the run.
- `fundament ca list` reads what the signer issued from its journal.

Not chosen: telling a person's certificate from a host's under the site CA by a name or a usage,
which the responder may not read; the authority is what it checks.

## Consequences

- A person's VPN certificate under any other authority stops working at the cutover.
- A host's certificate that is revoked is refused by the NFS servers whose tlshd reads a CRL,
  after the serial is in `revoked.txt` and the servers have the list; a host that does not answer
  the push takes it at its next converge. What the site does not record is not revoked: the
  controller keeps no ledger of the host certificates it signed, so the serial is read off the
  host.
- The controller path, on a site without a `ca` service, has no revocation and keeps no list; its
  certificates end by their date.
- A site whose sign-in cannot say a person's groups and that has an online signer has no way to a
  person's certificate until the signing at enrolment is built
  ([../identity.md](../identity.md#who-the-sign-in-admits)).
- **Not built yet:** the signing at enrolment (V1): the site bundle's `vpn` member, the checks of
  the signing request, the signing by `fundament person enrol` and the document that brings the
  certificate back.

Not verified: no step-ca, no appliance and no Mac was run. Whether OPNsense hands an imported revocation list
to its IPsec responder is not established; until the hand check of a site's first VPN
([../network.md](../network.md#the-first-vpn-of-a-site)) shows a revoked certificate refused, a
revocation is known to hold at the signer and to end the tunnels that are up.
