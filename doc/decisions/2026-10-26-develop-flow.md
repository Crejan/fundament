# develop as the integration branch

Branch `agent/develop-flow`. Layout and format: `../conventions/index.md`.

## Change

`develop` is the integration branch: agent branches start from it and
land on it through `make integrate/<slug>` after review; the operator
tests on `develop` and merges it into `main`; the guard protects `main` in
every checkout and the root checkout as a whole. Mechanism: `CLAUDE.md`,
"Branches and worktrees"; `tools/worktree.py` and `tools/guard.py`
docstrings.

## Decisions

1. **Two branches, two owners.** Agents and the orchestrator move
   `develop`; only the operator moves `main`, by merging `develop` from
   the root checkout outside agent sessions. Reason: integration tests run
   on `develop` before anything reaches `main`, so `main` is always the
   last state the operator tested.
2. **`develop` stays linear.** `integrate` rebases the branch onto
   `develop` and fast-forwards; no merge commits. Reason: one commit per
   theme can be bisected and cherry-picked; `prepare-merge` produces that
   one commit.
3. **Check after the rebase, not before.** `integrate` runs `make check`
   on the rebased tree and stops before the fast-forward when it fails.
   Reason: the check then certifies exactly the tree that lands on
   `develop`. The branch stays rebased on failure, so the fix is made on
   the tree that failed and the next `integrate` has nothing left to
   rebase. A rebase conflict is different: the rebase is aborted and the
   branch restored, because a half-rebased branch is not a thing an agent
   should inherit.
4. **One develop worktree, created by `integrate` only.** `develop` lives
   in `.claude/worktrees/develop` and nowhere else; `add`, `rm` and
   `integrate` refuse the slug `develop`. Reason: the root checkout is
   pinned to `main` and may never switch, so a fast-forward needs a
   second checkout of `develop`; one fixed path keeps it findable, and
   `add` would have made it an `agent/develop` branch.
5. **`develop` is created from `main` when missing**, by `add` and
   `integrate`, with one line on stderr. Reason: the first run after this
   branch reaches `main` has no `develop` yet; creating it silently would
   hide where `develop` started.
6. **`rm` counts a branch as merged against `develop`**, squashed or not.
   Reason: a branch is finished when `develop` holds its tree, and
   `prepare-merge` squashes, so a commit-based test would refuse every
   finished branch.
7. **`make check` runs `uv run --locked`.** Reason: without `--locked`, a
   stale `uv.lock` is rewritten during the check, so `integrate` would
   land a lock change nobody reviewed, or stop on a dirty tree it caused
   itself. The lock was re-locked on this branch because it had drifted
   (`fundament-model` 0.2.0).
8. **`main` is protected wherever it is checked out.** The guard refuses
   the verbs listed in its docstring in any checkout on `main`, every
   move of `HEAD` or `refs/heads/main` by `update-ref`, `symbolic-ref` or
   `branch -f/-d/-D/-m/-M main` from anywhere, and keeps refusing every
   listed git write in the root checkout. Reason: the root checkout was
   the only protected place before, and a second checkout of `main` was
   unguarded.
9. **`checkout` counts as a branch switch** with `-b`, `-B`, `--detach`,
   or a ref before a `--` that no path follows. Reason: restoring paths
   from a tree-ish is legitimate on `main` and must stay allowed; the
   guard tells the two apart by the arguments, not by refusing both.
10. **The guard is a tripwire, not a wall.** It follows `cd` segments,
    newline-split commands and `env`/`VAR=x` prefixes; it does not look
    into subshells or `sh -c`; a heredoc line that reads like a git
    command is inspected too. Reason: a false refusal on `main` costs one
    rerun, a missed command costs the operator a review; the sandbox and
    the operator's merge are the wall, and a parser that blocks on its
    own confusion wedges the session.

## Consequences

- The operator no longer merges agent branches. The orchestrator runs
  `make integrate/<slug>` after review; the operator tests on `develop`
  and merges `develop` into `main` from the root checkout.
- The guard rules of this branch are live only after that first merge:
  the hook runs the root checkout's `tools/guard.py`.
- The first `make worktree/<slug>/add` or `make integrate/<slug>` after
  the merge creates `develop` from `main`.
- `prepare-merge`, the reviewer and the docs agent diff against
  `develop`, not `main`.

## Open

- Not verified against the live repository; the tests run against fixture
  repositories only.
- `CLAUDE.md` says the guard refuses "any git write in the root checkout";
  the guard refuses the verbs its docstring lists. `git pull`, `git fetch`,
  `git tag` and `git branch <new>` pass there. Either the prose narrows or
  the list grows; the operator decides.
