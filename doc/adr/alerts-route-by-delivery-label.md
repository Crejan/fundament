---
id: alerts-route-by-delivery-label
title: Alerts route by the delivery label a rule pack sets, never by alert names
date: 2026-11-24
status: proposed
---

# Alerts route by the delivery label a rule pack sets, never by alert names

## Context

Routing by alert names makes the routing template know every pack and every
domain it alerts about. Home text: `doc/observability.md`, "Departures from
the source".

## Decision

A rule pack sets a `delivery` label on the alerts that leave the default
route. The Alertmanager configuration routes on that label and on severity
only; it names no alert.

## Consequences

- A new pack routes its alerts without touching the routing template.
- Implemented in
  `collections/ansible_collections/fundament/observability/roles/alertmanager/templates/alertmanager.yml.j2`
  and the packs under the `prometheus` role's `templates/rules/`.
