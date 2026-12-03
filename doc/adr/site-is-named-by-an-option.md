---
id: site-is-named-by-an-option
title: The site is named by the option --site, never by a positional
date: 2026-12-02
status: accepted
---

# The site is named by the option --site, never by a positional

Supersedes the sentence of [one-fundament-command.md](one-fundament-command.md) that makes
the site directory the first positional argument.

## Context

[one-fundament-command.md](one-fundament-command.md) decided that a verb that works on a site
takes the site directory as its first positional argument. Measured on 2026-12-02 over the
nineteen registered commands, six never followed it: `adopt`, `boot`, `discover`, `flows`,
`names` and `iso build` took `--site`; `person` and `ca` took the site after their verb;
`part` required `SITE_DIR/PART`; `secret` took both forms and a variable
(`FUNDAMENT_SITE_DIR`) that no site and no other command read. Three hand-written rules told a
site from a verb by the first word (`secret`, `controller`, `part`), so a site directory
spelled like a verb had to be written `./check`; seven commands overrode the parser's usage
with a string of their own, and the dispatcher's usage line was true of no command.

The operator asked for one form and decided on 2026-12-02: every command that works on a site
takes it as the option `--site DIR`, and none takes it as a positional.

## Decision

A command that works on a site takes `--site DIR`, accepted before or after a sub-verb. Its
value is a site directory, or `<site dir>/<part>` where the command takes a part; the part has
no option of its own. Omitted, the site is the nearest directory at or above the working
directory that holds `site.yml`, found by one function, `site_directory`, as before. One helper
adds the option to a parser, with one help text, for every command.

No positional names a site, no alias keeps the old form and no environment variable names a
site. A call in the old form is refused by the parser with the usage exit (2) and runs on no
site.

Not chosen: the positional on every command, as the earlier decision says. A position then
means one thing in no command: the host of `ssh`, the login of `person`, the ref of `secret`
and the playbook of `play` all follow it, and a first-word rule has to guess which one a
word is.

## Consequences

- The first-word rules, `FUNDAMENT_SITE_DIR` and the hand-written usage strings the parser
  says itself are deleted; the parser's own usage is the usage.
- The site's `Makefile`, its step lists and every page that spells a command change; a
  repinning site follows [../operate/repin.md](../operate/repin.md), "The site is named with
  --site".
- Inside the site directory no command names the site.
