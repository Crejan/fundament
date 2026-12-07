---
id: port-not-redesign
title: A mechanism is ported as it is and changed only where a site name must become an input
date: 2026-11-02
status: accepted
---

# A mechanism is ported as it is and changed only where a site name must become an input

## Context

fundament is generalised from one working lab's provisioning repository. A
per-step redesign of each mechanism cost more than it returned and produced
drift from what ran. Home text: `CLAUDE.md`, "What this is" and "How the work
runs".

## Decision

A mechanism moves as it is: tasks, handlers, templates, files and defaults.
It changes only where a site name has to become an input or a model-derived
binding, or where two sites need it differently. The schema follows the
sites' data: an entity or field is added when a ported role or a site's
inventory needs it, never ahead.

## Consequences

- A check that blocks a mechanical port (a surface digest, a load refusal for
  a case no site has) is relaxed in the same commit and named; the token check
  never is.
- Tests a port brings along move with it; none are written new unless a defect
  is found.
- Verification is the acceptance site: it loads, then it converges.
- Implemented as procedure, not code: the builder's brief in
  `.claude/skills/fundament/agents/builder.md`, "Porting a role".

## Corrections

- 2026-12-07: the context named `CLAUDE.md`, "How the work runs", as home text. That section
  was cut to what fundament adds to the workspace rules and no longer states these
  consequences. This record is their home; the section points here.
