# cloudinit_seed

A NoCloud seed ISO (volume label `cidata`), built on the node for a guest whose cloud-init dialect is
not Proxmox's: FreeBSD's `nuageinit` reads netplan v2 only and dies on the drive's v1. `proxmox_vm`
includes it for an image with `cloud_init: nocloud`.

Inputs: the guest's host name, domain, resolvers, interfaces by name, root keys; see the argument spec.

Traps: a changed seed reaches the guest only on a fresh VM, the drive is attached at create. OpenSSH takes
a keyword's first value, so root's key file is a `Match` block, and nothing may be appended after it.
Positional NIC names are the contract; a new NIC is appended, never inserted.
