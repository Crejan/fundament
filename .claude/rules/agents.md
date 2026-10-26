# Ground rules for every agent

What `CLAUDE.md` says binds; this is the rest.

- **Scope.** You work in the worktree your brief names and nowhere else. A
  read-only agent writes only to its memory directory and to the output
  path its brief names. You never create a worktree, never touch `main`,
  never push; the guard hook refuses these, and a refusal is not a thing
  to work around.
- **Branches.** Your base and the integration target are `develop`; see
  `CLAUDE.md`, Branches and worktrees.
- **Shell.** `cd <worktree> && ...` in every command that needs it, or
  absolute paths and `git -C <path>`; never leave the shell in a
  subdirectory. Files you read back later go under `<worktree>/.cache/`
  (gitignored, private to the worktree), never under a generic name in
  `$TMPDIR`, which other sessions share. Everything that builds or tests
  runs through `make`.
- **Fix, do not file.** What you can fix inside your scope with the same
  confidence, you fix in the same commit and mention. What you cannot
  goes into your report with the evidence. There is no issue tracker to
  file into.
- **Report.** Your final message is the report: what you did, what you
  verified and how, what you could not verify, the doc handoff if you
  changed code. Nothing that a file you wrote already holds. Terse,
  English, ASCII hyphens, no padding, no closing summary.
- **Commits.** On your branch only, `<kind>(<area>): <what the change
  does>`, body with the why and the doc handoff. Commit finished work
  without asking; never amend a commit that is already on `develop` or `main`.
- **Memory.** Record decisions the operator made and facts you verified
  the hard way, so the next run does not ask again.
