---
id: controller-keeps-its-tools-under-homebrews-prefix
title: The controller keeps its tools under Homebrew's shared prefix, and the record names the limit
date: 2026-12-08
status: accepted
---

# The controller keeps its tools under Homebrew's shared prefix, and the record names the limit

## Context

[The control runs on the operator's Mac, in a user account of its own](control-runs-on-the-operators-mac-in-an-account-of-its-own.md)
counts on the programs of a run being out of reach of the operator's account. On the first Mac
they were not: `age`, `git-crypt` and `age-plugin-se` come from Homebrew's prefix,
`/opt/homebrew`, which the operator's account owns and can write, and the `unlock` setting names
a program there.

A run starts `fundament` and its Python, `git`, `git-crypt`, `age`, `ssh`, `ssh-agent`,
`ssh-add`, `rsync`. `ssh` and its kin are the system's. `age` publishes macOS binaries with
checksums and proofs and `age-plugin-se` a macOS archive; `git-crypt` publishes no macOS binary,
and Homebrew's build links a library of the same prefix, so a copy of the program alone would
not leave that prefix behind (the projects' release pages and Homebrew's formula data, read
2026-12-07).

Asked was whether the controller account gets tools of its own instead: a) a Homebrew of its own
at a short prefix, b) MacPorts, or c) `/opt/homebrew` kept and the limit named in the record.

## Decision

The operator's answer of 2026-12-08, verbatim: "c. The operator, 2026-12-08: the controller keeps
the tools under /opt/homebrew; the record names the limit (a session of the operator's account
that changes /opt/homebrew reaches the store)."

- **The third-party programs come from `/opt/homebrew`**, installed and updated by the operator's
  account as before. The same holds for `uv`, and for an interpreter of that prefix that the
  controller's `fundament` runs on.
- **The run's `PATH` is the controller's own**, not the caller's: the account's `~/.local/bin`,
  the system's directories, then Homebrew's.
- **`fundament` itself is the account's own**, installed in its home.
- **`fundament controller check` names the limit and does not fail on it.** What lies under
  `/opt/homebrew` and only administrator accounts can change is a `limit:` line, and one line says
  what that means. What any other account can change, and what an account other than the
  controller and root can change anywhere else, stays a finding.

### The limit

**A session of the operator's account that changes `/opt/homebrew` reaches the store.** It needs
no root, no password and no presence check to change it: the prefix is that account's. It can
replace `git-crypt`, `age`, `age-plugin-se`, a library they load or an interpreter there, or put
a program there under a name the system's directories do not have. The next run the operator
starts executes it as the controller account, and the operator's own touch or passphrase opens
the store for that run. The program gets what it is handed, the store's key among it, and
everything the controller account can: every secret, the automation key (root on every host) and
the CA's root, and it can leave something behind in the account. `uv` of that prefix installs the
controller's `fundament`, so a changed `uv` chooses what `fundament` is.

So the separation of the two accounts that the accepted record decides holds against **reading
files**: the operator's account reads nothing in the controller's home. It does not hold against
a taken session of the operator's account that changes `/opt/homebrew`.

## Consequences

- Nothing to set up and one Homebrew to update. Every update or install there changes what the
  next run executes; the packages are taken at Homebrew's word.
- Further limits: the operator's account is an administrator, so one deceived sudo is root and
  everything; its terminal sees what is typed and printed in a run; the set-up and the hand
  scripts are started from that account and its product checkout, whose commit the site pins but
  whose scripts are as that account has them; the Python dependencies are taken at the package
  index's word, resolved at install and not from a lock.
- The decision names `/opt/homebrew`. A Homebrew at another prefix, `/usr/local` on a Mac with an
  Intel processor included, is not covered: what lies there stays a finding.
- Rejected by the operator, a Homebrew of the controller account at a prefix of its own: it would
  have kept the operator's account from changing what a run starts without root, at the cost of a
  second Homebrew to update and a prefix whose binary packages Homebrew calls perhaps not yet
  stable (<https://docs.brew.sh/Support-Tiers>, read 2026-12-07).
- Rejected by the operator, MacPorts, whose prefix root owns.
- Rejected, binaries by pinned checksum in the account's home: there is none for `git-crypt` on
  macOS, and building it is a build chain of ours.
- Rejected, copies into a directory root owns: with the library it is packaging of our own, taken
  from the prefix that is not trusted.
- Not verified on a Mac: which accounts and groups own and can write the entries of
  `/opt/homebrew`, that the check reads the operator's account as an administrator there, and
  which interpreter the first installation took.

## Corrections

- 2026-12-11: among the further limits, "the Python dependencies are taken at the package index's word, resolved at install and not from a lock" is wrong in its second half: the install takes them at the versions of the commit's `uv.lock` ([tool-environment-is-fixed-by-the-commit](tool-environment-is-fixed-by-the-commit.md)). Their files are still taken at the index's word; no hash is checked.
