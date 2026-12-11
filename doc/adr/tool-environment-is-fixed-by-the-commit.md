---
id: tool-environment-is-fixed-by-the-commit
title: The installed tool takes its Python dependencies at the versions the commit's uv.lock names
date: 2026-12-11
status: accepted
---

# The installed tool takes its Python dependencies at the versions the commit's uv.lock names

## Context

`make install` builds the product's wheels and gives them to `uv tool install`, which reads no
lock: it resolves every public dependency from the package index, at that moment, as the newest
that fits the ranges of the packages' `pyproject.toml`. So one commit installs different code on
different days, on a controller too, and the tool that opens the secret store runs versions no
test of that commit ran. Home text: [../operate/install-release.md](../operate/install-release.md#build-and-install).
The accepted record
[controller-keeps-its-tools-under-homebrews-prefix](controller-keeps-its-tools-under-homebrews-prefix.md)
names this among its further limits ("resolved at install and not from a lock"); it describes the
state and decides nothing about it.

Measured on 2026-12-11, an install of commit `6840c7be` with uv 0.13.5 and CPython 3.14.9:

- 47 packages, five of them the product's wheels and 42 from the index.
- 18 of the 42 differed from `uv.lock`, the versions the tests run. Among them `ansible-core`
  2.22.1 (locked 2.21.5), `cryptography` 51.0.1 (locked 50.0.2), `google-api-core` 2.46.1
  (locked 2.44.0) and `zensical` 0.1.6 (locked 0.1.2).
- The test suite run on the installed versions passed (4609 passed, 21 skipped). No converge on
  a real site was run on them here.

The rest of what a release carries is already fixed by the commit: the build backend comes from
the locked `.venv` (`--no-build-isolation`), the external collections have exact versions in
`collections/requirements.lock.json`, and the environments the product builds on hosts are synced
from tracked locks (the host kit, [one-host-kit-per-host](one-host-kit-per-host.md); the booking
and place environments).

## Decision

Accepted on 2026-12-11 by the mayor, option A, as working out two rules that already hold: the
landing check's test run is the review of what is installed, and an install on a controller
fetches nothing the commit does not name. Option B (hashes verified, an installer of our own) is
not taken now: the files are taken at the index's word, the same limit the accepted record on
Homebrew's tools names. It stays the stricter way, the operator's to ask for.

The commit fixes the Python packages of the installed tool.

- **`uv.lock` is the one home.** `make wheels` exports it into `dist/constraints.txt`
  (`uv export --frozen --all-packages --all-extras --no-dev --no-emit-workspace`), and
  `make install` and the install from a copied `dist/` pass it to `uv tool install
  --constraints`. No second lock is tracked, and the generated file is not tracked either.
- **No hash check.** uv 0.13.5 `tool install` ignores the hashes of a constraints file, so the
  versions are fixed and the files are taken at the index's word.
- **Refresh.** `uv lock --upgrade` (or `--upgrade-package <name>`), then `make booking/lock`,
  as work of its own that an agent does on a bead of the mayor's, landed by the test run like any
  change. The mayor asks for one for a known vulnerability, a fix or feature the product needs,
  and once before a release.
- **Not fixed:** the interpreter's patch release (`.python-version` names the minor) and `uv`
  itself, both the machine's own.

Tried on 2026-12-11 in a scratch tool directory: with the exported file all 47 installed packages
had the versions of `uv.lock`.

### Options

| Option | What the commit fixes | Cost |
|---|---|---|
| A, taken: constraints exported from `uv.lock` | every version, the tested one | a line in `wheels`, a line in `install`, the install page |
| B: A with the hashes verified | every version and the files' bytes | `uv tool install` gives way to a `uv venv`, `uv pip install --require-hashes` (which refused a wrong hash in the same trial), the own wheels with `--no-deps` and a link on `PATH`: an installer of our own, and what reads the tool's directory moves with it |
| C: `--exclude-newer` with the commit's date | the newest of that day | one option, no file; installs what no test ran wherever the lock is older than the commit |
| D: exact or capped ranges in `pyproject.toml` | the direct dependencies only | the transitive ones still move; two places to refresh |
| E: as today | the product's own packages | none; one commit, different code |

A is taken: it is the form the booking host already has, "the tested environment", at the
price of two lines. B guards against an index that serves other bytes under a locked version, a
risk the product also takes with Homebrew's packages
([the record above](controller-keeps-its-tools-under-homebrews-prefix.md)).

## Consequences

- One commit installs one set of Python packages, and it is the set the landing check ran.
- No dependency moves by itself: a security fix reaches a controller only after a refresh has
  landed and the operator has installed it. Nothing here watches for the need.
- A controller that holds a newer version than the lock is taken back to the locked one at its
  next install (on the day of the measurement, `ansible-core` 2.22.1 to 2.21.5). No refresh
  precedes the first install under this rule: the installed versions become the tested ones.
- The sentence of the Homebrew record on dependencies "resolved at install and not from a lock"
  is wrong from here on and has an entry under its `## Corrections`.
