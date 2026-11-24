---
id: firewall-rules-derive-from-the-model
title: Firewall rules combine the declared policy with flows derived from the model; declared rows win
date: 2026-11-24
status: proposed
---

# Firewall rules combine the declared policy with flows derived from the model; declared rows win

## Context

The idea of fundament is that everything follows from the model once, so a
site should not restate a flow a mechanism implies. Home text:
`doc/model/policy.md`, "Derived flows" and "Duplicates and coverage". This
draft covers what is in force in the code today; a mode switch between
derived, check-only and manual policy is not built.

## Decision

The rules are made from the declared flows plus flows the model derives
(clients to their servers, scrapes, proxies, command callers, the IdP,
gateway echo, egress). A derived flow is an `allow` in the `normal` class,
sorted after the declared flows. A declared flow named like a derived one,
or saying the same, is refused; a broader declared allow covers it and
renders alone.

## Consequences

- A site cannot forget or contradict a flow a mechanism needs.
- A declared deny or an early flow takes effect ahead of every derived flow.
- Implemented in `fundament_model.derived` (`derive_flows`, `covered`,
  `check_derived`, `all_flows`, `rendered_flows`).
