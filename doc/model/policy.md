# Flows, egress, NAT and derived flows

*Explanation.*

Who may reach what, and how it becomes firewall rules. Fields:
[model/README.md#policyyml](../../model/README.md#policyyml). Parsing and
rule checks are `load_policy.py`; rules, egress, NAT and admin sources are
`policy.py`; derived flows `derived.py`; the export `aerleon.py`.

## Egress

Every segment an appliance gateways states `egress: allow|deny`, its
default toward the internet; the attribute is refused on any other
segment. There is no product default: an egress policy is a site value,
and no single default fits both a build uplink that must not reach out and
an office that must. The loader names the segment that lacks it.

`allow` derives the segment's flow to the internet, `egress-<segment>`
([Derived flows](#derived-flows)), contributed after every declared and
derived flow; `deny` derives none. Being a derived flow, it reaches every
renderer of the appliance's forward set, not only the Aerleon export, and
a declared flow from the segment to `internet` is its duplicate or covers
it like any other ([Duplicates and coverage](#duplicates-and-coverage)).
`egress(site, segment)` answers the attribute itself.

A declared `early` deny from an `egress: allow` segment toward the
internet loads by design: it carves an exception (a host, a range) out of
the segment's default and renders before the egress flow. The model does
not refuse a deny that contradicts a derived allow; order decides.

The product renders inbound rules only: a host's firewall admits what the
flows reach on it and the appliance's forward set says what crosses it; no
renderer writes a host's own egress fence (what a host may open toward
others or the internet). A site that fences a host's egress does so by a
site role until the model carries the relation.

## NAT

`masquerade` on a `backend` segment is the NAT a gateway host does: the segment's
gateway host NATs it out of its own default route. The segment appliance
derives its own: every segment it gateways with a pass out of the site leaves
masqueraded on its public interfaces (the OPNsense area `outbound`), and a
pass into its WireGuard star from a prefix the spokes do not route back leaves
masqueraded on the tunnel: what a spoke routes back is the tunnel segment and
its peer entry's `allowed`, so no fact beside the peers says it. A source that
covers a segment the spokes route back, the internet as `0.0.0.0/0`, gets no such
NAT: the appliance matches the row on prefixes, so it would translate the
spokes' own traffic toward that destination too, and the internet does not
reach a tunnel address through the appliance. A remote prefix that does route
through the appliance into the tunnel stays translated. One address the spokes route
back ([One address of a host](#one-address-of-a-host)) passes untranslated; a source
that holds it leaves translated for the rest of its prefix.

A destination's own firewall admits a source as it arrives, not as it left:
`host_rules(site, host)` is `flows_to` with each IPv4 source replaced, per
destination address of the rule, by what the model's NAT on the way makes of it.
A source on a `masquerade` segment arrives as its gateway host's address on
the interface it leaves by (the one on the destination's segment, else the
default route), where that is the masquerade's out interface; to the gateway
itself and inside the segment it stays. That address, or an untranslated
source, then also arrives as the appliance's tunnel address where the
appliance's NAT into a tunnel matches it: the NAT matches on source and
destination prefixes, whichever flow the packet passed by. The host admits
both, the address before the tunnel NAT and the tunnel address. The product
does not own that NAT yet: it infers it from the peers' `allowed` lists, which
it renders on neither end, and the appliance's `outbound` area may not be
switched on or not live. A host that admitted the tunnel address alone would
lock out the real source. Both arrive only through the tunnel and only past
the appliance's pass, so the wider set admits nothing new from elsewhere. A
source that reaches one destination of the rule translated and another not is
admitted as both. A provider a flow reaches through a host's forward (not an
appliance's) admits on the forwarded endpoint also what the source arrives as at the
forward's published address, the tunnel address included: the DNAT keeps the
source, and the via host's `masquerade` matches only its backend's own prefix. The
surplus finding below does not follow a forward. A
service the host publishes itself (`publish` with `via: self`) is reached on
the host's own public address, in front of which the model knows no NAT: a
source outside the site's prefixes keeps its declared prefix there, beside what
it arrives as through the appliance, whether the flow renders at the router
or at the host alone. A source inside the site's prefixes reaches the host
through the appliance and is translated as above. The
host and guest ufw rows, the hub firewall's metrics sources and the
allow-lists built from flow sources read `host_rules`.

The appliance sees the same address. A rendered flow (`rendered_flows`: an implicit
flow in check or manual, or in `implicit_off`, is none), declared or derived, whose source
lies on a `masquerade` segment no appliance gateways renders on the appliance
from the address the source leaves its gateway host with toward each
destination (the same `gateway_nat` the host admits), on the interface of the
segment that address lies on. Nothing renders where the gateway does not
translate (the source stays on a segment the appliance cannot see), where the
translated address is already a source of the flow on that segment, or where
the destination lies on that segment. A derived flow does not render this way
when the translated address lies on a tunnel segment: the gateway is then a
tunnel peer, and nothing is derived from behind one. The pass carries the flow's
own direction only; a pass into a tunnel from a source the spokes do not route
back takes the tunnel NAT as any other.

Behind the tunnel NAT a host cannot tell senders apart: every source the
appliance passes into the tunnel and translates arrives as its tunnel address,
so a port that admits that address for one flow admits every such pass to it.
The load's finding `masquerade.tunnel_nat_surplus` names each such port: per
host, IPv4 allow rule that admits a tunnel address (TCP, UDP or any; ICMP has
no port to separate) and destination address of the rule, it compares what is
intended, the declared sources of every flow that gives the host that
protocol and the whole port, after their gateway's masquerade, with what is
passed, the sources of every allow rule of the appliance's set toward that
address and some port of it (`flows_between_segments`; one without ports
covers every port, an exclusion such as the site's own prefixes on a flow to
the internet is honoured) that the NAT translates to that address. What is
passed and not intended is the surplus. A passed prefix that flows to the port
cover in part is reported once, by its segment, as the prefix less the part
they give. One line per host, port and tunnel address names each surplus
prefix with the flows that pass it; the cure is to narrow those flows at the
router or state the port. No converge refuses on it, and it changes no rule.

One finding per appliance that has tunnel NAT rows derived while its converge does not write the
`outbound` area (or runs no role): the rows are model-only. It refuses nothing and changes no rule.

`nat(site, host)` lists
the masquerade segments a host gateways and the forwards that name it as
`via` ([services.md#forwards](services.md#forwards)).

## Targets

A flow's `to` takes, besides a service and a segment:

- `internet`: every address outside the site's prefixes. The rule carries
  the site's prefixes as `Rule.exclude`, so the exclusion follows every
  change of the address plan.
- `{interface: {host, name}}`: a host's port, attached or not. Such a flow
  sets `Rule.interface` and matches the interface's addresses, or the
  interface alone where it has none. One shape serves an appliance-style
  port rule and a guest's port: `flows_to(site, host)` feeds every host's
  firewall, a guest's like any other. A flow to an addressed interface
  from another segment also crosses the appliance like a flow to the host's
  address there (`flows_between_segments`); a flow to an unaddressed
  interface stays host-only, since only its host can match it.
- `{class: <name>}`: every address of every host that carries the class, implied
  classes included (`query.hosts_with_class`; a parked host has none). Each host's
  firewall matches it like a flow to the host; at the appliance it crosses toward those
  addresses. The way to say "these hosts, whatever their number" without a segment, which
  would reach every other host there too.
- `{interface: {class: <name>, role: <role>}}`: every interface of that `role` (`field`,
  `test-pair`) on the hosts of the class, matched on the interface alone, as a flow to
  that one interface would be on each; an interface marked `sealed` is passed by
  ([The firewall on the endpoints](#the-firewall-on-the-endpoints)).
- `{foreign: <name>}`: a row of `foreign`, prefixes that are no segment of the
  site ([Foreign prefixes](#foreign-prefixes)).
- `{multicast: <group address>}`: a group on the source's own segment (mDNS,
  `224.0.0.251` udp 5353). It renders on the appliance, on the source segment's
  interface; nothing crosses.
- `{fqdn: <name>}`: a host name outside the site, which the appliance resolves
  (an OPNsense `host` alias), in both families, for a pass or a block. It
  renders on the appliance only; `Rule.fqdn` names it and `destinations` stays
  empty, which here never means any address.

A flow to a segment, a class, an interface (one host's or a class's), a foreign row, a
multicast group or a host name takes `ports`, a list of `{proto, port?,
icmp_types?}`: every host's port on that segment, for what lands on whichever
machine the day decides. A service says its own through its endpoints, and a
service-less target otherwise means every port.

A service target narrows to part of the service, as a derived flow's target does:

```yaml
to: {service: node-metrics, hosts: [hv1, store], endpoints: [metrics], segments: [office]}
```

`hosts` are some of its providers, `endpoints` some of its endpoints, `segments` the
segments its providers are reached on; each is optional, none may be empty. A host that
does not provide the service, an endpoint it lacks, an unknown segment, or a narrowing
that meets nowhere is refused. One such row states any implicit flow to a service
exactly ([Proposed rows](#proposed-rows)).

## One address of a host

`{host: <name>, segment: <name>}` is the host's address on that segment alone, both
families; `{host: <name>}` is every address it has. The host must have an address there,
so a renumbering follows. The word is the same in two places:

- A flow's `from`. A flow that means the address a host uses toward one segment (a parent
  reaching its guests, a gateway host's address on a backend) says so, rather than
  admitting the host from all its segments. The implicit `jump` flows use it, so their
  proposed rows state them exactly. It is a source only; the Aerleon export names it
  `address-<host>-<segment>`.
- An entry of a WireGuard peer's `allowed`, beside segment names: that address alone is
  routed to the peer, as a /32 and a /128 in the rendered AllowedIPs
  (`wireguard_peers`), each only where the tunnel segment of the peer's interface carries
  that family: an address of a family the tunnel does not carry cannot be routed through
  it. Every reader takes the same set (`sources.peer_entries`). A segment name renders
  both of its prefixes, whatever the tunnel carries. On a spoke's entry for the appliance it is routed back: the
  appliance derives no tunnel NAT for that address, the host admits it as itself, and a
  source that holds it is translated for the rest, as prefixes (see NAT). On the
  appliance's entry it is a route toward that one address, like a segment behind a peer
  (`peer_routed_addresses`), not a routed segment: nothing behind it is a source.

## A class as a source

`from: {class: <name>}` is every address of every host with the class, implied classes
followed and parked hosts left out (`query.hosts_with_class`): the hosts a class's roles run
on, without naming the segments they sit on. A class the catalogue does not hold is refused.
The implicit `syslog`, `directory` and `license` flows use it, so their proposed rows state
them exactly. It is a source only; the Aerleon export names it `class-<name>`, a set of its
hosts' sets.

## Portal clients

`from: {portal: <segment>}` is the clients the segment's captive portal signed
in: the appliance's table of the zone (`portal.zone_id`), `Rule.portal`. It
renders at the router only, defaults to `at: [router]` and refuses `host`: no
host's firewall knows who signed in. A flow from the plain segment stays the
whole segment. The Aerleon export and `verdict` leave such a rule, and one to
a host name, out: neither has a rendering there.

## Where a flow renders

One flow is both the appliance's rule and the firewall of each host it reaches.
`at: [router]` or `at: [host]` keeps it to one: "the management segment passes
everything" is a router row above narrow host rows. Such a row covers a derived flow, or
is its twin, only where the derived flow renders at that place alone (a forward through
the appliance, a public self-publication); elsewhere the other place would lose the rule. A flow at
`host` toward `internet` or a foreign row is refused: it would render nowhere.

## Foreign prefixes

`foreign` names prefixes that are no segment, IPv4 and IPv6, so nobody writes a
placeholder segment, device or MAC to refuse a neighbour. They may overlap a
segment: a neighbour's whole plan with the site's own uplink inside it is the
usual case. A row is a flow's source or target, and a forward's source. As a
target it renders on the appliance only, toward its prefixes, and as a source
on every interface, since it may arrive on any. It is no site prefix, so
`egress` does not exclude it: what blocks a neighbour is a deny that sorts first.

A block toward a foreign row holds in a family the source segment has no prefix
in, matched on the interface: the way to state "this segment routes no IPv6" is
a deny toward a row such as `2000::/3`. An allow never does ("never from
anywhere" stands).

## The appliance's own inbound set

`flows_between_segments(site, own=<appliance>)`, what the OPNsense renderer
reads, adds what a client addresses to the appliance on the client's own
segment: traffic inside a segment otherwise never reaches the appliance. The
call without `own`, which `verdict` and the forward export read, stays the
crossing set; on nftables that traffic is the input policy of the appliance.

Clients need no flow for their gateway: the derived `dns-*` and `ntp-*` flows
and `ping-<segment>-<appliance>` (echo in both families) reach it. `gateway_access:
false` on the segment is the one switch and takes those three away. A flow the
site declares still renders.

A block also reaches the appliance toward a segment it does not gateway, since
a client's default route crosses it; an allow toward one does not, since the way
there is another host's. A source on such a segment crosses as its gateway host's
address where the gateway masquerades it (see NAT).

A flow to a service, declared or derived, also reaches the address a forward of a
host other than an appliance publishes it on, on the forward's port, narrowed like
the flow (endpoints, segments, hosts). The appliance passes toward that address; the
via host's own firewall takes no rule, since its DNAT passes the traffic, and the
provider's rule is the flow's own.

A segment behind a WireGuard peer is the exception: a segment no appliance gateways
that the appliance's own peer entry allows (`hosts/<appliance>.yml`, `peers: [{host,
allowed: [<segment>]}]` on its `wireguard` interface; `peer_routed_segments`). The
entry is a route and a NAT hint, never a pass. Toward the segment the appliance
counts as crossed: a flow, declared or derived, renders on the ingress segment's
interface as any pass into the tunnel does, and the tunnel NAT follows (see NAT).
From the segment nothing is derived: only a declared flow renders, entering on the
tunnel segment's interface; a derived flow whose source lies there renders nothing
on the appliance. A `{host, segment}` entry there is crossed toward the same way, for
that one address only ([One address of a host](#one-address-of-a-host)). A route that no
allow rule of the appliance crosses into, a segment or one address, is a check finding
(`idle_peer_routes`).

A flow to a service the appliance itself provides on a segment it does not
gateway (an uplink: the IKE, ESP and WireGuard listeners, types `ikev2` and
`wireguard`) renders on the appliance's interface there, allow or block; a
source on a segment the appliance gateways keeps its own interface, where it
enters.

ICMP endpoints narrow to `icmp_types`; a flow may carry a `category`: `fundament doc` draws one
diagram per category, a derived flow under its origin, an uncategorised declared one under
`general` ([../converge/index.md#fundament-doc](../converge/index.md#fundament-doc)).

## Derived flows

The model writes the flows that follow from other entities, so a site
cannot forget or contradict them:

| Flow | From | To |
|---|---|---|
| `dhcp-<segment>-<provider>`, `pxe-<segment>-<provider>` | every pool's clients | their DHCP server and boot provider ([The DHCP flow](#the-dhcp-flow)) |
| `dns-<segment>-<provider>`, `ntp-<segment>-<provider>` | every segment | each `dns` and `ntp` provider serving on it (`derived.SERVER_TYPES`; [services.md#resolvers-and-time-servers](services.md#resolvers-and-time-servers)) |
| `scrape-<host>-<service>` | the provider of the product type `prometheus` | every scrape target |
| `proxy-<proxy>-<service>` | a reverse proxy | each upstream on another host ([edge.md](edge.md)) |
| `command-<account>-<host>` | a command account's callers ([Command callers](#command-callers)) | the account host's `ssh` endpoint ([people.md#command-accounts](people.md#command-accounts)) |
| `idp-federation` | the IdP | the directory's `ldaps` endpoint ([idp.md#derived-flows-and-slots](idp.md#derived-flows-and-slots)) |
| `oidc-<service>` | each host carrying a confidential OIDC client, once | the proxy publishing the IdP |
| `ping-<segment>-<appliance>` | a routed segment | its gateway's echo ([The appliance's own inbound set](#the-appliances-own-inbound-set)) |
| `dns-zone-<zone>-<resolver>` | every resolver host | each zone's host on its DNS endpoints ([../network.md#dynamic-zones](../network.md#dynamic-zones)) |
| `ca-<signer>-<segment or host>` | the vpn segments' people and every host with a host certificate | the signer's `https` endpoint ([../identity.md#the-online-signer-step_ca](../identity.md#the-online-signer-step_ca)) |
| `share-<share>` | a share's `clients`; shares with the same clients on one service are one flow, named after the first | the exporting service on its provider ([storage.md](storage.md)) |
| `jump-<parent>-<guest>` | the parent's address on a segment both hold (`{host, segment}`) | the `ssh` endpoint of a guest whose every address is on a segment the controller's path does not route ([virt.md#connection](virt.md#connection)) |
| `syslog-<sink>-<class>` | the classes whose profiles run the syslog client (`{class}`) | the first `syslog` service with a provider, as the client's binding reads it, on the endpoint of its `transport` (`plain-tcp`: `plain`, `tls`: `tls`; `pull` derives none, the sink fetches) |
| `directory-<service>-<class>` | the classes with `realm: true` (`{class}`) | each directory service on its type's `client_endpoints` ([services.md](services.md)) |
| `license-<license>-<seat class or host>` | a `dcv` service's providers (`{class}` or `{host}`) | the `dcv-license` service its `license` names, on its providers and the forwards that publish it |
| `forward-<service>-<source>` | a forward's `from` (kind `forward`; `forward-internet` where it holds `any` or a foreign row) | the service's provider on the forwarded endpoints; through an appliance at `host` only, since the appliance's forward passes it; none where the provider is the appliance itself ([services.md#forwards](services.md#forwards)) |
| `publication-<service>` | `any` | a service published `via: self` without `listen` whose provider carries one of its names as a public name (`names: [{name, public: true}]`), on the published endpoint, at `host` only: its public address may be its provider's and cross no appliance |
| `listener-<service>` | `any` | an appliance's `wireguard` or `ikev2` listener service |
| `egress-<segment>` | a routed segment with `egress: allow` | `internet`, last ([Egress](#egress)) |

Each is `allow`, order class `normal`, sorted after the declared flows,
carries `Flow.origin`, its kind, and narrows its target to the providers,
endpoints and segments it needs. A declared flow named like a derived one is
refused; one that says what a derived flow says takes its place or renders
beside it ([Duplicates and coverage](#duplicates-and-coverage)).
`all_flows(site)` lists every declared and derived flow; `rendered_flows(site)`
is what the rules are made from: the derived flows that are applied
([Policy modes](#policy-modes)).

An appliance's WireGuard interface with a `listen_port` and no `wireguard` service on the
appliance is a check finding: no listener flow states it until the service exists.

A client flow (dhcp, pxe, dns, ntp) is one per provider host, `<provider>`
being the host; the service is appended only where one host serves two of
a kind on the segment. One flow per segment would merge two providers into
one network set, and with different ports per binding the export would
admit the cross product.

### Duplicates and coverage

The check compares effective rules, not names. A flow's atoms are the
rules the rule layer renders for it, per family: (source prefix,
destination prefix, protocol, ports, ICMP types), with its narrowing
(hosts, endpoints, segments) applied and a source group expanded to its
members, so an alias of a derived flow's source counts as that source.
The destinations come from one module, `fundament_model.destinations`,
which the rule layer renders from as well, so the check judges exactly
what the firewall would hold: a service target is its providers'
addresses on its endpoints, a segment target the segment's prefixes, an
interface target its addresses (or the interface alone), `internet`
every address outside the site's prefixes. One atom lies within another
when its source and destination prefixes are contained in the other's,
the protocol matches (or the other's is any), its ports lie inside, and
its ICMP types are a subset (no types meaning all). So a declared flow to
a segment holds a derived flow to a provider whose address lies in that
segment, and an ICMP flow narrowed to some types never holds one that
admits all.

- A declared allow with the derived flow's effect, order class `normal`
  (`derived.DERIVED_ORDER`), no `log` and the derived flow's places, whose atoms all lie
  within one derived flow's is a twin: it loads, renders, and is a check
  finding naming the derived flow ("flow X equals implicit Y; delete X", or
  "lies within"). An equal twin takes the derived flow's place; a narrower
  one renders beside it, since allows add up and the union is the derived
  flow. An explicit `order: normal` is that effect too. Only a kind in auto
  has twins: in check or manual the declared flow is the statement. A
  command account's caller flow is never a twin: it admits one forced
  command, a declared flow a session, and only the declared one is a path
  for `connection` ([virt.md#connection](virt.md#connection)).
- A narrower declared allow with `log: true` or in `early` or `late` says
  something the derived flow does not (it is logged, or ordered
  elsewhere): it loads and renders beside the derived flow. This is how a
  site logs one host's egress or one segment's DNS without turning the
  derived flow off.
- A declared allow broader than a derived flow, in order class `early` or
  `normal`, at every place the derived flow renders, loads and covers every
  derived flow whose atoms it holds whole, each of the derived flow's
  per-family atoms inside the declared flow's. `derived.implicit_flows(site)`
  names the covering flow.
- A `late` declared flow covers nothing: it renders after the derived
  flows, so it cannot stand in for one.
- The DHCP and gateway echo flows are never covered
  (`derived.KEPT_ORIGINS`): the broadcast rules ([The DHCP flow](#the-dhcp-flow))
  and the gateway's own address on the clients' segment are more than
  their atoms.

Covering is a rendering choice, not a model one. `all_flows(site)` keeps
every declared and derived flow, covered, off and unapplied ones included: it
is the model's statement of what reaches what.
`fundament_model.rendered_flows(site)` omits the derived flows that are not
applied; it is what the rule layer reads (`flows_to`, `flows_between_segments`,
the rule order, `connection`) and the Aerleon export with it, so no renderer
writes a covered rule twice.

Typical cases: a site's admin ssh flow from `admin-sources` to every
host's sshd covers the derived caller flows of the diag agent
([people.md#command-accounts](people.md#command-accounts)); a flow from a
segment to its `dns` or `ntp` service as a whole admits the providers'
addresses on every segment, more than the derived per-segment flow, so it
loads and covers that one; an operators' flow to a whole segment covers
the derived resolver, time server and boot flows to providers inside it.
A declared deny is matched before every derived allow ([Rules](#rules)); one
that holds all of an applied derived flow, where that flow's traffic is
matched, is a check finding ("flow X blocks all of implicit Y; list Y in
implicit_off if meant") until the site lists the derived flow in
`implicit_off`. A deny that blocks part of one is no finding.

### The DHCP flow

DHCP is DHCPv4 (the product's `dhcp` type). `flows_to` yields, for the
dhcp origin, three kinds of rule with the same ports, the broadcasts once
per server interface on the flow's segment and matched on that interface:

- the unicast renewal: the segment's prefix to the server's address;
- the `init` broadcast: a client without a lease sends from `0.0.0.0` to
  `255.255.255.255` (RFC 2131 4.1), source `policy.UNSPECIFIED`,
  destination `policy.BROADCAST`; the interface match stands in for the
  segment the source cannot name;
- the `rebind` broadcast: a rebinding client sends from its leased address
  to `255.255.255.255` (RFC 2131 4.4.5), source the segment's prefix,
  destination `policy.BROADCAST`.

`Rule.broadcast` names the phase (`init`, `rebind`, or none for the
unicast rule), so each broadcast is a term of its own. The flow has no
IPv6 rule. PXE needs no broadcast rule: TFTP after the offer is unicast to
the boot provider.

## Policy modes

Implicit flows are the derived flows; a kind is a derived flow's origin
(`derived.KINDS`): `dhcp`, `pxe`, `dns`, `ntp`, `gateway-echo`, `scrape`,
`command-account`, `proxy`, `idp-federation`, `oidc`, `dns-zone`, `ca`,
`share`, `jump`, `syslog`, `directory`, `license`, `forward`, `forward-internet`,
`publication`, `listener`, `egress`. site.yml `policy` sets how a kind applies:

```yaml
policy: {mode: auto, kinds: {scrape: manual, proxy: check}}
```

- `auto`: the kind's flows render as above. Without `mode`, a kind not in
  `kinds` takes its product default (`derived.DEFAULT_MODES`): `check` for the kinds
  whose implicit flows admit a source from the internet (`derived.INTERNET_KINDS`:
  `forward-internet`, `publication`, `listener`), `auto` for every other. So an
  internet-facing relation is applied only by a declared row or a site setting. A
  forward is `forward-internet` where its `from` holds `any` or a foreign row and
  `forward` (auto) where it names the site's own segments, since a mode is per kind,
  never per flow. A site's `mode` applies over the defaults.
- `manual`: the kind's flows render nowhere; the site writes its own. One
  check finding per kind with relations no declared allow holds ("policy:
  kind scrape is manual, 3 relations have no flow").
- `check`: rendered as in manual; one check finding per such relation,
  naming the policy.yml row that would admit it ([Proposed rows](#proposed-rows)).
- `dhcp` and `egress` are always auto: the broadcast rules of a pool cannot be
  stated by a flow, and `egress: allow` is the site's own statement already. A
  `kinds` entry setting either to another mode is refused, as is an unknown
  kind or mode.

A declared allow that holds a relation whole silences its finding in check
and manual. The gateway echo flow is held by no declared flow
([Duplicates and coverage](#duplicates-and-coverage)); its finding goes with
`implicit_off`.

policy.yml `implicit_off` is a list of derived flow names (a list, since YAML
reads a bare `off` as false). Such a flow renders nowhere, in every mode; to
replace one, switch it off and declare a flow under another name. A name no
derived flow carries is a check finding, not a refusal, so a product rename
cannot stop a load.

The rule to remember:

1. An allow you write that holds an implicit one takes its place.
2. A deny you write is matched before any implicit allow.
3. To remove one implicit flow, name it in `implicit_off`; nothing else changes it.

`fundament doc` lists every implicit flow on `flows/implicit.md` with its
kind, what it follows from, its kind's mode and its state, and a column
Source ("explicit" or "implicit <kind>") on each firewall page.

### Proposed rows

`relations.proposal` is the one text of the policy.yml row that admits an implicit
flow: the check finding prints it, and `fundament flows` writes it. The row is named
`explicit-<flow>`: a declared flow cannot carry a derived name (that refusal stays,
since two flows cannot share one), the implicit flow stays readable in the name, and a
kind set back to auto makes an accepted row a twin finding, never a load refusal. It
states the flow's `from` and `to`, its `at` where it renders at one place, and its
description, under a comment line `implicit
<flow> (<kind>)`. Where the flow narrows a service to some providers, endpoints or
segments, the row's `to` carries the narrowing that changes what it admits
([Targets](#targets)), so the row admits exactly the flow. Should a row still admit
more, the comment and the finding end in `wider than it, also admits <address>
<proto>/<port>, ...`. The gateway echo has no row: no flow states its rules. An accepted
row whose implicit flow the model no longer derives is a check finding ("policy: flow
explicit-X stands for implicit X, which the model no longer derives; delete it").

`<site>/policy.proposed.yml` holds one row per implicit flow not applied (its kind in
check or manual, neither covered nor off), sorted by name, under `flows:`. The loader's
layout names it and never reads it: a proposed row applies only once it is in
policy.yml. `fundament flows` prints the rows; `--apply` writes the file whole beside
the lock; where the model proposes nothing, a file left over is reported and `--prune`
removes it. `fundament check` has one finding while the file lacks a proposed row or
holds one the model no longer proposes (rows compared by text, comments aside).

`fundament flows --accept NAME...` appends the named rows to policy.yml's `flows`,
each under its comment, through the round-trip YAML of intake (`yamledit`), so the
file's comments, order and quoting stay. It refuses a name the model does not propose
(a kind in auto: nothing to accept), a name policy.yml has, a policy.yml with
uncommitted changes or outside a git work tree, and a site that does not load with the
rows (policy.yml is written back as it was). It never commits, prints what it wrote,
and rewrites the proposed file, removing it where nothing is left. The accepted row is
a hand row: it holds its relation, so the check finding goes, and it renders the rules
auto would.

## Admin sources

`admin-sources` is a reserved source-group name the product reads (a jail's
ignore list, the bound of the controller and of a command account's
callers); its members are site data, and a site may declare none.
`admin_sources(site)` resolves it. Two other source-group names are
reserved and refused as group names: `any` (every address) and `site`
(`entities.SITE_CALLERS`, the catalogue's `from: site`, so the two never
read alike).

## Command callers

`policy.yml` `command_callers` maps a command account to the source of its
callers, a group name or `{segment: <name>}`, in the grammar of the
controller below. It is the site's half of an account the catalogue
declares `from: site`
([people.md#command-accounts](people.md#command-accounts)): the product
declares the account, the site decides its reach. Each source must lie
inside `admin-sources`, the same check the controller passes
(`load_policy._inside_admin`), so a site without that group activates no
such account. A key naming no `from: site` account of an active catalogue
entry is refused.

A caller flow opens the account host's sshd to the whole source, not only
to the forced command, so the reach of a product account into every
managed host is a site value with no product default.

## The controller

`site.yml` `controller` says where the controller runs, in the flow source
grammar: a source group or `{segment: <name>}`. It is required while
`admin-sources` has members, and every prefix of it lies inside them
([Command callers](#command-callers) share the check); on a
site whose `admin-sources` has none it is refused. It exists so that
`connection` checks the rules from the controller's own prefixes, not from
whichever admin source happens to be admitted
([virt.md#connection](virt.md#connection)).

## Rules

How a flow becomes rules (per family, protocol, ports and ICMP types; the
host's inbound set and the appliance's forward set; the sort order) is the
README's, `policy.yml`. Load-bearing: rules sort by order class, then deny
and reject before allow, then declaration order; derived flows come after
every declared one in their class. A `late` block that overlaps a derived
allow (a packet matches both: family, interface, protocol, ports, a source and
a destination meet; a host name meets anything outside the site) sorts in the
derived flows' class, so it precedes the pass rather than lying dead behind
it: a block of named internet endpoints renders ahead of the egress pass.

A flow from an appliance's own address on a segment it gateways (its resolver
asking a zone host) enters none of its interfaces: in that appliance's set it
is one `outbound` rule per family and port without an ingress interface, and
no other set (the Aerleon forward policy included) renders it.

`esp` is a protocol without ports, in both families, beside `tcp`, `udp`,
`icmp` and `icmpv6`.

## policy.lock

`<site>/policy.lock` is the site's applied firewall policy as sorted text lines, one fact
per line, tracked in the site. One installed product cannot render the previous product's
rules, so this committed file is what shows, in `git diff`, what a product upgrade or a
model edit changes in the applied rules before any converge. It is a pin like `release`,
not a status file: it changes only when the applied policy does. It is generated, and
tracked on purpose: in the site, never in the product. The loader never reads it.
Code: `policy_lock.py`.

The lines (`lock_lines`), each `<kind> <host> ... from <sources> ...`:

| Kind | From | Read from |
|---|---|---|
| `host` | the inbound rules of a host on which a role writes the firewall (`firewalls.firewall_role`), and `host <name> firewall off` where that role leaves it off | `masquerade.host_rules`: sources as they arrive; `to` only where a destination is not the host's own address (`self`) |
| `router` | the rule set of an appliance that runs `opnsense_converge` with the `rule` area | `flows_between_segments(own=)`; `in` the ingress segment, `out` the box's own traffic, `any` every interface; `to internet`, `to name:<fqdn>` |
| `snat` | its outbound NAT rows, with the `outbound` area | `opnsense.outbound`, an alias resolved to its prefixes |
| `dnat` | its forwards, with the `forward` area; a host's forwards | `nat()` |
| `masquerade` | a host's source NAT of a backend segment | `nat()` |

`host` and `router` lines end in `flow <name>` and `explicit` or `implicit <kind>`, the
kind being the derived flow's origin. Both read the rendered flows
(`derived.rendered_flows`), so an implicit flow that is covered, in `implicit_off` or of a
kind in check or manual writes no line. Ports are `tcp/22`, `tcp/8000-8100`, a bare protocol
for every port, `icmp/echo-request` for ICMP types; prefixes are normalised and in
address order; a captive portal's source is `portal:<segment>`. Lines that differ only in
their sources are one line with the union, so the sources are what a comparison pairs
on. For example:

```
host web1 allow tcp/443 from 192.0.2.0/26,2001:db8:0:10::/64 flow staff-web explicit
host web1 allow tcp/9100 from 192.0.2.66/32 flow scrape-mon1-node-metrics implicit scrape
router fw allow udp/53 in office from 192.0.2.64/26 to 192.0.2.65/32 flow dns-office-fw implicit dns
snat fw on wan any from 192.0.2.64/26 to any
dnat fw on uplink tcp/443 from any to 198.51.100.194 forward 192.0.2.67:443 service proxy
```

The lock is a set: it carries no rule order, sequence, log flag or order class, so a flow
moved in `policy.yml` changes nothing in it; nor a product version or a date.

`fundament flows [--site DIR] [--json]` (`fundament_intake`) prints the difference between
the committed lock and the model: the lines removed and added (`-`/`+`), per host the rules
added, removed and those whose sources widened, narrowed or were replaced, and a summary.
Exit 0 equal, 1 different or no lock, 2 the site does not load. `--apply` rewrites the
lock (only that file, never a commit; refused where there is none), `--baseline` writes
the first one (refused where there is one). `fundament check` has one finding while the
lock differs and one while the site has none; no converge refuses on it.

At a repin: `fundament flows` shows per host what the release adds, removes or widens;
review, `fundament flows --apply`, commit the lock with the pin.

## The firewall on the endpoints

Which role writes a host's inbound firewall (`firewalls.firewall_role`): `ufw_base` on a
machine, VM or cloud VM of the apt family that carries no guests; `cloud_hub_firewall` on a
tunnel hub; for a container, `lxc_container` or `incus_container` on its node. A
hypervisor's firewall is its cluster manager's, so no role writes it. A host without one
has no `host` lines in `policy.lock`, and the load reports it while flows reach it:

```
host hv1: no role writes its firewall; the 12 rules the model renders for it are not enforced, and policy.lock leaves them out
```

`ufw_base_enabled: false` applies the rules and leaves the firewall off: the lock keeps
the host's lines and adds `host <name> firewall off`, so switching it on is a difference
of the lock, and the load reports one line per class or host that sets it:

```
class workstation sets the firewall off (fundament.linux.ufw_base.ufw_base_enabled false): 2 hosts (desk1, desk2), the rules the model renders for them are not enforced
```

A host page marks a host whose rules are not enforced, either way, and its firewall page
says why.

User ports: an endpoint's users start their own listeners (notebooks, ROS and DDS, remote
debuggers, ad hoc servers), which no service names. The site states them as a flow to the
class, from the segment the hosts live on, on the unprivileged range in both protocols;
every other segment reaches the hosts only through a flow that names a service:

```yaml
user-ports:
  from: {segment: office}
  to: {class: workstation}
  ports: [{proto: tcp, port: 1024-65535}, {proto: udp, port: 1024-65535}]
  action: allow
  at: [host]
```

The range covers the product's own listeners on the hosts too (a metrics exporter, a remote
desktop). Splitting it around them would not hold, since `ufw_base` only adds rules, so the
load reports instead, one line per flow, service and port, the sources the class flow
admits beyond the service's own flows (`firewalls.class_port_surplus`). A deny to the
service, which sorts first, narrows one port again:

```
flow user-ports admits 192.0.2.64/26, 2001:db8:0:20::/64 to service node-metrics tcp/9100 on 1 hosts (desk1); the flows of node-metrics admit 192.0.2.66/32, ... there
```

Field ports: a camera, a robot or a 1:1 link on an interface of role `field` sends from
addresses of no segment, so a segment source never admits it. One row passes the class's
field ports whole:

```yaml
field-ports:
  from: any
  to: {interface: {class: workstation, role: field}}
  action: allow
  at: [host]
```

An interface with an isolated foreign device behind it (a robot of another maker) is
marked `sealed: true` in the host file, beside `role: field`. The class row then passes it
by, and only a row naming that interface admits anything there, narrowed to what the rig
needs:

```yaml
rig-modbus:
  from: any
  to: {interface: {host: desk1, name: fb0}}
  ports: [{proto: tcp, port: 502}]
  action: allow
  at: [host]
```

Not covered by these rows: IGMP (ufw's own before.rules), IPv6 link-local senders, ports
below 1024, and what Docker publishes past ufw.

## Aerleon

`aerleon_export(site, targets)` adds: `internet` is a
network `internet` with the network `site` as `destination-exclude`; a
derived flow's term, and a declared flow's to a narrowed service, names a network and
service set of its own (`flow-<name>`), so its narrowing survives; a flow to an interface matches
`source-interface` on the host, and an addressed interface's forward term on
the appliance names the interface network; `icmp-type` where an endpoint
narrows. The DHCP `init` broadcast is the term `<flow>-broadcast-udp`
over the networks `unspecified` and `broadcast`; the `rebind` broadcast
is `<flow>-rebind-udp`, from the segment's set to `broadcast`; both on the
server's interface. The flow's own network set holds the unicast
destinations only. A covered derived flow has no term. An egress flow's forward term is
`egress-<segment>`, without a second segment suffix.

Not verified: the `internet`, interface, addressed-interface forward,
`icmp-type`, DHCP broadcast and egress terms were not rendered with
`aclgen`.
