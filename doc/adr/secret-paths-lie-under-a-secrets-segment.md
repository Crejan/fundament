---
id: secret-paths-lie-under-a-secrets-segment
title: Every path the secret store trusts lies below a secrets directory under the passwd home
date: 2026-10-27
status: accepted
---

# Every path the secret store trusts lies below a secrets directory under the passwd home

## Context

An agent sandbox on the same controller denies reads by path. The store is
safe from agents only where its paths are where that sandbox denies. Home
text: `doc/secret-store/index.md`, "Boundary 1: the path rule".

## Decision

A path the store trusts passes only when it is absolute and its own real
path, under the real passwd home (with `$HOME` unset or equal to it), spelled
as on disk in every existing component, and below home through a segment
named `secrets`. Any other path is `StoreDenied`.

## Consequences

- Held to it: the git-crypt checkout and its git dir, the controller settings
  file, the converge's settings file and socket directory.
- Run state and output hold no secret and lie outside the segment.
- The product repository has no directory named `secrets`.
- Implemented in `fundament_secrets.provider.outside_sandbox`.
