---
id: missing-required-type-param-is-a-host-finding
title: A required service type param only its role reads is a finding on its providers when left out
date: 2026-11-24
status: accepted
---

# A required service type param only its role reads is a finding on its providers when left out

## Context

The accepted decision `missing-required-option-is-a-host-finding` made a required role
option no level sets a finding on its host instead of a refusal of the site load. A
service type's params are bound at load by `params.bind`, which refused a required param
the binding left out, so a site could not bind a service whose operator fact did not exist
yet (an archive's digest before the build). Some type params are read by the model itself
(a view, a slot, a flow, a check derives from them); those cannot be absent at load. Home
text: `doc/model/catalogue.md`, "Typed parameters"; `doc/model/inventory.md`, "Refused
inputs".

## Decision

A service type's required param that the model never reads, only the role it is handed
to, is marked `role_only: true` in the type's declaration. A binding that leaves it out
loads; every host providing the service carries a finding naming the service, the param
and the type, through the same refused-inputs path as a role option's, and the pre-flight
refuses a converge that targets such a host. A stated value is checked in full. A required
param without the marker stays a load refusal when left out.

## Consequences

- One site can land its service rows, flows and slots before every role-only fact exists.
- The marker is a claim about the model's readers: a param the model starts to read loses
  it in the same change.
- Implemented in `fundament_model.params` (`ROLE_ONLY`, `bind`), the service's `unstated`
  field (`load_svc`) and `fundament_model.profile_table` (`unstated_params`, read by
  `input_refusals`).
