---
id: tlshd-sees-no-system-trust-store
title: tlshd sees no system trust store
date: 2026-12-04
status: accepted
---

# tlshd sees no system trust store

## Context

tlshd takes the system trust store when the file its `x509.truststore` names fails `access()`.
Read in ktls-utils 1.0.0-1 of Debian 13 with its patches, `src/tlshd/config.c`
(`tlshd_config_get_client_truststore`, `tlshd_config_get_server_truststore`) and the callers in
`client.c` and `server.c`, which then call `gnutls_certificate_set_x509_system_trust`;
`tlshd_config_get_truststore` of 1.4.0 does the same. The product's trust store is the site CA
alone, so without `/etc/fundament/tls/ca.pem` any public CA passes: on a server for a client's
certificate, on a client for the server's under its public name.

`nfs_tls` asserts the file at the unit's start (`AssertPathExists=`). tlshd asks for the file at
every handshake, so a running one uses the system store from the moment the file goes until its
next restart. A converge does not restart it for that.

## Decision

The operator decided on 2026-12-04, in their words: "Q1: a, tlshd does not see /etc/ssl/certs.
Q2: a, tlshd_does_not_start_without_its_truststore is durable."

The drop-in `tlshd.service.d/fundament.conf` also carries
`InaccessiblePaths=/etc/ssl/certs`. tlshd reads its trust store, certificate, key and CRL under
`/etc/fundament/tls/` only. The fallback then finds no root, and a handshake without `ca.pem`
fails instead of trusting a public CA.

Measured on Debian 13 with GnuTLS 3.8.9, outside tlshd: with an empty `/etc/ssl/certs` in a mount
namespace `gnutls_certificate_set_x509_system_trust` loads 0 certificates, 150 without; the same
under the directive in a user unit of systemd 257 with this drop-in, which starts while the file
of its assertion is there. Not tried: tlshd itself under the directive, a system unit, and
Ubuntu.

## Consequences

- The property holds whenever the file goes, also in a running tlshd; the assertion stays and
  says why a start fails.
- A converge that writes the drop-in restarts tlshd; a running one would keep its old view of
  the filesystem.
- A site cannot let tlshd verify a peer by a public CA. No role configures that today.
- On Ubuntu 24.04, whose tlshd ignores `x509.truststore`, tlshd has no root at all and every
  handshake fails.
- It leans on GnuTLS reading the system store from `/etc/ssl/certs`, as Debian builds it; a
  distribution that reads it elsewhere needs its path.
- Rejected, a path unit that stops tlshd when the file goes: more units, and a window until it
  runs.
- Rejected, the assertion alone: it leaves the running daemon open.
