---
id: model-terms-follow-netbox-policy-follows-aerleon
title: Model terms follow NetBox and Infrahub, policy follows Aerleon
date: 2026-11-24
status: accepted
---

# Model terms follow NetBox and Infrahub, policy follows Aerleon

## Context

A model with its own words for common things makes every reader translate,
and an export to an established tool is cheaper when the shapes already
match. Home text: `model/README.md`, the paragraph under its title.

## Decision

Where it costs nothing, model terms are NetBox's and Infrahub's (prefix,
interface, vcpus, manufacturer and model). Flow policy follows Aerleon's
shape: named network and service sets, one policy per host input and per
appliance forward.

## Consequences

- The model exports as Aerleon definitions and policies from a pure
  function: `fundament_model.aerleon`.
- A term that does not fit the model keeps the model's own word.
