---
id: control-runs-on-the-operators-mac-in-an-account-of-its-own
title: The control runs on the operator's Mac, in a user account of its own, and the store is closed between runs
date: 2026-12-06
status: accepted
---

# The control runs on the operator's Mac, in a user account of its own, and the store is closed between runs

## Context

"The control" is what issues and decides at a converge: the converge and its run state, the
secret store with the automation key (root on every host), and the root of the VPN CA. The code
assumes one machine for it, the operator's controller, with the store's checkout unlocked on
disk. That machine is also a user machine: a taken user session read everything, every host and
every secret included. An agent's session on it is kept out by the store's path rule and the
sandbox, which stops a mistake and not a compromised session
([../secret-store/index.md](../secret-store/index.md#boundary-1-the-path-rule)).

The places the control could run were compared: the Mac as it is; the Mac with the controller in
a separate user account; the signer's intermediate on a server with the root kept on the Mac; a
control host (a container or a VM on a server) holding store, CA root and automation key and
running the converge; and that host with every converge released by the operator's approval for
the commit.

## Decision

The operator's answer of 2026-12-06, verbatim: "the control (converge, store, root of the CA)
keeps running on the operator's Mac, in another user account than the operator's own. That is
the draft's recommendation; take the rest as the draft has it."

- **The Mac, in an account of its own.** The controller is a standard (not administrator) macOS
  account with a home of mode 0700. The store's checkout, the exported-key custody, the run
  state, the outputs and the CA root live there and nowhere in the operator's account. The
  operator starts a run from their own account as that account, one command per run
  ([../operate/new-controller.md](../operate/new-controller.md#the-controller-account)).
- **The store is closed between runs** (the operator's "K1 1 / K2 b"): the checkout is locked,
  and each command that opens the store unlocks it for its run and locks it again at the end,
  whatever the end is. The key is opened by an installed tool the operator sets, with a typed
  passphrase as the independent way that works on any machine
  ([../secret-store/providers.md](../secret-store/providers.md#closed-between-runs)).
- **What goes to a server, and only that:** the online signer's intermediate for persons' VPN
  certificates, the root staying in the store
  ([persons-vpn-certificates-have-a-ca-of-their-own](persons-vpn-certificates-have-a-ca-of-their-own.md)).
  Neither the converge nor the store nor the root moves to a server, and no site CA or approvals
  CA is put on a host that is always on.

### What would trigger a control host

A control host is looked at again when all three hold: the approvals broker runs and its
released-by-approval form exists, keys in hardware exist for the operator's approvals, and a
second operator exists. Until then it adds a hypervisor that weighs as much as the Mac, a
repair problem (the host cannot repair the host it runs on, nor its node), and a conflict with
the decision that the approvals issuer is the operator at a converge and no always-on host
holds the site CA's key (procession's). It is its own decision then, with its own record.

## Consequences

- A taken session of the operator's own account reads no store, key or CA root. What it gets is
  a deceived presence check, or root or the kernel of the Mac. A taken session of the
  controller account reads whatever a run has open; what the closing shortens is the time, to
  a run, and not the reach: whoever holds that session can wait for the next opening.
- A run costs one presence check (a touch or a typed passphrase), and a second clone of the
  site and of the store, in the controller account.
- The unlock command, the product's binary and the controller's settings are what a program in
  the controller account changes to get what a run opens; the settings are under the store's
  path rule, the others are the account's own files.
- Reversible: the account (a clone and `git-crypt unlock` move the store), the validity, the
  areas. Not reversible: the intermediate on a server (a taken host means a new root, there
  being no root CRL), an approvals CA on an always-on host.

Not verified: no Mac was used. That `sudo -u` from the operator's account asks for a presence
check, that the Secure Enclave key of the account answers a process started that way, and the
path rule under the second home are the hand check of
[../operate/new-controller.md](../operate/new-controller.md#hand-check-the-controller-account-and-the-closed-store).

## Corrections

- 2026-12-07: the first consequence, that a taken session of the operator's own account reads no
  store, key or CA root and gets at most a deceived presence check, root or the kernel, is wrong
  in two cases. Where a program a run starts lies where that account can write it, as in the
  Homebrew prefix the account's set-up uses, the account gets what the program is handed. And a
  passphrase typed in a run started from that account is typed into its terminal, which can read
  it; the passphrase of `key.passphrase.age` then opens the store with any clone of it. So also
  "the others are the account's own files" does not hold for the unlock command's program there.
- 2026-12-07: of what is "not verified", the Secure Enclave key was tried: on macOS 27.2.1,
  `age-plugin-se keygen --access-control=any-biometry`, in a shell opened by `sudo -u` into the
  account made that day, ended with `Authentication failure`. No key of the account exists, and
  why it failed is not known.
- 2026-12-08: the first of the two cases above, the Homebrew prefix, stays as it is, by the
  operator's decision
  ([controller-keeps-its-tools-under-homebrews-prefix](controller-keeps-its-tools-under-homebrews-prefix.md)):
  a session of the operator's account that changes `/opt/homebrew` reaches the store. The
  separation of the two accounts holds against reading files, not against that.
- 2026-12-08: that "each command that opens the store unlocks it for its run and locks it again",
  and that a run costs one presence check, holds for a command by itself. A script given to
  `fundament secret hold` is one run with the commands it starts: one presence check, the store
  open from its start to its end, the time it waits for a person included, and locked at every
  end as a run's is
  ([../secret-store/cli.md#one-opening-for-a-script](../secret-store/cli.md#one-opening-for-a-script)).
  The store stays closed between runs.
