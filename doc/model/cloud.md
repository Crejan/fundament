# Cloud providers, cloud VMs and booking estates

*Explanation.*

What the model holds of a cloud provider, of the VMs the site keeps there,
and of a booking estate whose nodes are booked per person and are no model
hosts. Schema: [model/README.md#siteyml](../../model/README.md#siteyml)
(the `cloud` provider), [model/README.md#cloudyml](../../model/README.md#cloudyml).
Parsing and checks are `load_cloud.py`; queries `cloud.py`.

## The provider entry

A `cloud` provider in `site.yml` names its driver, its accounts with their
purpose (`service`, `booking`, `image`) and the image prefix the bake
program writes under. Each account has its own credential slot
(`site/provider/<provider>/<account>/token`, gate `stop`): a booking service and an image bake run
with credentials that cannot do each other's work.

Two switches are off in the product and the site's to set: `ipv4_only` forces IPv4 resolution of the provider API, `ingress`
lets the driver render the flows to its VMs into the provider's firewall.
`provider_ingress(site, provider)` gives those rules per host, from
`flows_to`, and is empty while `ingress` is off: the flows stay the one
home of who may reach a cloud VM.

No check ties a placement or an estate to an account's purpose: no rule
says which purpose a VM needs.

## Cloud VM placement

A `cloud_vm` host requires `placement`: provider, account, instance type,
location (a region of the provider in the provider's own spelling, upper case and
underscores included, or `auto`), image (a provider image name
or a registry family), OS volume size, and optionally `spot` (an interruptible instance at the provider) and a `description` the provider shows. `auto` takes an image name only: a
family is a volume in a location, which `auto` picks at the order.

Instead of one instance type and one location a placement may state `candidates`: an
ordered list of rows `{instance_type, location}`, first row preferred. It is the site's own
order of preference and its statement of where the host's data may lie: an order takes the
first row the provider has free and never one outside the list. The load refuses both forms in
one placement, an empty list, a repeated row, `location: auto` in a row, a region the provider
does not have, and an `image: {template: <family>}` whose rows name more than one location (a
template is a volume in one location). `auto` is another thing: the provider's price decides,
the stated type is ignored and any location may be taken; it stays for the bake target.
A reader of a placement's type or location reads `rows`, which is the one combination or the
list ([cloud.md#verda_provision](../cloud.md#verda_provision)). `instance_name` defaults to the host
name; the A/B recovery slot overrides it, which is why it is a field. It is
unique per provider and account: a driver that keys instances by name would
converge two hosts onto one instance. The
public address is never stored: the provider assigns it and may change it,
so it is the driver's to read, not a model fact. A data volume is a
`storage.yml` volume with the provider's volume `type`, admitted on cloud
hosts only (one volume row shape, [storage.md#volumes](storage.md#volumes)).

The controller reaches a cloud VM on its address on a `vpn` or
`node-tunnel` segment ([virt.md#connection](virt.md#connection)); before the
tunnel exists, and while it is gone, at its public name or at the address
`--at` states
([../converge/index.md#the-way-to-a-cloud-vm](../converge/index.md#the-way-to-a-cloud-vm)).

## The template registry

`cloud.yml` `templates` is the one registry of what may be booked, for
service VMs and nodes alike: rows of provider, families, image name, and
optionally version, region, note. `cloud_templates(site, family,
region=None)` gives a family's rows in a region or any. A placement's
`{template: <family>}` and an estate's families must have a row of their
provider. A row's image name starts with its provider's `image_prefix`,
the namespace the bake program writes under; one row per provider, family
and region, a row without a region being its own key (the any-region row
and a region's row are no duplicates).

The bake ledger (what was baked when, from which inputs) is not model data:
only the bake program and the operator read it, no query or converge does.
It stays with the image builder. The registry row is what may be booked;
the ledger is how it came to exist.

## Booking estates

An estate is one booking deployment: the `cloud-booking` service that books
nodes, the provider account it books on, the node class booked nodes take
their values from (nodes are no model hosts), the families,
the warm pool, the receiver it notifies, the node group, the tunnel, the
`node-anchor` service and its public endpoint. The booking program is the
package `python/booking`; the estate is what its role (`bind_booking`,
[../cloud.md#booking](../cloud.md#booking)), the anchor reconciler and the
node-push contract read.

Load-bearing rules:

- **One active booking host.** `standby` is a cold host; a standby that is
  the booking host is refused, and so is
  one that is no host of a machine kind (`load_cloud.STANDBY_KINDS`: no
  device, no appliance), since the booking service moves onto it. Exactly one
  booking service active per account is the booking service's lease, not
  a model check.
- **The management peer is its own fact** (`management_peer`): the host that
  holds the node tunnel's second row, the WireGuard peer the anchor keeps for
  management. Default the booking host; a live estate whose tunnel runs on the
  standby names it there. Anything but the booking host or the standby is
  refused, and so is a second row of another host. The row is optional:
  a booking host that reaches the anchor routed (through the site's
  VPN) or on the anchor's own bridge needs none; a `management_peer` the estate
  names needs it.
- **The group has a gid**: it is the booked nodes' primary group on both
  backends ([people.md#estate-persons](people.md#estate-persons)).
- **The endpoint is a dynamic public record.** The anchor's provider
  address changes on a rebuild; nodes dial a stable name. The model derives
  a public record for the endpoint marked `dynamic` with the anchor host,
  and the provider driver fills its value
  ([edge.md#public-records](edge.md#public-records)). A public-dns zone
  must hold the name, else the estate is refused.
- **Two estates never share a tunnel.**
- **The shapes hold.** The warm pool's `warm` and `per_pair` are at most
  its `max`; the node class's `kinds` admit `cloud_vm`, since booked nodes
  take their values from it.

The product defaults of the timing fields (concurrency, poll interval,
retention, the wait ceiling in days) come from the booking specification
and are the README's.

## The node tunnel

A segment of role `node-tunnel` carries the nodes' /32s, allocated at run
time by the booking service, so the model holds one or two rows: the first
host index is the anchor's, the next, where there is one, the active booking
host's, the one management peer (optional; `node_tunnel`'s
`management_peer` is None without it, and the WireGuard binding then adds no management peer). A third row is refused
(one management peer per anchor, the assumption the node-push contract and the
reconciler state). The rows sit on WireGuard interfaces; the segment has no
pool, and its prefix leaves at least one host address beyond the rows. These shape
checks run on every `node-tunnel` segment, whether an estate names it or
not; the estate check adds only who holds the rows (the anchor, the
booking host).

`node_tunnel(site, estate)` gives what the anchor and the booking host
render: the prefix, the anchor and its tunnel address, the endpoint and
port, the destinations, the management peer and the keepalive.
`destinations` are the /32s the allow flows from the tunnel segment (or a
group holding it) reach. Consumption is a flow, not a list: a site lets
nodes reach a service by writing the flow, and the tunnel's routes follow.
A broader source (`any`) or a host's own tunnel /32 contributes no
destination, so a site-wide rule does not route every node everywhere.
An implicit flow counts as a stated one: a forward whose `from` names the
tunnel segment (or a group holding it) routes its service to the nodes; one
from `any` does not, and a hand row from the tunnel segment is then the only
route (the twin finding says so, [policy.md#duplicates-and-coverage](policy.md#duplicates-and-coverage)).

## DCV on booked nodes

The node class runs `dcv_server`, whose license endpoint comes from the `dcv`
service the host provides, as on every seat
([../workstation.md#what-a-site-provides](../workstation.md#what-a-site-provides)).
A site states one provided by the node class, `license` naming the
`dcv-license` service the nodes check out from, or empty where the provider
licenses DCV itself. Without it the builder host is refused, so no image is
baked without a licence statement. The endpoints' segments are ones the
builder holds an address on. The service derives a license flow from the node
class, which admits the builder; booked nodes are no model hosts and reach the
license service by a forward or a flow from the tunnel segment.

The builder's endpoint is the nodes': the image is baked on it. A node routes
only the tunnel's destinations, so neither the provider's name nor a forward's
address on a site segment reaches it. A host of an estate's node class
therefore takes the license provider's address that the tunnel's flows to the
service route, on the service's own `rlm` port
(`cloud.tunnel_destinations`); where none routes one, the binding refuses it.

A forward whose `from` names the tunnel segment admits the segment's whole
prefix at its via host, even where the tunnel routes the nodes straight to the
provider's /32: a stated source is admitted, and the model cannot know the
nodes never take the forward.

## Product types

`cloud-booking` and `node-anchor` (WireGuard over UDP) ship with
observability blocks. The anchor's reconciler is a command account of
`node-anchor` with `from: {type: cloud-booking}`: the model fixes its
callers, the booking hosts, so the site names none in `command_callers`
and the account is active wherever the anchor is. Its privilege is a grant
of the same block naming it
([people.md#command-accounts](people.md#command-accounts)).

Slots: per estate the node login key (`node-key`, generated; its public
half is baked into images) and the notifier credential (`notifier`,
[written by the chat server's converge](secrets.md#a-slot-a-converge-writes) where that is a
chat service of the site, else gate `stop`); the management and anchor tunnel keys are the WireGuard interface
slots ([secrets.md#entity-slots](secrets.md#entity-slots)). A person's
automation key for booked nodes:
[secrets.md#person-and-account-slots](secrets.md#person-and-account-slots).

## What a site provides

- Per cloud provider: driver, accounts with their purpose, image prefix;
  one credential per account, imported.
- A placement on every `cloud_vm`, instance names apart per account.
- `cloud.yml`: registry rows for every family it books or places, image
  names under the provider's prefix; per estate the fields above, a
  `node-tunnel` segment with the two rows on WireGuard interfaces, a
  `public-dns` zone holding the endpoint, the notifier credential where no converge writes it.
- The flows from the tunnel segment to whatever nodes must reach.
- A `dcv` service the node class provides, naming the nodes' license service.

Not built: no driver reads `provider_ingress`. The anchor's reconciler is
[../cloud.md#node_anchor](../cloud.md#node_anchor). The driver that fills the dynamic record:
[../cloud.md](../cloud.md).
