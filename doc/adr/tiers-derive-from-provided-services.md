---
id: tiers-derive-from-provided-services
title: A host's tier derives from its kind, its guests and the services it provides
date: 2026-10-27
status: proposed
---

# A host's tier derives from its kind, its guests and the services it provides

## Context

Converge order and reboot order need one vocabulary for what a host is to the
others. Deriving it from flows and mounts would be a guess. Home text:
`doc/model/roles.md`, "Tiers".

## Decision

One ordered list of tiers orders hosts for converge and, reversed, for
reboots. A host is `appliance` by kind, `hypervisor` by a class with guests or
guests placed on it, else the earliest tier other than `client` among the
services it provides, else `client`. A service type carries its tier; the
product marks a host's own agents `client` and the hubs `hub`.

## Consequences

- No site states a tier; a host changes tier by what it provides.
- A parked host has no tier.
- Implemented in `fundament_model.operations.tier_of` over
  `fundament_model.entities.TIERS`.
