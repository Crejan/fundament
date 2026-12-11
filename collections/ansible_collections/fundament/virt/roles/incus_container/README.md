# incus_container

The host's containers on Incus, the same contract as `lxc_container` without vmid-keyed Proxmox parts:
init when absent, limits, NIC, disk and proxy devices re-applied, start, bootstrap over `incus exec`, the
inbound firewall from outside; the wait for the guest's boot and the reads are `lxc_container`'s (absent where `incus list` does not name it). A guest is an inventory host reached with its Incus host as the ssh hop.
A guest whose record says `operator_run` (presence on-demand) is created with autostart off and
started only when created; a stopped one stays stopped and skips bootstrap and firewall until a converge
finds it running (`fundament.virt.guest_state` starts and stops it).

A guest this run creates whose half the site holds (the record's `host_key`) is born with its slot's
host key, as in `lxc_container`: `fundament.core.secret_file` into a root-only directory on the host's
`/run`, `incus file push` to `/etc/ssh/ssh_host_ed25519_key` (0600), the committed half as the `.pub`, an
sshd restart, the host's copy removed.

Inputs: bound (`bind_incus_container`; a `forwards` row through the host is a `nat=true` proxy device).
A guest's image is a row of kind `incus-image`, its `source` an Incus image reference handed to
`incus init`; the load refuses a `template` row here. `incus_container_family` holds a row for every
OS family with a collection (`like` picks it for a site's own family).

Traps: a dry run of a guest that does not exist yet announces its `incus init`, then skips the guest (no
devices to read, no `incus exec`); on a node where Incus is still to be installed no guest exists and
incus is not asked. The MAC is authoritative (a licence hostid can be it) and re-applied. The host key goes in at
creation only: a guest that exists keeps its own key until its converge installs the slot's. `shift` comes from the mount
row; set it where the guest's own root must own the directory. A disk device `mpN` keeps the number the live
config holds for its path, as in `lxc_container`; a proxy's index is positional. A placement still names a `vmid`, which Incus does not read.
