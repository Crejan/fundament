---
id: flow-source-admits-only-reaching-addresses
title: A source host admits only the addresses that can reach the flow's destinations
date: 2026-11-26
status: proposed
---

# A source host admits only the addresses that can reach the flow's destinations

## Context

A class, a group or a named host as a flow source admitted every address of its
hosts, so a host's fieldbus or isolated backend address showed up in the rules of
the log sink and the directory. This was the open point of
[firewall-rules-derive-from-the-model](firewall-rules-derive-from-the-model.md), which
it extends. Home text: `doc/model/policy.md`, "A class as a source".

## Decision

A source host, whether it comes from a class, a group or is named, admits only its
addresses that can reach the flow's destinations. An address on a segment without a
gateway row that holds none of the flow's destinations is left out. The segments of
the roles in `destinations.REACHING_ROLES` are never left out:

- `vpn` and `node-tunnel`: a tunnel address can be the real source through the
  tunnel, and a tunnel segment often has no gateway row.
- `public`: an uplink reaches everything through the provider's router, which has no
  row in the model, so "no gateway row" does not mean "cannot reach"; a host whose
  only path is such an uplink keeps its rule.

`destinations.flow_sources` is the one expansion. The host and appliance rules, the
atoms of the twin and cover checks, `policy.lock` and the Aerleon export read it, so
the lock, the matching and the export agree.

## Consequences

- At the repin a site's lock lines lose the addresses that cannot reach; `fundament
  flows` shows them.
- Where an address is left out, the Aerleon export names the source set
  `from-<flow>` instead of the whole `class-<name>`, `group-<name>` or `host-<name>`.
- Implemented in `fundament_model.destinations` (`flow_sources`, `REACHING_ROLES`),
  `fundament_model.entities` (`TUNNEL_ROLES`) and `fundament_model.aerleon`.
