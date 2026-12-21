# proxmox

A Proxmox node's baseline: `/etc/network/interfaces` and the resolver, repositories before any package
(the free edition, or the enterprise one where the host states a subscription), the nag, HA off, passthrough (IOMMU by CPU vendor, bootloader by `stat`, merged
command line, VFIO ids read with `lspci`), masquerade and forward rules, pool root properties, ZFS
module options, the host-wide NFS settings, the post-boot `fundament-guests-up` of a
passphrase-keyed pool.

Inputs: bound from the model (`bind_proxmox`); `proxmox_zfs_arc_max`, `proxmox_packages` and
`proxmox_vfio_disable_vga` per host.

A subscription (`proxmox_subscription_key`, the host's `proxmox-subscription` slot, non-empty only where the
host states one): `pvesubscription set` first (it writes the apt login the enterprise archive needs), a key
the vendor does not take as active stops the run before a repository changes, then the enterprise sources of
pve and Ceph are the only Proxmox ones left, and the nag patch and its apt hook are gone. The key is an
argument of the vendor's tool, so it is in the process list for the second the call takes. Withdrawing the
statement restores the free repositories and the patch; the key stays set on the node.

Traps: never `systemctl restart networking` (it detaches every guest; `ifreload -a` is the handler).
On a node with a roaming uplink the default route's bridge ignores its routes without carrier, so
the uplink's route takes over (`fundament.network.roaming_uplink`); `away`, that bridge has no port
and its port no stanza.
Handlers run in definition order: initramfs before `proxmox-boot-tool refresh`. Every function of an
IOMMU group or none. The role never reboots and never upgrades. `fundament-guests-up` has not run
on a host; its call `pvenode startall --force 1 --vms "$containers"` is from the manual. Interface pins are
`fundament.network.interface_pinning`. `/etc/resolv.conf` has one owner
(`proxmox_resolver_owner`): where the host's resolver is its mesh client's, the role leaves it. On
a cloud hub the file opens with the node's own Unbound where it provides the site's `dns`; the
model refuses a list of loopback alone, and before phase service a refused loopback sends glibc to
the next server at once (`doc/network.md`, the resolver file of a Proxmox cloud node).
The IOMMU parameters go into `GRUB_CMDLINE_LINUX` on a GRUB node: `fundament.linux.boot`'s
drop-in sets `GRUB_CMDLINE_LINUX_DEFAULT` empty on a machine.
A cloud hub's guests (class `hypervisor` on a `cloud-hub`): the guests' bridge is a drop-in beside the
provider's interfaces file (`proxmox_guest_bridge`; the file ifupdown2 makes on such a host holds the loopback only, so a
`source` line for the directory is added where there is none, and the network is reloaded before the guests start; a dry run of a host that has no ifupdown2 yet announces the line, the file not being there), the forwards keep the client's address (no masquerade of
the reply), and the rule file holds the whole rule set, the hub firewall's default drop included, not the nat
table alone (`proxmox_nat_persist_whole`). Proxmox's own firewall stays `none` there.

Interfaces file: the postinst of Proxmox's ifupdown2 writes its own rendering of `/etc/network/interfaces` to
`interfaces.new` and `pvenetcommit.service` moves it over the file at the next boot, which drops the `source` line
of the guests' bridge; the role deletes `interfaces.new` after it edited the file.

