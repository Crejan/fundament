---
id: release-carries-every-collection
title: The CLI wheel carries every collection, and the release root is the only collection path
date: 2026-10-28
status: accepted
---

# The CLI wheel carries every collection, and the release root is the only collection path

## Context

The process that runs Ansible holds the secret store. A collection or plugin
found on a path outside the release would load code nobody pinned. Home text:
`doc/converge/index.md`, "Hermetic Ansible" and "What the release carries";
`doc/core.md`.

## Decision

The `fundament-cli` wheel ships every collection: `fundament/*` and the
external ones `galaxy.yml` depends on, at the versions of
`collections/requirements.lock.json`. The runner generates `ansible.cfg` with
the release root as the only collection path, role, library and plugin paths
at a directory that never exists, one inventory source and vars plugins off.

## Consequences

- A controller needs nothing from Galaxy.
- A source checkout vendors the lock under `collections/` so it has one root
  too.
- A release missing a dependency or the host kit is refused before any store
  opens.
- Implemented in `fundament_cli.converge.release` (`collection_root`,
  `dependency_refusals`, `kit_refusals`, `role_refusals`) and
  `fundament_cli.converge.ansible_cfg.settings`.
