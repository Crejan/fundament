# Services, names and DHCP

*Explanation.*

A service is a binding of a catalogue type to providers. Fields and the
product type list with each type's parameters:
[model/README.md#servicesyml](../../model/README.md#servicesyml). Parsing is
`load_svc.py`; names are `resolve.py`; the search list, resolvers, time
servers and DHCP options are `servers.py` (exported from the package under
the same names).
Publications and TLS on a binding: [edge.md](edge.md).

## Types and bindings

The product catalogue carries a type for every service an area names, so a
renderer selects by type and never by service name. A binding sets the
type's typed parameters
([catalogue.md#typed-parameters](catalogue.md#typed-parameters)). Where a
type's units are named, they are the software's own unit names.

`syslog`'s `transport` (`plain-tcp`, `tls` or `pull`) has no default and
every binding states it: a safety-relevant attribute is declared, never
defaulted, the pattern of a publication's `auth` and a segment's `egress`.

`mesh-peer` (home-fix-b) names its `mesh` provider, the segments the peer
`routes` for the mesh (each a segment of the site; forwarding follows their
families) and whether it is the mesh's `exit_node`; the routes are assigned
in the mesh's management, the peer's mesh address is the client's and no
attachment ([../network.md#the-mesh-peer](../network.md#the-mesh-peer)).

`dns-zone` names a zone a source fills between two converges, the host that
serves it and the source (`static`, or a cloud provider with an adapter);
every `dns` provider forwards the zone there
([../network.md#dynamic-zones](../network.md#dynamic-zones)).

## Forwards

`forwards` publishes one endpoint (a single port) on another host's address
by DNAT. The `via` host is not a provider of the service, but for an
appliance remapping its own listener (a portal's login port to 443 on the
segments it serves): then `port` differs from the endpoint's, the segment
is one the endpoint is provided on, and the forward lands on the
appliance's own address there. The service needs a host provider: DNAT
reaches one address, not a class. A
forward is not `exposure` (an address on a public segment); it feeds
`nat(site, host)` of the `via` host ([policy.md#nat](policy.md#nat)). With an
appliance as `via` it is the appliance's port forward (area `forward`), and a
listener behind a tunnel of the appliance also gets a source NAT on the tunnel,
so its reply returns that way ([../network.md#the-appliance](../network.md#the-appliance)).

On an appliance `segment` may be a list: the first segment holds the
published address, and every further one takes the same address and port on
its own interface, an IPsec pool on the IPsec group. Clients there reach a
listener on another segment's address (a portal's login name) on the same
port; one forward is one address, so a refusal names a segment the appliance
holds no address on, and only an appliance takes a list.

A declared flow to a service reaches it where a forward through another host
publishes it too: the via host's address on the forward's segment, on the
forward's port. So a flow to a licence server on a hub's bridge renders at
the appliance toward the hub's tunnel address. The via host's own firewall
takes no rule (the DNAT passes the traffic by it), and an appliance's own
forward needs none (its `pass`).

`from` is required: a segment, a foreign row or `any`, so nobody publishes a
port to everyone by leaving a key out. The node writes one DNAT rule per IPv4
prefix, and retires a rule that left the model or changed its source or port.
An Incus host forwards by a `nat=true` proxy device, which takes no source;
there the limit is a chain in the mangle table the packet meets before the
device's DNAT, admitting each IPv4 prefix and dropping everyone else
(`doc/virt.md`, incus_host). Refused: a source with no IPv4 prefix, since the
rules are IPv4. IPv6 is not forwarded: the listener is the via host's IPv4
address. A forward only publishes; admission at the provider is a flow, and a
forward whose `from` (not `any`) has an IPv4 prefix no allow rule of the
provider's rule set admits on the forwarded endpoint is a finding naming that
prefix, until a flow from the source to the service is declared.

The forwarded port must be free on the `via` host's address on the
segment: a forward whose protocol and port fall inside an endpoint (port
ranges included) of any service `via` provides there is refused, and so
is a second forward on the same `via`, segment, protocol and port, on each
segment a list names. The
collision is per protocol: a udp forward beside a tcp endpoint of the same
number is fine. The check runs after the service and DHCP checks, whose
providers it reads.

## Search list

A segment's `search` names the zones a short name is tried in (default the
segment's own zone), then the base domain, then `site.yml`'s `search`, whole
domains for a name space that is no segment's zone. `search_list(site,
segment)` is the one list for `resolv.conf` and DHCP option 119 alike, so
the two cannot drift; there is no separate `domain_search`.

## Resolvers and time servers

`resolvers(site, host)` and `time_servers(site, host)` follow one rule
over the `dns` and `ntp` providers, and `dhcp_options` hands a pool's
clients the same:

1. A provider serving on one of the client's own segments is reached
   there. The model derives the flow that admits the segment to it
   (`dns-<segment>-<provider>`, `ntp-<segment>-<provider>`,
   [policy.md#derived-flows](policy.md#derived-flows)), so its own
   firewall lets the clients in.
2. Otherwise, per provider, the nearest address the declared flows admit:
   routed segments first, then site order, taking the first address that
   the first matching rule of the provider's firewall and, where the
   traffic crosses it, of the appliance allows from the client's segment
   (or the host's address) on any port endpoint of the service, with the
   endpoint's own segments and protocol. No matching rule means dropped.
   The ports are the binding's, never restated: a binding that moves its
   endpoint is checked on the moved port.

A host that provides a `dns` service and chooses none asks that service's
`upstreams` parameter and never itself: a resolver that needs itself at boot has
nothing to ask. A `dns` service of a non-appliance host states them; the
appliance's are its own.

`servers.verdict` is that rule evaluation: `None` where the rules admit,
else the reason (the flow that denied it, or that no rule matches). An
address on another segment than the client's that no appliance routes (a
host-only bridge) is reached by nobody off it, whatever the rules say
(fix-17); the way out of such a segment, through its gateway host, stays
judged by the rules alone;
`servers.admits` is the verdict as a bool. The connection projection
reports the verdict ([virt.md#connection](virt.md#connection)). A server the model's own
flows deny is therefore never handed out. A pool whose clients reach no
server of a type the site runs is refused at load, naming the segment and
the type: the site writes the flow that admits them. A site that binds no
`dns` or `ntp` service gets neither derived.

## Several DNS services, one choice

A site may run several DNS services: every `dns` service, and every `mesh`
provider with `dns: {domain}`, whose client brings a resolver at its own
address (the model holds none). A host or a class says which one it uses
(`resolver: <service or provider>`, `query.resolver_choice`); without it the
rule above runs over every `dns` service, as before (fix-11). A chosen `dns`
service narrows the rule to that service; a chosen mesh gives no resolvers,
since the client writes the file.

`query.resolver_owner(site, host)` is the one answer every resolver writer is
bound from: `product` (the node's `resolv.conf`, a container's or VM's
nameserver and search lines) writes as today; `mesh` writes nothing and says
so in one line, and the peer's mesh client runs with its DNS management on,
everywhere else off ([../network.md#the-mesh-peer](../network.md#the-mesh-peer)).
Refused at load: a name that is neither, a service of another type, the
host's own `dns` service, one the rule does not reach from the host, a
provider without `dns`, a mesh the host is no peer of, a name that is both a
service and a provider.

## Names

`names()` carries every DNS name with two flags from the host's extra
names:

- `retired`: kept so nobody takes it, still unique, never answered.
- `public`: the name sits at a `public` segment and is also a public
  record ([edge.md#public-records](edge.md#public-records)).

Under each suffix a `dns` binding lists in its `suffixes` parameter a
host's FQDN answers as `<label>.<suffix>` (never `<label>.<zone>.<suffix>`);
its names on further zoned segments derive nothing there, and every other
name under the base domain (an extra name, zoned or not, a published name)
answers as its first label too (`nas.home.<base>` and `pve.home.<base>` as
`nas.<suffix>`, `pve.<suffix>`). Two names meeting under a suffix at one
owner and address are one; at two the load refuses them. Published and redirect names join
`names()` at the proxy's address
([edge.md#what-a-publication-contributes](edge.md#what-a-publication-contributes)).
`query.live_names` is every name less the retired ones, what every
resolver renderer reads (the appliance's overrides, the `site_names`
binding).

## DHCP

DHCP and network boot are services, never segment flags; the rules a site
must satisfy (one leases provider per pool, at most one boot provider) are
the README's. `dhcp_options(site, segment)` derives servers, router,
domain name, next server and boot files, the search list, and the
resolvers and time servers a client on that segment uses, by the rule
above. A client's flows to its DHCP and boot providers derive, the DHCP
flow with the broadcasts of a client without a lease and of a rebinding
one ([policy.md#the-dhcp-flow](policy.md#the-dhcp-flow)).

A leasing row with a MAC is a reservation inside the pool. A static row with a
MAC is a reservation outside it: `dhcp_pool` leaves its index as a gap, and the
server still answers the host if it does ask.

A segment whose leases come from a device the product does not manage (a
provider's router) says `pool: {provider: <device>, first: <index>, last:
<index>}` instead of `dhcp: true`: the product writes no DHCP server, derives
no DHCP flow and expects no MAC, documents the range
(`query.device_pool(site, segment)` as addresses) and refuses at load any
attachment whose index lies inside it, since it can reserve nothing there.
The provider is a host of kind `device`; `dhcp` and `pool` together are
refused.
