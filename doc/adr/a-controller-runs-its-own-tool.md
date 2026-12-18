---
id: a-controller-runs-its-own-tool
title: A controller runs its own tool, so the commands that open the store, converge or play refuse a tool another account can replace
date: 2026-12-18
status: proposed
---

# A controller runs its own tool, so the commands that open the store, converge or play refuse a tool another account can replace

## Context

[The control runs in an account of its own](control-runs-on-the-operators-mac-in-an-account-of-its-own.md),
and its separation from the operator's account rests on the controller running its own programs.
The accepted record
[controller-keeps-its-tools-under-homebrews-prefix](controller-keeps-its-tools-under-homebrews-prefix.md)
sets the run's `PATH` to the controller's own and makes `fundament controller check` name every
program with where it was found.

In the operator's run of 2026-12-18 a shell of the controller account, entered with
`sudo -u <account> -H -i`, ran the bare `fundament` of the account the operator came from: `sudo`
on macOS keeps the caller's `PATH` (it has no `secure_path`), the login shell kept it, so the
caller's `~/.local/bin` came first, and the play printed the caller's interpreter under that
home. `HOME` was the controller's, so store and state were the controller's. Both tools were the
same release from the same verified wheels, so that run did no harm. But a tool that lies in
another account's home can be replaced by that account, and it then runs with the controller's
store open. The check already finds this (`tool fundament`: `programs.changeable` reports an
entry another account owns); nothing refused the run.

## Decision

Proposed by the mayor's brief of 2026-12-18; to be accepted by the mayor.

**The property.** A command that opens the store, converges or plays runs only on a tool this
account owns or root owns, and no directory on the way to it can be changed by another account.

**What "own" means.** The running tool is three paths: the `fundament` executable as invoked
(`sys.argv[0]`; where that is not named `fundament`, the one beside the interpreter), the
interpreter that runs it (`sys.executable`) and the directory of the product's code. Each, links
followed to where the target lies, passes `programs.changeable`: every entry from `/` to it is
owned by this account or root, and none is writable by every account, or by a group with a
member other than this account and root. A sticky directory is looked at entry by entry. This is
the mechanism `fundament controller check` already runs on every program and on `PATH`; the
refusal is the same function, not a second one (`programs.own_tool_refusal`).

**Where it is checked.** In the dispatcher (`fundament_cli.main`), after the command is known and
before the command loads, so before the site, the settings or the store are read. `fundament iso`
checks itself, its own script `fundament-iso` being one more way in.

**What is refused.** From the code, by what the command does:

| Command | Does | Refused |
|---|---|---|
| `converge`, `play` | converge or play | yes |
| `secret`, `person`, `ssh`, `cp`, `adopt`, `boot`, `iso build` | open the store | yes |
| `part` | converges and plays, and `pack` opens the store | yes |
| `ca list`, `ca revoke` | play | yes |
| `controller rename-site`, `controller import-known-hosts` | move the store and the run state; write the converge's trust | yes |
| `ca client-config`, `controller check` | read the model, or only look (no store, no secret value) | no |
| `check`, `flows`, `query`, `doc`, `overview`, `clients`, `ssh-config`, `names`, `discover`, `iso usb`, `--version`, `-h` | open no store | no |

`controller check` is what says why: `tool fundament` (and `tool fundament on PATH` where the bare
name finds another tool) is a finding, whose fix is the account's own `PATH` and `command -v
fundament`. Only a refusal stops anything; the check warns by its finding and its exit 1.

**What is not refused.**

- A tool under the same user's home, wherever (the guest's `.cache` of a checkout, CI's tools
  directory): its owner is the running account.
- A root-owned system install.
- A link in `~/.local/bin` to a tool elsewhere in the same home (uv's layout): the link is judged
  where it leads.
- What lies under `/opt/homebrew` and only administrator accounts can change: the accepted limit
  of the record above, as for every program.

A link that leaves the home is judged where it leads: into another account's home it is refused,
into a root-owned directory it passes.

**Not checked.** Access control lists are not read (as everywhere in `programs`); the files inside
the tool's directories are not walked, only the entries on the way to them, so a package file of
the tool's environment that is writable by another account while its directory is not is not
found. The check reads POSIX owners and mode bits; a platform without them (not one the product
runs a controller on) is not covered. A path that cannot be looked at is a refusal: who changes it
is unknown.

## Consequences

- A shell that kept the caller's `PATH` stops at its first command that matters, with the path of
  the tool and the account that owns it, and the fix; `fundament check` and `--version` still
  run, so the shell can be diagnosed in place.
- A root session that runs a user's tool is refused too (root is the running account; the user is
  another).
- A test or a script that calls the commands in-process runs on the interpreter of the checkout's
  environment; it passes where that environment is the running account's own, as on the guest and
  in CI.
- The record
  [controller-keeps-its-tools-under-homebrews-prefix](controller-keeps-its-tools-under-homebrews-prefix.md)
  holds: this adds a refusal for the product's own tool and no new limit.
