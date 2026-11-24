---
id: site-is-its-own-repository
title: A site is a separate repository pinned to a release, and the product names no site
date: 2026-11-24
status: proposed
---

# A site is a separate repository pinned to a release, and the product names no site

## Context

One product serves several sites. A site's names and values inside the
product would make every other site inherit them and leak one customer's
facts to the next. Home text: `CLAUDE.md`, "What this is", and
`.claude/rules/site-neutral.md`, which this ADR does not restate.

## Decision

A site is its own repository: the model data, the secrets binding and its
documentation, pinned to a fundament release. The product holds no customer,
site or person name and no customer value in any form; where a source has a
name, the product has a model entity, a role input or a neutral example.

## Consequences

- The product's only sites are the invented fixtures under
  `tests/model/fixtures/sites/`; examples use reserved names and documentation
  prefixes.
- Every reader takes a site directory: `fundament_model.loader.load_site`.
- The pin is its own decision (`release-pin-is-major-minor`).
- A token check run from outside the product enforces neutrality on every
  write and commit; a hit is fixed by renaming, never by editing the list.
