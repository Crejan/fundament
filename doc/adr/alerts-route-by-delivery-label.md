---
id: alerts-route-by-delivery-label
title: Alerts route by the delivery label a rule pack sets, never by alert names
date: 2026-11-24
status: accepted
---

# Alerts route by the delivery label a rule pack sets, never by alert names

## Context

Routing by alert names makes the routing template know every pack and every
domain it alerts about. Home text: `doc/observability.md`, "The hub
mechanism".

## Decision

A rule pack sets a `delivery` label on the alerts that leave the default
route: `immediate`, `announce` or `person`. The route tree matches on that
label, on severity and, below `delivery: person`, on the `user` label; no
route names an alert. Inhibit rules are not routing and name alerts.

## Consequences

- A new pack routes its alerts without touching the routing template; an
  inhibition between alerts is still written in the template.
- Implemented in
  `collections/ansible_collections/fundament/observability/roles/alertmanager/templates/alertmanager.yml.j2`
  and the packs under the `prometheus` role's `templates/rules/`.

## Corrections

- 2026-12-03: the context named the section "Departures from the source" as the home text, which left the page with its history; it names "The hub mechanism", which states the routing rule; `doc/observability.md`.
