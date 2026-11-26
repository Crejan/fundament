---
id: certificate-expiry-by-a-kit-collector
title: Certificate and CRL expiry is read by a host kit collector, not an established exporter
date: 2026-11-20
status: accepted
---

# Certificate and CRL expiry is read by a host kit collector, not an established exporter

## Context

The site CA's leaves on a host are X.509 files, OpenSSH certificates and
CRLs. The X.509 file exporter reads only the first; a TLS probe sees only
listeners, and NFS over TLS and SSH are none. Home text:
`doc/observability.md`, "Certificate expiry".

## Decision

Every managed host runs the slow-tier collector `fundament-cert-expiry` of the
host kit. It reads the paths the installing roles drop under
`/etc/fundament/certs.d/` and writes expiry and CRL metrics from openssl's and
ssh-keygen's dates. The rule pack `certificates` alerts on them.

## Consequences

- No extra binary per host; the collector runs in the node exporter's tiers.
- Not seen: the appliance's IKEv2 server certificate and CRL, and the
  people's device certificates.
- Implemented in `fundament_host.certs` (`expiry_main`), registered in
  `python/host/pyproject.toml`.
