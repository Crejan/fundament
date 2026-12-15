---
id: a-site-pins-the-exact-release-another-fundament-state-runs-only-when-asked-for-and-warns
title: A site pins the exact release; another fundament state runs only when asked for, and warns
date: 2026-12-15
status: proposed
---

# A site pins the exact release; another fundament state runs only when asked for, and warns

## Context

The product has one version and a release is a tag on `main`
([one-version-for-the-product-moved-by-a-release](one-version-for-the-product-moved-by-a-release.md)),
so a site can pin what it runs on exactly. The operator decided on 2026-12-15 that the exact
pin applies to site releases only: experimentally, one must also be able to run the site with
other fundament states, and fundament then warns. This replaces the pin of
[release-pin-is-major-minor](release-pin-is-major-minor.md).

## Decision

- `site.yml release` names the exact release, quoted, three numbers (`"0.7.0"`). The load
  refuses another shape (a major.minor, an unquoted number) and says what to write.
- Every verb that opens the store or reaches a host runs only where the installed tool is that
  release: the version equals the pin, and the build is a release (the tag `v<version>` on the
  commit it was built from, no changed files). Else the run is refused before the store opens,
  naming the pin, the installed version and commit, why, and the option below.
- `fundament --other-release <command> ...` runs it all the same. The option is of the run,
  never a field of the site, so nothing experimental stays committed. It warns: the same line
  is the first and the last line of the run, a line of the run's report and of its
  `ansible.log`. It changes nothing else: the boundary on committed code of `main`, the store
  and the checks hold.
- `fundament check` never refuses for it: it lists the difference as its `release:` line, with
  the same facts.

## Consequences

- A run on another fundament state is deliberate and stays visible afterwards.
- A site's pin moves with every release, patch releases included; the repin is the site's
  commit as before ([../operate/repin.md](../operate/repin.md)).
- Implemented in `fundament_cli.converge.release` (`pin_difference`, `pin_refusal`,
  `pin_warning`), the dispatcher of `fundament` and the `site.yml` check in
  `fundament_model.loader`.
