---
id: a-release-is-built-once-and-the-tag-publishes-those-files
title: A release is built once and promoted; the tag publishes the files that were built and shown
date: 2026-12-21
status: proposed
---

# A release is built once and promoted; the tag publishes the files that were built and shown

Draft by the builder for the mayor, who brings it to the operator.

## Context

The operator's standing direction of 2026-12-21, for every release path of the city: a release is
built once and promoted, never built again. The artifact that was built and shown is the one the
tag publishes, bit for bit.

[a-release-carries-its-wheels-on-github-and-a-site-pins-their-checksum](a-release-carries-its-wheels-on-github-and-a-site-pins-their-checksum.md)
(accepted) has the release script build twice: a candidate build before the tag, which says `not a
release` and is shown and discarded, and the release's own build after the tag, whose files are
uploaded and whose checksum a site pins. The reason is `python/cli/hatch_build.py`: it records in
the CLI wheel whether the tag `v<version>` exists and on which commit, so a wheel built before the
tag differs from one built after it. The operator saw the first and published the second, and only
`fundament --version` was run on the second before the tag was pushed.

## Decision

The release script makes the annotated tag locally before the one build. That build records the
tag's commit, so its tool says `release v<version>`; it is built into the directory the files are
kept in, shown, and checksummed. The one question comes after it. On yes the tag is made again on
the same commit with the checksum of those files in its message and pushed, and those files are
uploaded. No build is made after the tag and none is discarded.

Where the run ends before the tag is pushed (a no, a stop, Ctrl-C), the script removes the local
tag it made in this run, never one that was there before and never a pushed one, and says so: a
tag left behind would make a later build call itself a release.

The hook that records the tag stays as it is. Rejected: taking the tag state out of the wheel into
a record beside it, so the same bytes are valid before and after the tag; it changes what a wheel
says of itself and buys nothing the local tag does not.

### Statements this changes

The accepted record's decision stands; two of its statements do not hold:

- "The wheels are the ones of the build that says `release v<version>`, made after the tag": the
  build is made once, with a local tag, before the tag is pushed.
- "The first of the two builds a release script makes ... is shown and discarded; the files that
  are published are those of the second": there is one build.

The checksum a site pins is the sha256 of the SHA256SUMS of the files that were built and shown.
[../operate/release.md](../operate/release.md) follows the new order.

## Consequences

- What the operator is shown (`fundament --version` of the built tool, the file list, the
  checksum) is of the files that are uploaded. A second build can no longer differ from the first.
- Nothing is tested on these files before the tag is pushed beyond `fundament --version`; the
  tests run on the tree in the guest. This record adds no test of the wheels.
- `main` is pushed before the question, as before; a no leaves `main` pushed and no tag.
