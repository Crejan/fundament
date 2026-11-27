# example

## What this site is

The invented lab of the example group, run by its administrators for the group's
researchers and guests. It stands in one server room behind its own firewall, with a hypervisor,
a storage server and desks on the floor; booked compute comes from the cloud provider `cloudy`,
backups go to the offsite box `vault-box`. It runs the directory and sign-in, file shares,
remote desktops, monitoring and the public web pages under example.org.

## Basics

Run from the repository's root; `example` is this directory.

- Read the docs: `fundament doc example --serve`, then open the address it prints; Ctrl-C
  ends it.
- After every edit: `fundament check example`, then `fundament flows --site example`.
- The secret slots the model derives: `fundament secret example slots`.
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
- The site's own roles: `collections/`.

## Where state lives instead

- The generated handbook (`fundament doc`): hosts, services, flows, secrets, findings, the
  release pin.
- `fundament check example`: the findings as they are now.
- `handover.md` in `doc/`: contacts, contracts, custodians, where the controller's state lives.
