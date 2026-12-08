---
id: first-vpn-key-is-a-file-until-pledge-holds-it
title: The first VPN key of the one who administers is made with openssl and kept in the login keychain until pledge holds it
date: 2026-12-08
status: proposed
---

# The first VPN key of the one who administers is made with openssl and kept in the login keychain until pledge holds it

## Context

- On a site with a `ca` service that starts in the cloud, the gateway's public SSH closes when its
  responder runs, and from then on the controller comes in over the VPN. The certificate it needs
  for that is the online signer's: the controller signs no person
  ([persons-vpn-certificates-have-a-ca-of-their-own](persons-vpn-certificates-have-a-ca-of-their-own.md)).
- The signature the product offers for a person is the one of the enrolment, from a request that
  `pledge` makes. `pledge` is another project's release, and a site may need its first certificate
  before it has one.
- `fundament person vpn-cert` has the signer sign a request that comes as a file, with the same
  checks of the request, the memberships and the answer as the enrolment
  ([../network.md#a-certificate-from-a-request-in-a-file](../network.md#a-certificate-from-a-request-in-a-file)).
  It takes a public request only; where its key is made and kept is not the product's to see, and
  is the question here.
- A certificate of the signer renews with its own key until the site revokes it, so a copy of key
  and certificate is a way in until then
  ([../network.md#a-persons-vpn-certificate-at-enrolment](../network.md#a-persons-vpn-certificate-at-enrolment)).

## Decision

Proposed, not taken:

- Until `pledge` holds the VPN key of that machine, it is an ECDSA P-256 key made with the
  system's `openssl` in the account that dials the VPN, in a directory of mode 700, and imported
  into that account's login keychain as not extractable. The key file and the PKCS#12 made for the
  import are removed after it. The commands are on
  [../operate/first-install.md#the-controllers-first-certificate](../operate/first-install.md#the-controllers-first-certificate).
- Such a certificate is not renewed. Before it ends a new key is made and signed the same way.
- When `pledge` takes over, the old certificate is revoked first (`fundament ca revoke`, which
  revokes every certificate of the person), then the person enrols.

Not chosen:

- **Waiting for `pledge`.** The site cannot be started.
- **The controller signing with the VPN CA**, as on a site without a `ca` service. No revocation
  list covers such a certificate, and it is a second issuer beside the signer.
- **A key in the Secure Enclave without `pledge`.** It takes a program of the product's that
  `pledge` already is. Whether macOS's own VPN client can use such a key made by another tool was
  not established.

## Consequences

- The key exists as a file from the request to the import. Whatever runs in that account during
  that time can copy it, and the copy dials the VPN until the certificate is revoked or ends.
- The key of this one certificate is not bound to the Secure Enclave or to a touch.
- Not verified: that macOS's IKEv2 client can use a key imported this way. No Mac ran these
  commands.
