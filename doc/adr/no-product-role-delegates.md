---
id: no-product-role-delegates
title: No product role delegates by inventory name; site CA signing runs in the controller process
date: 2026-10-28
status: proposed
---

# No product role delegates by inventory name; site CA signing runs in the controller process

## Context

ansible-core resolves a delegate by inventory name, so a site host named like
the controller would answer for it, and a signing module that takes the CA
key as a file would put that key on a target. Home text:
`doc/converge/index.md`, "No delegation"; `doc/core.md`, "site_ca_sign".

## Decision

A product role does not delegate. A role that needs the controller's files
uses `fundament.core.controller_files`. Signing with the site CA runs in the
controller process with `cryptography`, the CA key read from the store into
memory and never written out.

## Consequences

- The role-surface check refuses `delegate_to`, `local_action` and
  `delegate_facts`; the few uses that remain (a BMC reached from the
  controller as the reserved `localhost`, a guest's run state read on its
  node) are exceptions pinned by digest with their reason in
  `fundament_model.rolesurface`.
- Implemented in
  `collections/ansible_collections/fundament/core/plugins/action/site_ca_sign.py`
  and `controller_files.py` beside it.
