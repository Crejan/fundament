# fundament.virt

*Explanation.*

The virtualisation layer: a Proxmox node, the LXC and KVM guests on it, Incus as the option for a rented VM that does not run Proxmox. These
roles make a guest and make it reachable; what runs inside is the guest's own converge, its host's
profile, in the tier after its node's. Rows, phases, predicates and `after` reasons live in
`python/model/src/fundament_model/catalogue/profiles.yml`; the model's side (placement, `virt.yml`,
mount rows, queries, connection) is [model/virt.md](model/virt.md). Options of each role:
`meta/argument_specs.yml`; bound options: `meta/fundament.yml`.

| Role | Profile, row | Page section |
|---|---|---|
| `proxmox_install` | `hypervisor`, predicate `cloud_vm`, phase `identity` | [proxmox_install](#proxmox_install) |
| `proxmox` | `hypervisor`, predicate `machine`, phase `os`; predicate `cloud_vm`, phase `identity` | [proxmox](#proxmox) |
| `proxmox_listeners` | `hypervisor`, predicate `cloud_hub`, phase `identity` | [proxmox_listeners](#proxmox_listeners) |
| `proxmox_cluster` | `hypervisor`, predicate `cluster_member`, `storage` | [proxmox_cluster](#proxmox_cluster) |
| `qnetd` | `base`, predicate `qnetd_provider`, `service` | [qnetd](#qnetd) |
| `container_state_datasets` | `hypervisor`, phase `storage` | [container_state_datasets](#container_state_datasets) |
| `guest_volumes` | `hypervisor` and `incus-host`, predicate `encrypted_volumes`, `storage` | [guest_volumes](#guest_volumes) |
| `lxc_container` | `hypervisor`, predicate `guest_containers`, `service` | [lxc_container](#lxc_container) |
| `proxmox_vm` | `hypervisor`, predicate `guest_vms`, `service` | [proxmox_vm](#proxmox_vm) |
| `cloudinit_seed` | no row; `proxmox_vm` includes it | [cloudinit_seed](#cloudinit_seed) |
| `proxmox_backup_job` | `hypervisor`, predicate `guest_backup_jobs`, `service` | [proxmox_backup_job](#proxmox_backup_job) |
| `proxmox_firewall` | `hypervisor`, phase `harden` | [proxmox_firewall](#proxmox_firewall) |
| `incus_host` | `incus-host`, `service` | [incus_host](#incus_host) |
| `incus_container` | `incus-host`, predicate `guest_containers`, `service` | [incus_container](#incus_container) |

Classes: `hypervisor` (a machine, and a cloud VM where it is the class of a cloud hub) and `incus-host`
(a machine or a cloud VM) both have `guests`. A rented host of class `cloud-hub` runs Proxmox VE 9 on
Debian 13 like any node (installed by [proxmox_install](#proxmox_install)), with its own firewall (`fundament.cloud.cloud_hub_firewall`) and Proxmox's at
`none`; `incus-host` is the option for a rented host that does not run Proxmox, with Incus from the
Incus project's repository. A host is not both. Record, the accepted ADR:
[adr/cloud-hub-container-host-is-proxmox-ve-9-on-debian-13.md](adr/cloud-hub-container-host-is-proxmox-ve-9-on-debian-13.md). The
filters in `plugins/filter` build what the roles hand to `iptables`, `pct`, `qm`, `ufw`, `pvesh` and `incus`;
the five files there are `guest_args`, `nat_reconcile`, `forward_limit`, `mount_numbers` and `vzdump_plan`.

A guest's inbound firewall is written from outside by its node's role and by nothing else, so the
in-host firewall row does not run on a container. `pct` and `incus exec` serve only what must precede
the first ssh. A Proxmox node's own firewall is Proxmox's, written by `proxmox_firewall`; an Incus
host's no role writes.

## proxmox_install

Proxmox VE 9 on the Debian 13 image of a provider, for the tunnel hub: a `cloud_vm` of the classes
`cloud-hub` and `hypervisor`. It follows the vendor's page "Install Proxmox VE on Debian 13 Trixie": the
vendor's key, the `pve-no-subscription` repository, `proxmox-default-kernel`, one reboot into it,
`proxmox-ve` and `postfix` (local only), then the Debian kernel and `os-prober` removed. The baseline
`proxmox` follows it in the same phase.

Order on the hub, by the profile table: the firewall `cloud_hub_firewall` stands in phase `access`, and
this role is in phase `identity`, the first after `access`, so no Proxmox package, and no Proxmox listener (`pveproxy`
8006, `spiceproxy`, `rpcbind`), exists while the host's input policy is still ACCEPT. The role reads
the policy as well and refuses to install while it is not DROP, for IPv6 too where the host has a
global address (the hub firewall drops IPv6 as it does IPv4). It reads it again after the reboot, directly before `proxmox-ve`: the
rules of the new boot come from the file the firewall role saved, and a host that came back without them stops there. The file in `/etc/cloud/cloud.cfg.d` that base places (`doc/linux.md#base`), named to sort last there, tells cloud-init to leave the hostname and `/etc/hosts` to the
product. cloud-init merges that directory in the order of the names and the instance's own cloud-config (user-data,
vendor-data) over it, so the role reads what cloud-init's own merge makes of the two settings before the reboot and refuses,
naming the files that sort after its own, where one still manages the name; a file of the image is never edited or deleted.
After the reboot the node's name is judged again, before `proxmox-ve`: a hosts line cloud-init took back stops the run there.
A rerun on a host that came back so resets the Proxmox units that stayed failed and starts them where `pve-cluster` was one.
The postinst of `pve-manager` ignores the failure of `pvecm updatecerts` and leaves `/etc/pve` without its skeleton (`priv`, `nodes`),
and every write there then answers that the cluster filesystem is not online; so the role runs that command wherever the node's
certificate under `/etc/pve/nodes` is missing, whatever the earlier run did, and fails where it is still missing afterwards.

Inputs: `proxmox_install_node_name` (bound: the host's own name; its hostname must be it and must
resolve to an address that is not loopback, which `base` writes); `proxmox_install_hosts_address` (bound: the
address `base` maps that name to, the model's, empty where the class keeps a loopback line; a dry run of a fresh host
judges it, since `base`'s line is only simulated there and the image still maps the name to `127.0.1.1`);
`proxmox_install_kernel`,
`proxmox_install_packages` and `proxmox_install_reboot_timeout` by option; `proxmox_install_subscription`
(bound: the host states a subscription; the install still reads `pve-no-subscription` while Proxmox is not
installed, since the key is set with a tool the packages bring, and leaves the repository to the baseline
afterwards).

The provider's network stays as it is. A `cloud_vm` has `network_managed: false` unless it says
otherwise, and a `cloud_vm` that carries guests refuses `true`: the product writes no interfaces file on
it, but the baseline writes the node's `resolv.conf` (the site's own resolver first, then the
network's: [network.md](network.md#the-resolver-file-of-a-proxmox-cloud-node)). Before anything is
installed the role reads that systemd-networkd configures the default route's interface (the Debian 13
cloud image gives it to cloud-init and netplan), notes its address and gateway, and compares them after
the install. A node of a hub keeps Proxmox's own firewall at `none`: `proxmox_firewall_enable` of any
other level is refused at load, and the finding for a node whose firewall is off does not fire for it,
since its firewall is the hub's.

The reboot happens only while `pve-manager` is not installed, so only on a host with no guest, and is
awaited. A host that has Proxmox and runs another kernel gets `/var/run/reboot-required`, and no role
reboots it.

Traps: the host has no console, so every refusal comes before the first change (not Debian 13 on amd64,
hostname not the node's name, a name that resolves to loopback only, Secure Boot on, cloud-init managing
`/etc/hosts`, Incus installed, the input policy not DROP, the interface not held by networkd). The key is
placed while no package owns it: `proxmox-archive-keyring` ships another file at that path. Packages
install without recommends (`grub-pc`, the nftables `proxmox-firewall`, `zfsutils-linux`, `frr`,
`skopeo` stay out). A dry run of a fresh VM announces the install, and a dry run of a node whose `pve-cluster` is
stopped announces its start: the roles after it that ask Proxmox's own tools (`proxmox_cluster`,
`container_state_datasets`, `lxc_container`, `proxmox_vm`, `proxmox_backup_job`) say that `/etc/pve` is not a mount
and end, and `proxmox_firewall` says so and leaves out what reads it; the dry run exits 0. The NAT of `proxmox`
says the same where `pve-manager` is not installed yet. `ifupdown2` reloads `/etc/network/interfaces` once on its first install; the file
holds loopback only. Not run on a Verda VM: the first real run is the operator's, and the first risks
are the image's network manager (not networkd), a hostname that is not the model's name, and a global
IPv6 address.

## proxmox

Order on a node: network; repositories; packages; the subscription nag; HA off; passthrough; NAT; ZFS;
the NFS settings; the post-boot command; the report of a pending reboot.

Inputs, bound by `bind_proxmox`: `proxmox_network_managed`, `proxmox_network` (the rows of
`/etc/network/interfaces`: ports, leases, bonds, vlans, bridges; on a node with a roaming uplink the
default route's bridge ignores its routes without carrier, and `away` it gives up its port,
[network.md#roaming_uplink](network.md#roaming_uplink)), `proxmox_dns_servers`,
`proxmox_dns_search`, `proxmox_resolver_owner` (`mesh` leaves the node's `resolv.conf` to the mesh client, see "One owner of the resolver" below), `proxmox_ha_off` (no cluster, or a cluster without `ha`), `proxmox_passthrough`,
`proxmox_pool_properties`, `proxmox_nat` (masquerades of the backend segments it gateways, forwards
through it, one row per source, each with whether the node translates its reply),
`proxmox_nat_persist_whole`, `proxmox_guest_bridge` (a cloud hub's guests, below), `proxmox_unlock` (passphrase pools and the vmids to start after them),
`proxmox_mask_nfs_server` (a guest serves NFS), `proxmox_kit_prefix`, `proxmox_subscription_key`
(the host's `proxmox-subscription` slot where the host states `subscription: true`, else empty;
[A subscription](#a-subscription)), `proxmox_wakeonlan_mac` (the
MAC of the port `fundament.linux.boot` sets wake-on-LAN on, for a board with `wol`; the role records it
in the node config with `pvenode config set --wakeonlan`, the tool's own mechanism, so a peer's
`pvenode wakeonlan <node>` knows where to send; empty records nothing). The rest: see
[What a site provides](#what-a-site-provides).

Traps:

- **The file's wiring is refused at load, on a node whose network the role writes.** A physical
  port beneath a bridge of a `public` segment and beneath a bridge of any other is the outside
  and the inside on one wire (`outside_and_inside_share_no_nic`; a bridge that carries both is
  the same refusal, and a vlan id cannot be shared, its name is its id). A port is a member of
  one bond or a port of one bridge, never of two (`a_port_is_used_once`). An interface holds the
  attachments of one segment: the file writes one address per interface and a second segment's
  would not reach it (`a_node_interface_holds_one_address`).
- **Repositories before packages.** A fresh node has only the enterprise source, which answers 401, so
  every package name fails to resolve until the sources are rewritten. The no-subscription pve and
  ceph repositories go through `fundament.linux.apt_source` ([linux.md](linux.md#apt_source)), which
  retires an older copy of either (a `.list`, a line of `sources.list`); the enterprise sources are
  another URI and stay disabled by the role, unless the host states a subscription
  ([A subscription](#a-subscription)).
- **A subscription is the site's statement, never assumed.** Without `subscription: true` a node reads
  the free repositories and the nag patch applies, as before; see [A subscription](#a-subscription).
- **Never `systemctl restart networking`.** It re-creates the bridges and detaches every running guest;
  the handler is `ifreload -a`, which does not re-attach a detached guest either.
- **The wrong command-line file is silent.** `/etc/kernel/proxmox-boot-uuids` decides between
  `/etc/kernel/cmdline` and `/etc/default/grub`; the editor `fundament-kernel-cmdline` merges, and refuses
  a parameter that would be code.
- **Handlers run in definition order:** the initramfs before `proxmox-boot-tool refresh`.
- **Every function of an IOMMU group, or none.** A second function left on a host driver keeps the guest
  from starting. The ids are read with `lspci`, so a replaced card needs no edit.
- **The IOMMU switch is a CPU property.** An unknown vendor stops the run.
- **NAT rules are owned narrowly:** a `fundament egress` or `fundament forward` comment, or an uncommented
  masquerade of a network the role manages. Rules are added before old ones are removed; a forward that
  left the model or changed its source or port is retired, and `rules.v4` is rewritten even when it was the
  last rule, or the next boot would bring it back. It holds the nat table alone (`iptables-save -t nat`):
  with pve-firewall on, a full save would carry its `PVEFW` chains and IP set references into the boot
  restore, ahead of the daemon that owns them.
- **A cloud hub's guests** (classes `cloud-hub` and `hypervisor`, kind `cloud_vm`) get what an Incus
  host gives them: a bridge with static addresses and no port, NAT out of the default route, the hub's own
  resolver, and each published port as a DNAT limited to its sources. The bridge is a drop-in,
  `/etc/network/interfaces.d/fundament-guest-bridge`, because a provider VM's interfaces file is not the
  role's (`proxmox_network_managed: false`); the file ifupdown2 makes on a host that had none holds the loopback only, so the role adds a
  `source` line for the directory where the file has none, and reloads the network (`ifreload -a`) before the guests start. The
  forward keeps the client's address, as an Incus proxy device does: the hub is the guests' gateway, the
  reply returns through its own conntrack, and the guest's rules name the client. A source the DNAT rows
  do not name is not translated and meets the hub's default drop. The rule file is the hub's whole rule
  set (`netfilter-persistent save`, only where the file's nat table differs from the live one; the hub
  firewall saves where its filter table differs), never the nat table alone: the default drop is in
  it, whichever of the two ran last. The resolver the guests ask is the hub's `dns` service, admitted on
  the bridge by `cloud_hub_firewall` from the flows; the guests' egress is dropped there for anything the
  NAT does not take out ([cloud.md](cloud.md#cloud_hub_firewall)). Proxmox's own firewall stays at
  `none` on such a host: another level is refused, and no finding says that its firewall is off. A site
  that moves a guest from Incus to Proxmox changes the host's class and the image row, not its flows.
- **A forward does not keep its source** (a node that is no cloud hub). The forward's masquerade matches every packet the node routes to
  the target's address and port, so the provider sees the node's address on its segment for every
  sender, and the per-source DNAT rows are the only admission. The model admits that address on the
  provider and the lock's `dnat` line names it after `as` ([model/policy.md#nat](model/policy.md#nat), with the hand
  check).
- **`fs.leases-enable=0` is host-wide** because NFSv4 delegations are not namespaced; rolling it has a
  blast radius. The idmap rule is commented out because the host's resolver answers `nobody`.
- **`nfs-server` is masked by writing the link**; the systemd module fails on a node without the package.
- **The role never reboots and never upgrades.** A node's reboot takes every guest down.
- **`fundament-guests-up` has never run on a host;** its call `pvenode startall --force 1 --vms "$containers"` is from the manual.
  Root runs it after each boot of a node with a `prompt` pool; `--vms` also starts that pool's VMs.

### A subscription

A host that states `subscription: true` holds a Proxmox subscription, and nothing else says so: the
product buys and assumes none. It needs the host's slot `host/<h>/proxmox-subscription` (a `stop` slot, the
key as the vendor's shop gives it, imported by the operator), and is refused at load on a host that runs no
`fundament.virt.proxmox` row. The node then reads the enterprise repository of pve and of Ceph and no other:
`pvesubscription set` first, because it writes the apt login the enterprise archive answers 401 without
(`/etc/apt/auth.conf.d/pve.conf`, `ceph.conf`), and a key the vendor does not take as active stops the run
before a repository changes; then every copy of the free repositories goes (the product's file, a `.list`, a
line of `sources.list`) and the enterprise sources are written; the nag patch and its apt hook are removed
and not applied again. Without the statement a node reads `pve-no-subscription` and the nag patch applies.
Withdrawing the statement puts the free repositories back and leaves the key set on the node.

On a rented VM the install reads `pve-no-subscription` once, because the tool that sets the key comes with
the packages; the baseline, which runs after it, switches to the enterprise repository in the same converge.

## proxmox_listeners

A Proxmox node that is also a cloud hub offers its management over the tunnel and nowhere else.
Inputs, bound by `bind_proxmox_listeners`: `_address` (the host's own address on its WireGuard
interface of a tunnel segment, the admin VPN's before the node pool's), `_tunnel_unit`
(`wg-quick@<interface>.service`), `_mask_rpcbind` (true; a host that serves an NFS share is refused,
its rpcbind would listen on every address).

What a fresh `proxmox-ve` install on Debian 13 opens, read from the packages (Debian trixie 13.8 and
`pve-no-subscription` for trixie, 2026-12-15) and what the role does with each:

| Listener | Default bind | Here |
|---|---|---|
| pveproxy, tcp 8006 | every address | `LISTEN_IP` in `/etc/default/pveproxy` |
| spiceproxy, tcp 3128 | every address | the same file: it reads pveproxy's configuration |
| pvedaemon, tcp 85 | 127.0.0.1 | nothing; it is loopback by itself |
| pmxcfs (`pve-cluster`) | no TCP socket | nothing |
| corosync | only with `/etc/corosync/corosync.conf`, on the ring addresses | nothing on a single node; a cluster states its ring |
| rpcbind, tcp and udp 111 | every address, IPv4 and IPv6, by `rpcbind.socket` | the service and the socket masked |
| postfix, tcp 25 | an unattended install takes Internet Site: every interface | `postconf -e inet_interfaces=loopback-only` |
| chrony | a client: no server socket without an `allow`; its command port is loopback | nothing |
| sshd, tcp 22 | every address | not this role's: the hub's firewall scopes it, the fallback door opens it |
| `pve-firewall`, `proxmox-firewall`, `pve-ha-*`, `qmeventd` | unix sockets or none | nothing |

The daemons start on every address when the packages install, until this role binds them: the
hub's firewall stands first (phase `access`), and the check of
[cloud_hub_listener_check](cloud.md#cloud_hub_listener_check) reads the sockets last. The tunnel
address is only there once the tunnel is up, so a drop-in orders pveproxy and spiceproxy after its
unit (`Wants`, so a tunnel restart does not stop the way back in). Who may reach 8006 and 3128 is the
model's flow of kind `pve-management` ([model/policy.md](model/policy.md)): on a hub the admin
sources and the controller, at the hub's tunnel address; the hub's firewall admits them on the tunnel
interface. On-prem nodes are not touched: they keep what they have, their local network and the
Proxmox firewall's built-in admissions, unless a site gives the node the class `cloud-hub`.

## proxmox_cluster

Membership as `virt.yml clusters` states it. On every member, in the storage phase after
`admin_keys`: the cluster state is read; a node in another cluster is refused by name; every member's
name is resolved and must give its link address (corosync and the join go by name; `base` writes
`/etc/hosts` from the model); root's cluster identity, the member's `cluster-key` slot (an `ssh-key`
of `type: rsa`, 4096 bits when the store makes it), is installed as `/root/.ssh/id_rsa`, the one file
`pvecm add --use_ssh` (through `ssh-copy-id`) and `pvecm qdevice setup` read; the host keys the model
knows go into root's `known_hosts`; the quorum
client is installed where the cluster has a device. Then the master creates the cluster (`pvecm
create`), and, where a member is still to join or the model names no device, removes the quorum
device first, as the tool requires; a joiner refuses to join with guests on it, joins the master
(`pvecm add <master> --link0 <own> --use_ssh`, one at a time, retried while the master creates) and
waits for quorum; once every member is present the master sets the device up
(`pvecm qdevice setup <address> -f`); HA resources under a cluster without `ha` are refused, and
with `ha` the HA services run. The converge runs the tier's hosts in lockstep, so the master's create precedes every join and
every join precedes the setup.

Inputs, bound by `bind_proxmox_cluster`: `proxmox_cluster_name`, `_create` (the master),
`_link_address`, `_master_address`, `_members` (name to link address), `_key_ref` (the ref `host/<member>/cluster-key` as plain
text, an rsa key), `_key_public` (its public half,
`public/host/<member>/cluster-key.pub`),
`_known_hosts` (the master's host key on a joiner, the device's on the master, from
`public/host/<h>/ssh-host-key.pub`), `_quorum_device` (its link address, empty for none), `_ha`.
`admin_keys` on every member and on the device takes every member's cluster key
(`admin_keys_cluster_keys`, [linux.md](linux.md#admin_keys)), so root's key file authorizes the join
and the setup. A missing public half is a `Refusal`: the host is no target until `fundament secret
init host/<member>/cluster-key` (and a host key) has written it and the file is committed.

Traps:

- **Root's `id_rsa` is the model's, and it is rsa.** pvecm hard-codes the file and creates it as an
  rsa key, so every existing cluster holds one there; the slot is `ssh-key` with `type: rsa` so that
  a member's key imports with `fundament secret put host/<member>/cluster-key --from-file
  /root/.ssh/id_rsa` (any rsa key of 2048 bits or more, older pvecm made 2048) and `init` makes what
  the tool makes (4096 bits). An ed25519 key is refused naming rsa. A key a hand put there is
  replaced by the slot's.
- **A joiner takes the cluster's `storage.cfg`.** The storage phase adds the node's storages onto it
  afterwards, which is why the row sits ahead of `container_state_datasets`.
- **Leaving is a hand's work.** The role never deletes a node and never changes a running cluster's
  link: `pvecm delnode` on the master, a reinstall of the node.
- **A member still missing leaves the device for the next converge**: the setup needs every member,
  and the tool starts `corosync-qdevice` on each over the cluster's own ssh.

## qnetd

corosync-qnetd on the host a cluster names as `quorum_device`: the package and the service, on any
managed host that provides a `qnetd` service. The master enrols it from its side; root's key file
here holds the members' cluster keys. The device votes from outside the cluster, so it is no member.
The members reach its `qnetd` endpoint by an implicit flow of kind `cluster`
([model/policy.md#the-kinds](model/policy.md#the-kinds)); the device's own firewall admits them.

## container_state_datasets

Inputs, bound: `container_state_datasets_entries` (every dataset of the node's pools, parents first),
`container_state_datasets_storages` (the Proxmox storages the node is a node of, added with `pvesm add`).

A rented VM has no pool: its storage is a `dir` one, a row of `virt.yml storages` (`{type: dir, backing:
/srv/pve, nodes: [hub]}`, on the OS volume or a data volume the provider attached), which a guest names as
its `storage` or the class as `lxc_container_storage`. It is defined with the content `rootdir,images,vztmpl`;
a node with no dataset in the model asks ZFS nothing.

Traps: a received dataset is never created, because OpenZFS refuses a full receive over an existing
encrypted one; its properties apply once it has arrived. The mountpoint is always set: a dataset mounted
elsewhere fails a guest's pre-start hook like a missing one. The pool comes first from the storage phase,
and a `prompt` pool must be unlocked before this runs.

## guest_volumes

The host side of every LUKS volume of `storage.yml` on the host, the same on a Proxmox node and on an
Incus host: `cryptsetup`, the crypttab generator, the key file, the volume found and opened
([linux.md#luks_volume](linux.md#luks_volume)), its crypttab and fstab lines, the mount and the
directories (`subdir` of the volume's `mounts`) its guests receive. The guest's mount of such a
directory is its manager's: `lxc_container` (`pct set -mpN`, numbered by path like every mount) or
`incus_container` (a disk device).

Inputs, bound: `guest_volumes_volumes` (`bind_guest_volumes`: per volume the mount, the size in GiB, the
device, the key's slot `host/<host>/luks-<name>` and the subdirectories) and `guest_volumes_units` (per start
unit, `pve-container@<vmid>.service` or `incus.service`, the volume mounts it requires).

What the site states. On a rented VM that is no Incus host (a Proxmox hub of class `cloud-hub`) the volume
is a `storage.yml` row, `volumes: {data: {host: hub, mount: /srv/data, size: 100, mounts: [{host: guest, path:
/srv, subdir: guest, shift: true}]}}`, and a provider data volume of `type` is set up the same way. Its slot
is made by `fundament secret init`.

Traps:

- **The host owns the volume.** Device-mapper needs `CAP_SYS_ADMIN`, and a guest able to open it would be
  privileged: no guest role opens a volume, and the guest only ever sees a mounted directory.
- **Open again after a reboot** takes the crypttab line, the key file (root, 0400) and the unlock generator.
  From Debian 13 and Ubuntu 26.04 the generator (`systemd-cryptsetup-generator`) is in the package
  `systemd-cryptsetup`, which `systemd` only recommends, so an image may lack it and the volume stays
  closed with nothing failing (`nofail`); the role installs the package where the file is missing.
- **A guest never starts on a volume that did not open.** Both lines say `nofail` so the host (no console)
  boots on, which alone would let a guest start on the empty mountpoint and write onto the unencrypted root
  disk. The start unit of each guest carries `RequiresMountsFor=` the volume's mount, so the start fails
  with `Dependency failed` and the mount unit named (`pct start` says only that `systemctl start
  pve-container@<vmid>` failed; `journalctl -u pve-container@<vmid>` and `systemctl status` of the mount
  unit say why; `journalctl -u cryptsetup@<volume>` says why the volume did not open). Only the guests that
  bind a volume wait for it, and the host and the other guests are untouched. On an Incus host the one
  daemon starts every instance, so the daemon (`incus.service`) waits and no instance starts. A guest
  that stops binding a volume loses its drop-in at the next converge.
- **The key is on the root disk**, so the volume protects a detached or snapshotted disk, not a running VM.
- **The directories are root-owned here and left alone.** An unprivileged container on a Proxmox node needs
  the directory to be its root's (uid 100000, or the idmap's): `lxc_container` sets that for a `shift` mount
  of a volume (`pct` shifts nothing on a bind mount, Incus' `shift=true` does).
- **Before the guests.** A directory made before the volume is mounted would lie under the mount, so the
  row stands ahead of `lxc_container` and `incus_container`.

## lxc_container

Per guest: refuse until its received datasets arrived; make the mount sources no dataset owns; create from
the template when absent; then on every run reconcile hostname, NICs, resolver, size, autostart, mounts, features,
device and idmap lines and startup against `pct config`; start; bootstrap; firewall. A fenced
guest's NICs carry `firewall=1` ([the guest fence](#the-guest-fence)).

Inputs, bound: `lxc_container_guests`, `lxc_container_automation_key`, `lxc_container_modules` (the
kernel modules the guests' tunnels need, `wireguard` for a guest with a wireguard interface; loaded
now and listed under `modules-load.d`).

<a id="an-id-map"></a>
**An id map.** An unprivileged container maps the ids inside it onto a range of the node's
(`idmap` in its placement). pve-container gives the guest its default map (`u 0 100000 65536`,
`g 0 100000 65536`) only where the config holds no `lxc.idmap` line at all, so a site that states
one row states the whole map. The one reason to state any is a group number the container must
hold unchanged, which on a hosted directory is the provider's, far above 65535 (the
[ADR](adr/hosted-directory-group-numbers-are-the-providers.md)). Three rows do it, with no number
known beforehand:

```yaml
placement:
  idmap:
    - {type: uid, inside: 0, outside: 100000, count: 65536}
    - {type: gid, inside: 0, outside: 100000, count: 65536}
    - {type: gid, inside: 165536, outside: 165536, count: 4294801759}
```

The first two are the node's default block for the ids 0-65535, which the rootfs is owned under
(create-only: a changed base on an existing guest is refused, with the line that says rebuild). The
third maps every gid from 165536 to 4294967294 to itself, so the node's group number and the
container's are the same number; a gid outside every row is refused by the kernel (`EINVAL`), and
the login that carries it ends with an error, not a dropped group. An optional row
`{type: gid, inside: 65536, outside: 65536, count: 34464}` adds 65536-99999; 100000-165535 cannot
be an identity, its outside is the default block. The load refuses a map the node or the kernel
would refuse: on a privileged container, a type that leaves a gap in 0-65535, rows that overlap
inside or on the node, a row that ends past 4294967294.

The role checks the base of every guest's map before it writes anything, so a refused run delegates nothing. It writes the lines before the guest's first start, and the node's side: in `/etc/subuid`
and `/etc/subgid`, root's delegation (`root:<outside>:<count>`) for each outside range a row
reaches beyond the default block, in one marked block; lines the product did not write stay, and a
range the model dropped goes with the next run. The set of `lxc.idmap` lines of the guest is the
model's rows: a line the model no longer states is removed, and a running guest is rebooted for a
changed map. What a person's login shows: `id` in the container prints the provider's number for
the group. Root in the container holds CAP_SETGID over every mapped gid, which with the wide row
is every group number on the node; that reaches only what the container can see, but a directory
or socket a node group owns and the guest mounts is open to it.

**Born with its slot key.** A guest record's `host_key` holds the ref of the guest's
`host/<guest>/ssh-host-key` slot and its committed Ed25519 half, or nothing where the site holds no
half (`bind_lxc_container`). For a guest this run creates, the bootstrap places the key once the
SSH server is in place: `pct push` needs a running guest, and `pct create` gave the guest keys of its
own, which this replaces. `fundament.core.secret_file` writes the private half into a root-only
directory under the node's `/run` (a tmpfs; the action returns no content), `pct push` places it as
`/etc/ssh/ssh_host_ed25519_key` (root, 0600), the committed half becomes the `.pub`, sshd restarts,
and the node's copy is removed whatever failed. The controller dials the guest only after that, so
its first contact verifies against the half (trust word `half`;
[converge/index.md#host-keys](converge/index.md#host-keys)). The node's lookup scope holds its
containers' host key refs (`secret_slots.guest_host_keys`) and its run gates none of them: the half
is made and committed before the node's run (`fundament secret init
host/<guest>/ssh-host-key`). An existing guest is never touched here; its converge installs the key
([linux.md#ssh_host_key](linux.md#ssh_host_key)). A VM is born with its own key.

**Booted, then asked.** Before anything is read or written in a running guest, the run waits for the
guest's own word that its boot has ended (`systemctl is-system-running`: `running`, or `degraded` with
a failed unit), 150 asks two seconds apart, and then fails naming the guest and the answer. Each read
that decides a step (a package, the key file, the drop-in, sshd, the resolver, the firewall's state)
says what it finds and exits 0, so a guest that does not answer fails the run and nothing is taken
for missing. A dry run asks a guest it would start nothing and announces every step.

Traps:

- **Create-only values.** A changed privilege or a vmid holding another hostname is refused. A changed
  template, storage or disk size is ignored on an existing guest, without a message; rebuild it.
- **The container template.** `lxc_container_template_storage` names the storage that caches the templates:
  `local` (the node's own, `/var/lib/vz`) or a `dir` storage of `virt.yml` that has the template content
  (`pveam download` takes no other); `lxc_container_template_dir` is derived from it (`<path>/template/cache`),
  and a storage the model cannot place is a refusal of the host. It is fetched only for a guest that does not exist yet. The Proxmox
  mirror drops a release's older point releases, so an exact name (`debian-13-standard_13.1-2_amd64.tar.zst`)
  goes stale and its download fails. An image `source` without the archive suffix (`.tar.`) is a prefix:
  a node whose template cache holds a file starting with it keeps that file (the newest by version order
  where it holds several; no download because the mirror moved on); otherwise the run updates the index
  and takes the newest name by version order that `pveam available --section system` offers starting
  with it. Let a prefix name one release line (`debian-13-standard`): names of another shape under one
  prefix do not compare. A prefix that matches nothing, or an exact name whose download fails, fails the
  run with a message naming the source and every name the index offers that shares its first word
  (`debian-13`). The dry run reads the index as the node holds it, before the update the real run makes,
  and names the template it would download, or says that nothing matches yet.
- **The host key goes in at creation only.** A guest created before its half was committed, or by a
  run that failed between `pct create` and the bootstrap, keeps the key `pct create` gave it; with
  the half committed and nothing carried, its first contact is refused (`--rekey`).
- **One owner of the name**. At every start `pct` writes the config's `hostname` into the
  guest: to `/etc/hostname` its first label on the Debian family (`Setup/Base.pm`) and the whole name
  on the RHEL family (`Setup/CentOS.pm`, which also sets `HOSTNAME=` in an existing
  `/etc/sysconfig/network`), and `<net0 address> <hostname> <label>` (with the localhost lines where
  the file has none) between `# --- BEGIN PVE ---` and `# --- END PVE ---` in `/etc/hosts`, keeping
  every line outside the markers. An edit inside the guest lasts until the next start, so the node
  owns the name: the record's `hostname` is the realm name of a realm member or a directory server,
  else the FQDN, else the model name. `base` writes neither file on the guest (`base_names_by_node`),
  `freeipa_server` no hosts line (`freeipa_server_names_by_node`); no `.pve-ignore` file.
- **A rename takes effect at the next start.** `pct set --hostname` on a running guest changes the
  config only (a fast-plug option); the dry run shows the config line before and after and says so.
  A rename is never a reboot reason by itself. A vmid whose config names the guest by its model name
  or by that hostname is the guest's.
- **The directory server's FQDN.** `ipa-server-install` needs `hostname` to answer the FQDN. The
  server is RHEL family, whose start writes the whole configured name, so its config hostname, the
  realm name `freeipa_server_hostname` holds, keeps `/etc/hostname` the FQDN across every start; the
  role's own hostname task is a no-op there.
- **Proxmox re-serialises `netN`,** so NICs are compared marker by marker.
- **A mount is its path, not its number**. `pct set -mpN` replaces whatever holds `mpN`
  silently, so the role reads `pct config` first: a path the guest holds keeps its `mpN`, a new path takes
  the lowest number nobody holds between those of the mounts above and below its path, since `pct`
  mounts in number order and a mount above hides a lower one beneath it; a pinned `slot` is taken as it is
  and refused where another path holds it or its path sits under another number. A number whose path
  the model no longer has is named in every run and left as it is; removing it (`pct set <vmid> -delete
  mpN`) is by hand. Each number and its reason is a debug line of the run, the dry run's too.
- **`resolv.conf` is regenerated at start only,** so a changed resolver is also written live.
- **One owner of the resolver**: a guest record's `resolver_owner` is `mesh` where the guest
  uses its mesh client's resolver; then neither the container nor the VM role sets a nameserver or
  search line, and the node's `proxmox` role leaves the node's `resolv.conf` the same way
  (`proxmox_resolver_owner`, [model/services.md](model/services.md#several-dns-services-one-choice)).
  The node's file is written through `fundament.linux.resolver_file`, which `mesh_peer` includes again
  after its DNS switch ([network.md](network.md)); the role also stops and masks `systemd-resolved`
  where it is installed, so a program asks the file's servers in order.
- **Features and device lines apply at start,** so the role reboots a running guest when they changed.
  A running guest is not started (the status read says so); the dry run announces each `pct set`
  with the config line before and after, the start or the reboot and its reason, the bootstrap
  steps and the firewall commands in order.
- **A dry run creates nothing.** For a guest that does not exist yet it announces the template and the
  `pct create` (with the slot host key the bootstrap pushes, where the guest has one), then skips that
  guest: there is no config to read, no `pct exec` to run and nothing to start. Its reconcile, start, bootstrap and firewall show in the first dry run after the real run created it.
- **A bind mount with a missing source fails `pct start`.** A dataset's own mountpoint is never created
  here, which would hide a missing dataset; other sources are, and an empty one is legitimate.
- **Firewall.** The rule set is applied in one `pct exec`, so an abort cannot strand it half-open, and a
  hash in the guest decides whether it runs. A flow to an interface is refused. ICMP is left to ufw's own
  rules. A guest with no flows admits nothing inbound and is reached through `pct`.
- **The previous state file is adopted**. A guest that holds only `/var/lib/ansible-ufw-state.sha1`,
  an earlier generation's name, keeps its live firewall: the run records the model's hash under
  `/var/lib/fundament-ufw-state.sha1` instead of resetting it, and the dry run says so. That hash is of
  another rule structure and never matches, so the model's rules apply at the guest's next rule change;
  delete the old file in the guest to apply them now. The read of the old name can go once every
  container of every site has been converged by a release with this rule (each then holds the new file).
- **An unpinned MAC is derived from the IPv4 address,** so a rebuilt guest keeps its reservation.
- **A guest's tunnel is no NIC.** An attachment on a container's `wireguard` interface gets no `netN`
  and no bridge on the node; the container dials it (`fundament.network.wireguard`). It holds `net_admin` in its own network namespace, which is what wg-quick
  needs, but never `sys_module`: the node loads `wireguard`, or the link type is unknown inside.

## proxmox_vm

Per VM: for a VM to be created, stop at once where the node has no `/dev/kvm` (no VM is made; a node whose VMs all exist is not stopped); fetch the image when absent; build the seed or the drive's key file; create when absent; grow an
imported disk once; attach USB at create; reconcile `hostpci` against `qm config`; start. An image of `kind:
iso` with an `os` installs itself and powers off: the role waits for that, only after a create, then boots.

Inputs, bound: `proxmox_vm_guests`, `proxmox_vm_automation_key`.

Traps:

- **Only `hostpci` and the `firewall=1` flag of the NICs are reconciled on an existing VM.** Any other change takes `qm destroy` and a converge.
- **`ide0` and `ide2` are q35's only IDE slots:** the ISO owns `ide2`, the seed or the drive `ide0`.
- **Positional NIC names are the contract.** Never reorder a VM's `interfaces`; append.
- **`qm disk resize` refuses to shrink,** and runs only between create and first start.
- **`citype nocloud`,** because Proxmox picks the datasource from ostype.

## cloudinit_seed

A NoCloud seed ISO, volume label `cidata`, for an image with `cloud_init: nocloud`. FreeBSD's `nuageinit`
reads netplan v2 only and dies on the Proxmox drive's v1, taking the ssh keys with it.

Traps: a changed seed reaches the guest only on a fresh VM. OpenSSH takes a keyword's first value, so root's
key file is a `Match` block, and nothing may be appended after it. The key file sits under `/etc/ssh`
because `nuageinit` creates no parent. Every NIC gets an entry, or FreeBSD runs a DHCP timeout on it.

## proxmox_backup_job

The hypervisor's own guest backup, `virt.yml guest_backups` ([model/virt.md](model/virt.md#guest-backups)),
on the node that holds the datacenter's jobs: a cluster's master, else the standalone node. The NFS
share a job dumps to becomes a Proxmox storage (`pvesm add nfs` / `pvesm set`, with the share's
server on a segment every node holds, its export, the content, the nodes and the retention as
`prune-backups`), and the job itself goes through `pvesh create|set /cluster/backup` with the
selection as vmids; an `exclude` names modelled guests and, as ids, guests of the hypervisor
the model does not hold, and both reach the job as ids. Both are planned by a filter
against one read of the live state
(`pve_storage_plan`, `vzdump_job_plan`, tested in `tests/core`): a second run plans nothing, a key the
model dropped (a selection the job moved away from, a mail that went) is deleted by name.

Inputs, bound by `bind_proxmox_backup_job`: `proxmox_backup_job_jobs`, `proxmox_backup_job_storages`;
`proxmox_backup_job_nfs_options` by level. Traps: a `dir` storage of `virt.yml` is added by the
storage phase and only named by the job; the share's `clients` must admit the nodes; a guest
renumbered in the model is another guest to the job; an excluded id the model later gives a guest
is refused at load, so the exclusion is renamed, never lost; the mail goes through the node's own
mailer.

## proxmox_firewall

Proxmox's own firewall, pve-firewall with its iptables backend, at the datacenter and the node
level only. On every node, in the harden phase after `proxmox_cluster` (a join replaces the
joiner's `/etc/pve`): `/etc/pve/firewall/cluster.fw` (its `enable`, the `management` IP set with
the controller's and the admin sources' prefixes; Proxmox adds the local network itself) and the
node's `/etc/pve/local/host.fw` (its `enable`, `ndp: 1`, `nf_conntrack_allow_invalid`, and one
line per rule of `masquerade.host_rules`: deny before allow, one per address family and per ICMP
type, the sources as a comma list, `-i` where a flow names an interface, a comment naming the
flow), both written whole. `pve-firewall compile` follows the write. A guest keeps its inbound
firewall inside ([lxc_container](#lxc_container)); the node writes a guest file only for a guest
the model fences ([The guest fence](#the-guest-fence)).

Inputs: `proxmox_firewall_enable`, `proxmox_firewall_hand_check` and
`proxmox_firewall_take_over`, per node (the host file's `params`, or a class);
`proxmox_firewall_conntrack_allow_invalid`.
Bound by `bind_proxmox_firewall`: `proxmox_firewall_rules` (`bindings.node_firewall_rules`),
`proxmox_firewall_management`, `proxmox_firewall_local_network` (the prefix of the segment the
node's names resolve on: its cluster's link, else its FQDN's; `query.names_attachment`),
`proxmox_firewall_datacenter`, `proxmox_firewall_guests` and `proxmox_firewall_unfenced` (the
guest fence below).

**The switch.** `proxmox_firewall_enable` is `none` by default: both files are written with
`enable: 0`, and nothing changes on the node. `datacenter` switches `cluster.fw` on and writes
`host.fw` with `enable: 0`: the node's input does not change, the guests' path does. `node`
switches both on. A cluster has one `cluster.fw`, so its members are all `none` or none is: a
cluster whose members disagree is refused, the host's binding naming both sides. No level goes
on unless `proxmox_firewall_hand_check` beside the switch holds the date (`"YYYY-MM-DD"`,
quoted) of the recorded node check of the [hand check](#the-hand-check); the role refuses otherwise, and the load
reports the node as a finding. The first switch on a live node is the operator's
([operate/switch-node-firewall.md](operate/switch-node-firewall.md)).

```yaml
# hosts/<node>.yml
params:
  fundament.virt.proxmox_firewall.proxmox_firewall_enable: node
  fundament.virt.proxmox_firewall.proxmox_firewall_hand_check: "2026-12-01"
```

**Files it did not write.** Both files start with the line `# fundament.virt.proxmox_firewall
writes this file whole; ...`. A `cluster.fw` or `host.fw` that exists without it (written by
hand, through the GUI or by `pvesh`, which drop comments) is never overwritten, whatever its
`enable`, at `none` too: before any write, in the dry run as in the real run, the role refuses,
naming the file and the command that shows it (`cat /etc/pve/firewall/cluster.fw`, `cat
/etc/pve/nodes/<node>/host.fw`). A datacenter firewall switched on by hand, or a group or alias
of `cluster.fw` a guest file uses, would otherwise be switched off or dropped by a converge. The
site takes the files over by stating `proxmox_firewall_take_over: "YYYY-MM-DD"` beside the
switch: the date the operator read them and accepted that the product replaces them. The date
covers what a file held up to the end of that day (UTC, by the file's modification time): a
file a hand or the GUI changed after it is refused again until the date is renewed, the guest
files included. A file with the line is the product's whatever its `enable`: the model
switches a level on and off again (`node` back to `none`) without the date. No finding names a
node that waits for it: the refusal is the signal.

**Before a level goes on**, in the dry run as in the real run, the role refuses, naming what it
found:

- a guest firewall file with `enable: 1` (`grep -l 'enable: *1' /etc/pve/firewall/*.fw`) or a
  guest NIC with `firewall=1` (`grep -l 'firewall=1' /etc/pve/nodes/*/lxc/*.conf
  /etc/pve/nodes/*/qemu-server/*.conf`), on any node of the cluster, that the product did not
  write: the datacenter's switch brings both to life. A file is the product's by its first line,
  as the node's two are; a NIC flag has no line, so it is the product's where its vmid is a
  guest the model fences on this node (`lxc_container` and `proxmox_vm` set it earlier in the
  same run) or whose `<vmid>.fw`, on any node of the cluster, carries the product's first line
  (a member's fenced guest is not refused at another member);
- before the datacenter goes on, another node whose `host.fw` is missing or not `enable: 0`
  (`grep -L 'enable: *0' /etc/pve/nodes/*/host.fw`): Proxmox's default is on, so the datacenter's
  switch would switch that node's input on unprepared; its own converge at `none` writes
  `enable: 0`;
- a `local_network` from `pve-firewall localnet` other than the model's, naming both: Proxmox
  admits its local network to its management ports by itself (corosync it admits per peer ring
  address, not from the local network);
- at the node level, rules without a NIC-wide allow of tcp 22 (ufw_base's refusal); the load
  has refused a node whose rules do not admit the controller to ssh already
  ([model/virt.md#connection](model/virt.md#connection));
- a warning of `pve-firewall compile`, which skips a line it cannot parse; it refuses with a
  guest fenced under a datacenter level that is to be on too, where the file is live at once.

**The revert.** The content is written first with no level raised; then a transient timer
starts (`systemd-run --unit=fundament-node-firewall-revert --on-active=300s`) that copies the
product's own file with `enable: 0`, held under `/var/lib/fundament-proxmox-firewall/`, back
over `cluster.fw` where the datacenter went on, else over `host.fw`, so the reverted file still
carries the product's first line; then the switch is written. The converge's next tasks
probe: `pve-firewall status` until no change is pending, a fresh connection from the controller
(`meta: reset_connection`, then `wait_for_connection`, 60 s), and on a cluster member `pvecm
status` (quorate) and `corosync-cfgtool -s` (no link down). Only then is the timer stopped. A
run that dies, a probe that fails or a lost session leaves the timer, and the level goes off by
itself. The revert undoes the switch, not `bridge-nf-call`: switching off, the timer or
stopping the daemon leave both values at 1 until a reboot or `sysctl -p
/usr/lib/sysctl.d/10-pve.conf` (pve-cluster's file, which sets them to 0). The probe is the converge's own fresh ssh, the path the switch could cut; a timer left
for a hand to stop would turn a forgotten step into a silent revert after a green run. To keep a
level after a failed probe, checked by hand: `systemctl stop fundament-node-firewall-revert.timer`
on the node.

Traps:

- **The chain order.** In the classic backend `PVEFW-HOST-IN` holds, in this order: the rules of
  `host.fw`, then those of `cluster.fw`, then the built-in management allows (the `management`
  IP set and `local_network` to tcp 8006, 22, 5900-5999, 3128 and 60000-60050), then corosync,
  then the policy. A matching deny among the product's rules beats the built-ins, so the model's
  rules alone decide reachability. The built-in corosync allow is per peer ring address from
  `corosync.conf`, udp 5404:5405, not from `local_network`. The model renders what the built-ins
  admit as implicit flows of kind `pve-management` and `cluster` all the same. Read from the
  source of pve-firewall 6.0.4 and proxmox-firewall 1.2.1 (PVE 9.1); the
  [hand check](#the-hand-check) confirms it on a node.
- **The datacenter switch sets `bridge-nf-call`.** Within one daemon cycle (10 s) it sets
  `net.bridge.bridge-nf-call-iptables` and `-ip6tables` to 1, whatever `host.fw`, the guest
  files or the NIC flags say: every bridged guest frame then passes `PVEFW-FORWARD`, conntrack
  (which drops INVALID) and the nat table, so the `datacenter` stage is where it begins. Nothing
  in pve-firewall sets the values back.
- **Both files are the role's once taken over.** After `proxmox_firewall_take_over`, an alias,
  IP set, group or rule written by hand in either file is replaced, and a guest `.fw` that names
  a group of `cluster.fw` then fails the compile. An edit through the GUI drops the first line,
  so the next converge refuses again until the file is read and the date renewed.
- **Conntrack on the guests' path.** A guest that routes asymmetric paths (a routing appliance
  on the node) may lose packets as INVALID once the datacenter is on;
  `proxmox_firewall_conntrack_allow_invalid: true` is Proxmox's remedy.
- **ICMP is the model's.** pve-firewall admits no echo by itself, unlike ufw: a node no flow
  pings stops answering ping.
- **The boot restore holds NAT only.** `rules.v4` is the nat table ([proxmox](#proxmox)); the
  filter rules are pve-firewall's at boot.
- **Not the nftables backend.** It is off by default in every 9.x: the 9.1 admin guide calls it
  a tech preview, and PVE 9.3 graduated it but kept it opt-in. The product states the classic
  backend with `nftables: 0` in `host.fw` and writes `policy_in: DROP`, `policy_out: ACCEPT` in
  `cluster.fw` (the defaults of both backends, stated). The status probe, the compile check, the
  localnet check and the chain order above are correct for the classic backend only.

### The guest fence

A guest the model fences (`outbound: fenced`, [model/policy.md#outbound](model/policy.md#outbound))
on a node that runs this role and whose switch is `datacenter` or `node` gets its fence from the
node, outside the guest, so the guest's root cannot lift it:

- `/etc/pve/firewall/<vmid>.fw`, written whole, first line the product's like the node's two
  files: `enable: 1`, `policy_in: ACCEPT`, `policy_out: DROP`, `ndp: 1`, `dhcp: 1` and the `OUT`
  rows of the guest's outbound set (`policy.flows_from`), one per address family and ICMP type,
  `-source` the guest's own addresses, `-dest` the flow's, a comment naming the flow. No `IN`
  row: the guest's inbound firewall stays inside. An internet allow is two rows: a `DROP` of
  the site's prefixes on the same protocol and ports, then the allow without a destination; it
  stands after every row that names a destination, so the `DROP` never shadows a flow to a
  site host. A deny toward the internet is refused by the binding (the policy already drops it).
- `firewall=1` on every NIC of the guest: `lxc_container` through `pct set --netN`, `proxmox_vm`
  at `qm create` and, for an existing VM, by adding the flag to the line `qm config` holds (the
  MAC, a tag or a rate stay). Both take it off only where the product's own `<vmid>.fw` (its
  first line) is there and the model no longer fences the guest, and the role removes that
  file in the same run; a guest the model does not fence keeps its NICs as they are, the flag
  set by hand for a firewall of the guest's own included, so a site that fences nothing changes
  nothing. Both leave the flag unset (and a set flag as it is) while a `<vmid>.fw` stands that
  is not the product's, which the flag would bring to life before the node role refuses it;
  where the site takes that file over, the flag follows at the next converge. A container's
  `pct set --netN` replaces its whole line, so a rate or tag set by hand goes with it where
  the line is set (a marker the model names is missing, or the flag changes); a VM's line is
  never replaced.
- The files are written with the node's two, before the switch and so under the revert timer,
  and `pve-firewall compile` reads them, any warning of it failing the run. A product file for
  a guest no longer fenced, or whose node is short of the datacenter level, is removed. A
  `<vmid>.fw` of a fenced guest that is not the product's is refused like the node's own files,
  until `proxmox_firewall_take_over` states the date (a later edit of the file refuses again).
  Where a guest is fenced the run also asks `systemctl is-active pve-firewall` and fails while it
  is not `active`: a fence written for a stopped daemon is applied by nobody.
- A refusal inside a guest's rows (a deny toward the internet) is the value of the node's
  guest option, so the load reports it as a finding with its reason.

Order at a site: the node's datacenter stage first and watched for a day (it brings
`bridge-nf-call` and conntrack's `INVALID` drops to every bridged guest, see the traps above),
then `outbound: fenced` on the guest. A guest file written while the datacenter is live fences
at once; nothing reverts it but the next converge.

What it does not do: inbound (the guest's own ufw), a host that is no guest of a node (the load
finding says no role writes its fence), a flow to a host name (a finding). Not verified on a
node, and the first thing the guest-fence hand check shows (`tools/probe/guest_fence.py`, once
at the release candidate, about 30 minutes): pve-firewall's guest options and `OUT` row syntax
(read from Proxmox's documentation), whether the classic backend applies the file to a container's
veth as to a VM's tap, whether `firewall=1` set by `pct set` or `qm set` on a running guest takes
effect without a restart, and the order of the `DROP` of the site's prefixes before the internet
allow inside one file.

### The first run on a live node

The design's sequence (issue of the node firewall), verbatim:

- `fundament flows` shows the returning lines and the new kinds. The site reviews them, runs
  `--apply` and commits the lock.
- Check mode on one node: the `.fw` diffs, `pve-firewall compile`, and `pve-firewall simulate`
  for three paths: controller to node:22, an admin source to 8006, member to member udp 5405.
- Stage: write every node's `host.fw` with enable 0, then set `cluster.fw` enable 1. Host input
  does not change; only the guest path does, and `bridge-nf-call-iptables` and `-ip6tables` are 1
  within 10 s and stay 1 until a reboot or `sysctl -p /usr/lib/sysctl.d/10-pve.conf`, a revert
  included. Watch the guests for a day.
- Then one node at a time, a non-master first:
    - start a transient systemd timer (`systemd-run`, 5 min) that sets `host.fw` back to enable 0;
    - set enable 1;
    - probe a fresh controller ssh, `pvecm status` (quorate, expected votes) and
      `corosync-cfgtool -s` (links connected);
    - stop the timer.

  pve-firewall has no rollback of its own but rereads the file within seconds, so a converge
  that dies or a session that is lost reverts by itself. Operator watches: a second open ssh
  session (Proxmox's own advice), the GUI, `pvecm status`, `journalctl -u pve-firewall`, one
  guest per bridge, and the NAT guests' egress. Hand check, per node, recorded with commit and
  date:
    - from a source outside the admitted set, 8006 and 22 do not answer; from an admin source
      they do;
    - the cluster is quorate;
    - guests and NAT egress work;
    - on a node with masquerade rules, after the datacenter stage, a guest on the same bridge as
      the uplink still reaches its peers on that bridge (bridged frames pass the nat table once
      `bridge-nf-call` is 1);
    - after a reboot the firewall is on again and the NAT rules are restored from `rules.v4`.

How the product carries it:

1. `fundament flows`, review, `--apply`, commit the lock.
2. The product-wide reading of the [hand check](#the-hand-check) once, then its node check on
   each node, recorded; the node's date goes beside its switch.
3. Converge every node at `none`: each `host.fw` and the `cluster.fw` are written with
   `enable: 0`, and nothing changes on the node. A refusal here means a file holds hand content
   or a level switched on by hand: read it (`cat` as the refusal says), then state
   `proxmox_firewall_take_over` with the date, and converge again.
4. The stage: `proxmox_firewall_enable: datacenter` on every member; watch the guests for a day.
5. One node at a time, a non-master first: `node` on that node; the timer, the probe and the
   timer's stop are the role's.
6. The node check again after the switch, recorded with commit and date.

The commands: [operate/switch-node-firewall.md](operate/switch-node-firewall.md).

### The hand check

Two read-only checks, both before any switch; the date in `proxmox_firewall_hand_check` is the
node's. As root.

The product-wide reading, once, on one node of the site. Its two open points (whether the
datacenter switch sets `bridge-nf-call`, and where the built-ins sit in `PVEFW-HOST-IN`) are
answered from the source of pve-firewall 6.0.4 and proxmox-firewall 1.2.1; the reads confirm
them on the node.

| Command | Look for |
|---|---|
| `pve-firewall status` | `disabled/running`: the daemon runs, the datacenter firewall is off |
| `sysctl net.bridge.bridge-nf-call-iptables` | its value now, with the firewall off: 0 |
| `grep -n 'bridge-nf-call' /usr/share/perl5/PVE/Firewall.pm` | the daemon sets it unconditionally with the datacenter switch: open point one |
| `pve-firewall compile \| grep -n -A60 PVEFW-HOST-IN` | in `PVEFW-HOST-IN`, the rules of `host.fw` before the `management` and corosync allows (with the datacenter off the compile may print nothing; then the order is in `Firewall.pm`, next rows): open point two |
| `dpkg-query -W -f='${Package} ${Version}\n' pve-firewall proxmox-firewall pve-cluster` | pve-firewall 6.0.4 and proxmox-firewall 1.2.1; with other versions the source reading does not apply |
| `sed -n '2008,2016p;5303,5340p' /usr/share/perl5/PVE/Firewall.pm` | the bridge-nf-call setting without a condition, and the `nftables` option read from `host.fw` |
| `grep -n -e 'add host rules first' -e 'allow standard traffic for management ipset' -e 'corosync inbound rules' -e 'implement input policy' /usr/share/perl5/PVE/Firewall.pm` | rising line numbers in this order: the user rules, the management allows, corosync, the policy |
| `grep -rn 'bridge-nf' /usr/lib/sysctl.d /etc/sysctl.d` | `10-pve.conf` of pve-cluster setting both to 0, and no site file setting them |
| `ls -l /run/proxmox-nftables-firewall-force-disable` | the file present: the nftables daemon is dormant |
| `iptables -S FORWARD; iptables -t nat -S` | the FORWARD rules and the nat rules a bridged frame meets once the value is 1 |

The node's check, on each node, after the product-wide reading:

| Command | Look for |
|---|---|
| `pve-firewall localnet` | the local network it detects, against the model's (the node's cluster link, else its FQDN's segment) |
| `cat /etc/pve/firewall/cluster.fw /etc/pve/nodes/<node>/host.fw` | whether each file carries the product's first line or is the site's own |
| `ls /etc/pve/firewall/` and `grep -l 'firewall=1' /etc/pve/qemu-server/*.conf /etc/pve/lxc/*.conf` | the guest files and the NICs that already carry `firewall=1` |
| `pvecm status` | on a cluster member: quorum and members as the model has them |
| `pveversion` | the version the product-wide reading was made on |

Record the property, the date, the product commit, the node and the outputs with the site (its
own pages or the tracker), then state the node's date in `proxmox_firewall_hand_check`. The
product-wide outputs are recorded once; until they are, no default switches anything on.

## incus_host

The runtime, one pool, one managed NAT bridge re-applied every run, and the source limit of each forward
through the host.

Where Incus comes from. The Incus project's own package repository (`pkgs.zabbly.com/incus/<line>`, the
packager the project's install page names for Debian and Ubuntu), never the distribution's package: Debian
13 and Ubuntu carry their own builds of different age, and the project supports its own. The line is an LTS
series, `incus_host_line`: `lts-6.0` or `lts-7.0`; the feature line and the daily builds are not offered. The
source is `fundament.linux.apt_source` with the host's `distribution_release` as suite, and the signing key
is fetched from the project and refused unless its text has the sha256 pinned in the role (its fingerprint
is the one the project's page names). A host that has the distribution's Incus keeps it, as `apt` installs
nothing already present: a site's repin installs the project's packages over it (`apt install incus
incus-client`, its versions carry an epoch). A dry run of a host without the source announces the install.

Inputs, bound: `incus_host_bridge` (the bridge on the host's `backend` segment; none refuses the host),
`incus_host_forward_limits` (each forward through the host whose `from` is not `any`:
its listen address, protocol, port and IPv4 source prefixes as they arrive at the host: a source the
appliance translates into a tunnel on the way is its tunnel address too, `masquerade.forward_sources`).

A forward's limit. Incus implements a `nat=true` proxy device as a DNAT in its own nftables table, at the
prerouting hook with priority -100 (the xtables driver of Incus 6.0, chosen only on a host whose `iptables`
is the legacy one with rules in use: the nat table's `PREROUTING`); the device takes no source match. The
role keeps the chain `fundament-forward` in the mangle table, jumped to from `PREROUTING` (priority -150), so
it meets the packet before the DNAT, with its original destination: per forward one `RETURN` per source
prefix, then a `DROP` of everyone else to that address, protocol and port. The chain is the role's alone,
compared with `iptables-save -t mangle` and rebuilt whole by one `iptables-restore --noflush` where it
differs, so a forward or a source that left the model leaves the host; `netfilter-persistent save` then
writes it to `rules.v4`, restored at boot before Incus starts. A failed `iptables-save` fails the run; only
a host without the program counts as without the chain. The rebuild leaves one jump: where `PREROUTING`
holds more than one (`iptables-save -t mangle` lists `-A PREROUTING -j fundament-forward` twice), the
surplus is deleted in the same restore and the saved rules follow, with or without a limit declared. It runs before `incus_container`, so a
limited port is never published open. A forward with `from: any` writes no rule.

`incus admin init --preseed` runs only where the pool's name is not in `incus storage list`; a daemon
that does not answer the list fails the run with its own error.

IPv6: the proxy device listens on the host's IPv4 address on the segment, so nothing reaches the guest over
IPv6 through a forward; a source's IPv6 prefixes are left out, and a source with none is refused at load.
The host's own connections to the listener take `OUTPUT`, not `PREROUTING`, and are not limited.

## incus_container

The contract of `lxc_container` on `incus`: init when absent; limits, NIC, disk and proxy devices re-applied;
start; the wait for its boot; bootstrap; firewall, with the same reads
([lxc_container](#lxc_container)). A guest is reached by ssh with its host as the hop.

Inputs, bound: `incus_container_guests`, `incus_container_automation_key`. A `forwards` row through the host
becomes a `nat=true` proxy device, so the guest sees the client's own address.

A guest this run creates is born with its slot key as in [lxc_container](#lxc_container), through
`incus file push` (`--mode 0600 --uid 0 --gid 0`) from the host's `/run`, after the SSH server is in
place; at creation only.

Traps: the MAC is authoritative and re-applied; a licence hostid can be it. A disk device `mpN` is numbered
as in `lxc_container`, from `incus config device show`; a proxy's index is its position. A dir pool has no quota: leave `disk` out, or Incus errors at creation. Only the first
NIC is attached. A dry run announces the `incus init` of a guest that does not exist yet and skips the rest
of that guest, as in `lxc_container`. On a node where Incus is still to be installed it asks no `incus`:
every guest is to be created.

## An on-demand container

A container guest of `presence: on-demand` (its own or its classes') is the operator's to run,
for a standby that must never run beside its active twin. Its node creates it with
autostart off and starts it once, when it creates it, for its first bootstrap; after that a converge
neither starts nor stops it, and the dry run says which of the two it does. A stopped one keeps its
config reconciled; its resolver, bootstrap and firewall (all through the guest) wait for a converge
while it runs. A converge that targets it while it is down leaves it out with one line naming how to
start it; a converge naming it alone fails with that line. Where a read on the node fails, the line
says `not read` and the run ends red (see the converge guide). Start and stop:

    fundament play virt.guest_state -e host=<guest> -e state=started|stopped [--check]

`state: stopped` is a clean shutdown bounded at 120 s (`incus stop --timeout`, `pct shutdown
--timeout`), never a kill. Any other guest is refused: its run state is its node's converge. A guest
of `presence: always` keeps the old contract (started on every run).

## What a site provides

- `public/site/automation-key.pub`, committed: every bootstrap and seed writes it.
- Hosts: class `hypervisor` or `incus-host`; on a node `interfaces`, `default_route`, `routes`, `passthrough`
  (every function), `subscription: true` where the node holds a subscription, with its key imported
  ([A subscription](#a-subscription)), `network_managed: false` on a cold spare; `mac_from: <port>` on a bridge whose MAC
  must survive a bond failover (`hwaddress ether` in its stanza).
- A hardware row with `memory` for the memory budget; `memory_reserve` where the product's default
  (2 GiB plus a tenth of the memory, the ARC's default ceiling) is not the node's
  ([model/hosts.md](model/hosts.md#hardware-profiles-and-bios-policy)).
- Guests: `placement` ([model/virt.md](model/virt.md#placement)), `os`, `interfaces`, attachments on segments
  the parent also holds, or on the guest's own `wireguard` interface (no bridge, the node's module).
- `virt.yml`: `storages`, `images`, `clusters` (members, master, link, `ha`, `quorum_device`: a managed
  host that provides a `qnetd` service, on the link, no member), `guest_backups` (`exclude`: guest
  names, and ids for guests the model does not hold). `storage.yml`: `pools`
  with `key`, `datasets` and `mounts`, `shares[].binds`, `volumes` and their `mounts`; an NFS share a
  guest backup dumps to, its `clients` admitting the nodes. `services.yml`: `forwards`; a `qnetd`
  service on the quorum device. `policy.yml`: the flows that become a guest's or a node's firewall
  (the members' flows to each other and to the `qnetd` service are derived, kind `cluster`). A `backend` segment with `masquerade` for host-only guests, and a flow
  from the parent to the `ssh` service of a guest that sits on host-only segments alone: the controller
  reaches it with its parent as the jump; without that flow a container is reached by `pct` and a VM
  not at all ([model/virt.md](model/virt.md#connection)).
- Per cluster member, committed: `public/host/<member>/cluster-key.pub` and
  `public/host/<member>/ssh-host-key.pub`, the device's host key too: `fundament secret init
  host/<member>/cluster-key` (a new member) or `put ... --from-file /root/.ssh/id_rsa` (an existing
  one) writes the first; the host key's half the store writes with the slot. The cluster role refuses
  a member until they exist.

An image's `source` decides how it arrives:

A container takes the kind its parent's manager boots: `template` on a Proxmox node, `incus-image`
on an Incus host ([model/virt.md](model/virt.md)); the load refuses another. The image is read when a
guest is created, so no existing guest changes.

| `kind` | `source` | Result |
|---|---|---|
| `template` | an exact `pveam` name, with its archive suffix (`debian-13-standard_13.1-2_amd64.tar.zst`) | `pveam update`, `pveam download` of that name, unless cached |
| `template` | a `pveam` name without the suffix: a prefix (`debian-13-standard`) | a cached file starting with it, else `pveam update` and `pveam download` of the newest name by version order that `pveam available --section system` offers |
| `template` | a URL | fetched into the template cache, checked against `sha256` if set; without one the converge warns and `fundament check` lists it ([model/findings.md](model/findings.md#finding-unchecked-fetch)) |
| `incus-image` | an image reference like `images:<distro>/<version>` | handed to `incus init` as it stands |
| `cloud`, `appliance` | an absolute path | must be on the node, or the VM is refused |
| `cloud`, `appliance` | a URL | fetched into the ISO directory; an unpacked image only |
| `iso` | a volume like `local:iso/<name>.iso` | must be on the node |
| `iso` | a URL | fetched into the ISO directory |

Role options a site may set; every other input is bound:

| Option | Type | Default | Where | What it is |
|---|---|---|---|---|
| `proxmox_zfs_arc_max` | str | empty, half of RAM | per host | ARC ceiling, like `8G`; set it where guests pin memory |
| `proxmox_cluster_packages` | list | `corosync-qdevice` | class | What a member installs where the cluster has a quorum device |
| `proxmox_cluster_join_retries`, `_join_delay` | int | `30`, `10` | class | How long a joiner waits for the master's create |
| `qnetd_packages` | list | `corosync-qnetd` | class | The quorum device's daemon |
| `proxmox_firewall_enable` | enum | `none` | per host, or class | `none`, `datacenter` or `node`: which firewall levels go on ([proxmox_firewall](#proxmox_firewall)) |
| `proxmox_firewall_hand_check` | str | empty | beside the switch | The date (`"YYYY-MM-DD"`) of the recorded [hand check](#the-hand-check); no level goes on without it |
| `proxmox_firewall_take_over` | str | empty | beside the switch | The date (`"YYYY-MM-DD"`) the operator read the node's files and accepted their replacement; without it, or for a file changed after that day (UTC), a file the product did not write is never overwritten |
| `proxmox_firewall_conntrack_allow_invalid` | bool | `false` | per host | `nf_conntrack_allow_invalid` in `host.fw` |
| `proxmox_backup_job_nfs_options` | str | `vers=4.2` | class | The mount options of an NFS dump storage |
| `proxmox_packages` | list | `python3`, `python3-proxmoxer` | class or host | The node's packages; a site lists its tools here (the product installs none of its own choosing) |
| `proxmox_vfio_disable_vga` | bool | `false` | per host | vfio-pci's `disable_vga` for the passed-through devices, so the host's VGA arbitration never claims a display card passed through |
| `proxmox_zfs_expire_snapshot` | int | `0`, never | class | Snapshot automount expiry, seconds |
| `proxmox_bond_parameters` | dict | LACP, fast, miimon 100, layer3+4 | class | The set a bond without its own `mode` takes |
| `proxmox_ceph_release` | str | `ceph-squid` | class | The Ceph repository directory for the node's release |
| `lxc_container_storage` | str | `local-zfs` | class | Rootfs storage where a placement names none |
| `lxc_container_disk` | int | `8` | class | Rootfs GiB where a chassis names none |
| `lxc_container_template_storage` | str | `local` | class | The storage caching templates: `local`, or a dir storage of `virt.yml` |
| `lxc_container_template_dir` | str | `/var/lib/vz/template/cache` | derived | The directory that storage keeps its templates in; bound from `lxc_container_template_storage` |
| `proxmox_vm_storage` | str | `local-zfs` | class | Disk storage where a placement names none |
| `proxmox_vm_cores` | int | `4` | class | vCPUs where a chassis names none |
| `proxmox_vm_memory` | int | `16384` | class | MiB where a chassis names none |
| `proxmox_vm_disk` | int | `50` | class | Boot disk GiB where a chassis names none |
| `proxmox_vm_iso_storage` | str | `local` | class | The storage ISOs attach from |
| `proxmox_vm_iso_dir` | path | `/var/lib/vz/template/iso` | class | That storage's ISO directory |
| `proxmox_vm_cloud_user` | str | `root` | class | The account Proxmox's drive creates |
| `proxmox_vm_install_retries` | int | `120` | class | Polls, 30 s apart, for an unattended install |
| `incus_host_packages` | list | `incus`, `incus-client` | class | The runtime's packages |
| `incus_host_line` | str | `lts-6.0` | class | The Incus repository's LTS line, `lts-6.0` or `lts-7.0` |
| `incus_host_storage_pool` | str | `default` | class | The pool's name |
| `incus_host_storage_driver` | str | `dir` | class | The pool's driver |
| `incus_host_bridge_ipv6` | str | `none` | class | The bridge's `ipv6.address` |
| `incus_host_limit_packages` | list | `iptables`, `netfilter-persistent`, `iptables-persistent` | class | The packet filter of a forward's source limit |
| `incus_container_storage` | str | `default` | class | The pool where a placement names none |
| `incus_container_cores` | int | `2` | class | `limits.cpu` where a chassis names none |
| `incus_container_memory` | int | `2048` | class | `limits.memory` MiB where a chassis names none |

An LXC guest without `memory`, `vcpus` or `swap` takes Proxmox's own default.

## What a site does by hand

- **A rebuilt VM's host key.** A rebuilt VM has new host keys, and no role touches the controller's
  `known_hosts`, because a role does not delegate. Forget the old key on the controller after `qm destroy`.
- **An Incus placement still names a `vmid`.** The loader requires one and keeps it unique; Incus never reads
  it. Give it any free number.
- **A travelling node's uplink at a venue is joined on site, never modelled per venue:** the node's
  `roaming_uplink` takes whatever appears ([network.md#roaming_uplink](network.md#roaming_uplink)),
  the steps are [operate/take-node-to-venue.md](operate/take-node-to-venue.md). The home port
  re-plugged at home comes back outside its bridge: `ifreload -a` on the node, or a reboot. A
  `forwards` row stays as it is: away from home it matches nothing, and the uplink's fence drops
  anything new arriving from it.
- **Leaving a cluster.** The product joins and enrols the device; `pvecm delnode` and the node's reinstall
  stay a hand's work.

## What a controller needs

Nothing from Galaxy. `community.general` (`zfs`, `modprobe`, `crypttab`), `ansible.posix` (`sysctl`,
`mount`) and `community.proxmox` (a guest's `pct` connection, which needs `paramiko`, a dependency of
`fundament-cli`) are pinned in `fundament.core`'s `galaxy.yml` and ship in the release:
[converge/index.md#what-the-release-carries](converge/index.md#what-the-release-carries).
