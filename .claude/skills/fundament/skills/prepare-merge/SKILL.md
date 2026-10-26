---
name: prepare-merge
description: Consolidate a finished agent branch for review and integration into develop - squash the commits into as few as the change genuinely needs, rewrite the decision records so they state outcomes rather than the drafting path, bump the versions the change touches, and verify the tree is unchanged. Use when a branch is finished, or when asked to squash, tidy the history or prepare a branch for develop.
---

# Prepare a branch for integration into `develop`

The working history records how the work happened; `develop` should carry a
history that records what the change is: one commit per theme, so it can be
bisected or cherry-picked. Never merge, never push, never touch `develop`
or `main`: the orchestrator integrates after review, the operator merges
`develop` into `main`.

## 1. Ground truth

Work in the branch's worktree, never the repository root. If the branch is
stacked on another agent branch, resolve the stack down to `develop` and treat
it as one unit unless told otherwise.

```
git -C <worktree> log --oneline develop..HEAD
git -C <worktree> diff --stat develop..HEAD
git -C <worktree> rev-parse HEAD      # save: the tree must come out identical
```

## 2. Commit structure

Default to one commit. Split only where a reader of `develop` could say why
these are two changes: if reverting one alone would not make sense, it is
one commit. Being authored at different times or in different directories
is not a reason.

The message carries the why: what was missing or wrong, what the change
does, what was verified and how, and the doc handoff as its last section.

## 3. Decision records

A decision record under `doc/decisions/` states each decision in its final
form with its reason. Drop the deliberation: an approach tried and
reverted, the order the work happened in, a draft entry revised on the same
branch. Keep findings about the system that explain the design. One file
per branch; merge the files of a stack.

Records already on `develop` are never rewritten.

## 4. Versions

Every package under `python/` and every collection carries one version.
For each whose tree the diff touches in behaviour (code, templates,
defaults, argument specs; not tests or documentation alone), the version
must move on this branch: patch for a fix, minor for new behaviour, major
for a change a consumer's files or workflow do not survive. One bump per
branch, sized by the largest change.

```
git -C <worktree> diff --stat develop..HEAD -- <package dir>
```

## 5. Rewrite and verify

Soft reset to the merge base with `develop` and one fresh commit, or an interactive rebase,
whichever is less error-prone for the stack in hand. Then, without
exception:

```
git -C <worktree> diff <saved-tip> HEAD     # MUST be empty
make -C <worktree> check                    # MUST be green
```

A non-empty diff means the rewrite lost or added something: fix it, never
explain it away. `ansible-lint` needs the network for collections, so when
the sandbox refuses it, say so.

## 6. Report

- The final series, one line per commit.
- The tree-identity check, stated as passed.
- What was dropped from the decision records and what was kept, so the
  operator can object to a judgement rather than discover it.
- Versions touched, what each became and why that size, or why none.
- Check results.
- The final command, for the orchestrator: `make integrate/<slug>`; and
  any step the change needs after integration.
