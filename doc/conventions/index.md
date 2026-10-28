# Documentation conventions

`doc/` is the mechanism documentation of the product, written only by the
`fundament:docs` agent. This page is the rule every other page follows.

## What a page holds

- How a module works: what it derives from which model entities, in what
  order, which assumption is load-bearing, what breaks when a piece is
  missing, what a site repository must provide.
- No values. A value is cited by the variable, role input, model attribute
  or program that holds it; the code is its home.
- Every fact has one home. A second mention links to the first by path and
  anchor. Nothing restates `CLAUDE.md`, a rule under `.claude/rules/` or a
  tool docstring; the page points there.
- Nothing of a site: no runbook, incident, hardware or value of a
  customer. Examples use the documentation ranges (`example.org`,
  `192.0.2.0/24`, `2001:db8::/32`) and an obviously invented fixture site.

## Layout

- `doc/conventions/` - this page.
- `doc/decisions/` - one record per agent branch,
  `<YYYY-MM-DD>-<slug>.md`, dated by the day the record is written and
  named by the branch slug (`agent/<slug>`). A stack of branches is one
  record.
- `doc/<module>/` - one directory per module, `index.md` first, once the
  module exists; one further page per unit of the module beside it
  (`doc/host/kit.md`). A module page ends with `What a site provides` and
  `What the operator still verifies` where it has any: the site's
  obligations, then what has not run outside the agent sandbox, written
  generically.

## Decision records

A record states each decision in its final form with its reason: what was
chosen, why, and what it replaces. Not the deliberation, not the review
rounds, not the order the work happened in. Sections, in this order:

1. `Change` - the branch in one line.
2. `Decisions` - a numbered list; each entry is outcome, reason, and the
   home of the mechanism it describes.
3. `Consequences` - what an operator or agent now does differently.
4. `Open` - what was not verified, and every disagreement between the
   handoff and the diff, left for the operator.

A record already on `develop` is never rewritten; a later record that
revises an entry names it as `<file>#<entry>`.

## Style

English, ASCII hyphens, terse. Every command in a fence. Links by path and
anchor, never by line number. House style: `.claude/rules/house-style.md`.
