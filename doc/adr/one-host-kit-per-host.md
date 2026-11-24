---
id: one-host-kit-per-host
title: Host programs run in one pinned Python environment per host; only its prefix is an input
date: 2026-10-26
status: accepted
---

# Host programs run in one pinned Python environment per host; only its prefix is an input

## Context

A program on the distribution's interpreter changes what it imports with a
distribution upgrade. Home text: `.claude/rules/host-runtime.md`, which this
ADR does not restate; `doc/linux.md`, "host_kit".

## Decision

A role builds one environment per host under a local prefix from a lock: an
exact interpreter patch, the host core library and the host programs as entry
points. It is built at converge, beside the live one, proved by a self-test,
then switched to. Product names in it are fixed; the prefix and mirrors are
inputs.

## Consequences

- A unit names the materialised binary; no resolver runs at service start.
- Every host publishes the build it runs.
- A release without the kit wheel is refused before any play.
- Implemented in `collections/ansible_collections/fundament/linux/roles/host_kit/`
  and `fundament_cli.converge.release.kit_refusals`.
