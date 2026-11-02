# fundament.virt

The virtualisation layer: a Proxmox node, the LXC and KVM guests on it, Incus on a rented VM. These
roles make a guest and make it reachable; what runs inside is the guest's own converge, its host's
profile, in the tier after its node's. Rows, phases, predicates and `after` reasons live in
`python/model/src/fundament_model/catalogue/profiles.yml`; the model's side (placement, `virt.yml`,
mount rows, queries, connection) is [model/virt.md](model/virt.md). Options of each role:
`meta/argument_specs.yml`; bound and per-host options: `meta/fundament.yml`.

| Role | Profile, row | Page section |
|---|---|---|
| `proxmox` | `hypervisor`, phase `os` | [proxmox](#proxmox) |
| `container_state_datasets` | `hypervisor`, phase `storage` | [container_state_datasets](#container_state_datasets) |
| `lxc_container` | `hypervisor`, predicate `guest_containers`, `service` | [lxc_container](#lxc_container) |
| `proxmox_vm` | `hypervisor`, predicate `guest_vms`, `service` | [proxmox_vm](#proxmox_vm) |
| `cloudinit_seed` | no row; `proxmox_vm` includes it | [cloudinit_seed](#cloudinit_seed) |
| `incus_host` | `incus-host`, `service` | [incus_host](#incus_host) |
| `incus_container` | `incus-host`, predicate `guest_containers`, `service` | [incus_container](#incus_container) |

Classes: `hypervisor` (a machine) and `incus-host` (a machine or a cloud VM) both have `guests`. The
filters in `plugins/filter` build what the roles hand to `iptables`, `pct`, `qm` and `ufw`:
`nat_reconcile`, `forward_reconcile`, `iptables_argv`, `pct_net`, `qm_net`, `lxc_idmap`, `ufw_rule`,
`seed_interface`.

A guest's inbound firewall is written from outside by its node's role and by nothing else, so the
in-host firewall row does not run on a container. `pct` and `incus exec` serve only what must precede
the first ssh.

## proxmox

Order on a node: network; repositories; packages; the subscription nag; HA off; passthrough; NAT; ZFS;
the NFS settings; the post-boot command; the report of a pending reboot.

Inputs, bound by `bind_proxmox`: `proxmox_network_managed`, `proxmox_network` (the rows of
`/etc/network/interfaces`: ports, leases, bonds, vlans, bridges), `proxmox_dns_servers`,
`proxmox_dns_search`, `proxmox_ha_off` (no cluster, or a cluster without `ha`), `proxmox_passthrough`,
`proxmox_pool_properties`, `proxmox_nat` (masquerades of the backend segments it gateways, forwards
through it, one row per source), `proxmox_unlock` (passphrase pools and the vmids to start after them),
`proxmox_mask_nfs_server` (a guest serves NFS), `proxmox_kit_prefix`. The rest: see
[What a site provides](#what-a-site-provides).

Traps:

- **Repositories before packages.** A fresh node has only the enterprise source, which answers 401, so
  every package name fails to resolve until the sources are rewritten.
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
  last rule, or the next boot would bring it back.
- **`fs.leases-enable=0` is host-wide** because NFSv4 delegations are not namespaced; rolling it has a
  blast radius. The idmap rule is commented out because the host's resolver answers `nobody`.
- **`nfs-server` is masked by writing the link**; the systemd module fails on a node without the package.
- **The role never reboots and never upgrades.** A node's reboot takes every guest down.
- **`fundament-guests-up` has never run on a host;** `pvenode startall --force --vms` is from the manual.
  Root runs it after each boot of a node with a `prompt` pool; `--vms` also starts that pool's VMs.

## container_state_datasets

Inputs, bound: `container_state_datasets_entries` (every dataset of the node's pools, parents first),
`container_state_datasets_storages` (the Proxmox storages the node is a node of, added with `pvesm add`).

Traps: a received dataset is never created, because OpenZFS refuses a full receive over an existing
encrypted one; its properties apply once it has arrived. The mountpoint is always set: a dataset mounted
elsewhere fails a guest's pre-start hook like a missing one. The pool comes first from the storage phase,
and a `prompt` pool must be unlocked before this runs.

## lxc_container

Per guest: refuse until its received datasets arrived; make the mount sources no dataset owns; create from
the template when absent; then on every run reconcile NICs, resolver, size, autostart, mounts, features,
device and idmap lines and startup against `pct config`; start; bootstrap; firewall.

Inputs, bound: `lxc_container_guests`, `lxc_container_automation_key`.

Traps:

- **Create-only values.** A changed privilege or a vmid holding another hostname is refused. A changed
  template, storage or disk size is ignored on an existing guest, without a message; rebuild it.
- **Proxmox re-serialises `netN`,** so NICs are compared marker by marker.
- **`pct set -mpN` replaces a slot silently,** so a slot the live config gives to another target is refused.
- **`resolv.conf` is regenerated at start only,** so a changed resolver is also written live.
- **Features and device lines apply at start,** so the role reboots a running guest when they changed.
- **A bind mount with a missing source fails `pct start`.** A dataset's own mountpoint is never created
  here, which would hide a missing dataset; other sources are, and an empty one is legitimate.
- **Firewall.** The rule set is applied in one `pct exec`, so an abort cannot strand it half-open, and a
  hash in the guest decides whether it runs. A flow to an interface is refused. ICMP is left to ufw's own
  rules. A guest with no flows admits nothing inbound and is reached through `pct`.
- **An unpinned MAC is derived from the IPv4 address,** so a rebuilt guest keeps its reservation.

## proxmox_vm

Per VM: fetch the image when absent; build the seed or the drive's key file; create when absent; grow an
imported disk once; attach USB at create; reconcile `hostpci` against `qm config`; start. An image of `kind:
iso` with an `os` installs itself and powers off: the role waits for that, only after a create, then boots.

Inputs, bound: `proxmox_vm_guests`, `proxmox_vm_automation_key`.

Traps:

- **Only `hostpci` is reconciled on an existing VM.** Any other change takes `qm destroy` and a converge.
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

## incus_host

The runtime, one pool, one managed NAT bridge re-applied every run, and the host side of each LUKS volume.

Inputs, bound: `incus_host_bridge` (the bridge on the host's `backend` segment; none refuses the host),
`incus_host_volumes`.

Traps: a device that is LUKS is opened, never reformatted; a foreign signature aborts; one fact gates
`luksFormat` and `mkfs`. The key is on the root disk, so the volume protects a detached or snapshotted disk,
not a live VM. The host owns the volume, because a guest able to open it would be privileged.

## incus_container

The contract of `lxc_container` on `incus`: init when absent; limits, NIC, disk and proxy devices re-applied;
start; bootstrap; firewall. A guest is reached by ssh with its host as the hop.

Inputs, bound: `incus_container_guests`, `incus_container_automation_key`. A `forwards` row through the host
becomes a `nat=true` proxy device, so the guest sees the client's own address.

Traps: the MAC is authoritative and re-applied; a licence hostid can be it. A device's index is its mount slot,
a proxy's its position. A dir pool has no quota: leave `disk` out, or Incus errors at creation. Only the first
NIC is attached.

## What a site provides

- `public/site/automation-key.pub`, committed: every bootstrap and seed writes it.
- Hosts: class `hypervisor` or `incus-host`; on a node `interfaces`, `default_route`, `routes`, `passthrough`
  (every function), `network_managed: false` on a cold spare.
- A hardware row with `memory` for the memory budget; `memory_reserve` where the product's default
  (2 GiB plus a tenth of the memory, the ARC's default ceiling) is not the node's
  ([model/hosts.md](model/hosts.md#hardware-profiles-and-bios-policy)).
- Guests: `placement` ([model/virt.md](model/virt.md#placement)), `os`, `interfaces`, attachments on segments
  the parent also holds.
- `virt.yml`: `storages`, `images`, `clusters`. `storage.yml`: `pools` with `key`, `datasets` and `mounts`,
  `shares[].binds`, `volumes` and their `mounts`. `services.yml`: `forwards`. `policy.yml`: the flows that
  become a guest's firewall. A `backend` segment with `masquerade` for host-only guests.

An image's `source` decides how it arrives:

| `kind` | `source` | Result |
|---|---|---|
| `template` | a `pveam` name | `pveam update`, `pveam download` |
| `template` | a URL | fetched into the template cache, checked against `sha256` if set |
| `template` on Incus | an image reference like `images:<distro>/<version>` | handed to `incus init` |
| `cloud`, `appliance` | an absolute path | must be on the node, or the VM is refused |
| `cloud`, `appliance` | a URL | fetched into the ISO directory; an unpacked image only |
| `iso` | a volume like `local:iso/<name>.iso` | must be on the node |
| `iso` | a URL | fetched into the ISO directory |

Role options a site may set; every other input is bound:

| Option | Type | Default | Where | What it is |
|---|---|---|---|---|
| `proxmox_zfs_arc_max` | str | empty, half of RAM | per host | ARC ceiling, like `8G`; set it where guests pin memory |
| `proxmox_packages` | list | a baseline | per host | The node's packages |
| `proxmox_zfs_expire_snapshot` | int | `0`, never | class | Snapshot automount expiry, seconds |
| `proxmox_bond_parameters` | dict | LACP, fast, miimon 100, layer3+4 | class | The set a bond without its own `mode` takes |
| `proxmox_ceph_release` | str | `ceph-squid` | class | The Ceph repository directory for the node's release |
| `lxc_container_storage` | str | `local-zfs` | class | Rootfs storage where a placement names none |
| `lxc_container_disk` | int | `8` | class | Rootfs GiB where a chassis names none |
| `lxc_container_template_storage` | str | `local` | class | The storage caching templates |
| `proxmox_vm_storage` | str | `local-zfs` | class | Disk storage where a placement names none |
| `proxmox_vm_cores` | int | `4` | class | vCPUs where a chassis names none |
| `proxmox_vm_memory` | int | `16384` | class | MiB where a chassis names none |
| `proxmox_vm_disk` | int | `50` | class | Boot disk GiB where a chassis names none |
| `proxmox_vm_iso_storage` | str | `local` | class | The storage ISOs attach from |
| `proxmox_vm_iso_dir` | path | `/var/lib/vz/template/iso` | class | That storage's ISO directory |
| `proxmox_vm_cloud_user` | str | `root` | class | The account Proxmox's drive creates |
| `proxmox_vm_install_retries` | int | `120` | class | Polls, 30 s apart, for an unattended install |
| `incus_host_packages` | list | `incus`, `incus-client` | class | The runtime's packages |
| `incus_host_storage_pool` | str | `default` | class | The pool's name |
| `incus_host_storage_driver` | str | `dir` | class | The pool's driver |
| `incus_host_bridge_ipv6` | str | `none` | class | The bridge's `ipv6.address` |
| `incus_container_storage` | str | `default` | class | The pool where a placement names none |
| `incus_container_cores` | int | `2` | class | `limits.cpu` where a chassis names none |
| `incus_container_memory` | int | `2048` | class | `limits.memory` MiB where a chassis names none |

An LXC guest without `memory`, `vcpus` or `swap` takes Proxmox's own default.

## What a site does by hand

- **A rebuilt VM's host key.** A rebuilt VM has new host keys, and no role touches the controller's
  `known_hosts`, because a role does not delegate. Forget the old key on the controller after `qm destroy`.
- **An Incus placement still names a `vmid`.** The loader requires one and keeps it unique; Incus never reads
  it. Give it any free number.
- **The mobile-node uplinks are the site's:** a fair uplink, a Wi-Fi fallback and a re-plug unit are no
  product mechanism. A `forwards` row names its sources; dropping it with an uplink's state waits for them.
- **A cluster's membership and quorum device are not built.** The model's `clusters` drives only HA off and
  the hosts line; join a node by hand.

## What a controller needs

Nothing from Galaxy. `community.general` (`zfs`, `modprobe`, `crypttab`), `ansible.posix` (`sysctl`,
`mount`) and `community.proxmox` (a guest's `pct` connection, which needs `paramiko`, a dependency of
`fundament-cli`) are pinned in `fundament.core`'s `galaxy.yml` and ship in the release:
[converge/index.md#what-the-release-carries](converge/index.md#what-the-release-carries).
