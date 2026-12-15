# guest_volumes

The host side of the LUKS volumes of `storage.yml` whose directories the host's guests receive, the same
on a Proxmox node and on an Incus host: the key file (root, 0400, from the volume's `luks-<name>` slot),
`cryptsetup`, the crypttab generator, the volume found by its LUKS2 label and opened, its crypttab and fstab
lines, the mount, and the directories the guests receive. The guest's mount is its manager's role
(`lxc_container`, `incus_container`), which runs after this one.

Inputs: bound (`bind_guest_volumes`: per volume the mount, the size, the device, the slot and the
directories; per guest start unit the mounts it requires).

Traps: the host owns the volume: device-mapper needs `CAP_SYS_ADMIN`, and a guest able to open it would
be privileged, so no guest role opens a volume. A volume is found by its label and set up only on a blank
disk (`fundament.linux.luks_volume`, `doc/linux.md#luks_volume`). It is open again after a reboot only
through the crypttab line and its generator: from Debian 13 and Ubuntu 26.04 the generator is the package
`systemd-cryptsetup`, which `systemd` only recommends, so the role installs it where the file is missing.
Both lines say `nofail`, so a volume that fails to open leaves its mountpoint empty and the host boots on
(it has no console). Nothing then keeps a guest from starting on that empty directory and writing onto the
unencrypted root disk, so the unit that starts each guest requires the mount of its volume
(`RequiresMountsFor=` in a drop-in: `pve-container@<vmid>.service` per guest on a Proxmox node,
`incus.service` on an Incus host, whose daemon starts every instance): the start fails, naming the mount
unit, and the other guests and the host carry on. The failure and where to read it: `doc/virt.md#guest_volumes`.
The key sits on the root disk, so the volume protects a detached or snapshotted disk, not a running VM.
The directories are made root-owned and then left alone: their owner is the guest manager's.
