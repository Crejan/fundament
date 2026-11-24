---
id: cloud-vm-public-name-derives-no-site-name
title: A publication under a cloud VM's public name derives no site name
date: 2026-11-24
status: accepted
---

# A publication under a cloud VM's public name derives no site name

## Context

A cloud VM's public extra name is left to public DNS, but a publication under
the same name added it back at the serving host's first address, the tunnel
address: two statements for one name, the later one winning silently. A
service such a VM publishes publicly must be answered publicly to site
clients too. Recorded in commit 81b7813; home text: `doc/model/edge.md`,
"What a publication contributes".

## Decision

The site names skip a publication name or alias that is a live public name of
the cloud VM serving it, unless the publication has a listen segment. Every
reader of the site names drops it alike.

## Consequences

- The site resolver gives no tunnel answer for such a name.
- Certificates, proxy server names, redirect URIs, probes and public records
  are built from publication names and stay.
- Implemented in `fundament_model.resolve.resolve_names`.
