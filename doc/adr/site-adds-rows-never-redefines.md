---
id: site-adds-rows-never-redefines
title: A site adds catalogue rows under its own names and never redefines a product row
date: 2026-10-27
status: accepted
---

# A site adds catalogue rows under its own names and never redefines a product row

## Context

A site row that shadows a product row would let a product upgrade change
nothing on that site without anyone noticing. Home text:
`doc/model/catalogue.md`, "Two layers"; `model/README.md`, "Catalogue".

## Decision

The catalogue merges product first and the site on top. A site row named like
a product row (service type, class, hardware, role, cpu, profile) is refused
at load. A site class may imply product classes; the reverse cannot occur. A
site gives values for any class, product classes included.

## Consequences

- A product upgrade cannot be silently shadowed by a site.
- A site that needs a variant of a product row adds its own under another
  name.
- Implemented in `fundament_model.catalogue`: `_merge` (the refusal),
  `extend` and `load_catalogue` (the order).
