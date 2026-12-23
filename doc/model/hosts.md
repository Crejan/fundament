# Hosts, interfaces and hardware profiles

*Explanation.*

What a host is, what its file needs, and what the network and virt renderers
need of it: its ports, routes and board. Fields:
[model/README.md#hostshostyml](../../model/README.md#hostshostyml),
[model/README.md#segmentsyml](../../model/README.md#segmentsyml). Parsing is
`load_net.py`; the checks that need resolved addresses and the queries are
`hostnet.py`, each `(site, host, ...)`. Addresses and names:
[segments.md](segments.md).

## What a host is

A host is one file `hosts/<host>.yml`, named by its file: a machine, guest,
appliance, device or cloud VM of the site. `kind` is its one required key; its
classes say what it is for ([terms.md#base-terms](terms.md#base-terms)), its
attachments where it sits ([segments.md#attachments](segments.md#attachments)).

### The kinds

| Kind | What it is | What the kind implies |
|---|---|---|
| `machine` | a physical box | may name `hardware`, a `bios` policy and `passthrough`; with a class that has `guests` it is a parent and its tier `hypervisor` |
| `container` | a guest | needs a `placement` with container keys; reached by ssh, through its parent, or by `pct` ([virt.md#connection](virt.md#connection)) |
| `vm` | a guest | needs a `placement` with VM keys |
| `appliance` | the router and firewall | tier `appliance`; the segments whose gateway row it holds are routed ([segments.md#the-gateway-row-and-routing](segments.md#the-gateway-row-and-routing)); its interfaces carry a `key`; it may have a `placement` (a router VM); the product owns no sshd on it |
| `device` | a switch, a UPS, a provider's router | never projected into the inventory, so no run reaches it; may lease a segment's device range ([segments.md#pools-and-dhcp](segments.md#pools-and-dhcp)) and be a port's `far_end`; never `disposable` |
| `cloud_vm` | a rented VM | needs a `placement` naming provider and account ([cloud.md#cloud-vm-placement](cloud.md#cloud-vm-placement)); reached on its tunnel address, or while that is gone on its public side ([virt.md#connection](virt.md#connection)); may be a parent |

A class may name the kinds it applies to (`kinds`); a host of another kind is
refused.

### The states

Whether a run reaches a host is a state, not a kind: it follows from the host's
classes, `login`, `parked`, `planned` and the kind `device`. Managed and converged name one
state (`people.converged`).

| State | Which host | Reached by | Runs roles | Tier | Slots | In the inventory |
|---|---|---|---|---|---|---|
| managed | the class `managed`, implied ones included; not parked, no device | `connection`: ssh as root where the flows admit the controller, else through its parent or by `pct`, a cloud VM on its tunnel address ([virt.md#connection](virt.md#connection)); none derives: a check finding | its role list, in the converge's tier plays | yes, `fundament_tier` | its own, its classes' and its services' (`ssh-host-key`, gate `generate`) | yes, in the group `managed`, with `fundament_os` |
| unmanaged | no `managed`, no `login`, not parked, no device | the connection the projection carries, where one derives; a whole-site converge leaves it out | not by a whole-site converge, which targets the group `managed`; by a playbook `fundament play` runs against it, as the appliance's own ([../network.md#the-appliance](../network.md#the-appliance)) | `fundament_tier` is projected; a tier play reaches it only through a `--limit` naming it | its classes', its services', its interfaces' and BMC's; no host key | yes, its axis groups, not `managed` |
| play target | `login` (and optionally `reach`), no `managed` | ssh with its own login, through its carrier where it names one ([inventory.md#play-targets-outside-the-converge](inventory.md#play-targets-outside-the-converge)) | not by a whole-site converge; its site roles run on its carrier (`fundament play linux.site_roles`), never in a tier play | `fundament_tier` is projected; a tier play reaches it only through a `--limit` naming it | `ssh-host-key` (gate `stop`, its key lines, imported), `become-password` with `sudo-password` | yes, with its login; none derives: a check finding |
| parked | `parked: true` | nothing; a `--limit` naming it is refused | none: its role list is empty | none | its host rows still derive (a managed one keeps its `ssh-host-key`); none of its classes', since it leaves every derived host set | only in the group `parked`, with name and kind ([inventory.md#parked-hosts](inventory.md#parked-hosts)) |
| planned | `planned: true` | nothing; a `--limit` naming it is refused, and a limit's hub that is planned is reported and left out | none: no run reaches it, though its role list derives as for any managed host | none | its own, which the run that installs it asks for; a slot only it reads is no other run's | only in the group `planned`, with name and kind ([inventory.md#planned-hosts](inventory.md#planned-hosts)) |
| device | kind `device` | nothing; a `--limit` naming it is refused | none | none projected | what its classes, interfaces or hardware row declare (a BMC) | never |

### Guests and placement

A guest is a host with `placement` on a parent: a machine or cloud VM of a class
with `guests`, which holds an attachment or a carried bridge on every segment the
guest uses. The placement carries size and keys, the image follows the guest's
`os`: [virt.md#placement](virt.md#placement), [virt.md#virtyml](virt.md#virtyml).
A cloud VM's placement is its booking: [cloud.md#cloud-vm-placement](cloud.md#cloud-vm-placement).

### Hardware and CPU rows

A host names its board in `hardware`, a site row; the row names its CPU in `cpu`, a
`cpus.yml` row the boards with that CPU share ([Hardware profiles and BIOS policy](#hardware-profiles-and-bios-policy)).
Role values take the host's first, then the hardware row's, then the CPU row's, then
the classes' ([roles.md#parameter-values](roles.md#parameter-values)); the board's
selection facts pick profile rows ([roles.md#predicates](roles.md#predicates)); the
kernel block merges the other way, hardware lowest ([../linux.md#the-kernel-block](../linux.md#the-kernel-block)).

## A host of a part

`part: <part>` in a host file names the part of the site the host belongs to
([part.md](part.md)): a file `parts/<part>.yml`. The site's load leaves the host out, that
part's load takes it, with its attachments stated in the part's file.

## What a host file needs

For a host of a class the site already has:

1. **Copy a sibling.** Take a host file of the same class and kind (`fundament doc`
   lists hosts with their classes; or search `hosts/` for the class) and change what
   is the new host's own: interfaces, hardware, placement, `params`.
2. **The minimal keys.** `kind`, `classes`, and with `managed` (implied counts) an OS:
   the site's `default_os`, or the host's own `os` where it differs or the site states
   no default ([The operating system](#the-operating-system)). `interfaces` with each port's `mac` (or `match`)
   where a row leases on a `dhcp` segment; a guest's `placement`; a board's `hardware`
   where its values or a BIOS policy matter.
3. **The attachment rows.** One row per segment in `attachments/<segment>.yml`:
   `<index>: {owner: <host>, interface: <port>}`, at an index no row, gateway or device
   range holds ([segments.md#attachments](segments.md#attachments)). A guest's parent
   must hold the same segments.
4. **What derives without being stated.** Addresses, names and the FQDN, the DHCP
   reservation, the tier, the role list and its values, the flows to the services it
   provides, and its slots. A managed host's `ssh-host-key` slot
   (`host/<host>/ssh-host-key`) has gate `generate`: `fundament secret init` on that ref,
   or phase 0 of the first converge that targets the host, creates it and writes the
   public half to `public/host/<host>/ssh-host-key.pub` in the operator's checkout
   ([../secret-store/ansible.md#secret_gate](../secret-store/ansible.md#secret_gate));
   the host's converge installs the private half once the half is committed
   (`fundament.linux.ssh_host_key`; [inventory.md#host-keys](inventory.md#host-keys)).
   The first contact stays trust on first use, or the line carried for the host.
   The half must be committed: the runner seeds the run's known hosts from the pinned
   commit's snapshot. A host with a committed half is checked strictly against it, or a
   line carried from an earlier contact; without one it is trusted on first use
   ([../converge/index.md#host-keys](../converge/index.md#host-keys)). A realm member
   adds a `join-password` slot ([inventory.md#realm-members](inventory.md#realm-members)).

After the edit, `fundament check`
([../converge/index.md#fundament-check](../converge/index.md#fundament-check)) shows a
wrong row or key as a `model:` line (exit 2), and as `finding:` lines a host no
connection derives for (no flow admits the controller to its ssh,
[inventory.md#unreachable-hosts](inventory.md#unreachable-hosts)), an input no level
sets ([inventory.md#refused-inputs](inventory.md#refused-inputs)), and `policy.lock`
while it differs: the host's own firewall rules and the derived flows to and from it
change the rule set. `fundament flows` shows the lines added; review them, `fundament
flows --apply`, commit the lock with the host
([policy.md#policylock](policy.md#policylock)). A machine taken in from the wire gets
its file and rows from `fundament adopt` ([../enroll.md#intake](../enroll.md#intake)).

## Interfaces

An interface row carries what a renderer writes into the host's network
configuration, never an address: addresses derive from attachments.
Load-bearing rules:

- A port is identified by its MAC, or by `match` where nobody has read the
  MAC (a driver for a radio, the original kernel name as the last resort),
  never both.
- `role` (a field port, a test pair) says what the port is for, independent
  of how it is addressed: an attachment, a `static` address or nothing. lldp
  leaves every port with a role out; `unattached` lists the address-less ones.
- An appliance's `key` (`wan`, `lan`, `opt<N>`; `enc0` on an `ipsec` interface, the IPsec
  group policy-based tunnels arrive on) is unique; the appliance's NIC order is the list order.
- A WireGuard interface's `peers` name hosts that have a WireGuard
  interface themselves; `allowed` segments route to the peer, and a `{host,
  segment}` entry that host's one address there
  ([policy.md](policy.md#one-address-of-a-host)); `endpoint` is
  `{segment: S}` (the segment it is dialled on) or `{name: <public name>}`, exactly one (`wireguard_peers(site, host, iface)`). On an
  appliance `allowed` may name a segment another host gateways (a hub's
  bridge): a route, never a pass ([policy.md](policy.md#the-appliances-own-inbound-set)).
- A tunnel interface (`wireguard`, `ipsec`; `TUNNEL_TYPES`) has no NIC and no
  MAC: the host dials it itself. On an appliance it takes a `key` like a port
  and its attachment is the VPN segment's gateway row, so the policy can name
  the segment with nothing cabled; a placeholder port with an invented MAC is
  the wrong shape. An `ipsec` interface of a managed Linux host takes no `key`: it is the gateway
  row of the vpn segments the host terminates as the provider of an `ikev2` service, and the load
  refuses one without the service ([../network.md](../network.md#the-ikev2-responder-of-a-linux-host)). On a guest the attachment is the guest's own
  (`hostnet.tunnel_interfaces`): the placement check asks the parent for no
  address and no bridge on that segment, and the guest gets no NIC for it. A
  MAC on one is refused; `listen_port` and `peers` stay WireGuard's.
- A static address without a segment of its own (a host-only bridge, a
  transfer link) is a one-row segment of role `backend`. There is no
  segment-less address kind, so every address still resolves as (segment,
  index).
- A bridge may pin its MAC to a port beneath it, `mac_from: <port>` (through
  vlans and bonds; the port has a MAC of its own), so the node's address
  survives a bond failover; the node's bridge stanza carries it
  (`proxmox_network`). Without it the kernel chooses. Never with `mac`.
- A MAC is unique across the site: `duplicate mac` names both rows. One
  exception, the operator's acknowledgement and never a default: two NICs on
  two hosts that share no segment may carry one MAC when both rows say
  `shared_mac: true` with a `why` (a licence hostid, one instance per L2
  domain). An attachment row's MAC never shares.

- `carries: <segment>` on a bridge: the parent bridges the segment for its
  guests and holds nothing on it. No row, so no address, no DNS name, no DHCP
  slot and no firewall rule; `carried(site, host)` answers, and the guest's NIC
  and the node's bridge stanza read it. An attribute rather than a row without
  an address, so none of the many address readers has to skip it. The bridge
  and what lies beneath it count as in use, and take no router advertisements.
  Refused: on anything but a bridge, with `dhcp`, `static` or `role`, on a host
  of no class that carries guests or an Incus host, an unknown segment, one carried twice or one
  the host holds an address on, and one no guest uses (a cluster member passes
  on another member's guest, since the bridge must exist before the guest moves).

`unattached(site, host, role=None)` lists the ports without an
attachment.

## Unroutable segments

Every host address derives from a segment, so `segments_of` refuses a
`prefix` or `prefix6` that overlaps a range in `load_net.NOT_ROUTABLE`:
loopback, unspecified, link-local, multicast and reserved. Overlap, not
containment, so a wide prefix that covers a refused range is refused too.
A segment on loopback would make a managed host the controller itself
(Ansible's implicit localhost); the others hold no unicast host. The
projection's backstop on the derived addresses:
[inventory.md#the-controller-is-no-site-host](inventory.md#the-controller-is-no-site-host).

## Uplink and default route

`uplink(site, host)` is the interface that leases the host's way out. It
is marked where a host leases on two segments, and where it has no lease at all
(a static uplink); with exactly one lease it derives. On a host whose netplan the product writes, the uplink port's `mac`
(a bond's, pinned to member 0's) is the one source MAC the uplink's egress filter
lets leave ([../network.md#interfaces](../network.md#interfaces)); a leased uplink
has one anyway, a flagged uplink with a static address needs it said.

`default_route(site, host)` resolves in this precedence:

1. the declared `default_route` segment's gateway;
2. the uplink's lease;
3. the one static attachment behind a gateway.

A `cloud_vm` may instead name in `default_route` a port that has no attachment (the port
the provider assigns an address to): its way out is then that interface alone, with no
segment, prefix, gateway or address, since the provider's network is never a model value.
A rented VM (`network_managed: false`) that holds an attachment on a `public` segment instead
is a finding ([findings.md](findings.md#finding-rented-vm-attachment)): the placeholder address
would be taken for the host's own.
The interface either form leaves by is the one a masquerade the VM performs for its guests (a
cloud hub) and the hub firewall's guest egress rule take. A name
that is a segment of the site is the segment.

A host with static attachments on two gatewayed segments must declare
`default_route`: the model refuses to guess between them. `routes(site,
host)` gives the declared extra routes; each gateway lies on one of the
host's segments.

## Router advertisements

`accept_ra` is a host switch, not an interface field. When on (the
default), the interface carrying the management attachment and each
interface carrying an attachment on a segment with `slaac: true` accept
router advertisements and autoconfigure (`accept_ra(site, host)`); every
other interface takes none. Off turns them off everywhere, a `slaac`
segment included. Every renderer that writes RA settings reads this one
function; today that is the hypervisor's `/etc/network/interfaces`
(`fundament.virt.proxmox`), which turns RAs and autoconf off on a bridge
with ports outside the list. The netplan the product writes for other hosts
does not read it: its uplink takes advertisements whatever the switch says,
and its drop-in keeps their routes at the metric of the uplink's leases
([../network.md#interfaces](../network.md#interfaces)).

`slaac` is the segment's fact that its router (a device, say a consumer
router announcing the provider's delegated prefix) announces prefixes. It
is legal beside `prefix6`: the host keeps its static address and gains the
announced one. Nothing else follows from an autoconfigured address: the
model holds no address for it, the directory and DNS get no record of it,
and the firewall writes no rule for it. A host is reached by its model
addresses only.

## Hardware profiles and BIOS policy

A profile states the board's facts (memory, cores, wake-on-LAN, serial
consoles with the preferred one first, firmware, TPM, BMC) and the BIOS
settings the board requires. Profiles are site rows
([catalogue.md#hardware-profiles-are-site-rows](catalogue.md#hardware-profiles-are-site-rows)).
The facts that select roles (CPU row, GPU, out-of-tree modules, BMC
sensors) and the role values that follow a board:
[roles.md#predicates](roles.md#predicates),
[roles.md#parameter-values](roles.md#parameter-values).

A host may state its own BIOS policy, keys from the vocabulary in
`entities.py`. It needs a hardware profile, and it may never contradict the
profile's required settings: the loader refuses the host, so a policy that
would brick the board never reaches a renderer.

A profile's `memory` comes with `memory_reserve`, the MiB the host keeps
for itself, below `memory` (0 is a statement and loads) and refused without
it. A row with `memory` and no reserve gets the product's default,
`entities.memory_reserve_default`: 2 GiB for the system plus a tenth of the
memory, the ZFS ARC's default ceiling since Proxmox VE 8.1. The two are the
hypervisor's budget ([virt.md#queries](virt.md#queries)).

`wol: true` says the board wakes on LAN; its one consumer is
`fundament.linux.boot`, which sets it on the default route's physical port
([../linux.md#boot](../linux.md#boot)).

## The FQDN and a host's name on a segment

Every kind of name side by side: [names.md](names.md).

`query.fqdn(site, host)` is the host's FQDN: its label on
`query.fqdn_attachment(site, host)`, the host's own first attachment (not
the BMC's, not retired) in the site's segment order whose segment has a
zone, as `<label>.<zone>.<base domain>`. It is the string the resolver
answers for that attachment ([services.md#names](services.md#names)); a
test holds it inside `names()`. `None` where no own attachment sits on a
zoned segment.

Why this rule: it rests on declared order alone. The name the controller
reaches the host by would move with a flow or the controller and rename
hosts, which breaks keytabs. Cost: a multi-homed host whose wanted name is
not on its first zoned attachment needs its segments reordered, until a
declared attribute exists.

A host's extra name (`names: [{name, at?, retired?, public?, zoned?, vpn?}]`) lands
under the base domain, `<name>.<base domain>` (a dotted name is a relative
part there: `pub.docs`); with `zoned: true` it lands under the zone of its
attachment's segment, `<name>.<zone>.<base domain>`, exactly like the
attachment's own name, and is refused at a segment without a zone. A
`public` name sits at an attachment on a segment with role `public`, except
on a cloud VM: there it names the provider's address, which no attachment
of the site holds, so it takes no `at` and no zone, no resolver of the site
answers it, and it is a dynamic record of the public zone the provider
driver's play writes ([edge.md#public-records](edge.md#public-records)). A
publication the VM serves under that name derives no site name either (no
appliance override, no principal); the VM's own names under its tunnel zone
stay. A site that wants the name internal leaves `public` off, and loses the
public record with it ([edge.md](edge.md#what-a-publication-contributes)). The
realm's CA name stays unzoned, the directory's convention. On an appliance
that terminates IPsec, `vpn: true` marks the public name a VPN client dials,
the responder's IKE identity: a box with two public names loads only with one
marked ([network.md](../network.md#the-appliance)). Under a `dns`
suffix every name answers as its first label
([services.md#names](services.md#names)).

`query.name_on(site, host, segment)` is the host's name on one segment,
`<host>.<zone>.<base domain>`, `None` where the segment has no zone: the
one formatter of a segment name outside the resolver. The share server's
name, the IdP's federation name and a cluster peer's name
(`guests.cluster_peers`) mean "the name on this segment", not the FQDN,
and call it.

## The operating system

`os` on a host is the key of an OS definition
([catalogue.md#operating-systems](catalogue.md#operating-systems)). A site states
the one its hosts run once, as `default_os` in `site.yml`, a key of the same table:
every host with `managed` and no `os` of its own takes it, machine, appliance, cloud
VM or guest alike, a parked one too, and a host that states `os` keeps its own
([../adr/site-states-its-default-os.md](../adr/site-states-its-default-os.md)). A
managed host without `os` on a site without `default_os` is refused at load, not
reported as a finding, since `role_list` has no answer without a family and an empty
list would read as "no roles". On a host without `managed`, `os` is optional, checked
against the same table, no gate reads it, and the default is not given to it: an
unmanaged guest's image and an unmanaged appliance's system are their own.

There are two levels, the site and the host: no class, kind or part states a default
(a part takes its site's `site.yml`, [part.md](part.md#what-follows-from-the-site)),
and no class states a host's `os`. A `default_os` in neither table is refused once,
under its own name.

The load writes the default into `Host.os` (`load_net.with_default_os`) before
anything reads it, so rows, images, media, the projection and the pages see one
resolved key; `Host.os_defaulted` says it is the site's, which the host page and a
load refusal over that key say too. `query.os_of(site, host)` is that key's definition;
nothing else derives it, and a guest's image follows it
([virt.md#virtyml](virt.md#virtyml)). `query.os_like(site, host)` is the family's
`like`, else the family: the key for model-side selection.

Changing `default_os` changes the OS of every host that takes it, in one line. A host
that still runs the old one is refused by the gate until it is upgraded or states
that `os` itself, so give each host that stays behind its own line first.

The fact picks rows, and the gate proves it
([../converge/index.md#the-os-gate](../converge/index.md#the-os-gate)). Left
underived on purpose: mirrors (`site.mirrors`, chosen in `base`), package and unit
names (role mechanism, by `os_family` in each role's `vars/`), and a group per
family, which has no consumer.

## Other host attributes

`passthrough` lists the PCI devices guests may own (machines only;
[virt.md](virt.md) checks a guest's `pci` against it). `kernel` (a block, also on a class, a CPU row and a hardware row; [../linux.md#boot](../linux.md#boot)), `kernel_hold`,
`network_managed` and `disposable` are read by the base and enroll areas;
their meaning is the README's. `subscription` states that a Proxmox node holds a subscription
([../virt.md#a-subscription](../virt.md#a-subscription)). `outbound: fenced` (also a class's)
states that the host's outbound default is drop and only what a flow from it states is open
([policy.md#outbound](policy.md#outbound)); absent, it is open. `params` (the host's role values, any
option its roles declare and no binding writes, the first level) is
[roles.md#parameter-values](roles.md#parameter-values);
`login`, `reach`, `parked` and `planned` are
[inventory.md](inventory.md); a cloud VM's `placement` is
[cloud.md#cloud-vm-placement](cloud.md#cloud-vm-placement).

`console: {via: <host>}` records that the host's serial console hangs on
another site host's serial port (a USB adapter): the `via` must be a host of
the site and not the host itself. A recorded relation and nothing more:
no renderer reads it, the getty on the console is the hardware row's
`consoles` ([../linux.md#boot](../linux.md#boot)).
