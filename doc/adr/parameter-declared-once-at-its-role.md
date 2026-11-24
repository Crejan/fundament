---
id: parameter-declared-once-at-its-role
title: A parameter is declared once, at its role; the catalogue's roles.yml is built, never written
date: 2026-10-27
status: proposed
---

# A parameter is declared once, at its role; the catalogue's roles.yml is built, never written

## Context

A role's options declared in its argument specs and again in the model drift
apart. Home text: `doc/model/roles.md`, "A parameter is declared once, at its
role".

## Decision

A role declares its options in `meta/argument_specs.yml` and, for what Ansible
cannot say (URL, bound, secret), in `meta/fundament.yml`. There is no second
declaration in the model: the model's declaration form is generated from the
specs. The product's `catalogue/roles.yml` is built by `make catalogue/roles`
and untracked; a source checkout generates it in memory; a site's roles are
read at load from its own `collections/`.

## Consequences

- An option renamed in a role is renamed for the model at once.
- Every consumer that needs the file (tests, wheels) runs the target first.
- Implemented in `fundament_model.rolespecs` (`collect`, `render`, `main`) and
  `fundament_model.catalogue` (`_product_roles`, `_site_role_specs`); the file
  is listed in `.gitignore`.
