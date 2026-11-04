# incus_container

The host's containers on Incus, the same contract as `lxc_container` without vmid-keyed Proxmox parts:
init when absent, limits, NIC, disk and proxy devices re-applied, start, bootstrap over `incus exec`, the
inbound firewall from outside. A guest is an inventory host reached with its Incus host as the ssh hop.

Inputs: bound (`bind_incus_container`; a `forwards` row through the host is a `nat=true` proxy device).

Traps: the MAC is authoritative (a licence hostid can be it) and re-applied. `shift` comes from the mount
row; set it where the guest's own root must own the directory. A disk device `mpN` keeps the number the live
config holds for its path, as in `lxc_container`; a proxy's index is positional. A placement still names a `vmid`, which Incus does not read.
