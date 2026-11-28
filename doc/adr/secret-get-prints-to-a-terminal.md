---
id: secret-get-prints-to-a-terminal
title: fundament secret get --print shows a value only on a terminal, never in an agent session
date: 2026-11-27
status: accepted
---

# fundament secret get --print shows a value only on a terminal, never in an agent session

Extends [secret-paths-lie-under-a-secrets-segment](secret-paths-lie-under-a-secrets-segment.md):
the path rule is the boundary the new refusal reuses. No accepted ADR states the
plaintext rule; it stands in `doc/secret-store/cli.md`, "Rules".

## Context

The rule is "no value on argv, in a prompt or on stdout; `get --to-file` is the
one plaintext exit". It keeps a value off a stream that a script, a log or an
agent's captured output could hold. The cost showed when an operator wanted to
read one password: `get --to-file`, `cat`, `rm`. The file exists, with the
value, for the length of that detour.

## Decision

`fundament secret <site> get <ref> --print` writes the value to stdout when,
and only when:

- stdout is a terminal (`isatty`). Into a pipe or a file it is refused, exit 2,
  with one line naming `--to-file`.
- the process is not an agent session: the agent-session variable set to `1` is
  refused first, as `fundament ssh` refuses it; behind that stands the store's
  path rule, which an agent sandbox cannot read past.

`--print` and `--to-file` exclude each other. The one stderr line per call
stays as it is. The value is written exactly as the kind encodes it, with no
newline added, so a terminal prompt may follow on the same line; a value that
holds its own trailing newline keeps it.

`--clip` is left out. It needs `pbcopy` on macOS and a clipboard tool a
Linux controller often lacks; clearing after N seconds needs a detached process
that outlives the command; clipboard history tools keep the value regardless;
and it is a second plaintext exit to carry for a small gain over `--print`.
Added later if an operator asks, on its own ADR.

## Consequences

- `cli.md` Rules: the plaintext exits become `get --to-file` and `get --print`
  to a terminal; the stdout ban holds for every other path.
- An agent cannot print: the agent-session variable refuses it, and a pty it
  opens still finds no store. A person on a terminal can read a value, as before
  with `cat`.
- The terminal's scrollback holds the value. Clear it afterwards (`clear` and
  the terminal's own clear-scrollback); the command does not.
- A pty passes `isatty`, so the guard stops a capture by mistake, not a person
  who wants the value out; the same stance as the typed-back ref.
- Tests in the build: refused into a pipe, refused in an agent session, prints
  to a pty, refused together with `--to-file`.
