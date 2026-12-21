# CLAUDE.md

Guidance for Claude Code agents working in this repository.

## What this is

fundament is model-driven provisioning for a site, generalised from one
working lab's provisioning repository: the same mechanisms, the site's names
and values out. Not a redesign. A mechanism is ported as it is and changed
only where a site name has to become an input or two sites need it
differently. A site is a separate repository: the model data, the secrets
binding and its documentation, pinned to a fundament release.

What stays as the base: the model package (site layout, loader, catalogue with
classes and the profile table, queries, bindings, the inventory projection), the
converge CLI and runner, the secret store, the host kit, and the collections
`fundament.core` (controller) and `fundament.linux` (host roles). The schema
follows the sites' data: an entity or field is added when a ported role or a
site's inventory needs it, never designed ahead.

## Layout

- `model/README.md` - the schema of the site model. No site data.
- `python/` - packages: `model` (loader, catalogue, queries; the product catalogue
  ships in it), `cli` (the converge runner, all collections in its wheel),
  `host` (the host core library and programs), `secret_store`. Each has its own
  `pyproject.toml`; the workspace root pins the dev environment.
- `collections/ansible_collections/fundament/<collection>/` - one namespace, one
  monorepo: `core`, `linux`, then one per domain. Every role has
  `meta/argument_specs.yml` and a README of a dozen lines (what it does, its
  inputs, its traps).
- `invariants/` - the properties that always hold, one file each with its check; read them, and
  propose a change as a question.
- `doc/` - `model/` the site file reference, `converge/` the operator's guide,
  `secret-store/`, one page per collection (`core.md`, `linux.md`, `network.md`).
- `doc/operate/` - the tasks of a site's administrator and of an agent working in a
  site; `index.md` is the task map, `build-site.md` the guide to which existing thing
  to use. A site task starts there, not at `doc/model/index.md`.
- `doc/generated/reference/catalogue/` (`make docs`) - every class, service type,
  profile, predicate, binding and flow kind with what it is for. Look there before
  designing. A new one that works out a decision of the operator is decided by the
  mayor and named in the mayor's report (a builder names it to the mayor at the
  hand-over, as a choice); one that sets direction is a question to the operator. Take
  care with a new word: choose a name that can be searched for, so that in doubt it
  can still be found and replaced later.
- `tests/` - contract tests, with fixture sites that name nobody.
- `tools/` - the programs make and the hooks run (the guard is `guard.py`), and the
  probes under `probe/`.
- `.claude/` - tracked: `skills/fundament/` the repository plugin (the builder, the
  guard hook) and `rules/`. `worktrees/` and `settings.local.json` are per-clone state.

## The rules that remain

- **A role reads its inputs and the host's facts**, never the model, `hostvars` or a
  site value. Every site token in a source becomes an input or a model-derived
  binding. `.claude/rules/model-first.md`.
- **Site neutral.** No customer name, host, person, domain or address, anywhere.
  `.claude/rules/site-neutral.md`.
- **Established tools over own code**, and simple code: delete what is unused first;
  small own code stays where a library would add weight.
- Style: `.claude/rules/house-style.md`. Programs on a host:
  `.claude/rules/host-runtime.md`.

## How the work runs

- The gates are `make check` and the token check; the token check is never relaxed. A landing
  and a builder's hand-over run `make check/landing`: every test but the slow groups whose area the
  change did not touch (`tools/landing.toml`), held to 90 seconds. `make check` is the full check:
  nightly on `agent/main` and at a candidate.
- One version for the product (the root `pyproject.toml`), 0.x, moved only by a release: a
  commit of its own, landed like any change, raises it to the number of the next release. A
  release is the tag `v<version>` on `main`, which the operator sets on the Mac with
  `make release` after a candidate passed `make check` (`doc/operate/release.md`); agents never
  tag. A change that asks something of a site writes its note into `doc/operate/repin.md` under
  the number the tree carries: those notes, by release, are the changelog a site reads.
- Verification is the acceptance site: it loads, then it converges; what breaks is
  fixed where it breaks.
- A test that breaks on an intended change and held only words or internals (a page compared
  byte for byte, a private function, the seams of a refactoring) is deleted, not repaired;
  a property it also held has its own test, named as the property.
- A mechanical port follows `doc/adr/port-not-redesign.md`; the report names what was
  relaxed.

The builder's report: what moved, what was relaxed, the inputs created, the model facts
needed.

## Working here

- **Everything runs through `make`.** The Makefile redirects the uv, Python-download and
  Ansible caches into `.cache/` of the checkout. `make help` is the ground truth.
- **`make check` and `make check/landing` run in a temporary directory of their own** and are
  red where the run leaves anything in it (`tools/leaves_nothing.py`). A killed run leaves its
  directory, which the next check in the checkout removes.
- **`$TMPDIR` is shared** between sessions. What you read back goes under the checkout's
  `.cache/` or the session scratchpad.
- **Shell.** `cd <path> && ...` per command, or `git -C <path>`; shell state does not
  persist.
- **Worktrees.** For the operator's own sandboxed session on the Mac: it runs neither
  `git worktree add` nor `remove` (it cannot write `.git/worktrees`). The workspace's
  `./cleanup --apply` removes finished worktrees. Teardown is not optional: the sandbox
  grows a deny rule per worktree and the shell stops starting past a dozen.
- **The root checkout** stays on `agent/main`. In that sandboxed session the sandbox
  protects its `.claude/`: a change to the plugin or the rules is made on a branch in a
  worktree.
- **The guard hook** (`tools/guard.py`) refuses every way of skipping the commit hooks
  (`--no-verify`, `commit -n`, a hooks path on the command line), any write to `main`, and
  in the root checkout every history move and every branch deletion or rename. In a Gas
  City session (`GC_SESSION_ID` set) it also refuses to create, move, delete or push a
  tag, a release branch (`release`, `release/...`, `release-...`) or `wip/*`: those are
  the operator's. Outside one it refuses `git push` and direct `git worktree` changes. A
  refusal is not a thing to work around. A hook that cannot run reports a non-blocking
  error: read it.
- **Docs check.** `make docs/check` builds `doc/generated` and lints the docs with docslint.
- **Tracker.** The handover and reports go into the bead's notes:
  `gc bd update <id> --append-notes "..."` (`--notes` would replace them).

## Setting up a clone

Accept the workspace trust dialog in this directory (the repository plugin loads only
after it), then `make sync` and `make check`.
