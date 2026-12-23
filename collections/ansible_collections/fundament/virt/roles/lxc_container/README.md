# lxc_container

The node's containers: `pct create` when absent, then on every run hostname, NICs, resolver, size, autostart,
mounts, features, device and idmap lines and startup reconciled against `pct config`, start, a
reboot when features or devices changed, bootstrap over `pct exec` (python3, sshd, the automation
key, the sshd drop-in), the inbound firewall from outside. The guest's own converge is its own host's
profile, in a later tier; `pct exec` is only for what must precede the first ssh. Nothing in a guest
is read or written before it says its boot has ended (`doc/virt.md`), and a read it does not answer
fails the run, never counts as "not there". The same holds for the guest itself: it is absent where
`pct list` does not name its vmid, and a failed list or status read fails the run.
A guest whose record says `operator_run` (presence on-demand) is created with onboot 0 and
started only when created; a stopped one stays stopped: its config is reconciled, its resolver,
bootstrap and firewall wait for a converge that finds it running, and it is never rebooted.

The NIC flag `firewall=1` is set on every NIC of a guest the model fences and taken off only
beside the product's own `<vmid>.fw` of a guest it no longer fences; otherwise the node's line is
left as it is (a flag set by hand stays, and none is set while a guest file the product did not
write stands). `pct set --netN` replaces the whole line, so a rate or tag set by hand goes with
it where the line is set; a line that needs no change is not set.

A guest this run creates whose half the site holds (the record's `host_key`) is born with its
slot's host key: after the SSH server is in place, `fundament.core.secret_file` writes the private
half into a root-only directory on the node's `/run`, `pct push` places it as
`/etc/ssh/ssh_host_ed25519_key` (0600), the committed half becomes the `.pub`, sshd restarts, and
the node's copy is removed. Its first ssh contact is then verified against the half.

Inputs: bound (`bind_lxc_container`: the guests, the automation key, the kernel modules the guests'
tunnels need); the image is a row of kind `template`, never an `incus-image`; `lxc_container_family`
holds a row for every OS family with a collection (`like` picks it for a site's own family);
`lxc_container_storage`, `lxc_container_disk` when the placement names none;
`lxc_container_template_storage`; `lxc_container_template_dir` is bound, the directory that storage keeps
its templates in (a dir storage's path with `template/cache`, else the node's `local`).

The id map: the guest's `lxc.idmap` lines are the model's rows, a line the model no longer states is
removed (a running guest is then rebooted), and root's delegation for each outside range a row
reaches beyond the node's default block (100000-165535) is written into `/etc/subuid` and
`/etc/subgid` in one marked block before the first start, after every guest's base is checked (a refused run delegates nothing); lines outside that block stay. Whole
map, example and why: `doc/virt.md#an-id-map`.

Traps: create-only values are refused, not ignored (privilege, and the base of the id map: the rows
that map the ids 0-65535, which the template is unpacked under); a disk change is not reconciled.
The id map is read from `pct config`, the current section only; a stale line is removed by its text
wherever the config file holds it, a snapshot's section too.
A dry run of a guest that does not exist yet announces its template and `pct create`, then skips the
guest (no config to read, no `pct exec`): its reconcile, start, bootstrap and firewall show in the
first dry run after the real run created it.
The image's `source` is a URL (with `sha256`; without it the template is fetched unchecked and the run warns), an exact `pveam` name (with its archive suffix, `.tar.`)
or a prefix without one: the mirror drops older point releases, so a pinned name goes stale. A prefix
takes a cached file starting with it (the node keeps what it has), else, after `pveam update`, the newest
name by version order that `pveam available --section system` offers; let it name one release line
(`debian-13-standard`). A prefix that matches nothing or a failed download fails, naming the source and
the names the index offers that share its first word (`debian-13`).
The host key goes in at creation only: a guest that exists (created before its half was committed,
or a creating run that failed before the bootstrap) keeps its own key until its converge installs the
slot's, and its first contact takes `--rekey`.
A directory of a LUKS volume (opened by `guest_volumes`, never by a guest) handed over with `shift` to an
unprivileged guest is made owned by the guest's root on the node (uid 100000, or the idmap's), as `pct`
shifts nothing on a bind mount.
A mount is its path: `pct set -mpN` replaces whatever holds `mpN`, so each path keeps the number
the live config holds, a new one takes the lowest free number, a pinned `slot` that holds another path
is refused, and a number the model no longer has is named and left (removal by hand). `pct` mounts in
number order, so a path under another's has the higher number: one that cannot get it is refused with
the `pct set -delete` that frees it. `tasks_from: homes` sets only the mounts of homes, for
`storage.make_homes`; a guest holds at most 256 mounts. `resolv.conf` is regenerated at
start only, so a changed resolver is also written live; a guest whose `resolver_owner` is `mesh` gets
none, its mesh client writes the file. A firewall with an interface rule is refused.
The guest's name is the node's: at every start `pct` writes the hostname to `/etc/hostname` (Debian
family its first label, RHEL family the whole name) and `<net0 address> <fqdn> <label>` between its
markers in `/etc/hosts`, and `base` writes neither; a rename of a running guest changes its config
only and takes effect at its next start, never a reboot by itself.
A guest's tunnel (a `wireguard` interface with its own attachment) is no NIC: the node bridges nothing
for it, the guest dials it itself (`wireguard`), and the node loads the `wireguard` module now
and at boot, since a container holds `net_admin` in its own namespace but never `sys_module`.
