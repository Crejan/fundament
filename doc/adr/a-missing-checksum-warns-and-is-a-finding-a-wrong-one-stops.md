---
id: a-missing-checksum-warns-and-is-a-finding-a-wrong-one-stops
title: A missing checksum of a fetched artifact loads and warns everywhere and is a check finding; a wrong one always stops
date: 2026-12-22
status: accepted
---

# A missing checksum of a fetched artifact loads and warns everywhere and is a check finding; a wrong one always stops

Accepted by the operator on 2026-12-22.

## Context

[Every fetched artifact is pinned by a digest](../../invariants/every_fetched_artifact_is_pinned_by_digest.md)
was decided with the operator's words "wenn keine sha hinterlegt ist nur warnen". Its open point was
whether that also means a converge warns instead of stopping where a site names a version or URL of
its own without a checksum. Two roles of the checked installers stopped before their fetch (the chat
server's installer of another version, the remote desktop bundle of a site's own URL), three more
stopped on a missing digest too (the GPU driver's installer, the appliance bootstrap script, the
diagnostics package a site names), and the
image rows and the apt keys loaded in silence. The places were uneven.

## Decision

The operator's answer, as the mayor put it to them, option b: "everywhere, a missing checksum loads
and warns visibly; fundament check lists it as a finding; a wrong checksum always stops."

1. A checksum a site or an image row may leave out and does not state: the model loads, the host's
   converge goes on, and the task that fetches prints one warning line naming the artifact, that it
   is fetched unchecked, and where its checksum is stated.
2. `fundament check` lists one open finding per artifact and host or image row
   ([the finding](../model/findings.md#finding-unchecked-fetch)). It is not for `acknowledged.yml`
   by default; it is repaired by stating the digest.
3. A checksum that is wrong stops the task before anything of the artifact is used, in every place,
   in check mode where the role can know. A string that is no sha256 stops the run before its first
   change.
4. What the product pins itself, a digest in the repository (a role's default or its table), is never
   optional and is no finding.

## Consequences

- This loosens the five roles that stopped on a missing digest. The point of the invariant that held
  them (its Open section) is closed by this record.
- `make pins` no longer lists a fetch that warns where its checksum is missing; it still lists a
  fetch that has no checksum at all, and a git ref that is no commit.
