---
id: every-site-has-its-own-ca
title: Every site has its own CA; the approval services take their TLS from it
date: 2026-11-28
status: proposed
---

# Every site has its own CA; the approval services take their TLS from it

## Context

The site CA, an X.509 and an SSH CA in the site's store that sign on the controller, was a
switch, `site.yml` `site_ca`, and every reader carried a branch for a site without it: the VPN
client certificate, the appliance's `trust` and `ipsec` areas, the host certificate, the online
signer, the NFS transport security. One reason a site gave for leaving it off, that it moves
every plain NFS share to mutual TLS, ended when a plain `sec: sys` share on a site with the CA
became a finding and no refusal. Meanwhile the approval services (`approval-broker`, `player`)
listened with TLS files the operator made and placed by hand, and the broker's role stopped a
converge until they were there.

The approval tools decided for their side that "there is no pinned certificate and no site
without an authority": every service of a site presents a certificate under the site's one TLS
root, and a person's bundle carries that one root (their `doc/approvals.md`, TLS between an
agent and a service). The onboarding design (a person sets up from one bundle) rests on it: one
TLS root for every bundle, and the services' host keys reaching a person's machine as SSH host
certificates the site's SSH CA already signs, with no hosts list and no new signing kind. The
operator decided on 2026-11-28 that the site CA becomes mandatory.

## Decision

Every site has its own CA. The flag `site_ca` goes, and a `site.yml` that still names it is
refused as an unknown key; the two slots `site/ca/x509` and `site/ca/ssh` derive on every site,
and a site commits `public/site/ca/x509.pub` and `ssh.pub` once. The branches for a site without
one are deleted: the refusals in `vpn_identity`, `check_ca`, the xprtsec check and
`bind_host_tls`, the appliance's inactive areas and their role input. The predicate `site_ca`
reads no flag any more: it holds in every load of a site, where `ssh_host_cert` runs on every
converged host of the `base` profile, and in no load of a part.

The approval types take the host certificate from the site CA: `host_tls` runs on their
providers for the DNS name their clients dial, and the listening unit gets the key by systemd
`LoadCredential=` (a copy for the unit's user alone, made at each start; the operator's answer
of 2026-11-26 to the TLS key question), the certificate and root read in place, the unit
restarted on a new pair. The roles no longer wait for hand-placed TLS files, and the type
parameters `tls_key`, `tls_cert` and `tls_root` go. That the copy passes the tools' secret rule
is hand check H10 (`doc/model/approvals.md#hand-check-h10`).

A part of a site ([part-of-a-site-is-described-in-one-file.md](part-of-a-site-is-described-in-one-file.md))
has no CA, neither its site's nor one of its own; the operator decided so on 2026-11-30.
Nothing in a part reads one: none of its hosts takes a TLS certificate from a site authority,
none of its services has its `tls` from one, an appliance's trust area is the only reader
left, and an SSH host certificate only adds to the pinned host key every run reaches a host
by. Its site's CA would be the wrong one to give it: whoever takes the node that travels
would hold certificates the site's machines believe, for the site's own names. A CA of the
part's own keeps that guard, and costs two slots, two committed halves and a converge stopped
until they are there, for nothing that reads them. So a part derives no `site/ca/*` slot, runs
no `ssh_host_cert`, writes no `trust` area, and its load reads no file under
`public/site/ca/`; what would take a certificate of a site CA there (a `ca` service, `tls:
internal-ca`, a `tls-host`, an end of an `xprtsec` share, an approval provider) is refused at
load (`doc/model/part.md`).

Not chosen: keeping the switch (a bundle then needs a TLS root made by hand and carries a hosts
list, so a new service host means a new bundle per person); a CA for a part, its site's (a
taken node holds what the site believes) or its own (slots, halves and a stop for nothing that
reads them); widening the tools' secret rule to a group-readable key
(the rule is right; the second choice, should H10 fail, is a copy of the key per service made by
its role).

## Consequences

- At the repin a site makes the two slots (`fundament secret <site> init site/ca/x509` and
  `site/ca/ssh`, or the next converge's gate) and commits the two halves
  (`doc/operate/repin.md`). Its converged hosts get an SSH host certificate at their next
  converge, the approval providers a host TLS certificate; no converge is forced.
- An appliance whose areas name `trust` (the default) imports the site CA as an authority, and
  its converge is refused until `public/site/ca/x509.pub` is committed. One that keeps its own
  trust store leaves `trust` and `ipsec` out of its areas.
- The plain-NFS finding reads the same on every site, so a site that acknowledged it under the
  old text acknowledges it again.
- The hand-made TLS files under `/etc/page/tls` and `/etc/player/tls` are no longer read.
- A part's hosts present their pinned host keys alone, a twin a key of its own under its
  original's name ([../model/part.md#no-ca](../model/part.md#no-ca)); an approval service and an
  `xprtsec` share run in a site, never in a part.

Not verified: a converge with the site CA on a site that had none; the credential's owner and
mode on the sites' guests (H10); the gate's generation into a git-crypt store.
