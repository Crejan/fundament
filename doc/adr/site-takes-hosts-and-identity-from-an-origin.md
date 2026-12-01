---
id: site-takes-hosts-and-identity-from-an-origin
title: A site may take hosts and identity from an origin site of its own repository
date: 2026-11-27
status: accepted
---

# A site may take hosts and identity from an origin site of its own repository

## Context

A travelling setup is a site of its own whose machines and realm are largely another site's:
the machines that travel with it are that site's, some of its guests are copies of that site's
guests on its own node, its catalogue is that site's, and its realm is a restore of that
site's. Written by hand, the travelling site restates them (devices with their MACs and
indices, the guests with their interfaces and vmids, the classes and profiles, the groups and
accounts) and drifts from the site they come from with every change there, with nothing to
report a missed one. A generated copy would track generated files; one site with a travel mode
would make every per-site state (store, lock, run lock, inventory) per mode. Until now
`model/README.md` said there is no inheritance between sites; no decision stood behind the
sentence. Home text: `doc/model/origin.md`.

## Decision

A site names an origin, another site of its repository, in `site.yml` (`origin`), under the
path rules of shared roles, one level deep and on the same release pin. `origin.yml` says what
the site takes:

- visitors: every origin machine, not parked, of a listed class with an attachment on a mapped
  segment, is a device of the site at its origin index plus the segment's offset, with its
  origin MAC and FQDN; a mapped segment carries the origin's zone, or the load refuses;
- stand-ins: each origin guest `stand_ins` names is a host of the site, the origin host whole
  with the site's `placement.parent` and `storage`; its attachments are the origin's on the
  segments the site holds by name (index, `static`, `plain` kept), its FQDN must equal the
  origin's, and its slots are the site's own. Its origin values for a role it does not run here
  are dropped once the site validates, and a finding names them;
- identity: the origin's `identity.yml` whole; the site then holds none.

The origin's catalogue lies between the product's and the site's: its rows serve the site
unrestated, a site row named like one is refused as one named like a product row is, and its
class values are the level `origin-class`, under the site's, so a site value on the same class
and key wins and the site catalogue page lists it with the origin value.

The origin is loaded first and composed into the site before validation. Nothing is written,
the origin's store is never read, and a visitor is never a converge target of the site. A host
has one home: a site host or attachment a visitor or a stand-in would take is refused.

## Consequences

- The travelling site states which classes and segments travel and which guests it copies, not
  each host; a change in the origin reaches it at the next load.
- A visitor is converged by its origin only; its firewall there must admit the visited site's
  admin sources, which a finding reports where it does not. A stand-in is converged by the site,
  with its own host key; nothing of it returns to the origin.
- The origin's class values reach every host of the site of those classes, product classes
  included: a site that keeps a value of its own sets it.
- A load of the site also loads the origin, and a controller of the site holds the whole
  repository. The converge's boundary and snapshot take the origin's directory beside the site,
  and a site role of the origin's layer runs from the origin's roles directory.
- Implemented in `fundament_model.origin`, `catalogue.OriginLayer` and `loader._origin`.

## Corrections

- 2026-12-01: superseded by [A part of a site is described in one file](part-of-a-site-is-described-in-one-file.md), accepted on that day. The mechanism this record describes (the origin key of site.yml, its file, visitors and stand-ins) is deleted from the product.
