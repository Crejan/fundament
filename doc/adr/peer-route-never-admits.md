---
id: peer-route-never-admits
title: A segment behind a tunnel peer is reached by flows, and the route admits nothing back
date: 2026-11-24
status: proposed
---

# A segment behind a tunnel peer is reached by flows, and the route admits nothing back

## Context

The site is the inner circle: from there a hub behind a tunnel may be
reached, the other direction is blocked by the firewall, and routing is not
the place for that. Recorded in commit 4de25e4; home text: `doc/network.md`,
"Tunnels"; `doc/model/policy.md`, "The appliance's own inbound set".

## Decision

A peer's `allowed` is a route, never a pass. A segment the appliance's peer
entry lists and no appliance gateways counts as crossed for flows toward it:
their passes render, the tunnel NAT and the hub's forward chain follow. From
such a segment nothing is derived; only a declared flow renders, on the
tunnel segment's interface.

## Consequences

- Every further path to a container behind a hub is a flow, not a new
  mechanism.
- A route no flow crosses is a finding: `fundament_model.policy.idle_peer_routes`.
- Implemented in `fundament_model.policy` (`peer_routed_segments`, read by
  `flows_between_segments`) and `fundament_model.bindings`
  (`_hub_forwards`, `bind_cloud_hub_firewall`).
