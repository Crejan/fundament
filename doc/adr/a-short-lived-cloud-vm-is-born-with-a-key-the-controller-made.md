---
id: a-short-lived-cloud-vm-is-born-with-a-key-the-controller-made
title: A short-lived cloud VM is born with a throwaway host key the controller made, sent in the order's startup script
date: 2026-12-17
status: accepted
---

# A short-lived cloud VM is born with a throwaway host key the controller made, sent in the order's startup script

Accepted as the operator's decision of 2026-12-17 (option 1 of the mayor's question). It builds
on the converge's host-key rules ([Host keys](../converge/index.md#host-keys)): a host with a
committed half or a carried line is dialled strictly, and a key that is neither is refused.

## Context

A cloud VM is born with the key its image's sshd made. For a host the model marks
`presence: ephemeral` (a golden-image builder is one) that happens at every re-creation, and each
time the first converge is refused until `--rekey` after a check that the provider's API cannot
support: it has no console output and no host-key field. Without a check the key is accepted
unverified. The provider's order does take an inline `startup_script` ("for this instance only",
run once as root at the first boot, not stored in the project's script list, not readable through
`/v1/scripts`).

## Decision

For a host with `presence: ephemeral` placed at a provider whose driver is `verda`, the provision:

- makes a fresh Ed25519 pair for the one creation with `ssh-keygen`, in a private directory of
  the run, and sends the private half in the order's inline `startup_script`, which places it
  as the instance's only host key (mode 0600), restarts sshd and removes every copy of itself and
  of the key it can reach;
- carries the public line for the host, replacing the host's earlier life's lines, in the run's
  copy of the carried file, which the run's end merges back under the run lock;
- destroys the controller's copy of the private half as soon as the order was made;
- sends nothing for an instance that already exists, and carries no line for one.

The first contact is then strict on the line the controller made: any other key is refused before
the play. The first converge installs the slot's key through `fundament.linux.ssh_host_key`; the
run after it sees the half presented and drops the carried line, as for any host born with a key
of its own.

### What is trusted, what is exposed

Trusted: the one key the controller made, from the order until the first converge. An impostor at
the provider's address cannot present it without the private half.

Exposed: the private half of that key, for the minutes between the order and the first converge,
to the provider (its API request, whatever it keeps of an inline script, and its hypervisor, which
can read the instance whatever is done) and to root on the instance for as long as a copy stays.
It is worth nothing once the first converge has replaced it: a copy that leaks later
impersonates nothing. The slot's key never leaves the controller's store. The private half is
in no log, no record and no stored script of the project, and not on the controller after the
order.

Not covered: a key made for an instance whose order the run did not finish carrying (a run killed
between the order and the carried line) leaves the host born with a key nobody carries, as before.
Whether the script runs before sshd's first answer and what the provider keeps of an inline
script is not stated by the provider; the script is written to hold either way, and the hand
try (`tools/probe/verda_first_contact.py`) shows both on a real instance.

## Consequences

- No `--rekey` and no out-of-band check for the first converge of a re-created short-lived host.
- A host without a half is no longer trusted on first use at its first creation either.
- A host that answers before the script ran presents another key and is refused until it has:
  run the converge again.
- Another provider with a startup script would need its own provision; the model's marker is
  `presence`, not the provider.

## Corrections

- 2026-12-18: "What is trusted, what is exposed" was a `##` section of its own, which the form of
  an ADR (Context, Decision, Consequences) does not have. It is now a subsection of Decision, its
  text unchanged. The decision stands.
