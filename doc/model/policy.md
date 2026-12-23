# Flows, egress, NAT and implicit flows

*Explanation.*

Who may reach what, and how it becomes firewall rules. Fields:
[model/README.md#policyyml](../../model/README.md#policyyml). Parsing and
rule checks are `load_policy.py`; rules, egress, NAT and admin sources are
`policy.py`; implicit flows `derived.py`, what they admit `relations.py`; the lock
`policy_lock.py`; the export `aerleon.py`. The task: [../operate/open-flow.md](../operate/open-flow.md).
Decisions: [firewall-rules-derive-from-the-model](../adr/firewall-rules-derive-from-the-model.md),
[model-terms-follow-netbox-policy-follows-aerleon](../adr/model-terms-follow-netbox-policy-follows-aerleon.md),
[host-admits-source-and-tunnel-address](../adr/host-admits-source-and-tunnel-address.md),
[peer-route-never-admits](../adr/peer-route-never-admits.md).

The page in five parts:

- The words: [A flow](#a-flow), [Declared, implicit, rendered](#declared-implicit-rendered).
- Where a rule lands and which run applies it: [Where a rule is applied and by which run](#where-a-rule-is-applied-and-by-which-run).
- What the model derives and how a site steers it: [Implicit flows](#implicit-flows), [Policy modes](#policy-modes), [Proposed rows](#proposed-rows).
- What is applied and how to review it: [policy.lock](#policylock), [fundament flows](#fundament-flows).
- The forms in detail, then rendering: [Targets](#targets) to [The controller](#the-controller), [Where a flow renders](#where-a-flow-renders) to [Aerleon](#aerleon).

## A flow

A flow says that a source may reach a target, or may not. A declared flow is one row of
`policy.yml` `flows`, keyed by its name; one row is both the appliance's rule, where the
traffic crosses it, and the inbound rule of every host it reaches:

```yaml
flows:
  staff-web:
    from: {segment: office}
    to: {service: wiki}
    action: allow
```

| Key | Required | What it says |
|---|---|---|
| `from` | yes | the source, one of the forms below |
| `to` | yes | the target, one of the forms below |
| `action` | yes | `allow`, `deny` (drops silently) or `reject` (answers) |
| `order` | no | the order class: `early`, `normal` (default) or `late` ([Rules](#rules)) |
| `ports` | no | `[{proto, port?, icmp_types?}]`, only toward a segment, a class, an interface, the internet, a foreign row, a multicast group or a host name; a service says its own through its endpoints |
| `at` | no | `[router]`, `[host]` or both (default); a portal source defaults to `[router]` ([Where a flow renders](#where-a-flow-renders)) |
| `log` | no | log the rule's matches |
| `description`, `category` | no | text; `fundament doc` draws one diagram per category |
| `note` | no | free text for the reader of the file |

A source group is a row of `policy.yml` `groups`: `{segments, hosts, groups, note?}`, its members
flattened. `any` (every address, both families) and `site` are reserved and refused as group
names; `admin-sources` is a group name the product reads ([Admin sources](#admin-sources)).

| Form | Word | As | Reaches |
|---|---|---|---|
| `<name>` | source group | from | its members' addresses; `any` every address |
| `{segment: <name>}` | segment | from, to | the segment's prefixes |
| `{host: <name>}` | host | from | every address of the host |
| `{host: <name>, segment: <name>}` | one address of a host | from | the host's address on that segment ([One address of a host](#one-address-of-a-host)) |
| `{class: <name>}` | class | from, to | every address of every host with the class, implied classes followed, parked hosts left out ([A class as a source](#a-class-as-a-source), [Targets](#targets)) |
| `{foreign: <name>}` | foreign row | from, to | prefixes that are no segment ([Foreign prefixes](#foreign-prefixes)) |
| `{mesh: <provider>}` | mesh | from | the `prefix` of a `mesh` provider of `site.yml`; toward a segment its routing peers route, their addresses there ([../network.md#the-meshs-management](../network.md#the-meshs-management)) |
| `{portal: <segment>}` | portal clients | from | the clients the segment's captive portal signed in, at the router only ([Portal clients](#portal-clients)) |
| `{service: <name>}` | service | to | the providers' addresses on the service's endpoints |
| `{service, hosts?, endpoints?, segments?}` | narrowed service | to | some of its providers, endpoints and segments ([Targets](#targets)) |
| `internet` | internet | to | every address outside the site's prefixes, on the flow's `ports` where it states them |
| `{interface: {host, name}}` | interface | to | one host's port, attached or not |
| `{interface: {class, role}}` | class interface | to | every interface of that `role` (`field`, `test-pair`) on the class's hosts; one marked `sealed: true` in its host file is passed by ([The firewall on the endpoints](#the-firewall-on-the-endpoints)) |
| `{multicast: <group address>}` | multicast group | to | a group on the source's own segment |
| `{fqdn: <name>}` | host name | to | a name outside the site the appliance resolves |

A host as a target is a service it provides, a class, or one of its interfaces: there is no
`to: {host}`. The order classes sort `early` before `normal` before `late`; within a class a
deny or reject sorts before an allow ([Rules](#rules)).

## Declared, implicit, rendered

- **Declared flow.** A row the site writes in `policy.yml`, as above.
- **Implicit flow.** A flow the model derives from other entities, so no site writes it
  down: a pool's DHCP, a scrape, a share's clients, a forward. "Implicit flow" and "derived
  flow" name one thing; this page says implicit, the code says both (`derive_flows`,
  `implicit_flows`). Each is an `allow` in the order class `normal`, named by the model, with
  its kind ([Implicit flows](#implicit-flows)). A declared row may not carry an implicit
  flow's name.
- **Kind.** What an implicit flow follows from, its `origin`: one of
  `derived.KINDS` ([The kinds](#the-kinds)). The mode is set per kind.
- **Relation.** One implicit flow seen as the fact it states, a source reaching a target,
  whether or not it renders: a check finding names one per relation, a manual one counts
  them. Its effect is a list of atoms (source prefix, destination, protocol, ports, ICMP
  types, per family), the same destinations the rule layer renders (`relations.atoms`).
- **Holds, within.** One atom lies within another when its source and destination lie
  inside the other's, the protocol matches or the other's is any, and its ports and ICMP
  types lie inside (`relations.within`). A flow holds another when every atom of the other
  lies within one of its own (`relations.holds`). A finding "flow X lies within implicit Y"
  is a declared allow narrower than Y; "flow X equals implicit Y" holds and is held;
  "flow X blocks all of implicit Y" is a deny holding Y
  ([Duplicates and coverage](#duplicates-and-coverage)).
- **Mode.** Per kind, `site.yml` `policy`: `auto` renders the kind's flows, `check` and
  `manual` render none and report what no declared allow holds, per relation or per kind.
  The product default is `auto` for every kind (`derived.DEFAULT_MODES`); `dhcp` and
  `egress` are always `auto` ([Policy modes](#policy-modes)).
- **`implicit_off`.** A list in `policy.yml` of implicit flow names that render nowhere,
  in every mode.
- **Rendered flows.** `all_flows(site)` is the model's statement: every declared and
  implicit flow. `rendered_flows(site)` is that without the implicit flows that are not
  applied (covered by a declared allow, in `implicit_off`, or of a kind in `check` or
  `manual`). Every renderer reads the rendered flows: the rule layer (`flows_to`,
  `flows_between_segments`, the rule order, `connection`), so each host's firewall and the
  appliance's set, the NAT rendering on the appliance, `policy.lock` and the Aerleon export.

## Where a rule is applied and by which run

A flow becomes rules in up to two places; each place has its own writer and its own run.
`fundament flows` names, per `policy.lock` line, which host's rules change
([fundament flows](#fundament-flows)).

| Place | Written by | Applied by |
|---|---|---|
| a host's inbound firewall: a machine, VM or cloud VM of the apt family that carries no guests | `fundament.linux.ufw_base`, profile `base`, phase `harden` | the host's converge, `fundament converge --limit <host>` |
| a tunnel hub (class `cloud-hub`) | `fundament.cloud.cloud_hub_firewall`, profile `cloud-hub`, phase `access` | the hub's converge |
| a Proxmox node: its `host.fw`, and the datacenter's `cluster.fw` | `fundament.virt.proxmox_firewall`, profile `hypervisor`, phase `harden`; on only where the site switches it on ([../virt.md#proxmox_firewall](../virt.md#proxmox_firewall)) | the node's converge |
| a fenced guest's outbound fence: a container or VM of a Proxmox node | `fundament.virt.proxmox_firewall` on its node, the guest file outside the guest ([Outbound](#outbound)) | the node's converge |
| a container | `fundament.virt.lxc_container` or `fundament.virt.incus_container` on its node, phase `service` | the node's converge, not the container's ([../virt.md](../virt.md)) |
| the appliance: its rule set, outbound NAT and forwards | `fundament.network.opnsense_converge`, profile `firewall` | its play only, never a converge: `fundament play network.opnsense_converge -e fundament_firewall=<appliance>` ([../network.md#the-appliance](../network.md#the-appliance)) |
| a host's source NAT of a backend segment (`masquerade`) and its forwards | `fundament.virt.proxmox` (its NAT tasks) on a gateway host that is a Proxmox node | the node's converge |

No role writes the firewall of an Incus host, an appliance's own host firewall, a device, a
parked host, or a cloud provider's firewall in front of a cloud VM (no driver reads
`provider_ingress`). A converged host flows reach that no role firewalls is a
load finding, and `policy.lock` leaves its rules out
([The firewall on the endpoints](#the-firewall-on-the-endpoints)). Which role writes a
host's firewall: `firewalls.firewall_role`.

## Implicit flows

The model writes the flows that follow from other entities, so a site does not write them
down. Each kind and the flows it derives: [The kinds](#the-kinds).

Each is `allow`, order class `normal` (so after the declared `early` and `normal` flows and
before the `late` ones, [Rules](#rules)), carries `Flow.origin`, its kind, and
narrows its target to the providers, endpoints and segments it needs. A declared flow named like an implicit one is
refused; one that says what an implicit flow says takes its place or renders
beside it ([Duplicates and coverage](#duplicates-and-coverage)).
`all_flows(site)` lists every declared and implicit flow; `rendered_flows(site)`
is what the rules are made from: the implicit flows that are applied
([Policy modes](#policy-modes)).

An appliance's WireGuard interface with a `listen_port` and no `wireguard` service on the
appliance is a check finding: no listener flow states it until the service exists.

A client flow (dhcp, pxe, dns, ntp) is one per provider host, `<provider>`
being the host; the service is appended only where one host serves two of
a kind on the segment. One flow per segment would merge two providers into
one network set, and with different ports per binding the export would
admit the cross product.

### The kinds

The kinds in the order of `derived.CONTRIBUTORS` (`egress` last, so its flows follow every other;
`derived.KINDS` lists `egress` before `mail`). The one-line summary of each kind and its default mode is
`derived.ADMITS`, listed on the generated
[implicit flow kinds](../generated/reference/catalogue/flow-kinds.md) page; this table adds
the flow name and how the target is narrowed.

| Kind | Flow name | Admits |
|---|---|---|
| `dhcp` | `dhcp-<segment>-<provider>` | a pool's clients to their DHCP server, with the broadcasts ([The DHCP flow](#the-dhcp-flow)) |
| `pxe` | `pxe-<segment>-<provider>` | a pool's clients to their boot provider |
| `dns` | `dns-<segment>-<provider>` | every segment to each provider serving on it of a service type flagged `resolver` ([services.md#resolvers-and-time-servers](services.md#resolvers-and-time-servers)) |
| `ntp` | `ntp-<segment>-<provider>` | every segment to each `ntp` provider serving on it |
| `gateway-echo` | `ping-<segment>-<appliance>` | a routed segment's clients to their appliance gateway, echo in both families ([The appliance's own inbound set](#the-appliances-own-inbound-set)) |
| `scrape` | `scrape-<scraper>-<service>` | the provider of the product type `prometheus` to every scrape target |
| `command-account` | `command-<account>-<host>` | a command account's callers to the account host's `ssh` endpoint ([Command callers](#command-callers), [people.md#command-accounts](people.md#command-accounts)) |
| `proxy` | `proxy-<proxy>-<service>` | a reverse proxy to each upstream on another host ([edge.md](edge.md)) |
| `idp-federation` | `idp-federation` | the IdP to the directory's `ldaps` endpoint ([idp.md#derived-flows-and-slots](idp.md#derived-flows-and-slots)) |
| `oidc` | `oidc-<service>` | each host of a confidential OIDC client or of a service whose publication has `auth: oidc`, once, to the IdP's public front |
| `approval` | `approval-<host>-<service>` | each host that runs a service for agents to the approval broker's `https` endpoint, except the broker's own host ([approvals.md](approvals.md#a-service-for-agents)) |
| `dns-zone` | `dns-zone-<zone>-<resolver>` | every resolver host to each zone's host on its DNS endpoints ([../network.md#dynamic-zones](../network.md#dynamic-zones)) |
| `ca` | `ca-<signer>-<segment or host>` | the segments that take VPN certificates (a vpn segment with `members` gatewayed on an `ipsec` interface), one flow per segment; and each managed Linux host that terminates IKEv2 itself, from its own address, to fetch the revocation list; all to the signer's `https` endpoint ([../identity.md#the-online-signer-step_ca](../identity.md#the-online-signer-step_ca)) |
| `share` | `share-<share>` | a share's `clients` to the exporting service on its provider; shares with the same clients on one service are one flow, named after the first ([storage.md](storage.md)) |
| `jump` | `jump-<parent>-<guest>`, `jump-<gateway>-<host>` | the parent's address on a segment both hold (`{host, segment}`) to the `ssh` endpoint of a guest the controller's path does not route; a gateway's address on a tunnel segment to the `ssh` endpoint of its WireGuard peer, where the controller sits in a pool the gateway ends ([virt.md#connection](virt.md#connection)) |
| `syslog` | `syslog-<sink>-<class>` | the classes whose profiles run the syslog client (`{class}`) to the first `syslog` service with a provider, on the endpoint of its `transport` (`plain-tcp`: `plain`; `pull` derives none) |
| `directory` | `directory-<service>-<class>`; `directory-<service>-<host>` for each other host of a class that holds a host [without the directory client](people.md#a-host-without-the-directory-client) | the classes with `realm: true` (`{class}`) to each directory service on its type's `client_endpoints` ([services.md](services.md)) |
| `license` | `license-<license>-<seat class or host>` | a `dcv` service's providers (`{class}` or `{host}`) to the `dcv-license` service its `license` names |
| `forward` | `forward-<service>-<source>` | a forward's `from` of the site's own segments (or a source group of them) to the service's provider on the forwarded endpoints, one flow per entry of a list; through an appliance at `host` only; none where the provider is the appliance. So a forward the site states without a declared flow admits its source at the provider, and the unadmitted-forward finding is silent; delete the forward, set the kind to check or manual, or list the flow in `implicit_off` not to admit it, and the finding returns ([services.md#forwards](services.md#forwards)) |
| `forward-internet` | `forward-<service>-<source>` | the same, where the forward's `from` holds `any` or a foreign row; a list that holds one is internet-facing as a whole, every entry's flow of this kind |
| `publication` | `publication-<service>`; `publication-<service>-<name>-<source>` | `any` to a service published `via: self` without `listen` under a public name of its provider, at `host` only; each source of a publication on its own port (its `auth: network` segments and foreign rows) to the proxy's `listen` address on that port ([edge.md#a-publication-on-its-own-port](edge.md#a-publication-on-its-own-port)) |
| `listener` | `listener-<service>` | `any` to an appliance's `wireguard` or `ikev2` listener service |
| `cluster` | `cluster-<cluster>-<source>-<target>` | each member of a `virt.yml` cluster from each other member's link address to its own, on corosync (udp 5405-5412), ssh (tcp 22) and the API (tcp 8006); each member's link address to the quorum device's `qnetd` endpoint ([../virt.md#proxmox_cluster](../virt.md#proxmox_cluster)) |
| `pve-management` | `pve-management-<node>-<source>` | on every node `proxmox_firewall` runs on, its local network (the segment its names resolve on), the `admin-sources` group and the controller to tcp 3128, 5900-5999 and 60000-60050 at its address there, `at: [host]`: what pve-firewall admits from them by itself, so the lock says so and `host.fw` holds it; a source whose prefixes lie inside another's gets no flow (of two that cover each other the first stays: network, group, controller), since a flow has one source and a second would repeat the first's lines ([../virt.md#proxmox_firewall](../virt.md#proxmox_firewall)); on a host of class `cloud-hub` that runs `proxmox`, no local network and no Proxmox firewall behind it: the `admin-sources` group and the controller to tcp 8006 and 3128 at its address on its tunnel (its WireGuard interface's attachment on a `vpn`, else `node-tunnel` segment), where the daemons are bound and the hub's firewall admits them ([../virt.md#proxmox_listeners](../virt.md#proxmox_listeners)) |
| `mail` | `mail-<host>` | each non-parked host that provides a `zulip` service, or an `alerting` service where the alert manager sends mail, to the site's `smtp-relay` provider's host (a name, or an address) on its port ([operations.md#the-mail-relay](operations.md#the-mail-relay)); where the host is fenced, only a relay stated by address has a host-side form |
| `egress` | `egress-<segment>` | a routed segment with `egress: allow` to `internet`, last ([Egress](#egress)) |

A flow name gains a suffix where two would collide: a client flow the service where one host
serves two of a kind on the segment, a caller flow the calling host where callers are a
type's providers, `oidc` and `idp-federation` the host where there are several.

### Duplicates and coverage

The check compares effective rules, not names. A flow's atoms are the
rules the rule layer renders for it, per family: (source prefix,
destination prefix, protocol, ports, ICMP types), with its narrowing
(hosts, endpoints, segments) applied and a source group expanded to its
members, so an alias of an implicit flow's source counts as that source.
The destinations come from one module, `fundament_model.destinations`,
which the rule layer renders from as well, so the check judges exactly
what the firewall would hold: a service target is its providers'
addresses on its endpoints, a segment target the segment's prefixes, an
interface target its addresses (or the interface alone), `internet`
every address outside the site's prefixes. One atom lies within another
when its source and destination prefixes are contained in the other's,
the protocol matches (or the other's is any), its ports lie inside, and
its ICMP types are a subset (no types meaning all). So a declared flow to
a segment holds an implicit flow to a provider whose address lies in that
segment, and an ICMP flow narrowed to some types never holds one that
admits all.

- A declared allow with the implicit flow's effect, order class `normal`
  (`derived.DERIVED_ORDER`), no `log` and the implicit flow's places, whose atoms all lie
  within one implicit flow's is a twin: it loads, renders, and is a check
  finding naming the implicit flow ("flow X equals implicit Y", or
  "lies within"). An equal twin takes the implicit flow's place; a narrower
  one renders beside it, since allows add up and the union is the implicit
  flow. The finding ends in what deleting the row changes, since lying within
  one implicit flow does not mean the row stands for nothing else: it may cover
  other implicit flows, which render themselves once it is gone, and a place may
  render the implicit flow less than its atoms say (nothing derived renders from
  behind a tunnel peer), and some admissions follow who a flow's source names rather than
  what it admits: a node tunnel takes the flows whose source names its segment, and `any`
  names none. So the site is re-derived without the row (`holders.deletion_effect`) and
  every rendered admission a flow feeds is compared: every host on which a role writes the
  firewall, as the source arrives there; every appliance that gateways a segment, and its
  tunnel source NAT; every forward's DNAT rows (an Incus host's limit chain and the lock's
  `dnat` lines read them); each estate's node tunnel destinations; each hub's forward
  chain. Together these are every line of `policy.lock`, compared by what it admits, since
  each line names its flow. Read off the flows but compared nowhere, since nothing enforces
  them: the controller's connection paths, the switches that ask whether a port is
  reached, the findings, the handbook, the Aerleon export and a cloud provider's ingress
  rules. The finding says "delete X; that changes nothing admitted". Where deleting the row
  loses any admission it does not offer the deletion: it says "keep X" and what would be
  lost, a node tunnel's destination or a hub's path by address; where it would only widen,
  it says so and "keep X if that is not meant". Either names the implicit flows that render
  in its place:

  ```
  policy: flow lab-licence lies within implicit forward-cloud-license-any (forward-internet); keep lab-licence: deleting it narrows the tunnel source NAT of appliance fw, as implicit license-cloud-license-jump (license) renders in its place
  policy: flow nodes-logs lies within implicit forward-logs-any (forward-internet); keep nodes-logs: deleting it takes 192.0.2.66/32 out of the node tunnel of estate lab
  ```

  In the first the row passed two segments to the licence server; it also held the seat's
  licence flow, which renders the seat's host alone. The appliance's filter is unchanged,
  since the forward from `any` passes there too; its tunnel source NAT translates one host
  where it translated the segments. In the second every host and appliance rule admits the
  same without the row, since the hub keeps the source and `any` holds the node pool; but
  the forward's flow from `any` gives the booked nodes no route, so the row is the only
  thing that does. Naming the node segment in the forward's `from` gives its implicit flow
  that source, and then deleting the row loses nothing. An explicit `order: normal` is that effect too. Only a kind in auto
  has twins: in check or manual the declared flow is the statement. A
  command account's caller flow is never a twin: it admits one forced
  command, a declared flow a session, and only the declared one is a path
  for `connection` ([virt.md#connection](virt.md#connection)).
- A narrower declared allow with `log: true` or in `early` or `late` says
  something the implicit flow does not (it is logged, or ordered
  elsewhere): it loads and renders beside the implicit flow. This is how a
  site logs one host's egress or one segment's DNS without turning the
  implicit flow off.
- A declared allow broader than an implicit flow, in order class `early` or
  `normal`, at every place the implicit flow renders, loads and covers every
  implicit flow whose atoms it holds whole, each of the implicit flow's
  per-family atoms inside the declared flow's. `derived.implicit_flows(site)`
  names the covering flow.
- A `late` declared flow covers nothing: it renders after the implicit
  flows, so it cannot stand in for one.
- The DHCP and gateway echo flows are never covered
  (`derived.KEPT_ORIGINS`): the broadcast rules ([The DHCP flow](#the-dhcp-flow))
  and the gateway's own address on the clients' segment are more than
  their atoms.

Covering is a rendering choice, not a model one. `all_flows(site)` keeps
every declared and implicit flow, covered, off and unapplied ones included: it
is the model's statement of what reaches what.
`fundament_model.rendered_flows(site)` omits the implicit flows that are not
applied; it is what the rule layer reads (`flows_to`, `flows_between_segments`,
the rule order, `connection`) and the Aerleon export with it, so no renderer
writes a covered rule twice.

Typical cases: a site's admin ssh flow from `admin-sources` to every
host's sshd covers the implicit caller flows of the diag agent
([people.md#command-accounts](people.md#command-accounts)); a flow from a
segment to its `dns` or `ntp` service as a whole admits the providers'
addresses on every segment, more than the implicit per-segment flow, so it
loads and covers that one; an operators' flow to a whole segment covers
the implicit resolver, time server and boot flows to providers inside it.
A declared deny is matched before every implicit allow ([Rules](#rules)); one
that holds all of an applied implicit flow, where that flow's traffic is
matched, is a check finding ("flow X blocks all of implicit Y; list Y in
implicit_off if meant") until the site lists the implicit flow in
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

A kind is an implicit flow's origin, one of `derived.KINDS` ([The kinds](#the-kinds)).
site.yml `policy` sets how a kind applies:

```yaml
policy: {mode: auto, kinds: {scrape: manual, proxy: check}}
```

- `auto`: the kind's flows render as above. Without `mode`, a kind not in
  `kinds` takes its product default (`derived.DEFAULT_MODES`): `auto` for every kind,
  the ones whose implicit flows admit a source from the internet (`forward-internet`,
  `publication`, `listener`) included. A site that wants those reviewed first sets them
  to `check` or `manual` in `kinds`. A forward is `forward-internet` where its `from`
  holds `any` or a foreign row (a list with one such entry as a whole, its other
  entries' flows included) and `forward` where it names the site's own segments only,
  since a mode is per kind, never per flow: a site can set the two apart. A site's
  `mode` applies over the defaults.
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

policy.yml `implicit_off` is a list of implicit flow names (a list, since YAML
reads a bare `off` as false). Such a flow renders nowhere, in every mode; to
replace one, switch it off and declare a flow under another name. A name no
implicit flow carries is a check finding, not a refusal, so a product rename
cannot stop a load.

The rule to remember:

1. An allow you write that holds an implicit one takes its place.
2. A deny you write is matched before any implicit allow.
3. To remove one implicit flow, name it in `implicit_off`; nothing else changes it.

`fundament doc` lists every implicit flow on `flows/implicit.md` with its
kind, what it follows from, its kind's mode and its state, and a column
Source (`explicit` or `implicit <kind>`) on each firewall page.

### Proposed rows

`relations.proposal` is the one text of the policy.yml row that admits an implicit
flow: the check finding prints it, and `fundament flows` writes it. The row is named
`explicit-<flow>`: a declared flow cannot carry an implicit flow's name (that refusal stays,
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
policy.yml. `fundament flows` prints the rows, `--apply` writes the file whole beside
the lock, `--prune` removes one the model no longer fills, and `--accept` moves rows into
policy.yml ([fundament flows](#fundament-flows)). `fundament check` has one finding while
the file lacks a proposed row or holds one the model no longer proposes (rows compared by text, comments aside).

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
| `out` | a fenced host's outbound rules, `out <host> policy drop` its default, and `out <host> firewall off` where its node's switch leaves the guest file not live; only a host whose fence a role writes ([Outbound](#outbound)) | `policy.flows_from` |
| `router` | the rule set of an appliance that runs `opnsense_converge` with the `rule` area | `flows_between_segments(own=)`; `in` the ingress segment, `out` the box's own traffic, `any` every interface; `to internet`, `to name:<fqdn>` |
| `snat` | its outbound NAT rows, with the `outbound` area | `opnsense.outbound`, an alias resolved to its prefixes |
| `dnat` | its forwards, with the `forward` area; a host's forwards; `as <address>` where the forwarding host translates the source ([NAT](#nat)) | `nat()` |
| `masquerade` | a host's source NAT of a backend segment | `nat()` |

`host`, `out` and `router` lines end in `flow <name>` and `explicit` or `implicit <kind>`, the
kind being the implicit flow's origin. Both read the rendered flows
(`derived.rendered_flows`), so an implicit flow that is covered, in `implicit_off` or of a
kind in check or manual writes no line. Ports are `tcp/22`, `tcp/8000-8100`, a bare protocol
for every port, `icmp/echo-request` for ICMP types; prefixes are normalised and in
address order; a captive portal's source is `portal:<segment>`. Lines that differ only in
their sources are one line with the union, so the sources are what a comparison pairs
on. For example:

```
host web1 allow tcp/443 from 192.0.2.0/26,2001:db8:0:10::/64 flow staff-web explicit
host web1 allow tcp/9100 from 192.0.2.66/32 flow scrape-mon1-node-metrics implicit scrape
out agents allow tcp/443 from 192.0.2.67/32 to internet flow agents-web explicit
router fw allow udp/53 in office from 192.0.2.64/26 to 192.0.2.65/32 flow dns-office-fw implicit dns
snat fw on wan any from 192.0.2.64/26 to any
dnat fw on uplink tcp/443 from any to 198.51.100.194 forward 192.0.2.67:443 service proxy
```

The lock is a set: it carries no rule order, sequence, log flag or order class, so a flow
moved in `policy.yml` changes nothing in it; nor a product version or a date.

`fundament flows` writes it and shows the difference ([fundament flows](#fundament-flows));
`fundament check` has one finding while the lock differs and one while the site has none;
no converge refuses on it.

## fundament flows

`fundament flows [--site DIR] [--json]` (`fundament_intake.flows`) compares the site's
committed `policy.lock` with the rule set the model gives now, and `policy.proposed.yml` with
the rows the model proposes. It never commits; the site commits what it writes.

| Invocation | Does | Refused where |
|---|---|---|
| `fundament flows` | review: prints each proposed row under its comment, the lock lines removed and added (`-`/`+`), per host the rules added, removed and those whose sources widened, narrowed or were replaced, and a summary | |
| `--apply` | rewrites `policy.lock`, and `policy.proposed.yml` where the model proposes rows | no lock exists |
| `--baseline` | writes the first `policy.lock` (and the proposed file) | a lock exists |
| `--accept NAME...` | appends the named proposed rows to `policy.yml` (below) | see below |
| `--prune` | removes `policy.proposed.yml` where the model proposes nothing; not with `--accept` | the model proposes rows |

The review also lists, as information, each declared allow that holds implicit flows, which
take no place of their own while it stands ([Duplicates and coverage](#duplicates-and-coverage)):
a deliberate wide row is no finding, so `fundament check` stays clean, and this list is where
the site sees it. Each line names the held flows with their kinds and says, from the site
re-derived without the row (`holders.held_rows`), whether the implicit flows alone would
admit less (or more) at a place: a host, an appliance or its tunnel source NAT, a DNAT, an
estate's node tunnel or a hub's forward chain (those two with the destinations or paths).

```
held: flow office-logs holds implicit forward-logs-office (forward); without office-logs less is admitted at host store
```

`--json` carries the same as `held`: `[{row, implicit: [{name, kind}], less, more}]`. It
never changes the exit code. `fundament doc` lists the rows on `flows/implicit.md`, under
"Held by declared rows".

Exit codes: 0 where the lock exists, equals the model and the proposed file is current (and
after every write); 1 where either differs or no lock exists; 2 where the site does not load.
`fundament check` has one finding while the lock differs or is missing and one while the
proposed file is not current ([findings.md#what-fundament-check-prints](findings.md#what-fundament-check-prints));
no converge refuses on either.

`--accept` appends the named rows to `policy.yml`'s `flows`, each under its comment, through
the round-trip YAML of `fundament_cli.yamledit`, so the file's comments, order and quoting stay.
It refuses a name the model does not propose (a kind in auto: nothing to accept), a name
`policy.yml` has, a `policy.yml` with uncommitted changes or outside a git work tree, and a
site that does not load with the rows (`policy.yml` is written back as it was). It prints
what it wrote and rewrites the proposed file, removing it where nothing is left. The accepted
row is a declared row: it holds its relation, so the check finding goes, and it renders the
rules auto would.

At a repin: `fundament flows` shows per host what the release adds, removes or widens;
review, `fundament flows --apply`, commit the lock with the pin. The task with the commands
in order: [../operate/open-flow.md](../operate/open-flow.md).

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
- `{mesh: <provider>}`: the peers of a `mesh` provider that states a `prefix`. The routing peers
  masquerade, so a host on a segment they route sees their addresses on it, and a rule toward
  such a segment names those; toward any other it names the prefix. The mesh's own policies
  admit the provider's `members` ([../network.md#the-meshs-management](../network.md#the-meshs-management)).
- `{multicast: <group address>}`: a group on the source's own segment (mDNS,
  `224.0.0.251` udp 5353). It renders on the appliance, on the source segment's
  interface; nothing crosses.
- `{fqdn: <name>}`: a host name outside the site, which the appliance resolves
  (an OPNsense `host` alias), in both families, for a pass or a block. It
  renders on the appliance only (a Linux host that terminates IKEv2 renders no forward row and no
  selector for it: a pool reaches the name only by a flow that states addresses); `Rule.fqdn` names
  it and `destinations` stays empty, which here never means any address.

A flow to a segment, a class, an interface (one host's or a class's), a foreign row, a
multicast group or a host name takes `ports`, a list of `{proto, port?,
icmp_types?}`: every host's port on that segment, for what lands on whichever
machine the day decides. A service says its own through its endpoints, and a
service-less target otherwise means every port.

A service target narrows to part of the service, as an implicit flow's target does:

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

A source host admits only the addresses that can reach the flow's target, whether it comes
from a class, a source group or `{host}`: an address on a segment that has no gateway row
and holds none of the flow's destinations is left out (a fieldbus, an isolated backend).
A gateway row means the segment routes; a backend segment whose gateway is a host keeps its
addresses. The roles whose addresses are never left out this way are
`destinations.REACHING_ROLES`:

- `vpn` and `node-tunnel`: a tunnel address can be the real source through the tunnel, and
  a tunnel segment often has no gateway row.
- `public`: an uplink reaches everything through the provider's router, which has no row in
  the model, so "no gateway row" does not mean "cannot reach" there; a host whose only path
  is such an uplink keeps its rule.

So a class's flow to the log sink does
not carry a host's fieldbus address, and a flow to the fieldbus segment does.
`destinations.flow_sources` is the one expansion: the host and appliance rules, the atoms of
the twin and cover checks, `policy.lock` and the Aerleon export read it. Where it leaves an
address out, the export names the flow's source set `from-<flow>` instead of the whole
`class-<name>`, `group-<name>` or `host-<name>`, so every named set stays true. A
`{host, segment}` source is that one address, never left out.

## Portal clients

`from: {portal: <segment>}` is the clients the segment's captive portal signed
in: the appliance's table of the zone (`portal.zone_id`), `Rule.portal`. It
renders at the router only, defaults to `at: [router]` and refuses `host`: no
host's firewall knows who signed in. A flow from the plain segment stays the
whole segment. The Aerleon export and `verdict` leave such a rule, and one to
a host name, out: neither has a rendering there.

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

## Where a flow renders

One flow is both the appliance's rule and the firewall of each host it reaches.
`at: [router]` or `at: [host]` keeps it to one: "the management segment passes
everything" is a router row above narrow host rows. Such a row covers an implicit flow, or
is its twin, only where the implicit flow renders at that place alone (a forward through
the appliance, a public self-publication); elsewhere the other place would lose the rule.
A flow at `host` toward a foreign row, a multicast group or a host name is refused: it would
render nowhere. Toward `internet` it renders at the outbound rules of a fenced source
([Outbound](#outbound)) and is refused where no host it starts at is fenced.

## Rules

How a flow becomes rules (per family, protocol, ports and ICMP types; the
host's inbound set and the appliance's forward set; the sort order) is the
README's, `policy.yml`. Load-bearing: rules sort by order class, then deny
and reject before allow, then declaration order; implicit flows come after
every declared one in their class. A `late` block that overlaps an implicit
allow (a packet matches both: family, interface, protocol, ports, a source and
a destination meet; a host name meets anything outside the site) sorts in the
implicit flows' class, so it precedes the pass rather than lying dead behind
it: a block of named internet endpoints renders ahead of the egress pass.

A flow from an appliance's own address on a segment it gateways, or on a tunnel
it dials (its resolver asking a zone host), enters none of its interfaces: in that
appliance's set it is one `outbound` rule per family and port without an ingress
interface, and no other set (the Aerleon forward policy included) renders it.

`esp` is a protocol without ports, in both families, beside `tcp`, `udp`,
`icmp` and `icmpv6`.

## The appliance's own inbound set

`flows_between_segments(site, own=<appliance>)`, what the OPNsense renderer
reads, adds what a client addresses to the appliance on the client's own
segment: traffic inside a segment otherwise never reaches the appliance. The
call without `own`, which `verdict` and the forward export read, stays the
crossing set; on nftables that traffic is the input policy of the appliance.

Clients need no flow for their gateway: the implicit `dns-*` and `ntp-*` flows
and `ping-<segment>-<appliance>` (echo in both families) reach it. `gateway_access:
false` on the segment is the one switch and takes those three away. A flow the
site declares still renders.

A block also reaches the appliance toward a segment it does not gateway, since
a client's default route crosses it; an allow toward one does not, since the way
there is another host's. A source on such a segment crosses as its gateway host's
address where the gateway masquerades it (see NAT).

A flow to a service, declared or implicit, also reaches the address a forward of a
host other than an appliance publishes it on, on the forward's port, narrowed like
the flow (endpoints, segments, hosts). The appliance passes toward that address; the
via host's own firewall takes no rule, since its DNAT passes the traffic, and the
provider's rule is the flow's own.

A segment behind a WireGuard peer is the exception: a segment no appliance gateways
that the appliance's own peer entry allows (`hosts/<appliance>.yml`, `peers: [{host,
allowed: [<segment>]}]` on its `wireguard` interface; `peer_routed_segments`). The
entry is a route and a NAT hint, never a pass. Toward the segment the appliance
counts as crossed: a flow, declared or implicit, renders on the ingress segment's
interface as any pass into the tunnel does, and the tunnel NAT follows (see NAT).
From the segment nothing is derived: only a declared flow renders, entering on the
tunnel segment's interface; an implicit flow whose source lies there renders nothing
on the appliance. A `{host, segment}` entry there is crossed toward the same way, for
that one address only ([One address of a host](#one-address-of-a-host)). A route that no
allow rule of the appliance crosses into, a segment or one address, is a check finding
(`idle_peer_routes`).

The appliance may be the spoke: its `wireguard` interface holds an address on a tunnel
segment that a peer gateways (a Linux hub), and the entry of that peer names what lies behind
the hub (the persons' pools, the hub's bridge, the booked nodes' tunnel). The same words hold,
with the tunnel segment the appliance dials (`dialled_tunnels`) as the interface where the
rules enter and leave. A declared flow from a segment behind the hub renders on that
interface, where the source arrives; a flow from the appliance's side toward what lies behind
the hub, or toward an address on the tunnel segment, crosses into the tunnel. A source on the
tunnel segment or behind the hub is passed toward the appliance's side only. Toward the tunnel
segment, toward what the entry routes behind the hub (a segment or one address) and toward
the internet, no allow or block renders on the appliance: the hub carries that traffic itself,
or nothing can send it into the tunnel. The appliance's own address on the tunnel segment is
the exception, and a flow from it is the appliance's own traffic (see above). The tunnel
segment named in the entry's `allowed` is the dialled one itself, no segment behind the hub.

A flow to a service the appliance itself provides on a segment it does not
gateway (an uplink: the IKE, ESP and WireGuard listeners, types `ikev2` and
`wireguard`) renders on the appliance's interface there, allow or block; a
source on a segment the appliance gateways keeps its own interface, where it
enters.

ICMP endpoints narrow to `icmp_types`; a flow may carry a `category`: `fundament doc` draws one
diagram per category, an implicit flow under its origin, an uncategorised declared one under
`general` ([../converge/index.md#fundament-doc](../converge/index.md#fundament-doc)).

## Egress

Every segment an appliance gateways states `egress: allow|deny`, its
default toward the internet; the attribute is refused on any other
segment. There is no product default: an egress policy is a site value,
and no single default fits both a build uplink that must not reach out and
an office that must. The loader names the segment that lacks it.

`allow` derives the segment's flow to the internet, `egress-<segment>`
([Implicit flows](#implicit-flows)), contributed after every declared and
implicit flow; `deny` derives none. Being an implicit flow, it reaches every
renderer of the appliance's forward set, not only the Aerleon export, and
a declared flow from the segment to `internet` is its duplicate or covers
it like any other ([Duplicates and coverage](#duplicates-and-coverage)).
`egress(site, segment)` answers the attribute itself.

A declared `early` deny from an `egress: allow` segment toward the
internet loads by design: it carves an exception (a host, a range) out of
the segment's default and renders before the egress flow. The model does
not refuse a deny that contradicts an implicit allow; order decides.

The segment's attribute is the appliance's default for a whole segment. What one host may
open is [Outbound](#outbound).

## Outbound

A host file or a class states `outbound: fenced`; absent, the host's outbound is open, which is
today's behaviour, so no site changes by the word's existence. A fenced host's outbound default
is drop, and it may open what a rendered flow from it states. There is no second table of
outbound rows: a flow stays "the source may reach the target", and the same row renders at its
source too. `policy.outbound(site, host)` answers the word (the host's, else its classes',
declared before implied); `policy.flows_from(site, host)` is the outbound set, read from the
same flows as `flows_to`:

- Sources resolve as for any flow (host, class, segment, group, one address, `any`), so the
  implicit flows a fenced host needs (dns, ntp, dhcp, syslog, directory, ca, oidc, approval)
  come by themselves; no hand list of resolvers.
- The segment's own default, `egress-<segment>`, is left out of the set: else its
  `egress: allow` would open the whole internet again. A fenced host states its internet
  reach itself: `from: {host: <name>}` (or a class), `to: internet`, `ports`.
- `ports` is allowed toward `internet`, both families. It narrows the appliance's rule too, so
  it serves unfenced hosts. The site's prefixes stay `Rule.exclude`; a role renders them as a
  deny of the site's prefixes on the flow's ports before the internet allow, since a plain
  allow to any address would admit site hosts the flows never named.
- `at: [host]` toward `internet` is admitted where a host the flow starts at is fenced;
  `at: [router]` keeps a row off every host. A flow to a host name (`fqdn`) has no host-side
  form (the derived `mail` flow to a relay stated by address has one): it renders at the router only, and the fenced source gets a finding naming the flow.
- A flow that renders at the router only, and a destination that is the host itself, are not in
  the set.

Enforcement is chosen per host, like `firewalls.firewall_role`, by `firewalls.egress_role`:

| Host | Enforced by |
|---|---|
| a container or VM of a Proxmox node that runs `fundament.virt.proxmox_firewall` | the node's guest file, outside the guest, so the guest's root cannot lift it |
| any other: a machine, a cloud VM, an Incus host or guest, an appliance | no role; the load finding `host <name>: no role writes its outbound fence; the <N> rules the model renders for it are not enforced`, and `policy.lock` leaves the rules out |

The guest file is live only where the node's `proxmox_firewall_enable` is `datacenter` or
`node`. Below that the load says `... sets the firewall off (...): <N> fenced guests (...), the
outbound rules the model renders for them are not enforced`, and the lock keeps the lines and
adds `out <host> firewall off`. The generated host page shows the outbound set under its
firewall page, and the flow pages name `outbound <host>` in "At", only for a site that fences
something: a site that fences nothing has no `out` line, no page change and no finding.

`fundament.virt.proxmox_firewall` writes the guest file and `lxc_container` and `proxmox_vm` set
the NIC flag ([../virt.md#the-guest-fence](../virt.md#the-guest-fence)); the lock pins the set
and the findings say what is not enforced. The Aerleon export reads the flows as before and
states no fence.

## NAT

`masquerade` on a `backend` segment is the NAT a gateway host does: the segment's
gateway host NATs it out of its own default route. The segment appliance
derives its own: every segment it gateways with a pass out of the site leaves
masqueraded on its public interfaces (the OPNsense area `outbound`), and a
pass into its WireGuard star from a prefix the spokes do not route back leaves
masqueraded on the tunnel: what a spoke routes back is the tunnel segment and
its peer entry's `allowed`, so no fact beside the peers says it. The spoke is the
peer the destination is routed to, or the host whose own end of a tunnel the
destination is. A host behind a peer that is no tunnel end, a guest on a hub's bridge
say, answers through that peer, so the peer's entry speaks for it. A host that is
itself a spoke of the hub the appliance dials is judged by the tunnel segment and its
own entry for the appliance alone: what it routes back over the hub is not read. A source that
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
WireGuard interface whose peer's `allowed` routes the destination, else the
default route), where that is the masquerade's out interface; an Incus host's
bridge NAT (`ipv4.nat`) matches no out interface and translates on every one.
To the gateway itself and inside the segment it stays. That address, or an untranslated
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
appliance's) admits on the forwarded endpoint also what the source arrives as through
the forward. Whether the forwarding host keeps the source depends on what renders the
forward there (`masquerade.forwarded_as`):

| Forwarding host | Renders the forward as | The source arrives as |
|---|---|---|
| a hypervisor node (`fundament.virt.proxmox`) | a DNAT per source prefix and a masquerade toward target and port | the node's address on the target's segment, else its default route's |
| a cloud hub that is a Proxmox node (`fundament.cloud.cloud_hub_firewall` too) | a DNAT per source prefix, no masquerade: it is its guests' gateway | itself, as at the published address |
| an appliance | its port forward; a source NAT only where the target lies behind one of its tunnels | itself; into a tunnel, the appliance's tunnel address |
| an Incus host | a `nat=true` proxy device, a DNAT alone | itself, as at the published address |
| any other host | nothing: no role renders it | itself |

Where the host translates, every source of the forward arrives as that one address, so the
provider admits it for a flow whose source the forward's DNAT rows take (a source they do
not take never passes the forward), and the implicit forward flow admits it alone: its declared source
never arrives there. The model's NAT row carries it (`Nat.translated`) and the lock's
`dnat` line ends in `as <address>`; the DNAT rows stay one per source prefix. The
unadmitted-forward finding then tests that one address against the provider's rules as
they arrive, else each source prefix. The surplus finding below does not follow a forward.

A forward is taken from its sources as they arrive at the forwarding host, not as they
are written: a source that crosses a translating hop on the way there (the appliance's
NAT into a tunnel, a gateway host's masquerade) arrives translated, so the DNAT rows,
an Incus host's limit chain and the lock's `dnat` line take what it arrives as
(`masquerade.forward_sources`, through the same `_arrives` that `host_rules` reads). A
forward on a spoke's tunnel address from a group of desktops the appliance passes into the
tunnel takes the appliance's tunnel address, and, as every host rule does, the desktops'
own addresses beside it; a source the spoke routes back keeps its own prefix. The
appliance's pass still admits the desktops alone: it sees them before its NAT. The
handbook's reach page names each entry that arrives translated and as what
(`masquerade.forward_arrivals`). The Aerleon export renders no forward.

**Trap, unchanged in code:** the node's masquerade matches every packet it routes to the
target's address and port, whoever sent it, so on such a forward the per-source DNAT rows
are the only admission: the provider sees the node's address for every sender and cannot
tell them apart. A flow from the node's address to the service admits every forward
through it.

**Hand check** (prepared, not run; valid for the commit it is run on). On the node,
`iptables -t nat -S PREROUTING | grep 'fundament forward'` lists one DNAT per source prefix
and `iptables -t nat -S POSTROUTING | grep 'fundament forward'` the masquerade toward target
and port. From a host of a listed source, connect to the published address and port
(`nc -vz <address> <port>`); on the provider, `ss -tn sport = :<target port>` (or
`tcpdump -ni any port <target port>`) shows the peer as the address the lock's `dnat` line names after `as`,
never the client's. From a host outside every listed source the connection is not taken
(refused or timed out), since no DNAT row matches. Record: property, date, commit,
environment, result. A
service the host publishes itself (`publish` with `via: self`) is reached on
the host's own public address, in front of which the model knows no NAT: a
source outside the site's prefixes keeps its declared prefix there, beside what
it arrives as through the appliance, whether the flow renders at the router
or at the host alone. A source inside the site's prefixes reaches the host
through the appliance and is translated as above. The
host and guest ufw rows, the hub firewall's metrics sources and the
allow-lists built from flow sources read `host_rules`.

The appliance sees the same address. A rendered flow (`rendered_flows`: an implicit
flow in check or manual, or in `implicit_off`, is none), declared or implicit, whose source
lies on a `masquerade` segment no appliance gateways renders on the appliance
from the address the source leaves its gateway host with toward each
destination (the same `gateway_nat` the host admits), on the interface of the
segment that address lies on, one the appliance gateways or dials; on a dialled one
toward the appliance's side only, as for any source there. That holds for
a masquerade segment behind a tunnel peer too: a declared flow from it renders from
the translated address, never from the source's own, which does not arrive.
Nothing renders where the gateway does not
translate (the source stays on a segment the appliance cannot see), where the
translated address is already a source of the flow on that segment, or where
the destination lies on that segment. An implicit flow does not render this way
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

## The firewall on the endpoints

Which role writes a host's inbound firewall (`firewalls.firewall_role`): `ufw_base` on a
machine, VM or cloud VM of the apt family that carries no guests; `cloud_hub_firewall` on a
tunnel hub; `proxmox_firewall` on a Proxmox node, Proxmox's own firewall
([../virt.md#proxmox_firewall](../virt.md#proxmox_firewall)); for a container,
`lxc_container` or `incus_container` on its node. An Incus host's no role writes. A host
without one has no `host` lines in `policy.lock`, and the load reports it while flows reach
it:

```
host ih1: no role writes its firewall; the 12 rules the model renders for it are not enforced, and policy.lock leaves them out
```

A node's firewall is off until the site switches its node level on
(`proxmox_firewall_enable: node`) with the date of the recorded hand check beside it: the
lock keeps the node's lines and adds `host <name> firewall off`, and the load reports one line
per setter, the product's default included, and one per node whose switch (`datacenter` or
`node`) is on without the date:

```
the default of fundament.virt.proxmox_firewall sets the firewall off (fundament.virt.proxmox_firewall.proxmox_firewall_enable none): 1 hosts (hv1), the rules the model renders for them are not enforced
hv1: fundament.virt.proxmox_firewall.proxmox_firewall_enable is node but fundament.virt.proxmox_firewall.proxmox_firewall_hand_check holds no date: the converge refuses it; record this node's read-only check of doc/virt.md (localnet, firewall files, guest flags, pvecm, pveversion), after the product-wide reading of its two open points, and state its date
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
desktop). Splitting it around them would not hold, since ufw's rule order stands only at the
first insert, so the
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
implicit flow's term, and a declared flow's to a narrowed service, names a network and
service set of its own (`flow-<name>`), so its narrowing survives; a flow to an interface matches
`source-interface` on the host, and an addressed interface's forward term on
the appliance names the interface network; `icmp-type` where an endpoint
narrows. The DHCP `init` broadcast is the term `<flow>-broadcast-udp`
over the networks `unspecified` and `broadcast`; the `rebind` broadcast
is `<flow>-rebind-udp`, from the segment's set to `broadcast`; both on the
server's interface. The flow's own network set holds the unicast
destinations only. A covered implicit flow has no term. An egress flow's forward term is
`egress-<segment>`, without a second segment suffix.

Not verified: the `internet`, interface, addressed-interface forward,
`icmp-type`, DHCP broadcast and egress terms were not rendered with
`aclgen`.
