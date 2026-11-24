---
id: missing-required-option-is-a-host-finding
title: A required option no level sets is a finding on its host, not a refusal of the site load
date: 2026-11-24
status: proposed
---

# A required option no level sets is a finding on its host, not a refusal of the site load

## Context

A required option no level set refused the whole site load, so a site waiting
for one operator fact could not be checked at all. Recorded in commit
66ec110; home text: `doc/model/inventory.md`, "Refused inputs";
`doc/model/roles.md`, "Parameter values".

## Decision

A required option no level sets takes the path of a binding's refusal: it is
a refused parameter at level `default`. The site loads, the host carries a
finding, the inventory projects the input as refused with its reason and
writes no value, and the pre-flight refuses a converge that targets the host.

## Consequences

- The rest of the site can be checked while one operator fact is missing.
- No host converges half-bound.
- Implemented in `fundament_model.profile_table` (`level_values`,
  `input_refusals`) and the pre-flight in
  `fundament_cli.converge.preflight.check`.
