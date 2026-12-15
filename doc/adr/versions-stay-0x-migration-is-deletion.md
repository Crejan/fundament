---
id: versions-stay-0x-migration-is-deletion
title: Versions stay 0.x until the first release, and a migration deletes what it replaces
date: 2026-11-24
status: accepted
---

# Versions stay 0.x until the first release, and a migration deletes what it replaces

## Context

Before the first release no site depends on an older behaviour that a
compatibility layer would preserve, and a version bump per change carries no
information. Home text: `CLAUDE.md`, "How the work runs";
`.claude/rules/house-style.md`, "Versions" and "Migration is deletion".

## Decision

One version per package, read through `importlib.metadata`, 0.x and not
bumped per change until the first release. A change that replaces something
deletes it: no compatibility layer, no flag for old behaviour.

## Consequences

- A site follows the product by its release pin and adapts at the move.
- Implemented where versions are read: `fundament_cli.converge.release`
  (`installed`, `versions`) and the package `__init__` modules.

## Corrections

- 2026-12-15: the sentence of the decision that gives each package a version of its own, not bumped per change, is superseded by [One version for the product, moved by a release](one-version-for-the-product-moved-by-a-release.md), proposed that day.
