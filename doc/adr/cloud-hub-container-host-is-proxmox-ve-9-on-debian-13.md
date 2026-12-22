---
id: cloud-hub-container-host-is-proxmox-ve-9-on-debian-13
title: The cloud hub's container host is Proxmox VE 9 on Debian 13, and every service on it answers only over the VPN
date: 2026-12-15
status: accepted
---

# The cloud hub's container host is Proxmox VE 9 on Debian 13, and every service on it answers only over the VPN

Accepted by the operator on 2026-12-22. The five decisions below are the operator's of 2026-12-15;
the seams after them are the mayor's, open to the operator's objection. This record states them;
the roles, the model and the provision are built in separate parts. The operator asked whether
this is an invariant: it is a product decision recorded here, no invariant.

## Context

A cloud hub is a rented host that terminates the node tunnel. Until now the pages said that a
rented machine has no Proxmox: containers on a rented host ran on Incus (the class `incus-host`,
from the distribution's archive of Ubuntu 26.04), and the class `hypervisor` admitted the kind
`machine` only ([../virt.md](../virt.md), [../cloud.md](../cloud.md)).

What was read for the decision:

- On Ubuntu 26.04 Incus is in `universe`, version 6.0.5-8. `universe` has Canonical's security
  commitment only with Ubuntu Pro, which the operator declined on 2026-11-27. The hub's
  container manager would run without that commitment.
- Proxmox's administrator guide calls the enterprise repository "most stable" and the
  no-subscription one "not always as heavily tested and validated". It states an order of the two
  repositories only for the Ceph packages. Debian's security updates come from Debian either
  way: the choice of repository changes how long a Proxmox package is tested, not who ships the
  base system's fixes.
- Proxmox's own page for an install on Debian 13 recommends the ISO installer and says nothing of
  a cloud VM. The package path on a plain Debian host is the one it documents for a machine that
  already runs Debian; a rented VM is not mentioned.

The product already has the pieces a Proxmox node needs on a host of class `hypervisor`: the
baseline role, the firewall of [node-firewall-is-proxmox-own](node-firewall-is-proxmox-own.md),
the container role `virt.lxc_container` and the image kinds of
[container-image-row-says-its-manager](container-image-row-says-its-manager.md). The class
`cloud-hub` has its own firewall, `fundament.cloud.cloud_hub_firewall`, raw iptables with the
default drop applied last.

## Decision

The operator's, 2026-12-15:

1. **The container host on the cloud hub is Proxmox VE 9 on Debian 13.** In their words: "all
   services reachable only over the VPN, not on 0.0.0.0". The web interface (8006), spiceproxy,
   rpcbind, postfix, the cluster services and the like bind to the tunnel side or to loopback, or
   are off. Public is only what the VPN needs, and public ssh until the site closes it, as today.
2. **Incus does not leave the product.** It stays as an option, with the Incus project's
   repository as its source, not `universe`. A site's hub that ran Incus follows to Proxmox.
3. **The hub that ran on Ubuntu 26.04 is deleted by the operator.** The next rollout orders a new
   instance and points the names at it. Nothing converts a running Ubuntu hub.
4. **The repository is `pve-no-subscription` now.** The enterprise repository comes later, as an
   option that switches on when a subscription is set.

5. **On a host of class `cloud-hub` the firewall stays `fundament.cloud.cloud_hub_firewall`**
   (the operator's "ok" of 2026-12-15 to the mayor's proposal; it narrows the decision of
   2026-11-27 on the node's own firewall): raw iptables, the default drop applied last, the
   fallback door. Three reasons: the host has no console, so a firewall that is not standing
   before the default drop is an outage with no way back; its IPsec rules need a policy match,
   which only iptables has here; and the firewall must stand before the Proxmox packages are
   installed. Proxmox's own firewall stays at `none` on such a host: the model refuses another
   level there, and the finding for a node whose firewall is off does not fire for it.

The seams, set by the mayor:

- The hub stays `kind: cloud_vm` with the classes `cloud-hub` and `hypervisor`. The class
  `hypervisor` admits the kind `cloud_vm`. The class `incus-host` stays as it is.
- A host that carries no guest yet may be rebooted by its install and awaited. A host with guests
  is never rebooted by a role.

## Consequences

- **What this narrows in accepted records, without changing a decision.**
  [node-firewall-is-proxmox-own](node-firewall-is-proxmox-own.md): its levels `datacenter` and
  `node` and its finding for a node left off hold for every node of class `hypervisor` that is not
  also of class `cloud-hub`. On a cloud hub the level is `none`, the finding is silent, and the
  hub's inbound rules are the raw iptables of `cloud_hub_firewall`.
  [container-image-row-says-its-manager](container-image-row-says-its-manager.md): a hub of class
  `hypervisor` takes `template` rows and is a Proxmox container parent. Its refusal of a container
  whose parent's profiles list both container roles holds: a host of both `hypervisor` and
  `incus-host` cannot carry a container, so a hub that takes the Incus option is `incus-host`
  and not `hypervisor`. Neither record has a statement that is
  wrong as a fact, so neither has an entry under `## Corrections`.
- [ubuntu-26-04-server-joins-the-catalogue-beside-24-04](ubuntu-26-04-server-joins-the-catalogue-beside-24-04.md)
  stands for every other host. Only the hub's OS changes: a hub is a Debian 13 host, the catalogue's
  `debian-13-proxmox` variant.
- The pages that said a rented machine has no Proxmox now say that a rented host of class `cloud-hub`
  and `hypervisor` carries Proxmox, and that `incus-host` is the option for a rented host that
  does not. The wording follows this record; the behaviour comes with the parts that build it
  (install, management, the guests' network and storage, the Debian 13 reading, the provision).
- Decision 1 holds after every converge, not only after the first: the hub has no console, so a
  listener on `0.0.0.0` that the install left is a hole in a host nobody can reach another way.
- A site's old hub is deleted (decision 3) and the new one is built whole; no role converts a
  host with guests. Where a role installs on a host with none, the seam above on reboots applies.
- Decision 4 adds one site fact: that a subscription is set. Without it the node uses
  `pve-no-subscription`. The form of that option is the install part's to choose and name.
- Rejected, Incus from `universe` on Ubuntu with no security commitment: see Context.
- Rejected, Proxmox's own firewall on the hub: see decision 5.

Not verified:

- Neither container path has created a container on a real host through the product: not
  `virt.lxc_container` on a Debian 13 host, not `virt.incus_container` from the Incus project's
  repository.
- No install of Proxmox on a Verda VM has run. That Proxmox's packages install on the rented
  image's Debian 13, that the cloud image's network configuration survives them, and that every
  listener of decision 1 can be bound to the tunnel side or switched off, are read from the
  vendor's pages and the packages, not run. The first real run is the operator's.
- Whether a failed install leaves the host reachable. The hub has no console; the firewall of decision 5
  is meant to keep the public ssh door standing, and that is not run on a Proxmox install either.
