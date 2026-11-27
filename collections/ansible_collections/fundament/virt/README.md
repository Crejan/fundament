# fundament.virt

The virtualisation layer: a Proxmox node, the LXC and KVM guests on it, Incus on a rented VM. Depends on
`fundament.core`, which pins `community.general` and `ansible.posix` for this collection's modules. A guest's own converge is
its host's profile, in the tier after its node's; these roles only make it and make it reachable.

| Role | Row | What it does |
|---|---|---|
| `proxmox` | `hypervisor`, phase os | The node's baseline |
| `container_state_datasets` | `hypervisor`, phase storage | Datasets, Proxmox storages |
| `lxc_container` | `hypervisor`, phase service | Containers: create, reconcile, bootstrap, firewall |
| `proxmox_vm` | `hypervisor`, phase service | VMs: image, seed, create, passthrough, install wait |
| `cloudinit_seed` | none, `proxmox_vm` includes it | A NoCloud seed ISO |
| `proxmox_cluster` | `hypervisor`, predicate `cluster_member`, phase storage | Membership: create on the master, join the others, the quorum device's setup (home-fix-b) |
| `qnetd` | `base`, predicate `qnetd_provider`, phase service | The quorum device's daemon (home-fix-b) |
| `proxmox_backup_job` | `hypervisor`, predicate `guest_backup_jobs`, phase service | The NFS dump storage and the vzdump job of `virt.yml guest_backups` (home-fix-b) |
| `proxmox_firewall` | `hypervisor`, phase harden | The node's own firewall, Proxmox's: cluster.fw and host.fw, off until the site switches it on |
| `incus_host` | `incus-host`, phase service | Runtime, pool, bridge, LUKS volumes |
| `incus_container` | `incus-host`, phase service | Containers on Incus |

Filters (`plugins/filter`): `nat_reconcile`, `forward_reconcile`, `iptables_argv`; the guests' argument
strings `pct_net`, `qm_net`, `lxc_idmap`, `ufw_rule`, `seed_interface`.

The source's container and VM playbooks became these rows. One lifecycle playbook:

| Playbook | Variables | What it does |
|---|---|---|
| `guest_state` | `host` (a container guest of presence on-demand), `state` (`started`, `stopped`) | Starts or stops it on its node, incus or pct, with a dry run (fix-20) |

The page of this collection: `doc/virt.md`.
