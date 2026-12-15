---
id: release-pin-is-major-minor
title: A site pins the product's major.minor, a mismatch is refused, and the pin moves by hand
date: 2026-10-28
status: accepted
---

# A site pins the product's major.minor, a mismatch is refused, and the pin moves by hand

## Context

Another minor release may read a site field differently, run other roles or
need a value the site does not have. Home text: `doc/converge/index.md`, "The
release pin".

## Decision

`site.yml release` names the major.minor of the `fundament-cli` the site was
written and last checked against, quoted. `converge` and `play` refuse
another major.minor right after the load, before the store opens; `check`
lists it as a finding. Another patch of the same minor passes. Nothing moves
the pin but the operator, after reading the release's changes and adapting
the site; no flag accepts an older release.

## Consequences

- An upgrade is a deliberate site commit.
- An unquoted number is refused at load, since YAML reads `0.10` as `0.1`.
- Implemented in `fundament_cli.converge.release` (`pin_of`, `pin_refusal`)
  and the `site.yml` check in `fundament_model.loader`.

## Corrections

- 2026-12-15: the pin is the exact release, and another fundament state runs only where the run asks for it, with a warning; "another patch of the same minor passes" and "no flag accepts an older release" no longer hold. Superseded by [A site pins the exact release; another fundament state runs only when asked for, and warns](a-site-pins-the-exact-release-another-fundament-state-runs-only-when-asked-for-and-warns.md), proposed that day.
