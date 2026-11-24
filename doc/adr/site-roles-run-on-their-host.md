---
id: site-roles-run-on-their-host
title: A site role runs on the host it configures, in a child run, ansible.builtin only, behind an allow-list
date: 2026-10-30
status: accepted
---

# A site role runs on the host it configures, in a child run, ansible.builtin only, behind an allow-list

## Context

A site needs roles of its own, but site Jinja in the controller process would
run beside the secret store. Recorded in commit 700ecc7; home text:
`doc/model/site-roles.md`; `doc/linux.md`, "site_role".

## Decision

A site role runs through the product role `fundament.linux.site_role` on the
host it configures (for a play target, on its carrier against the target over
ssh); the controller child never loads it. It uses `ansible.builtin` only,
reads no model and no lookup, and takes values through params, bindings and
its class's secrets. Before a run the runner checks the site's whole roles
tree against an allow-list of paths and surface forms, under one deadline.

## Consequences

- A site role is root on its host and reaches nothing else: not the store,
  the run directory, the agent or another host's variables.
- No site row may name the runner role (`fundament_model.entities.RUNNER_ROLES`).
- Every site YAML goes through one bounded reader (`fundament_model.yamlio`).
- Implemented in `fundament_model.site_roles` (`tree_problems`,
  `site_role_problems`) and
  `collections/ansible_collections/fundament/linux/roles/site_role/`.
