---
id: one-fundament-command
title: One operator command, fundament, dispatches over an entry-point group
date: 2026-10-27
status: accepted
---

# One operator command, fundament, dispatches over an entry-point group

## Context

Separate programs per package would each migrate under a new name once the
operator's tools grow together. Home text: `doc/secret-store/cli.md`, "The
`fundament` command"; `doc/converge/index.md`, "The commands".

## Decision

The distribution `fundament-cli` installs one script, `fundament`, a
dispatcher over the entry-point group `fundament.commands`. A package
registers a command as a callable taking the remaining argv and returning an
exit code; it owns its parser and exit codes. A verb that works on a site
takes the site directory as its first positional argument; omitted, it is the
nearest directory at or above the working directory that holds `site.yml`.

## Consequences

- `fundament secret`, `fundament converge`, `fundament check` and the others
  come from whichever packages are installed.
- Programs that are not operator commands (host programs, the catalogue
  builder, a service's own daemon) keep their own scripts.
- Implemented in `fundament_cli.main` over `GROUP`, with the group in
  `python/cli/pyproject.toml` and the packages that register into it.

## Corrections

- 2026-12-03: the sentence of the decision that makes the site directory the first positional argument of a verb is superseded by [The site is named by the option --site, never by a positional](site-is-named-by-an-option.md), accepted by the operator on that day.
