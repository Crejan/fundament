---
id: firewall-rules-derive-from-the-model
title: Implicit flows derive from the model per kind; a site sets each kind to auto, check or manual, and the applied rules are pinned in policy.lock
date: 2026-11-26
status: accepted
---

# Implicit flows derive from the model per kind; a site sets each kind to auto, check or manual, and the applied rules are pinned in policy.lock

## Context

A mechanism implies reachability: a pool's clients need their DHCP server, the metrics
server its targets, a proxy its upstreams. A site that writes each such flow by hand can
forget one a mechanism needs. Rules the product derives, in turn, change with a release,
and a repin must show the site what it changes in the applied rules before any converge.
Home text: `doc/model/policy.md`, "Implicit flows", "Policy modes" and "policy.lock".

## Decision

- The model derives implicit flows by kind (`derived.KINDS`; the target forms are the
  policy page's "Targets"). Each is an `allow` of order class `normal`, carries its kind as
  its origin and is narrowed to the providers, endpoints and segments it needs.
- A kind's mode is `auto` (rendered), `check` (not rendered; one finding per flow, naming
  the row that would admit it) or `manual` (not rendered; one finding per kind). The
  product default for every kind is `auto`; site.yml `policy` sets a mode for all kinds or
  per kind. The kinds whose rules no declared flow can state, or that the site already
  states, are always `auto` (`derived.FIXED_KINDS`).
- A declared allow that holds an implicit flow takes its place; a declared deny is matched
  before any implicit allow; policy.yml `implicit_off` removes one implicit flow by name.
  Nothing else changes an implicit flow.
- Load refuses only a declared flow that carries a derived flow's name (and, in site.yml,
  an unknown kind or mode or a fixed kind set otherwise). A declared flow equal to or
  within an implicit one, a deny that blocks all of an applied one, an `implicit_off` name
  no flow carries and an accepted row whose implicit flow is gone are check findings.
- For a kind in `check` or `manual` the model proposes, per flow not applied, the
  policy.yml row `explicit-<flow>` that admits it; `fundament flows` writes these to
  `policy.proposed.yml`, which the loader never reads, and `fundament flows --accept`
  moves chosen rows into policy.yml as hand rows.
- `policy.lock` is the applied rule set as sorted lines, generated and tracked in the
  site. A lock that differs from the model, or none, is a `fundament check` finding, never
  a converge refusal. It holds host lines only for hosts on which a role writes the
  firewall; a converged host that flows reach and no role firewalls is a finding.

## Consequences

- At a repin, `fundament flows` shows per host what the release adds, removes or widens
  in the applied rules; the site reviews it, runs `fundament flows --apply` and commits
  the lock with the pin.
- A site can still leave a needed flow out (a mode, `implicit_off`, a deny), but never
  silently: each shows as a finding.
- `derived.all_flows` is the model's statement of what reaches what, every implicit flow
  kept whatever its state. `derived.rendered_flows` leaves out those not applied; the
  host and appliance rule sets, `connection`, the Aerleon export, the lock and
  `fundament doc` read it.
- A source host (of a class, a group or named) admits only its addresses that can reach
  the flow's destinations: one on a segment without a gateway row and without a
  destination of the flow is left out, a tunnel or public segment's never.
  `destinations.flow_sources` is the one expansion the host and appliance rules, the
  atoms and the Aerleon export read.
- Implemented in `fundament_model.derived` (`implicit_flows`, `kind_mode`,
  `implicit_findings`, `proposed`), `fundament_model.relations` (`holds`, `proposal`),
  `fundament_model.policy_lock` (`lock_lines`, `lock_finding`) and
  `fundament_model.firewalls` (`firewall_role`, `firewall_findings`).
