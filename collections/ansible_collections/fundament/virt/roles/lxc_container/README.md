# lxc_container

The node's containers: `pct create` when absent, then on every run hostname, NICs, resolver, size, autostart,
mounts, features, device and idmap lines and startup reconciled against `pct config`, start, a
reboot when features or devices changed, bootstrap over `pct exec` (python3, sshd, the automation
key, the sshd drop-in), the inbound firewall from outside. The guest's own converge is its own host's
profile, in a later tier; `pct exec` is only for what must precede the first ssh.
A guest whose record says `operator_run` (presence on-demand, fix-20) is created with onboot 0 and
started only when created; a stopped one stays stopped: its config is reconciled, its resolver,
bootstrap and firewall wait for a converge that finds it running, and it is never rebooted.

Inputs: bound (`bind_lxc_container`: the guests, the automation key, the kernel modules the guests'
tunnels need); `lxc_container_storage`, `lxc_container_disk` when the placement names none;
`lxc_container_template_storage`.

Traps: create-only values are refused, not ignored (privilege); a disk change is not reconciled.
A mount is its path: `pct set -mpN` replaces whatever holds `mpN`, so each path keeps the number
the live config holds, a new one takes the lowest free number, a pinned `slot` that holds another path
is refused, and a number the model no longer has is named and left (removal by hand). `resolv.conf` is regenerated at
start only, so a changed resolver is also written live; a guest whose `resolver_owner` is `mesh` gets
none, its mesh client writes the file. A firewall with an interface rule is refused.
The guest's name is the node's: at every start `pct` writes the hostname to `/etc/hostname` (Debian
family its first label, RHEL family the whole name) and `<net0 address> <fqdn> <label>` between its
markers in `/etc/hosts`, and `base` writes neither; a rename of a running guest changes its config
only and takes effect at its next start, never a reboot by itself.
A guest's tunnel (a `wireguard` interface with its own attachment) is no NIC: the node bridges nothing
for it, the guest dials it itself (`wireguard_spoke`), and the node loads the `wireguard` module now
and at boot, since a container holds `net_admin` in its own namespace but never `sys_module`.
