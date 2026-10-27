# Flows, egress, NAT and derived flows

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
`egress(site, segment)` is a query only: it adds no rule, the renderer of
the routed segment reads it.

## NAT

`masquerade` on a `backend` segment is the one NAT mechanism: the segment's
gateway host NATs it out of its own default route. `nat(site, host)` lists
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

ICMP endpoints narrow to `icmp_types`; a flow may carry a `category` for
generated diagrams.

## Derived flows

The model writes the flows that follow from other entities, so a site
cannot forget or contradict them:

| Flow | From | To |
|---|---|---|
| `dhcp-<segment>`, `pxe-<segment>` | every pool's clients | their DHCP server and boot provider |
| `dns-<segment>`, `ntp-<segment>` | every segment | the `dns` and `ntp` providers serving on it (`derived.SERVER_TYPES`; [services.md#resolvers-and-time-servers](services.md#resolvers-and-time-servers)) |
| `scrape-<host>-<service>` | the provider of the product type `prometheus` | every scrape target |
| `proxy-<proxy>-<service>` | a reverse proxy | each upstream on another host ([edge.md](edge.md)) |
| `command-<account>-<host>` | a command account's callers | the account host's `ssh` endpoint ([people.md#command-accounts](people.md#command-accounts)) |

Each is `allow`, order class `normal`, sorted after the declared flows,
carries `Flow.origin`, and narrows its target to the providers, endpoints
and segments it needs. A declared flow named like a derived one or saying
what one says is refused: one fact, one home. `all_flows(site)` lists both.

## Admin sources

`admin-sources` is a reserved source-group name the product reads (a jail's
ignore list, the connection projection,
[virt.md#connection](virt.md#connection)); its members are site data.
`admin_sources(site)` resolves it.

## Rules

How a flow becomes rules (per family, protocol, ports and ICMP types; the
host's inbound set and the appliance's forward set; the sort order) is the
README's, `policy.yml`. Load-bearing: rules sort by order class, then deny
and reject before allow, then declaration order; derived flows come after
every declared one in their class.

## Aerleon

`aerleon_export(site, targets)` adds, for revision 3: `internet` is a
network `internet` with the network `site` as `destination-exclude`; a
derived flow's term names a network and service set of its own
(`flow-<name>`), so its narrowing survives; a flow to an interface matches
`source-interface` on the host, and an addressed interface's forward term on
the appliance names the interface network; `icmp-type` where an endpoint
narrows. Where no flow changed, the export is the revision 2 output: the
frozen export under `tests/model/fixtures/aerleon-rev2` and its test hold
every set and term, listing each addition with its reason.

Not verified: the `internet`, interface, addressed-interface forward and
`icmp-type` terms were not rendered with `aclgen`.
