---
id: release-carries-the-product-docs
title: The CLI wheel carries the product's hand-written docs, and every site's doc tree copies them
date: 2026-11-26
status: proposed
---

# The CLI wheel carries the product's hand-written docs, and every site's doc tree copies them

## Context

A site with the installed release has no product checkout, so `fundament doc`
had no concept page and no operator's guide to link. Publishing the pages at
an address would show another release's pages than the pinned one. Home text:
`doc/converge/index.md`, "What the release carries". Extends
[release-carries-every-collection](release-carries-every-collection.md).

## Decision

The `fundament-cli` wheel ships `doc/` without `generated/` and
`model/README.md` as package data, beside the collections. `fundament doc`
copies them under `product/` in every tree, with links into `doc/generated/`
pointed at the tree's own reference.

## Consequences

- A site's handbook links the pages of the release it runs.
- The wheel grows by about 0.4 MB.
- Implemented in `python/cli/hatch_build.py`, `fundament_cli.converge.release`
  (`doc_root`) and `fundament_cli.doc` (`product_docs`).
