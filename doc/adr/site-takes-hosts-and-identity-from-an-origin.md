---
id: site-takes-hosts-and-identity-from-an-origin
title: A site may take hosts and identity from an origin site of its own repository
date: 2026-11-27
status: proposed
---

# A site may take hosts and identity from an origin site of its own repository

## Context

A travelling setup is a site of its own whose machines and realm are largely another site's:
the machines that travel with it are that site's, and its realm is a restore of that site's.
Written by hand, the travelling site restates them (devices with their MACs and indices, the
groups and accounts) and drifts from the site they come from with every change there, with
nothing to report a missed one. A generated copy would track generated files; one site with a
travel mode would make every per-site state (store, lock, run lock, inventory) per mode. Until
now `model/README.md` said there is no inheritance between sites; no decision stood behind the
sentence. Home text: `doc/model/origin.md`.

## Decision

A site names an origin, another site of its repository, in `site.yml` (`origin`), under the
path rules of shared roles, one level deep and on the same release pin. `origin.yml` says what
the site takes:

- visitors: every origin machine, not parked, of a listed class with an attachment on a mapped
  segment, is a device of the site at its origin index plus the segment's offset, with its
  origin MAC and FQDN; a mapped segment carries the origin's zone, or the load refuses;
- identity: the origin's `identity.yml` whole; the site then holds none.

The origin is loaded first and composed into the site before validation. Nothing is written,
the origin's store is never read, and a visitor is never a converge target of the site. A host
has one home: a site host or attachment a visitor would take is refused.

## Consequences

- The travelling site states which classes and segments travel, not each machine; a change in
  the origin reaches it at the next load.
- A visitor is converged by its origin only; its firewall there must admit the visited site's
  admin sources, which a finding reports where it does not.
- A load of the site also loads the origin, and a controller of the site holds the whole
  repository. The converge's boundary and snapshot take the origin's directory beside the site.
- Later, under this decision: stand-ins (an origin host converged here with the site's
  placement) and the origin's catalogue as a layer between product and site.
- Implemented in `fundament_model.origin` and `loader._origin`.
