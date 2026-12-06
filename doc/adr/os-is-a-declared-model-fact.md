---
id: os-is-a-declared-model-fact
title: The OS is a declared model fact; rows select by family and a gate proves model and host agree
date: 2026-11-02
status: accepted
---

# The OS is a declared model fact; rows select by family and a gate proves model and host agree

## Context

A profile row chosen for one OS and a branch inside a role taken for another
could disagree silently. Recorded in commit 9bc9574; home text:
`doc/model/catalogue.md`, "Operating systems", and `doc/converge/index.md`,
"The OS gate".

## Decision

Every managed host states `os: <key>`; nothing derives it, and the image
follows it. A product table says which families and releases the product
stands behind; a site's `catalogue/os.yml` adds its own. Profile rows select
by family. One assert per tier play refuses a host whose facts are not the
model's. Facts keep choosing inside a role.

## Consequences

- A host whose facts disagree with its `os` is refused at converge until the
  model is corrected.
- A site family runs a product row only by `like` or `also_runs`.
- Implemented in `fundament_model.query` (`os_of`, `os_like`), the catalogue's
  `_os` and `_validate_os`, and the gate in
  `collections/ansible_collections/fundament/core/playbooks/converge.yml`.

## Corrections

- 2026-12-06: the sentence of the decision that makes every managed host state `os` itself is superseded by [A site states its default OS once; a host without its own takes it](site-states-its-default-os.md), the operator's decision of that day.
