---
id: host-admits-source-and-tunnel-address
title: Where the appliance may translate a source into a tunnel, a host admits both the source and the tunnel address
date: 2026-11-24
status: accepted
---

# Where the appliance may translate a source into a tunnel, a host admits both the source and the tunnel address

## Context

The model infers the appliance's source NAT into a WireGuard tunnel from the
peers' `allowed` lists, which the product renders on neither end, and the
appliance's outbound area may be off or not live yet. A spoke that admitted
the tunnel address alone locked out the real source. Recorded in commit
5a79c05; home text: `doc/model/policy.md`, "NAT".

## Decision

Where the appliance's tunnel NAT matches a source, a host's rule admits the
source as it was before that NAT (after a gateway host's masquerade) and the
appliance's tunnel address.

## Consequences

- Both arrive only through the tunnel and past the appliance's pass, so the
  widening is nominal.
- Behind the NAT a spoke cannot tell senders apart; a finding names a spoke
  port where the appliance passes senders no flow gives that port
  (`fundament_model.masquerade.tunnel_nat_surplus`).
- Implemented in `fundament_model.masquerade._arrives`, read by `host_rules`.
