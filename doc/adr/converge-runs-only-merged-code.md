---
id: converge-runs-only-merged-code
title: The converge runs only committed code from a clean checkout on main, never agent-written code
date: 2026-10-28
status: proposed
---

# The converge runs only committed code from a clean checkout on main, never agent-written code

## Context

Nothing in the store tells an agent from a person: whoever runs a converge
reads every secret. On a controller that also runs agents, the process that
holds the store must not run what an agent wrote. Home text:
`doc/secret-store/index.md`, "Boundary 2: the converge"; `doc/converge/index.md`,
"The boundary"; `README.md`.

## Decision

Before the store opens, the site and product checkouts must be real paths
outside any agent worktree, on `refs/heads/main`, with no changed, untracked
or hidden file, no replace ref, graft or filter driver. HEAD is read before
and after the check and must be one commit. The run reads a snapshot of that
commit's site subtree, exported from raw blobs, never the working tree.

## Consequences

- An edit, commit or ignored file after the check never reaches the run.
- Agent work reaches a converge only after the operator merged it to main.
- It is a guard, not a proof: HEAD is checked by name.
- Implemented in `fundament_cli.converge.boundary` (`checkout_refusal`,
  `checked_commit`) and `fundament_cli.converge.snapshot.export_site`.
