---
id: controller-account-has-programs-of-its-own
title: A run on the controller account starts only the system's programs and the account's own
date: 2026-12-07
status: proposed
---

# A run on the controller account starts only the system's programs and the account's own

## Context

[The control runs on the operator's Mac, in a user account of its own](control-runs-on-the-operators-mac-in-an-account-of-its-own.md)
counts on the programs of a run being out of reach of the operator's account. On the first Mac
they were not: `age`, `git-crypt` and `age-plugin-se` come from Homebrew's prefix, which the
operator's account owns and can write, and the `unlock` setting names a program there. Whoever
has that account changes one of them and gets the store's key at the next run, without root.

A run starts `fundament` and its Python, `git`, `git-crypt`, `age`, `ssh`, `ssh-agent`,
`ssh-add`, `rsync`. `ssh` and its kin are the system's. `age` publishes macOS binaries with
checksums and proofs and `age-plugin-se` a macOS archive; `git-crypt` publishes no macOS binary,
and Homebrew's build links a library of the same prefix, so a copy of the program alone would
not leave that prefix behind (the projects' release pages and Homebrew's formula data, read
2026-12-07).

## Decision

- **Nothing a run starts lies where another account than root and the controller can write it**,
  the program, its libraries and every directory on the way. The run's `PATH` is the
  controller's own, not the caller's.
- **The third-party programs come from a Homebrew of the controller account**, at a prefix of its
  own that is no longer in bytes than Homebrew's default, so that its binary packages can be used
  (<https://docs.brew.sh/Support-Tiers>, which calls custom prefixes new and perhaps not yet
  stable). The directory is made once with sudo and given to the account; the account installs
  and updates in it.
- **Python and uv are the account's own**: uv from that prefix, and an interpreter uv manages in
  the account's home, never one found in another account's prefix.
- **Where the binary packages do not work at such a prefix**, the programs come from MacPorts,
  whose prefix root owns. That is tried before it is chosen.

## Consequences

- At set-up, one command with sudo and some minutes of downloads. At every update, the operator
  updates two Homebrews; the controller's is updated as that account.
- A taken session of the operator's account can no longer change what a run starts without root.
  A taken session of the controller account can, as the accepted record says of the account's
  own files.
- Limits the pages must name: the operator's account is an administrator, so one deceived sudo is
  root and everything; its terminal sees what is typed and printed in a run; the set-up and the
  hand scripts are started from that account and its product checkout, whose commit the site pins
  but whose scripts are as that account has them; the packages are taken at Homebrew's word, and
  the Python dependencies at the package index's, resolved at install and not from a lock.
- Rejected, binaries by pinned checksum in the account's home: there is none for `git-crypt` on
  macOS, and building it is a build chain of ours.
- Rejected, copies into a directory root owns: with the library it is packaging of our own, taken
  from the prefix that is not trusted.
- Rejected, keeping Homebrew's shared prefix and naming it as a limit: the accepted record's
  separation of the two accounts would then hold only against reading files, not against a taken
  session.
- Not verified on a Mac: that the packages install at such a prefix without building from
  source, that the installed `git-crypt` loads nothing from the shared prefix, which interpreter
  the first installation took, and what MacPorts has built for the machine's macOS.
