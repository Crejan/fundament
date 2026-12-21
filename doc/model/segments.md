# Segments and attachments

*Explanation.*

The address plan of a site and who holds which address on it. A segment is a plan; an
attachment is a host's place in it; every address, DNS name and DHCP reservation derives
from the two. Fields:
[model/README.md#segmentsyml](../../model/README.md#segmentsyml),
[model/README.md#attachmentssegmentyml](../../model/README.md#attachmentssegmentyml).
Parsing is `load_net.py`; address arithmetic `addressing.py`; addresses and names
`resolve.py`; the queries `query.py`. Terms: [terms.md](terms.md).

```mermaid
flowchart LR
  site[site] -->|segments.yml| seg[segment]
  site -->|hosts/| host[host]
  host -->|interfaces| iface[interface]
  att[attachment] -->|index on| seg
  att -->|owner| host
  att -->|interface| iface
  seg -->|gateway index| att
```

## A segment

A segment is one entry of `segments.yml`: an IPv4 `prefix` and exactly one `role`, and
optionally an IPv6 `prefix6`, a `vlan`, a `gateway` index, a `zone`, an
`interface_prefix`, `dhcp` or a device `pool`, `gateway6`, `search`, `slaac` and `note`
(`entities.Segment`). It also carries what crosses its gateway: `egress` and `masquerade`
([policy.md#egress](policy.md#egress), [policy.md#nat](policy.md#nat)), a guest segment's
captive `portal` ([policy.md#portal-clients](policy.md#portal-clients)), a `vpn`
segment's `members` ([people.md#vpn-identities](people.md#vpn-identities)) and
`gateway_access`. The order of `segments.yml` is the site's segment order: addresses sort
by it, and a host's FQDN is taken from it.

Refused at load: two prefixes or two `prefix6` that overlap, a VLAN twice (1 to 4094), a
prefix overlapping loopback, unspecified, link-local, multicast or reserved space
([hosts.md#unroutable-segments](hosts.md#unroutable-segments)), a `search` zone that is
no segment's zone.

## An address is (segment, index)

An attachment holds an index, never an address. The index counts from the prefix's network
address: index 1 is the first host address, index 0 (the network address) and the last
index (the broadcast) are refused (`addressing.host_address`). Renumbering a segment is one
edit of its `prefix`; every row, name, rule and reservation follows. A static address
without a segment of its own (a host-only bridge, a transfer link) is a one-row segment of
role `backend`, so every address still resolves as (segment, index).

## Segment roles

Code selects segments by role, never by name (`entities.SEGMENT_ROLES`). What selects on
each role:

| Role | What selects on it |
|---|---|
| `management` | the interface carrying a management attachment accepts router advertisements (`hostnet.accept_ra`); the appliance's API address and its bootstrap's zone (`bind_opnsense_converge`, `bind_opnsense_bootstrap`); intake searches it, with `dhcp`, for new machines ([../enroll.md#intake](../enroll.md#intake)) |
| `internal` | intake searches it, with `dhcp`; `fundament adopt` takes a new machine's OS address on the one searched `internal` segment when no boot service decides (`adopt.os_segment`) |
| `guest` | the one role a captive `portal` may sit on |
| `backend` | `masquerade` is refused on any other role; a one-row segment for an address without a segment; an Incus host's guest bridge sits on one; a publication's plain upstream (`upstream_tls: none`) runs only across one ([edge.md](edge.md)) |
| `vpn` | `members` is refused on any other role; the appliance terminates it over IPsec where its gateway row is on an `ipsec` interface; a cloud VM is reached on its address there, and a cloud hub's SSH is admitted there ([virt.md#connection](virt.md#connection)) |
| `public` | a service's `exposure` and a `public` extra name sit on one; the appliance's interfaces on one are where the segments it serves leave, masqueraded (`opnsense.public_interfaces`) |
| `node-tunnel` | an estate's `tunnel`; its rows have a fixed shape ([cloud.md#the-node-tunnel](cloud.md#the-node-tunnel)); like `vpn`, a cloud VM's connection and a cloud hub's backbone |

## The gateway row and routing

`gateway` is an index. Its IPv4 address derives whether or not a row holds it, and is the
DHCP `routers` option and the next hop of a host's default route
([hosts.md#uplink-and-default-route](hosts.md#uplink-and-default-route)); its IPv6 address
is the hex-octet address of the index, or `gateway6` where declared (`query.gateway`).

The row at the gateway index is the segment's router (`resolve.router`). Who owns it decides
how traffic between segments flows:

- **An appliance.** The segment is routed (`policy.routed_segments`): traffic between two
  routed segments crosses the appliance, and its forward set, rendered from the flows,
  decides what passes ([policy.md#where-a-flow-renders](policy.md#where-a-flow-renders)).
  Such a segment states `egress` ([policy.md#egress](policy.md#egress)); its clients reach
  the appliance's resolver, time server and echo by derived flows unless `gateway_access:
  false` ([policy.md#implicit-flows](policy.md#implicit-flows)). The interface the row sits on
  carries a `key` (`opnsense.served_segments`).
- **Any other host** (a gateway host of a `backend` segment). The segment is routed from no
  other segment: a host on another segment reaches nobody on it (`servers.verdict`), except
  through a forward or the gateway host's `masquerade` out of it
  ([policy.md#nat](policy.md#nat)).
- **No row.** The address still derives for the hosts on the segment; no host of the site
  routes it.

## Attachments

`attachments/<segment>.yml` is the segment's table: index -> `{owner, interface?, static?,
plain?, retired?, ipv6?, mac?}` (`entities.Row`). A key written twice is refused.

- `owner` is a host of the site; `interface` one of its interfaces. Left out, the row takes
  `<interface_prefix>0` of the segment. `bmc` is the board's own NIC: its name is
  `<owner>-bmc`, and it is none of the host's own addresses (`resolve.host_addresses`).
- One `owner:interface` per segment.
- `static`: the host configures the address itself (its network configuration writes it,
  `netconfig`); without it, on a segment with `dhcp`, the host leases it by reservation.
- `plain`: the name also lives under the base domain.
- `retired`: the index stays taken and derives no name.
- `ipv6: false` drops IPv6; `ipv6: "::a"` sets the interface id.
- `mac` only for an owner without an `interfaces` table (a device); any other owner's MAC
  comes from its interface (a vlan's from its parent, a bridge's from its first port). On a
  segment with `dhcp`, a row that is neither `static` nor `retired` needs a MAC.

What derives from a row (`resolve.Address`): the IPv4 and IPv6 address with their prefix
length, the MAC, whether the segment's DHCP server reserves it (`lease`: `dhcp`, a MAC, not
retired, not the gateway index), and the names below. `query.address(site, host,
segment)` is a host's one address on a segment, `query.addresses(site, host)` all of them.

## Zones and names

`zone` is a label under the base domain. A segment without one carries no names. On a zoned
segment every row that is not retired derives `<label>.<zone>.<base domain>`, the label
being the owner (or `<owner>-bmc`); `plain` adds `<label>.<base domain>`. A host's FQDN is
its name on its own first zoned attachment in segment order
([hosts.md#the-fqdn-and-a-hosts-name-on-a-segment](hosts.md#the-fqdn-and-a-hosts-name-on-a-segment)).
Extra names, retired and public names, the `dns` suffixes and the search list:
[names.md](names.md), [services.md#names](services.md#names),
[services.md#search-list](services.md#search-list).
A name written twice, case aside, is refused naming both homes.

## Pools and DHCP

Three things are called pool here; the [terms page](terms.md#words-with-more-than-one-meaning)
lists the others (ZFS, name, warm and backup pools).

- **The DHCP pool**, `dhcp: true`: the product's DHCP service leases on the segment.
  `query.dhcp_pool` is every index but the gateway, the static rows and the rows without a
  reservation; a leasing row's reservation stays inside. Exactly one DHCP provider has an
  endpoint on the segment, and every type the site runs (DNS, NTP) must be reachable from it
  ([services.md#dhcp](services.md#dhcp)).
- **A device's lease range**, `pool: {provider, first, last}`: a device of the site (a
  provider's router) leases those indices. The product writes no DHCP server and derives no
  DHCP flow; no row may lie inside the range; never together with `dhcp`
  (`query.device_pool`).
- **A VPN pool** is a segment of role `vpn`.

## IPv6: the hex-octet rule

A segment with `prefix6` gives every row an IPv6 address beside its IPv4 one: the last IPv4
octet written as the hex digits of the interface id, so `.66` is `::66`
(`addressing.hex_octet_address6`). Two indices would share an octet under a shorter prefix,
so `prefix6` needs an IPv4 prefix of /24 or longer. A row's `ipv6` overrides the rule; the
gateway's IPv6 address follows it unless `gateway6` names another (link-local, or in
`prefix6`). `slaac: true` says the segment's router announces prefixes; a host keeps its
model address beside the announced one, and the model holds nothing for the latter
([hosts.md#router-advertisements](hosts.md#router-advertisements)).

## Tunnels

A VPN segment's gateway row sits on a tunnel interface of the appliance (`wireguard` or
`ipsec`, no NIC, no MAC), so the policy names the segment with nothing cabled
([hosts.md#interfaces](hosts.md#interfaces)). WireGuard peers route segments and single
addresses ([policy.md#one-address-of-a-host](policy.md#one-address-of-a-host)); who may
connect is the segment's `members`
([people.md#vpn-identities](people.md#vpn-identities)). Each `ipsec` segment with `members` is
an IKEv2 connection of its own, which takes only a certificate naming that segment; one without
`members` admits nobody. The collection side is
[../network.md#tunnels](../network.md#tunnels). A `node-tunnel` segment carries booked cloud
nodes, whose addresses the booking service allocates at run time
([cloud.md#the-node-tunnel](cloud.md#the-node-tunnel)).

## What a site states

- `segments.yml` (required): the segments, in the site's order.
- `attachments/<segment>.yml`: one table per segment that has rows.
- `hosts/<host>.yml`: the `interfaces` the rows name ([hosts.md](hosts.md)).
- `site.yml`: `base_domain`, and `search` for domains that are no segment's zone.

## What check reports

`fundament check` ([../converge/index.md#fundament-check](../converge/index.md#fundament-check))
prints a load problem, one `model:` line each, exit 2, for: overlapping prefixes or VLANs; a
refused range; `prefix6` beside an IPv4 prefix shorter than /24; index 0, the broadcast or an
index outside the prefix; an owner that is no host, an interface it lacks, an
`owner:interface` twice on a segment; a row on a `dhcp` segment without a MAC; a row inside
a device's range, `dhcp` beside `pool`, a range whose provider is no device; a `dhcp`
segment without exactly one DHCP provider, or one from which a DNS or NTP service the site
runs is not reached; a routed segment without `egress`, `egress` on any other; a key on the
wrong role (`masquerade`, `portal`, `members`); a duplicate name. These are stages 3 to 5 of
the load ([loading.md#the-stages](loading.md#the-stages)). A change that moves an address or a flow
also changes the rule set: one `finding:` line while `policy.lock` differs
([policy.md#policylock](policy.md#policylock)).
