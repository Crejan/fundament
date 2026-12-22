# Services, names and DHCP

*Explanation.*

A service is a binding of a catalogue type to providers. Fields and the
product type list with each type's parameters:
[model/README.md#servicesyml](../../model/README.md#servicesyml). Parsing is
`load_svc.py`; names are `resolve.py`; the search list, resolvers, time
servers and DHCP options are `servers.py` (exported from the package under
the same names).
Publications and TLS on a binding: [edge.md](edge.md). The task:
[../operate/add-service.md](../operate/add-service.md).
Decisions: `tiers-derive-from-provided-services`,
`missing-required-type-param-is-a-host-finding` (under `doc/adr/`).

## Types and bindings

A **service type** is a catalogue row (`service-types.yml`, product or site layer,
[catalogue.md#what-exists-and-where-to-look](catalogue.md#what-exists-and-where-to-look)):
what a kind of service listens on, which units carry it, what it needs and contributes.
A **service** is an entry of `services.yml`, the binding: it names a type, its
providers and the type's parameter values. The product carries a type for every
service it renders, so a renderer selects by type and never by service name.

```mermaid
flowchart LR
  type[service type] -->|endpoints, params, blocks, tier| svc["service: a binding"]
  svc -->|"provided_by: {host}"| host[provider host]
  svc -->|"provided_by: {class}"| cls[class] -->|every host of it| host
  host -->|"rows: class profiles, when: provider predicate"| role[role]
  svc -->|"params, through the row's binding"| role
  svc -->|endpoints| target[flow target]
  flow[declared or derived flow] --> target
  target -->|rules at| host
```

### What a type carries

`description` and `endpoints` are required; the rest is optional
(`catalogue.TYPE_KEYS`):

| Key | What it states |
|---|---|
| `description` | one line: what the service is |
| `endpoints` | name -> `{proto, port?, icmp_types?}`: what a provider listens on; the ports the software defines, a range as `"first-last"`, none for ICMP and ESP |
| `units` | the software's own systemd unit names; the failed-unit alert watches them on each provider |
| `tier` | `identity`, `storage`, `shared`, `client` or `hub`: where a provider converges ([roles.md#tiers](roles.md#tiers)); without it the directory type is `identity`, a type with `exports` `storage`, every other `shared` (`operations.type_tier`) |
| `params` | the typed parameters a binding sets ([Typed parameters](#typed-parameters)) |
| `monitoring` | `{exporter, endpoint, path}`: each provider is a scrape target on that endpoint |
| `exports` | `nfs` or `smb`: a provider serves shares ([storage.md#shares](storage.md#shares)) |
| `leases`, `boot_files` | a provider is the DHCP server of the segments its endpoints are on; the files a boot provider hands out per firmware ([DHCP](#dhcp)) |
| `secrets` | slots in namespace `host` (per provider), `service` (per service), `person` (per enabled person and service) or `site` ([secrets.md](secrets.md)) |
| `grants`, `command_accounts`, `accounts` | sudo rules on the providers, command accounts on them, accounts of the site ([people.md#grants](people.md#grants), [people.md#command-accounts](people.md#command-accounts), [people.md#accounts](people.md#accounts)) |
| `entitlements` | entitlements whose effects the providers deliver ([groups.md#entitlements](groups.md#entitlements)) |
| `deliveries` | what a people event does for a person in this service ([people.md#deliveries](people.md#deliveries)) |
| `client_endpoints` | a directory type: the names of its endpoints a realm member reaches, which the `directory` flows admit ([policy.md](policy.md)) |
| `leaver` | how a leaver's access at a type with users of its own is found and ended ([catalogue.md#the-leaver-block](catalogue.md#the-leaver-block)) |
| `observability` | collectors, rule packs, dashboards, verbs, units, probes ([operations.md#observability](operations.md#observability)) |
| `restore` | `{dump, guard?, load?, directory?, restore_point?}`: how a provider's state is dumped (to stdout; `directory: true`: into a directory the command is given) and loaded back (`restore_point: true`: by the type's own role, once its software is installed, [storage.md#the-restore-point](../storage.md#the-restore-point)), for a `{service}` backup source ([storage.md#backups](storage.md#backups)) |
| `directory` | the user and group containers: a provider is the site's directory ([people.md#the-backend-is-derived](people.md#the-backend-is-derived)) |
| `sso`, `clients` | how a provider is an OIDC client of the IdP; the IdP engine's reserved client ids ([idp.md](idp.md)) |
| `publish_defaults` | what every publication of the type gets unless it says otherwise ([edge.md](edge.md)) |
| `realm_ca`, `certificate`, `infopipe_readers` | the realm CA trust and the units it restarts; where a delivered certificate is read; the logins reading SSSD's InfoPipe ([catalogue.md#blocks-and-the-active-rule](catalogue.md#blocks-and-the-active-rule)) |
| `persons` | a provider serves persons, who get local users there on a site without a directory ([people.md#local-users](people.md#local-users)) |
| `own_auth`, `trusts_proxy`, `oidc_gate`, `proxy`, `tls_front`, `private_endpoints` | publication flags: authenticates its own users; reads forwarded headers; gates an `auth: oidc` publication itself; fronts publications; serves plain HTTP behind a proxy only; endpoints never published ([model/README.md#servicesyml](../../model/README.md#servicesyml), [edge.md](edge.md)) |
| `resolver` | the type is a resolver of the site: the product's `dns` and a site's own type alike get the resolver contract (the hand-out, the derived flow, split DNS, the zone flows); only `dns` gets the product's Unbound. Offers 53 on udp and tcp ([../network.md](../network.md#the-resolver-of-a-linux-host)) |
| `agents` | offers actions to agents; a host provides at most one service of such a type ([approvals.md](approvals.md)) |
| `user_text`, `user_rights` | what the type gives a person who uses it, and per param that names identity groups (a `str` or `list`) what a member may do: one sentence each, second person, for the user guide; a type no user meets has neither ([../operate/publish-user-guide.md](../operate/publish-user-guide.md)) |

Every block is active only while the type has a provider
([catalogue.md#blocks-and-the-active-rule](catalogue.md#blocks-and-the-active-rule)).

### What a binding states

`services.yml`: service name -> `{type, provided_by, segments?, endpoints?, exposure?,
tls?, monitoring?, units?, params?, forwards?, backup?, publish?, secrets?, note?}`:

- `type`: a type of the merged catalogue.
- `provided_by`: the providers, below.
- `segments`: the segments every endpoint is reached on; without them an endpoint
  listens on every address of its provider. `endpoints` overrides a type's endpoint by
  name (`port`, `proto`, `segments`, `icmp_types`) or adds one with `proto` and `port`.
- `params`: the type's parameter values, by bare name.
- `monitoring`: overrides the type's block (`via`: the segments a scraper reaches the
  providers on) or switches it off with `false`; `units` replaces the type's. The
  `exporter` of a type that names one is fixed: the rule packs match that job name and a site
  that sets another is refused at load.
- `exposure`, `tls`, `publish`: the address on a `public` segment, the certificate,
  the publications ([edge.md](edge.md)), each on its proxy's `https` port or on a `port`
  of its own ([edge.md#a-publication-on-its-own-port](edge.md#a-publication-on-its-own-port));
  `forwards` ([Forwards](#forwards)); `backup`:
  the `backups.yml` entry of the service ([storage.md#backups](storage.md#backups));
  `secrets`: pointers of the service's slots to other refs ([secrets.md#pointers](secrets.md#pointers)).

<a id="providers"></a>
### Providers

A service's providers are the hosts that run it (`query.providers`):

- `provided_by: {host: <name>}`: that one host. It must exist.
- `provided_by: {class: <name>}`: every host carrying the class, implied classes
  followed, parked hosts left out (`query.hosts_with_class`). The class must exist and
  have at least one such host, else the load refuses the service. The fixture site binds
  its `ssh` and `node-exporter` services to `{class: managed}` this way.

Some uses need one host, and the load refuses a class provider there: a forward (DNAT
reaches one address), a share's server, the proxy a publication goes `via`. A host
provider is infrastructure for grants that name
`infrastructure`; a class provider makes no host infrastructure
([people.md#grants](people.md#grants)). Every provider must hold an address on each
segment its endpoints name, and some address where they name none.

### Endpoints as flow targets

A service's endpoints are where flows land. A declared flow `to: {service: <name>}`
reaches every provider on each endpoint's segments and ports; `hosts`, `endpoints` and
`segments` narrow it ([policy.md#targets](policy.md#targets)). A binding that moves an
endpoint moves every rule with it: ports are never restated in a flow. A client of the
service reaches it by a declared flow ([../operate/open-flow.md](../operate/open-flow.md)).

### What a provider derives

Binding a service changes what its providers get, with nothing else written:

- **Its tier.** Unless the host is an appliance or a hypervisor, the earliest tier other
  than `client` among the types it provides ([roles.md#tiers](roles.md#tiers)).
- **Its roles.** A row whose predicate is a provider predicate (`ca_provider`,
  `pxe_provider`, `reverse_proxy` and the others, [roles.md#predicates](roles.md#predicates))
  runs where the host provides the type and its classes name the row's profile, `base`
  for most; the row's binding reads the service's params into the role's inputs
  ([roles.md#bindings](roles.md#bindings)).
- **Its slots, grants, accounts, entitlements and observability.** The type's blocks,
  now active, on the providers.
- **Implicit flows.** The flows a mechanism needs (scrape, proxy, dns, ntp, share,
  command account and the other kinds of `derived.KINDS`), each between the providers
  and the hosts or segments they serve ([policy.md#implicit-flows](policy.md#implicit-flows)).
- **Scrape targets**, one per provider, where the binding keeps a monitoring block.
- **Findings.** A required `role_only` param the binding leaves out is a refused input
  on every provider, and the pre-flight refuses a run that targets one
  ([findings.md#finding-refused-input](findings.md#finding-refused-input)).

### Typed parameters

A binding's `params` are checked against the type's declarations: an unknown name, a
wrong type or a value outside `choices` is a load problem; every declared parameter comes
back with its default filled in. A required parameter without a default is a load problem
when left out, unless the type marks it `role_only: true`, because only the role reads
it: then the site loads and the providers carry the finding above
([catalogue.md#typed-parameters](catalogue.md#typed-parameters)).

### Single types

`syslog`'s `transport` (`plain-tcp` or `pull`) has no default and
every binding states it: a safety-relevant attribute is declared, never
defaulted, the pattern of a publication's `auth` and a segment's `egress`.

`mesh-peer` names its `mesh` provider, the segments the peer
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

`from` is required, so nobody publishes a port to everyone by leaving a key out:
a segment, a foreign row, a source group of `policy.yml` by name, a list of these,
or `any`, which stands alone. A list publishes one port to several sources, which
two forwards could not (the free-port rule refuses the second on the same address
and port); a group says the same where the site names the set once for its flows
too. The DNAT admits the union of their IPv4 prefixes as they arrive at the `via` host:
a source the appliance translates into a tunnel on the way there arrives as its tunnel
address too ([policy.md#nat](policy.md#nat)). Each entry has its implicit
flow (`forward-<service>-<source>`), and a list holding a foreign row is
internet-facing as a whole: every entry's flow is of kind `forward-internet`, so
the site's mode for that kind decides for the published port as one
([policy.md#the-kinds](policy.md#the-kinds)). The node writes one DNAT rule per IPv4
prefix, and retires a rule that left the model or changed its source or port.
An Incus host forwards by a `nat=true` proxy device, which takes no source;
there the limit is a chain in the mangle table the packet meets before the
device's DNAT, admitting each IPv4 prefix and dropping everyone else
(`doc/virt.md`, incus_host). Refused: a source with no IPv4 prefix, since the
rules are IPv4. IPv6 is not forwarded: the listener is the via host's IPv4
address. A forward only publishes; admission at the provider is a flow, and a
forward whose `from` (not `any`) has an IPv4 prefix no allow rule of the
provider's rule set admits on the forwarded endpoint is a finding naming that
prefix, until a flow from the source to the service is declared. The implicit
`forward` and `forward-internet` flows are such allow rules: with the kind in auto the
forward's own sources are admitted and the finding stays silent; with the kind in check
or manual, or the flow in `implicit_off`, it returns.

A forward does not always keep its source. A hypervisor node masquerades every forward
toward the target's address and port, so every source arrives at the provider as the
node's address on the target's segment; an appliance translates only into one of its
tunnels; an Incus host keeps the source. Where the host translates, the provider admits
that one address, the finding tests it, and the lock's `dnat` line ends in `as <address>`;
the DNAT rows stay one per source prefix and are then the only admission
([policy.md#nat](policy.md#nat), with the hand check).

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
   [policy.md#implicit-flows](policy.md#implicit-flows)), so its own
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
appliance's are its own. A managed Linux host that provides the service runs
`fundament.network.unbound_resolver`: it answers the segments this rule hands its address to and
no others ([../network.md#the-resolver-of-a-linux-host](../network.md#the-resolver-of-a-linux-host)).

`servers.verdict` is that rule evaluation: `None` where the rules admit,
else the reason (the flow that denied it, or that no rule matches). An
address on another segment than the client's that no appliance routes (a
host-only bridge) is reached by nobody off it, whatever the rules say;
the way out of such a segment, through its gateway host, stays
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
rule above runs over every `dns` service. A chosen `dns`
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

Where every name comes from and which zone holds it: [names.md](names.md).

`names()` carries every DNS name with three flags from the host's extra
names:

- `retired`: kept so nobody takes it, still unique, never answered.
- `public`: the name sits at a `public` segment and is also a public
  record ([edge.md#public-records](edge.md#public-records)).
- `vpn`: the public name a VPN client dials.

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
