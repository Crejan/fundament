---
id: a-site-states-its-own-resolver-by-a-service-type-flagged-resolver
title: A site states its own resolver by a service type flagged resolver; the product installs Unbound only for its own type dns
date: 2026-12-16
status: proposed
---

# A site states its own resolver by a service type flagged resolver; the product installs Unbound only for its own type dns

## Context

The product binds `fundament.network.unbound_resolver` (and `unbound_stub_zones`, where the
site has zones) to every managed host that provides a service of type `dns`. A site whose
resolver is another engine on a managed host (a filtering resolver in a container, installed by
the site's own role) has no way to say so: type `dns` is the contract the resolver rule reads
(the segments' hand-out, the derived flow to port 53, split DNS, the zone flows), and a site type
of its own drops out of all of that. From release 0.7.0 on the host's page gains Unbound beside
the site's engine on port 53, and one of the two fails.

The reverse proxy has the same shape and a solution: a site type with `proxy: true` and its own
role ([doc/edge.md](../edge.md), "What a site provides").

## Decision

- A service type may carry `resolver: true`. The product's `dns` carries it. The resolver
  contract reads the flag, never the name `dns`: who is handed the resolver, the derived flow
  to port 53 and the zone flows, the endpoints the flows admit, `suffixes` and `upstreams`
  where the type declares them, split DNS, the mesh's nameserver groups, the resolver choice of
  a host. A type with the flag offers port 53 on udp and on tcp; the load refuses one that does
  not.
- The product's engine stays the product's: `unbound_resolver` and `unbound_stub_zones` are
  bound only to a provider of the type named `dns`. A site's own type gets neither.
- The zone forwards a site's own resolver needs are offered as a binding for site roles,
  `site_zone_forwards` (`zone_forwards`: `zone`, `addresses`, `private`, the rows
  `unbound_stub_zones` renders), as `site_publications` is for a proxy.
- A site that changes nothing sees no change.

Considered and not taken:

- **A param on the `dns` service** (`engine: site`). The type's own name would then say the
  product's resolver while the host runs another, and every reader of the type's params would
  have to know the one that switches the engine off. A flag on the type is read once, where
  the proxy's already is.
- **A role that steps back where a site role claims the port.** It makes the product read the
  site's role files to learn what they bind, the opposite of "site roles run on their host and
  the product reads no site code" ([site-roles-run-on-their-host](site-roles-run-on-their-host.md)),
  and a converge would decide by what a role does at run time, not by the model.
- **Forwarding the zones through the product for a foreign engine.** The product cannot render
  another engine's configuration; the binding hands the values to the role that can.

## Consequences

- A site that runs its own resolver on a managed host states a type flagged `resolver` before it
  converges that host at a release from 0.7.0 on; the note is in
  [../operate/repin.md](../operate/repin.md), under 0.8.0.
- A site's resolver role takes `site_names` (the names it answers) and `site_zone_forwards` as
  the product's own does; nothing checks that it does, so a site with `dns-zone` services reads
  [../network.md](../network.md#dynamic-zones).
- Implemented in `fundament_model.entities.is_resolver`, the contract sites that read it, and
  the predicates `dns_resolver` and `zone_resolver` in `fundament_model.profile_table`.
