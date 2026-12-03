---
id: delivered-appliance-root-password-is-not-asked
title: A delivered appliance's root password is not asked of the site
date: 2026-12-03
status: proposed
---

# A delivered appliance's root password is not asked of the site

## Context

The class `firewall` derives the slot `host/<fw>/root-password-hash` with the stop gate on a
required slot before a run. Only `opnsense_bootstrap` reads it, which builds a router VM (an
appliance with a `placement`) and seeds the hash into its first configuration. A delivered
appliance runs no build: its owner has set the root password, and the converge writes over the
API with the key pair of its own API user. So `fundament check` lists the slot of such a box as
read by nothing.

OPNsense's user API takes a password in clear text and hashes it itself
(`Auth/Api/UserController.php`, `setBaseHook`, branch `stable/26.1`, read and not run); it has
no way to take a hash.

## Decision

The slot is derived for a router VM alone. A delivered appliance's root password stays its
owner's, set and kept outside the product.

## Consequences

- To be implemented: the class's slot takes the condition "has a placement".
- A delivered appliance's finding about the slot ends. A value a site stored for one becomes an
  orphan of `fundament secret SITE check`; it is removed only once it lies elsewhere or is known
  to be unneeded.
- The product holds no root password of a delivered appliance: recovery on its console is the
  owner's.
- Rejected, a run sets the password: through the API the slot would hold the password itself
  instead of a hash, a run could not read back whether the box already has it and would write on
  every run or never again, and a router VM's seed would have to derive its hash from it.
  Keeping the hash would take an editor of the box's `config.xml` of our own on a firewall in
  service. Either way a run overwrites the password the owner set, and a wrong value shuts root
  out of the console and the GUI.
