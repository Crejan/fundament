---
id: role-reads-only-its-inputs
title: A role reads its inputs and the host's facts, never the model; the binding lives in the profile layer
date: 2026-10-28
status: proposed
---

# A role reads its inputs and the host's facts, never the model; the binding lives in the profile layer

## Context

A role that reads the model, `hostvars` or another role's variables serves
one site's layout only, and a value written twice drifts. Home text:
`.claude/rules/model-first.md`, which this ADR does not restate.

## Decision

A role declares `meta/argument_specs.yml` and reads only those inputs and the
host's facts. The model reaches a role in one place, the profile layer: a
binding computes inputs from the model per host, levels (host, hardware, cpu,
class, default) set the rest. A value a binding cannot render for a host is a
`Refusal`, never a half value.

## Consequences

- One role serves two sites unchanged; a second site's names change nothing.
- Role defaults are mechanism defaults only; a site value is a required input.
- Implemented in `fundament_model.profile_table` (`level_values`,
  `input_refusals`) and `fundament_model.bindings` (the `bind_*` functions,
  `Refusal`). Described in `doc/model/roles.md`, "Bound options" and
  "Bindings".
