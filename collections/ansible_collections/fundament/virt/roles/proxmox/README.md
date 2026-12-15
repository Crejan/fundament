# proxmox

A Proxmox node's baseline: `/etc/network/interfaces` and the resolver, free-edition repositories
before any package, the nag, HA off, passthrough (IOMMU by CPU vendor, bootloader by `stat`, merged
command line, VFIO ids read with `lspci`), masquerade and forward rules, pool root properties, ZFS
module options, the host-wide NFS settings, the post-boot `fundament-guests-up` of a
passphrase-keyed pool.

Inputs: bound from the model (`bind_proxmox`); `proxmox_zfs_arc_max`, `proxmox_packages` and
`proxmox_vfio_disable_vga` per host.

Traps: never `systemctl restart networking` (it detaches every guest; `ifreload -a` is the handler).
On a node with a roaming uplink the default route's bridge ignores its routes without carrier, so
the uplink's route takes over (`fundament.network.roaming_uplink`); `away`, that bridge has no port
and its port no stanza.
Handlers run in definition order: initramfs before `proxmox-boot-tool refresh`. Every function of an
IOMMU group or none. The role never reboots and never upgrades. `fundament-guests-up` has not run
on a host; `pvenode startall --force --vms` is from the manual. Interface pins are
`fundament.network.interface_pinning`. `/etc/resolv.conf` has one owner
(`proxmox_resolver_owner`): where the host's resolver is its mesh client's, the role leaves it.
The IOMMU parameters go into `GRUB_CMDLINE_LINUX` on a GRUB node: `fundament.linux.boot`'s
drop-in sets `GRUB_CMDLINE_LINUX_DEFAULT` empty on a machine.
A cloud hub's guests (class `hypervisor` on a `cloud-hub`): the guests' bridge is a drop-in beside the
provider's interfaces file (`proxmox_guest_bridge`), the forwards keep the client's address (no masquerade of
the reply), and the rule file holds the whole rule set, the hub firewall's default drop included, not the nat
table alone (`proxmox_nat_persist_whole`). Proxmox's own firewall stays `none` there.
