# The inventory projection, hosts outside the converge, and hubs

*Explanation.*

How the model becomes the run's inventory ([The projection](#the-projection)):
which hosts a play reaches and how, which groups exist, which hosts a limited
converge adds as hubs. Schema:
[model/README.md#hostshostyml](../../model/README.md#hostshostyml)
(`login`, `reach`, `parked`, `planned`),
[model/README.md#the-inventory-projection](../../model/README.md#the-inventory-projection).
Queries: `inventory.py`; connection `guests.py`; host keys `secret_slots.py`.

## Play targets outside the converge

A host a play must reach that the product does not own (a robot, a
hand-managed VM with a personal login) is a model host without the
`managed` class, with `login` (the user, a login name
([people.md#logins](people.md#logins)), and how it becomes root) and
optionally `reach` (the carrier host it is reached through). There is no
second inventory source: the model is the one owner of names. The hop lands on
the target's default route's segment where the carrier holds it, else on the first segment
both hold (`guests.reach_hop`); a router VM's seed admits the same address. `login` and `reach` on a managed host are refused, since a managed
host's login is the product's; `reach` needs `login`.

A carrier is a direct ssh hop that lands on a segment the target holds:
the projection names it as `fundament_jump` from the carrier's connection,
which carries no method, and the runner builds the jump's ProxyCommand
from that ([../converge/index.md#ssh_config](../converge/index.md#ssh_config)), so anything but a plain ssh hop would bypass the
carrier or land somewhere else. What the files alone get wrong is refused
at load by name (`guests.check_reach`, run after the flows resolve):

- a host as its own carrier;
- a carrier with a `reach` of its own: a chain, reported as a cycle where
  it returns, since a jump has one hop;
- a carrier holding no segment of the target: the hop has no address to
  land on, and no first address is guessed instead.

What the flows decide is no refusal but a check finding on the target
([Unreachable hosts](#unreachable-hosts)): a carrier no connection derives
for, a carrier the controller reaches only by `pct` through its node,
where a ProxyCommand would land as root on the node, and a carrier reached
through its own parent, since a jump has one hop. Such a target is
projected without `ansible_host` and `fundament_jump`. A container carrier
falls back to `pct` when a flow denies its ssh, so one deny flow must not
refuse the load.

A `sudo-password` login derives the host slot `become-password`, gate
`stop`: the operator imports it, the projection names it as a lookup
expression, never as a value
([secrets.md#entity-slots](secrets.md#entity-slots)).

## Parked hosts

`parked` keeps a host in the model (its names, addresses and keys stay
reserved) while no converge reaches it. A parked host is in the group
`parked` only, carries just its name and kind, and has no tier, role list or
hubs. It also leaves `hosts_with_class`, so it provides no class-provided
service and is no access or grant host; a declared flow from it is refused.
Taking it out of the derived host sets, rather than filtering each consumer,
is what makes "parked" one switch instead of a check every consumer must
remember.

## Planned hosts

`planned: true` is a host in the model that is not installed yet, for a site that goes live in
steps. `parked` leaves every derived set; `planned` does the opposite: the host keeps its
services, flows, addresses, role list and every derived set, so the rules other hosts render
for it and `policy.lock` are the same before and after its installation, and installing it is
removing the word. What changes is that no run reaches it. A planned host is in the group
`planned` only, with name and kind, so it is in no tier, class or `managed` group, and a play
that targets one of those never matches it. A parked host cannot also be planned, a device is
never planned, and a host reached through a planned host (a guest's node, a play target's
carrier) is planned too, else the load refuses.

What a run does for a host other than itself, and what each does with a planned one:

| Follow-up work | A planned host | Why |
|---|---|---|
| a converge or a play, with or without `--limit` | never reached; a limit naming it is refused | nothing answers there |
| a hub of a limited run (`hubs_of`) | named in the report as planned and not refreshed; `hubs_of` of a planned host is empty | a hub refresh is a run against the hub |
| the metrics server's scrape targets | left out | the target would be down until the installation; the flow that admits the scrape stays |
| the scanner's inventory pulls | left out | nothing to pull |
| the ACME issuer's certificate for it, and its push | neither issued nor pushed; the issuer's run names it | nothing to push to, and no certificate for a host that does not exist |
| a backup entry whose source is on planned hosts alone | the installed host that would run it runs none | its job would pull from a host that is not there |
| the directory's join entry for a realm member | kept, and its join password asked | the entry belongs to the directory's run; the member joins with it at its installation |
| a firewall rule on another host naming it, a DNS record, a lease, a route | kept | the model's own facts, which do not change at the installation |

`fundament check` says what an installed host would wait on from planned hosts, one line per
kind ([findings.md#finding-planned-service-waits](findings.md#finding-planned-service-waits),
[findings.md#finding-planned-backup-waits](findings.md#finding-planned-backup-waits)); the
lines stay open until the hosts are installed, so `check` is red while a step is outstanding, as
meant. It leaves out the findings that are about running the host itself (a refused input, no connection,
a host key's missing half, a delivered appliance's firmware): they come with the installation.
A cluster member's or a seat's host key line that a planned host's binding needs is a refused
input on the installed host until the half is committed; plan the cluster whole.

## Host keys

Every host a run reaches has an `ssh-host-key` slot. The model declares the slots and never records a key itself;
how a run checks host keys against them, strict where the site holds a
key and trust on first use only where it holds none, is the converge's:
[../converge/index.md#host-keys](../converge/index.md#host-keys).

- A managed host's slot is generated (gate `generate`): the gate makes it
  and the store writes the public half beside the site. Once the half is
  committed, the host's converge installs the private half
  (`fundament.linux.ssh_host_key`); until then the host keeps its own key,
  which a run accepts as the line carried for its alias beside the half
  ([../converge/index.md#host-keys](../converge/index.md#host-keys)). A
  container created by its node after the half was committed is born with
  the slot's key; the node reads that slot and never gates it.
- A play target's slot (gate `stop`, kind `text`, the `slots.yml` WHEN key
  `target`: the host has a `login`) holds the host's public key lines,
  which the operator imports, since the product never makes that key. It
  is the one host-key value that is operator-imported data, not a
  generated pair's public half.

`host_keys(site)` gives each managed host and play target a
`HostKey(ref, public)`: `ref` the slot, a pointer resolved; `public` true
where the key is generated and its public half is the store's public file,
false where the slot value is itself the public lines. `public` is static,
derived from the slot's generator; the model never reads the store, so it
does not say whether a value exists.

## Realm members

`realm_member(site, host)` is true on a directory site for a host with a
class flagged `realm`: the product's `directory-client`, implied by the
workstation, bastion and file-server classes, not by the hypervisor class,
and not for a host of a class that states `directory_client: none`.
A parked host is none: no converge reaches it, so it derives no join slot
and runs no identity row.
It is derived from classes, never probed from a client's configuration. The
function lives in `people` (`secret_slots` needs it, and `profile_table`
imports `secret_slots`). The profile table selects on it
([roles.md#predicates](roles.md#predicates)), the slot catalogue derives
the host's join password for it
([secrets.md#entity-slots](secrets.md#entity-slots)), and `hubs_of` names
the directory for it. On a local site it is false for every host, whatever
its classes.

## Hubs

`hubs_of(site, host)` names the hosts whose derived data includes the host,
each with its reasons: the scraper (where it is a scrape target), the `dns`
and DHCP providers serving its segments, the router of each routed segment
it is on, the directory (a realm member), and the hosts running backup
entries whose source is on it. A parked host has none and is no one's hub.

A converge with `--limit` adds every managed hub of its chosen hosts as a
`hub_only` host, unless `--no-hubs`: the hub runs phase 0 and the OS gate of
its tier play, and no role, since no role carries a hub marker. A hub the
product does not manage, and a managed hub no connection derives for, are
left out and named in the summary. A converge without `--limit` targets
every managed host, so it adds none
([../converge/index.md#targets-and-hubs](../converge/index.md#targets-and-hubs)).

## The projection

`inventory(site)` is the inventory as data: a pure function of the site,
sorted, byte-stable, so two runs on one model project the same bytes. The
inventory plugin `fundament.core.site` wraps it and adds only the site
directory (`fundament_site_dir`); the run's SSH identity and the jump's
ProxyCommand are the runner's `ssh_config`, never inventory variables
([../converge/index.md#the-inventory-plugin](../converge/index.md#the-inventory-plugin)).
Variables, groups and `all_vars` are the README's; the load-bearing rules:

- Devices are never projected: nothing runs a play on a switch or a UPS.
- Every name the projection and its plugin write is in
  `inventory.PROJECTED`, which no role option may take
  ([roles.md](roles.md#a-parameter-is-declared-once-at-its-role)).
- Transport comes from `connection(site, host)`
  ([virt.md#connection](virt.md#connection)): root on a converged host, the
  play target's own login, `pct` through a guest's node, the carrier as a
  jump; `fundament_public`, a cloud VM's public name, and `fundament_behind`
  `{host, address, user}`, a spoke's gateway, from which a run chooses its way
  (`inventory.rerouted`). The `pct` connection and its guest
  id variable are `community.proxmox`'s, which the core collection
  declares as a dependency (`galaxy.yml`, with the version range and why).
- `fundament_os`, `{name, family, release, distributions}`, is on managed hosts
  only, a parked or planned one without it, read from the merged OS table: the one input of the converge's gate
  ([../converge/index.md#the-os-gate](../converge/index.md#the-os-gate)). No role
  reads it; a role reads the host's facts.
- Each resolved role value appears twice: under `fundament_params` with its
  level, and under the option's own name, the role input itself. That
  second form is why every option carries its role's prefix and never a
  connection or product variable's name
  ([roles.md](roles.md#a-parameter-is-declared-once-at-its-role)).
  A bound value ([roles.md#bindings](roles.md#bindings)) is written the
  same way, with two exceptions: a `Lookup` becomes
  `lookup_expression(ref)` under the option's name, recorded in
  `Inventory.lookups[host][option]`, and appears in `fundament_params` as
  `{secret: ref, level}`, never the expression; a `Refusal` writes no
  value under the option's name and appears as `{refused: why, level}`
  ([Refused inputs](#refused-inputs)). A site role's secret
  ([site-roles.md](site-roles.md#values-from-the-model), `secrets:`)
  is the host's, resolved there from the refs the runner writes beside
  the role's params: it appears in `fundament_params` only, as
  `{secret: ref, level}` or, for a `persons:` option, `{secret: {login:
  ref}, level}` (`inventory.secret_refs`, the one form of both), under no
  option name and in no recorded lookup.
- Every value is plain data: strings, numbers, booleans, lists and maps,
  what JSON and Ansible's variable storage hold. A `Lookup` or any other
  object reaching a host's variables is a `ModelError` naming the host and
  key, a projection defect, never the plugin's parse error.
- `fundament_tier` is a host variable: the converge plays per tier read it.
- The become password is the one non-plain value, the secret lookup
  expression; nothing secret is ever a value in the inventory.
  `inventory.lookup_expression(ref)` is the one formatter of a lookup,
  and `Inventory.lookups` records, per host, every variable the
  projection wrote as one and its ref; the plugin trusts exactly these
  ([../converge/index.md#the-inventory-plugin](../converge/index.md#the-inventory-plugin)).
  A param under a projected name raises, behind the catalogue's own
  refusal.
- Every axis group (`kind_`, `class_`, `profile_`, `hw_`, `parent_`, `type_` (a service
  type's providers, what a lifecycle playbook targets),
  `managed`, `parked`, `planned`) is created even when empty, so a play targeting it
  matches nothing rather than failing on a missing group. Two names mapping
  to one group after character replacement are refused at load
  (`check_inventory`), and so is a host named like a fixed group
  (`inventory.FIXED_GROUPS`: Ansible's `all` and `ungrouped`, the
  projection's `managed`, `parked` and `planned`), whose pattern would match the group
  and the host at once. A computed `<axis>_<name>` group cannot collide
  with a host: a host name is a slug without `_`. A host named like the
  controller is refused as well
  ([The controller is no site host](#the-controller-is-no-site-host)).
- The projection is byte-stable across processes: a test dumps it under
  several hash seeds and compares the bytes, so no set or dict order can
  leak into it.

`fundament_classes` and the scrape targets' `classes` are one set, the
host's classes with implication followed, sorted
([operations.md#observability](operations.md#observability)): a metric's
class label and a play's class group cannot disagree.

### The controller is no site host

Ansible reads a few names as its implicit localhost: an inventory host so
named takes over every `localhost` pattern and delegation and is reached
over ssh at the site's address. `inventory.RESERVED_HOSTS` holds those
names (Ansible's `C.LOCALHOST`, held as a subset by a core test, since the
model imports no Ansible) and the loopback names of `/etc/hosts`; the
dotted ones are for the plugin, `NAME` already refuses a dot.
`check_inventory` refuses, at load:

- a host named in `FIXED_GROUPS` or `RESERVED_HOSTS`;
- a projected `ansible_host` or jump address (`fundament_jump`, `fundament_behind`) that
  `inventory.address_refusal` refuses: not an IP address, or loopback,
  unspecified, link-local or multicast. Devices, parked and planned hosts are not
  projected and not checked.

The address check is the backstop of the segment refusal at the source
([hosts.md#unroutable-segments](hosts.md#unroutable-segments)). The
inventory plugin refuses both again before it adds a host
([../converge/index.md#the-inventory-plugin](../converge/index.md#the-inventory-plugin)).

### Unreachable hosts

A managed host no connection derives for, and a play target whose carrier
has none (a host no flow admits, a device), loads with a finding; what that
means and who refuses it: [findings.md#finding-unreachable-host](findings.md#finding-unreachable-host).
A host the site does not converge is a model host without `managed`.

`unreachable_targets(site)` is the one home of these findings: per managed
host or play target (not parked, not a device) a `Finding(host, via, rule,
line)`. `via` is the host whose connection failed on the way, a play
target's carrier (unreachable or reached only by `pct`) or a container's
node where the node itself is unreachable, `None` where the host's own ssh
is denied; `rule` names the
denying flow or `no rule on <host>`; `line` is the text, the same in
`Site.findings` and in the projection's `unreachable`, where such a host is
projected without `ansible_host`, so a run fails on it visibly instead of
guessing an address. A container that is no target (not managed) behind an
unreachable node is no finding.

### Refused inputs

`refused_inputs(site)` maps every converged host (not a device, not
parked) with an input it gets no value for to `{<role>.<option>: why}`
(`profile_table.input_refusals`), and a provider of a service that leaves
out a `role_only` param to `{<service>.<param>: why}`
(`profile_table.unstated_params`). The site loads with a finding; the cases
and who refuses it: [findings.md#finding-refused-input](findings.md#finding-refused-input).
The projection writes no value under the option's name and records
`{refused: why, level}` in `fundament_params`. The base collection's page
names, per role, what its binding refuses: [../linux.md](../linux.md).

## What a site provides

- Play targets as model hosts without `managed`, with `login` and, where
  they hang off another host, `reach`: a carrier the controller reaches by
  ssh and that shares a segment with the target.
- Every play target's host key, imported once as its public key lines
  (`host/<target>/ssh-host-key`) before its first play.
- No host named like a fixed inventory group or a name in
  `inventory.RESERVED_HOSTS`, and no segment on an unroutable prefix.
- Flows that let the controller reach every managed host and carrier;
  until then each is a check finding and the runner refuses it as a
  target.
- The become password of every `sudo-password` play target, imported
  before the gate passes.
- `parked` on a host it keeps but no longer converges.

Not verified: no `pct` connection or ProxyCommand through a carrier ran
([../converge/index.md#a-pct-guest](../converge/index.md#a-pct-guest)). The
findings are printed by `fundament check` and `fundament doc`; the secret CLI
does not print them.
