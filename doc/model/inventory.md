# Hosts outside the converge, hubs and the inventory projection

How the model becomes the run's inventory: which hosts a play reaches and
how, which groups exist, what a one-host converge must refresh. Schema:
[model/README.md#hostshostyml](../../model/README.md#hostshostyml)
(`login`, `reach`, `parked`),
[model/README.md#the-inventory-projection](../../model/README.md#the-inventory-projection).
Queries: `inventory.py`; connection `guests.py`; host keys `secret_slots.py`.

## Play targets outside the converge

A host a play must reach that the product does not own (a robot, a
hand-managed VM with a personal login) is a model host without the
`managed` class, with `login` (the user and how it becomes root) and
optionally `reach` (the carrier host it is reached through). There is no
second inventory source: the model is the one owner of names (decision 36
C5). `login` and `reach` on a managed host are refused, since a managed
host's login is the product's; `reach` needs `login`.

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

## Host keys

Every managed host has the slot `ssh-host-key` (gate `generate`): the gate
makes it before enrolment, enrolment installs the private half, and the
runner writes the run's `known_hosts` from the public halves, keyed by
model name (decision 36 C2). `host_keys(site)` gives each managed host's
ref, a pointer resolved. A host whose slot holds no value yet is accepted on
first contact and its key recorded. The slot is found by its generator in
`slots.yml`, not by a key written in Python
([secrets.md#slots-are-catalogue-data](secrets.md#slots-are-catalogue-data)).

## Realm members

`realm_member(site, host)` is true on a directory site for a host with a
class flagged `realm`: the product's `directory-client`, implied by the
workstation, bastion and file-server classes, not by the hypervisor class.
It is derived from classes, never probed from a client's configuration. The
profile table selects on it
([roles.md#predicates](roles.md#predicates)) and `hubs_of` names the
directory for it.

## Hubs

`hubs_of(site, host)` names the hosts whose derived data includes the host,
each with its reasons: the scraper (where it is a scrape target), the `dns`
and DHCP providers serving its segments, the router of each routed segment
it is on, the directory (a realm member), and the hosts running backup
entries whose source is on it. A one-host converge extends its targets by
these and runs the same hub-refresh phase a whole-site converge runs
(decision 37); a parked host has none and is no one's hub. The reasons are
named so the refresh can run only the parts a hub needs.

## The projection

`inventory(site)` is the inventory as data: a pure function of the site,
sorted, byte-stable, so two runs on one model project the same bytes. The
inventory plugin wraps it and adds only what is no model data: the site
directory (`fundament_site_dir`), the run's SSH identity and the jump's
ProxyCommand built from it. Variables, groups and `all_vars` are the
README's; the load-bearing rules:

- Devices are never projected: nothing runs a play on a switch or a UPS.
- Transport comes from `connection(site, host)`
  ([virt.md#connection](virt.md#connection)): root on a converged host, the
  play target's own login, `pct` through a guest's node, the carrier as a
  jump, a cloud VM's bootstrap marker.
- Each resolved role value appears twice: under `fundament_params` with its
  level, and under the option's own name, the role input itself. That
  second form is why every option carries its role's prefix and never a
  connection or product variable's name
  ([roles.md](roles.md#a-parameter-is-declared-once-at-its-role)).
- `fundament_tier` is a host variable: the converge plays per tier read it.
- The become password is the one non-plain value, the secret lookup
  expression; nothing secret is ever a value in the inventory.
- Every axis group (`kind_`, `class_`, `profile_`, `hw_`, `parent_`,
  `managed`, `parked`) is created even when empty, so a play targeting it
  matches nothing rather than failing on a missing group. Two names mapping
  to one group after character replacement are refused at load
  (`check_inventory`).

`fundament_classes` and the scrape targets' `classes` are one set, the
host's classes with implication followed, sorted
([operations.md#observability](operations.md#observability)): a metric's
class label and a play's class group cannot disagree.

### Unreachable hosts

A managed host no connection derives for, and a play target whose carrier
has none (a host no flow admits, a device), is not refused at load:
refusing would add a requirement every site must meet before the model
loads, and reachability is a projection fact. It is listed in
`unreachable` with the reason (for a play target, the carrier's) and
projected without
`ansible_host`, so a run fails on that host visibly instead of guessing an
address.

## What a site provides

- Play targets as model hosts without `managed`, with `login` and, where
  they hang off another host, `reach`.
- The become password of every `sudo-password` play target, imported
  before the gate passes.
- `parked` on a host it keeps but no longer converges.

Not built: the inventory plugin; the `pct` connection and its vmid
variable are named after the community plugin's documentation and were
never exercised by a run.
