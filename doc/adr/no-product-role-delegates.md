---
id: no-product-role-delegates
title: A product role delegates only where its task cannot run on its target, never to a literal name; site CA signing runs in the controller process
date: 2026-10-28
status: proposed
---

# A product role delegates only where its task cannot run on its target, never to a literal name; site CA signing runs in the controller process

## Context

ansible-core resolves a delegate by inventory name, so a site host named like
the controller would answer for it, and a signing module that takes the CA
key as a file would put that key on a target. Home text:
`doc/converge/index.md`, "No delegation"; `doc/core.md`, "site_ca_sign".

## Decision

A product role delegates only where the task cannot run on its target: to the
reserved `localhost`, or to a host that a per-host input names, its value from
the site's model; never to a literal inventory name. A role that needs the
controller's files uses `fundament.core.controller_files`. Signing with the
site CA runs in the controller process with `cryptography`, the CA key read
from the store into memory and never written out.

A delegate named by an input is acceptable where a literal name is not: the
name comes from the model, the role reads only its inputs, and each such use
is listed and reviewed in one place. For the appliance roles the name is the
appliance's carrier, `bind_opnsense_bootstrap` binding the host's `reach`,
which the load checks names a host; or a per-host option the site writes on
the appliance (`opnsense_converge_delegate`, `opnsense_captive_portal_delegate`),
which no binding derives and the load refuses unless it is empty or names a
converged host of the site, while the binding points the API calls at the
appliance's management address. What remains: a wrong but existing host, so a
wrong `reach` watches the reboot from another host, and a wrong delegate option
runs the API calls, with the appliance's API key and secret, on another
converged host.

## Consequences

- The role-surface check refuses `delegate_to`, `local_action` and
  `delegate_facts`; each use is an exception with its reason in
  `fundament_model.rolesurface`, pinned by task digest (`EXCEPTIONS`: a BMC
  reached from the controller as `localhost`, a guest's run state read on its
  node) or, for the appliance roles, per role (`ROLE_EXCEPTIONS`).
- Implemented in
  `collections/ansible_collections/fundament/core/plugins/action/site_ca_sign.py`
  and `controller_files.py` beside it.
