# example-hosted

## What this site is

An invented office whose people live in a hosted workspace directory: hosts read the
provider's LDAP, web services sign in at the provider's issuer, and no directory server runs
here. Its desks and the docs host stand on the office segment, from which the controller runs
too.

## Basics

Run from the repository's root; `example-hosted` is this directory.

- Read the docs: `fundament doc example-hosted --serve`, then open the address it prints;
  Ctrl-C ends it.
- After every edit: `fundament check example-hosted`, then
  `fundament flows --site example-hosted`.
- The secret slots the model derives: `fundament secret example-hosted slots`.
- `fundament converge`, `fundament play` and `fundament secret` (other than `slots`) are the
  operator's: an agent writes the operator the exact commands and runs none of them.
- In this directory, `make doc`, `make check` and `make slots` run the same; `make init`, the
  operator's, says whether this controller is ready for the site and what is missing.

## Where things are

- The model: `site.yml` and the files beside it (`segments.yml`, `hosts/`, `attachments/`,
  `services.yml`, `policy.yml`, `identity.yml` and the others); the site's own catalogue rows
  in `catalogue/`.
- `doc/`: `handover.md`, `by-hand.md`, `decisions.md`, `secrets-sources.md`.
- `acknowledged.yml`: the check lines the site has read and accepts, each with its reason.
- `policy.lock`: the applied rule set, as `fundament flows --apply` writes it.
- `Makefile`: the release's site Makefile, unchanged.

## Where state lives instead

- The generated handbook (`fundament doc`): hosts, services, flows, secrets, findings, the
  release pin.
- `fundament check example-hosted`: the findings as they are now.
- `handover.md` in `doc/`: contacts, contracts, custodians, where the controller's state lives.
