# example-two

## What this site is

An invented second lab, independent of `example`, run by its own administrator. Two
hypervisors and a storage server stand in its room; its own CA signs the hosts' certificates, a
mesh overlay from the provider `overlay` connects the members, and backups go to the remote ZFS
host `far-box`. It runs the directory, file shares, desktops and monitoring under example.net.

## Basics

Run from the repository's root; `example-two` is this directory.

- Read the docs: `fundament doc example-two --serve`, then open the address it prints; Ctrl-C
  ends it.
- After every edit: `fundament check example-two`, then `fundament flows --site example-two`.
- The secret slots the model derives: `fundament secret example-two slots`.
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
- `fundament check example-two`: the findings as they are now.
- `handover.md` in `doc/`: contacts, contracts, custodians, where the controller's state lives.
