---
id: one-version-for-the-product-moved-by-a-release
title: One version for the product, moved by a release
date: 2026-12-15
status: proposed
---

# One version for the product, moved by a release

## Context

The packages carried versions of their own, none of them the product's, and the rule
"one version per package, not bumped per change" of
[versions-stay-0x-migration-is-deletion](versions-stay-0x-migration-is-deletion.md) gave
a site nothing to pin but a major.minor that no one moved on purpose. The operator decided
on 2026-12-15 that the product has one version and that a release is a tag on `main` that
the operator sets after a candidate passed its check.

## Decision

- One number is the product's version, the `version` of the root `pyproject.toml`. Every
  package under `python/` reads it from there at build (hatch's version source), and every
  collection's `galaxy.yml` carries it. A release raises it in a commit of its own, landed
  like any change; a tree between two releases carries the number of the release it is a
  candidate for.
- A release is the tag `v<version>` on `main`, set by the operator on the Mac. A build is
  that release only where the tag points exactly at the commit it was built from and the
  tree has no changed files; `fundament --version` says so, or says why the build is none.
- The middle number rises with a release that asks something of a site (model, findings,
  lock, a hand step), the last with one that asks nothing. 1.0 and the end of "migration is
  deletion" stay the operator's word for later.
- Nothing compares versions between the packages or between the collections: the wheels of
  one release are built and installed together, and a floor that only repeated history is
  gone.

This replaces "one version per package, not bumped per change" of
[versions-stay-0x-migration-is-deletion](versions-stay-0x-migration-is-deletion.md); its
second half, that a change which replaces something deletes it, stands.

## Consequences

- The version of a build says what it is, and `fundament --version` says whether it is a
  release: `fundament_cli.converge.release` (`why_not_release`, `identity`).
- A site pinning the exact release, and the experimental run against another state, are
  the next decisions' work and not recorded here.
