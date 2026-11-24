---
id: established-tools-over-own-code
title: Established tools over own code; a missing tool is a refusal, never a fallback
date: 2026-10-29
status: accepted
---

# Established tools over own code; a missing tool is a refusal, never a fallback

## Context

Own code for keys, parsers, protocols and process handling had grown where a
widely used package or the host's own tool does the job, with no audience
reviewing it. Home text: `CLAUDE.md`, "The rules that remain", and
`.claude/rules/house-style.md`, "Dependencies"; the ruling is commit 82786e4.

## Decision

No self-written code where a widely used tool or package (the distribution's
packages, mainstream PyPI, a standard system tool) does the job. A missing
tool is a refusal naming its package, never a fallback to own code. The
governing principle is simple code: no code without a consumer, no library
heavier than the code it replaces. The standard library used as intended
stays.

## Consequences

- Key generation, SSH lines and certificate reads go through `cryptography`;
  the host kit stays without a third-party dependency.
- Small own code stays where a library would add weight; commit 82786e4 lists
  what was kept.
- Example of the refusal: the module
  `collections/ansible_collections/fundament/linux/plugins/modules/apt_sources.py`
  fails through `missing_required_lib` naming its two packages (`LIBRARIES`).
