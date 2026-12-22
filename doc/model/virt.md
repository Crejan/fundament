# Guests, clusters and mounts

*Explanation.*

Containers and VMs on a hypervisor, the Proxmox storages and images they
use, clusters, and how the controller reaches a host. Fields:
[model/README.md#hostshostyml](../../model/README.md#hostshostyml)
(`placement`), [model/README.md#virtyml](../../model/README.md#virtyml).
Parsing and checks are `load_virt.py`; queries `guests.py`.

## Placement

A guest is a host with `placement` on a parent, a machine or cloud VM of a class with
`guests` ([hosts.md#what-a-host-is](hosts.md#what-a-host-is)). Its hardware and options sit on the placement, beside `chassis`,
which stays the size (memory, swap, disk, vCPUs, onboot, startup). Each key
has its product default; a VM key on a container or a container key on a
VM is refused.

The parent holds an attachment
([segments.md#attachments](segments.md#attachments)) on every segment its guests use,
or a bridge that `carries` it ([hosts.md#interfaces](hosts.md#interfaces)): that is the
bridge a guest's NIC joins, so a guest on any other segment is refused rather
than left without one. The exception is an attachment on the guest's own
tunnel interface (`wireguard`, `ipsec`): the guest dials it, the node forwards
nothing, so no bridge is asked for and `guest()` gives it no NIC; a container's
node loads the kernel module instead (`GuestSpec.tunnels`,
`bind_lxc_container`). A guest's `pci` must be a subset of the parent's
`passthrough`.

`onboot` left out reads true, except for a container of presence
`on-demand`, whose run state is the operator's (`GuestSpec.operator_run`,
the inventory's `fundament_operator_run`; there it derives false and an explicit
`onboot: true` is refused), and for a guest on a pool keyed by
`prompt`: there it derives false and an explicit `onboot: true` is refused,
because the guest cannot start before a person has typed the pool's key
([storage.md#pools-and-datasets](storage.md#pools-and-datasets)). A guest
sits on such a pool through its storage's backing or, for a container,
through a mount row from it; a VM relates to a pool through its storage
only. `prompt_guests(site, node)` lists those guests in startup order.

## virt.yml

- **Storages**: a storage names its backing and the nodes that see it. A
  guest's `storage` and `efi_storage` must be storages its parent is a node
  of; a storage node that carries no guests is refused. The backing is
  checked against the model. A `zfspool` storage spans its nodes, as
  Proxmox defines it: its backing is a pool name on the host, optionally
  with a path, and every node carries a pool of that name (the pool's
  `name`, [storage.md#pools-and-datasets](storage.md#pools-and-datasets));
  a path must be a declared dataset of each node's pool, the typo guard
  kept per node. `node_pool(site, node, name)` finds the node's own pool,
  and `prompt_pools` resolves a guest's storage on its own node. A `dir`
  backing is an absolute path. An `lvmthin` backing has no model entity to
  check against and stays unchecked. An unchecked typo would otherwise drop
  a passphrase pool from `prompt_guests` silently.
- **Images**: a container takes the image kind its parent's manager boots, a VM any
  other kind. The parent's manager is that of the container role its profiles list
  (`guests.CONTAINER_MANAGERS`): `fundament.virt.lxc_container` on a Proxmox node takes a
  `template`, `fundament.virt.incus_container` on an Incus host an `incus-image`. A parent
  whose profiles list neither (a site's class whose own role creates the containers) takes
  either kind; one that lists both is refused. A managed container without a named image
  gets the one row of its `os` and its parent's kind, and a row of the other kind is none:
  a site with Incus containers adds a row of kind `incus-image` per `os` they run. A named
  image of the other manager's kind is refused, naming the guest, the parent and the kind
  the parent takes. An `incus-image`'s `source` is an Incus image reference (`images:<distro>/<version>`),
  handed to `incus init` as it stands and never judged by the load; `sha256`, `ostype` and
  `secure_boot` on it are refused, as the role reads the `source` only. An image's `secure_boot` defaults to false, so an image must declare that it
  boots with Secure Boot before a guest wanting it may use it. An image's
  `os` is an OS definition's key
  ([catalogue.md#operating-systems](catalogue.md#operating-systems)); `version`
  is the artefact's own. A `template` image's `source` on Proxmox is an exact
  `pveam` file name with its archive suffix
  (`debian-13-standard_13.1-2_amd64.tar.zst`), a prefix without the suffix
  (`debian-13-standard`), which the node resolves to the newest name its
  template index offers, or a URL, checked against `sha256` where it is set; a URL without one is fetched unchecked, the
  converge warns and `fundament check` lists a finding
  ([findings.md](findings.md#finding-unchecked-fetch)).
  The mirror drops older point releases, so an exact name goes stale; a prefix
  does not ([../virt.md#lxc_container](../virt.md#lxc_container)).
  **The image follows the OS** (`guests.image_of(site, host)`), never the reverse.
  A managed guest takes the placement's `image` when named, and it must carry the
  guest's `os`: one without `os` or with another is refused, naming host, image and
  keys. With none named it takes the one image of its `os` whose kind its kind boots
  (`image_candidates(site, host)`); none or several are refused, the message naming
  the key and any candidates, rather than picked between. An unmanaged guest keeps
  its named image or has none, so `os` stays optional on a vendor image for it.
  A managed guest's `os` is its own or the site's `default_os`
  ([hosts.md#the-operating-system](hosts.md#the-operating-system)), and the image
  never replaces it: a named image of another OS than the default is refused as one of
  another than the guest's own would be, the message naming `default_os`.
  A new `source` or `sha256` moves no fact. Pointing an image at another key moves
  none either: where guest and image then disagree the load refuses. A guest's
  release upgrade is its own `os` line (written for it where it took the default), and its next rebuild picks the matching
  image. `guest()` returns the effective image and the kind and Secure Boot checks
  run on it.
- **Clusters**: every member holds an address on the `link` segment and is
  in one cluster only; the `master` is the member that creates the cluster
  and holds its datacenter-wide jobs, every other member joins it; `ha` says
  whether the HA services run. `quorum_device` names the host
  that votes with the cluster: a managed host that provides a `qnetd`
  service (the product's `qnetd` row runs on it), holding an address on the
  link, and no member, since the device votes from outside. Each member
  derives a `cluster-key` slot, root's identity toward the cluster
  ([secrets.md#entity-slots](secrets.md#entity-slots)); the public halves
  the store writes (`public/host/<h>/cluster-key.pub`,
  `public/host/<h>/ssh-host-key.pub`) are read into `Site.cluster_keys` and
  `Site.host_key_public`, and the cluster role refuses a member until they
  exist. `cluster_of(site, host)` gives a host's cluster or None.

## Guest backups

`guest_backups` is the hypervisor's own backup of its guests,
vzdump: one entry per job, `{host, storage, schedule, keep, guests,
exclude?, mode?, compress?, mail?, bandwidth?, content?}`. `host` is the
node that holds the job: a cluster member must be its master (the job is
the datacenter's, written once), a standalone node holds its own.
`storage` is an NFS share of `storage.yml` whose server holds an address on
a segment every node holds (the role adds it as a Proxmox storage), or a
`dir` storage of `virt.yml` on every node. `schedule` is the tool's
calendar grammar, unchecked. `keep` names at least one of `last`, `hourly`,
`daily`, `weekly`, `monthly`, `yearly` (`entities.BACKUP_KEEP`). `guests`
is `all` with an optional `exclude`, or `{classes: [...]}` or `{hosts:
[...]}`; every named host or exclusion is a guest of the job's nodes, every
class is in the catalogue. `exclude` lists guest names and, beside them,
guest ids of the hypervisor for guests the model does not hold (the
tool excludes by id either way; `GuestBackup.exclude_ids`); an id that is a
modelled guest's is refused naming both, since that guest goes by name and
a renumbering would otherwise silently drop the exclusion. `mode`
(`snapshot`, `suspend`, `stop`) and
`compress` (`zstd`, `gzip`, `lzo`, `none`) have the tool's defaults;
`bandwidth` is KiB/s; `content` is what a share-backed storage holds and
includes `backup`. `backup_nodes(site, job)` gives the nodes a job covers.

Cloud templates are no `virt.yml` rows; their registry is `cloud.yml`
([cloud.md#the-template-registry](cloud.md#the-template-registry)).

Storages, images and clusters are site rows with stable keys
([model/README.md#identifiers-and-export](../../model/README.md#identifiers-and-export)).

## Mount rows

One shape serves every directory mounted into a host: `{host, path, slot?,
ro?, subdir?, shift?}`, under a dataset's `mounts` (on the pool's host or
one of its container guests), under a share's `binds` (the share's mount
on the guest's parent, which must mount the share) and under a LUKS volume's
`mounts` ([storage.md#volumes](storage.md#volumes)). The ACME issuer's store
is a fourth source: a `share` certificate delivery derives a read-only mount
row into its consumer
([edge.md#tls-and-certificate-delivery](edge.md#tls-and-certificate-delivery)).

Mount rows are a container's: a dataset mount or a share bind on a VM is
refused, naming the dataset or share and the VM. A VM reaches storage
through its own `storage`.

A mount is its guest and its `path`: a path twice on one guest
is refused. `guest_mounts(site, host)` gives the rows in the order of their
source's name and no number: the mount number (`mpN`) is the hypervisor's,
and the container role keeps the one the live config holds for each path,
gives a new path the lowest number nobody holds between those of the mounts
above and below its path, and never reuses or removes a number the model no
longer has. Below a mount of a homes parent each home has a derived row
([storage.md#homes](storage.md#homes)). `slot` pins a number where something outside the product expects it
(a hand-written hook, a backup exclusion by `mpN`); a slot pinned twice is
refused at load, a pinned slot that holds another path at converge. The source of a dataset mount on the parent is the dataset's
on-host mountpoint
([storage.md#pools-and-datasets](storage.md#pools-and-datasets)).

## Queries

- `guest(site, host)` -> `GuestSpec`: vmid, node, size, onboot, startup,
  storages, image, NICs with the parent's bridge, mounts, the kind's keys.
- `memory_budget(site, node)` -> `MemoryBudget(node, total, reserve,
  guests, free)`: the node's hardware profile `memory` less its
  `memory_reserve` (what the host keeps for its OS and the ZFS ARC)
  against the guests that start with it; `free` is total less reserve
  less guests. A guest without `memory` counts its kind's default,
  `guests.GUEST_MEMORY_DEFAULT`, the hypervisor's config default for the
  kind (Proxmox `pct.conf` and `qm.conf` `memory`), so
  an unsized guest is never free; `guest()` keeps its `memory` unset,
  since the default is the hypervisor's to apply. Where the profile
  declares `memory`, the budget is a loader check as well: a node whose
  `onboot` guests take more than total less reserve is refused, the
  message naming the reserve. A guest that does not start with the node
  is not counted, and a node whose profile is silent keeps the budget a
  query. A profile's `memory` and `memory_reserve` come together
  ([hosts.md#hardware-profiles-and-bios-policy](hosts.md#hardware-profiles-and-bios-policy)).
- `cluster_peers(site, host)`, `cluster_of(site, host)`, `backup_nodes(site, job)`.

vmids are unique within the model; nothing checks them against a live
cluster.

## Connection

`connection(site, host)` says how the controller reaches a host, with
which user, through which carrier, and what else leads there (`public`,
`behind`); which hosts a run reaches at all is the host's state
([hosts.md#the-states](hosts.md#the-states)). In order:

1. A play target outside the converge
   ([inventory.md#play-targets-outside-the-converge](inventory.md#play-targets-outside-the-converge)):
   ssh with its own `login.user`, through its carrier to its address on a
   segment the carrier holds, without a carrier to its first address. No
   address is guessed for a carrier sharing no segment: the load refuses
   that carrier; a carrier reached only by `pct` or not at all makes the
   target a check finding
   ([inventory.md#play-targets-outside-the-converge](inventory.md#play-targets-outside-the-converge)).
   Its reach is the site's declaration, not checked against the flows.
2. A cloud VM: ssh to its address on a `vpn` or `node-tunnel` segment
   ([segments.md#segment-roles](segments.md#segment-roles)), with `public`,
   its first public name (`<name>.<base domain>`, empty where it has none):
   before the tunnel exists, and while it is gone, only the public side
   answers, and a run chooses
   ([../converge/index.md#the-way-to-a-cloud-vm](../converge/index.md#the-way-to-a-cloud-vm)).
3. `ssh` to the host's first address on its ssh endpoint (a service with
   an `ssh` endpoint it provides, the product type `ssh`) where the first
   matching rule of its firewall and, where the traffic crosses it, of the
   appliance admits every prefix of the site's `controller`
   ([policy.md#the-controller](policy.md#the-controller)) on the
   endpoint's port, for each address family the controller has, IPv4
   first (`servers.verdict`,
   [services.md#resolvers-and-time-servers](services.md#resolvers-and-time-servers));
4. else, for a guest whose every address sits on a segment the controller's path
   does not route (its own segment and, where that one is routed, every
   segment an appliance gateways,
   [segments.md#the-gateway-row-and-routing](segments.md#the-gateway-row-and-routing); a node's host-only bridge, an Incus host's
   bridge are neither), ssh to its address on a segment its parent holds, with
   the parent as the jump, where the guest's own rules admit the parent's
   address there to its ssh endpoint; the implicit `jump-<parent>-<guest>` flow
   admits exactly that ([policy.md#implicit-flows](policy.md#implicit-flows)), so in
   auto this step holds without a declared flow, and with the kind `jump` in check or
   manual a container falls back to `pct`;
5. else, for a container on an `incus-host`, ssh to its first address through
   that host; for any other container, `pct` through its parent's connection; where
   the node is unreachable too, the refusal names the node and carries
   the node's reasons;
6. else the query raises `ModelError` naming, per address, the flow that
   denied it, that no rule admits it, or that its segment is routed from no
   other: no address is guessed. Such a
   managed host or play target is a check finding of the load, not a
   refusal ([inventory.md#unreachable-hosts](inventory.md#unreachable-hosts)).

Every controller prefix of a family must be admitted, since the model
cannot know which of them the controller sits in. A family the rules deny
falls through to the next: with IPv4 denied and IPv6 admitted, the answer
is ssh on the host's IPv6 address. An earlier deny wins over a later
allow, and a host without an ssh endpoint is never reached by ssh.

The rules judged are those of the declared flows and of the derived flows
other than a command account's caller flows (`derived.COMMAND_ORIGIN`;
`servers.verdict` takes the flow subset). A caller flow opens sshd for one
forced command, never for the controller's session, so it is no path even
where its source holds the controller; removing every declared admin flow
leaves `connection` refused. On a site without a `controller` (one
whose `admin-sources` has no members) `connection` refuses every host the
rules decide (steps 3 to 5), a container too, since its node is reached by
ssh; play targets and cloud VMs on a tunnel are still reached, their reach
being declared, not derived from flows. A site makes a host reachable by
binding its ssh service and declaring the
flow from the controller; the same rules open the firewall the connection
then uses.

`behind` names a gateway: a host, no guest and no appliance, whose address in
step 2 or 3 lies on a `vpn` or `node-tunnel` segment it shares with a managed or
cloud host that lists it as a WireGuard peer and ends, by its own IKEv2 responder,
a pool the site's `controller` sits in. With that responder down the pool is gone
and the host is reached through the gateway; the implicit `jump-<gateway>-<host>`
flow admits the gateway's address on that segment to the host's ssh. A run takes
that hop only where the tunnel address does not answer directly. With the kind
`jump` in check or manual the site states the flow itself, else the host's own
rules shut the hop.
