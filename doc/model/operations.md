# Presence, maintenance, observability and jobs

*Explanation.*

What the base and observability areas read of the model. Fields:
[model/README.md#jobsyml](../../model/README.md#jobsyml),
[model/README.md#maintenanceyml](../../model/README.md#maintenanceyml),
[model/README.md#observabilityyml](../../model/README.md#observabilityyml).
Parsing is `load_ops.py`; queries `operations.py`.

## Presence

Whether a missing host is an incident. `presence(site, host)` takes the
host's own `presence`, else its declared classes', else its implied
classes', else `always`. `expected_up(site)` lists the hosts whose absence
is an incident. The product's workstation class is `on-demand`: a missing
scrape there is no incident. On a container guest `on-demand` also hands its
run state to the operator (fix-20, [virt.md](virt.md)): its node never starts or
stops it after creating it, and a converge leaves it out while it is down.

## Install layout

`install_layout(site, host)` derives `encrypted` or `plain` from the kind
(machines, VMs, cloud VMs; none for the rest) and the `encrypted` flag of
the host's classes. An encrypted class also declares the host's disk
passphrase slot ([secrets.md#the-disk-passphrase](secrets.md#the-disk-passphrase)).

## Maintenance

`maintenance.yml` holds the update windows, scope, exclusions, overdue
threshold and feature-update policy. There is no reboot field: the
product reboots nothing automatically.

`reboot_tiers(site)` is the converge tiers reversed
([roles.md#tiers](roles.md#tiers)) unless the site declares `tiers`, which
then replace the derivation. Derived tiers hold converged hosts only
([people.md#converged-hosts](people.md#converged-hosts)), grouped by
`tier_of`, hubs and clients first and the appliance last: what everything
else needs goes down last and comes back first. The hypervisor tier never
reboots by the product (`operations.hypervisor`: a host that carries guests
or has a class that may); a parked host has no tier.

`tiers` stays the override for a host the derivation cannot place. A
declared tier naming a hypervisor is refused: the hypervisor tier is
never automatic. Declared tiers otherwise override rather
than being refused where the model could derive: "declare only where the
model cannot derive" is a rule no loader check can run.

## Observability

Two halves, following the hub rule of `.claude/rules/model-first.md`:

- **Contributions** come from the entries that own a mechanism: the
  catalogue block `observability` on a type or class (collectors, rule
  packs with parameters, dashboards, diag verbs, units, probes). Only
  active blocks count. `observability_contributions(site)` merges them,
  each rule pack with the entries that ship it and its bound parameters;
  `diag_nouns(site)` lists the active blocks' verbs, what the dispatcher
  on this site can run, and `diag_nouns(site, host)` the verbs of the
  blocks that apply to the host (the profile table's `diag` predicate,
  [roles.md#predicates](roles.md#predicates)). Neither is the vocabulary a
  diag identity is checked against (below).
- **Site configuration** is `observability.yml`: alert receivers, digest,
  relay, runbook base, retention, dashboard roles, diag identities, and the
  rule packs' parameters. A pack's parameters are bound against its typed
  declaration ([catalogue.md#typed-parameters](catalogue.md#typed-parameters));
  a pack must be shipped by an active entry, and a pack with a required
  parameter must be listed.

A diag identity is `<login> -> {nouns}`. The login, in the login grammar
([people.md#logins](people.md#logins)), names a person of the site or
`entities.DIAG_AGENT`, the product's command account the dispatcher's
agent runs as ([people.md#command-accounts](people.md#command-accounts)),
while that account is active: until `policy.yml` `command_callers` names
its callers no host carries it, so the identity names nothing and is
refused, the message pointing at `command_callers`. Anything else (`root`, a group, a system account, nobody at all) is
refused, since an identity is a caller the dispatcher narrows. Every noun
comes from the one vocabulary `check_ops` uses: the `verbs` of every
catalogue entry's `observability` block, active or not, plus the core
nouns `entities.DIAG_CORE_NOUNS` that no entry owns. An identity narrowed
to a noun outside it, or a row that is no such mapping, is refused. Every
entry's verbs count, so an identity may name a noun before the site binds
the type that brings it; `diag_nouns(site)` is the narrower, active list.

`monitored_units(site, host)` is the units of the services the host
provides, of its jobs and of its types' and classes' blocks. Scrape
targets carry `instance` (the host name), `placement` (a guest's parent)
and `classes` (the host's classes with implication followed, sorted: the
inventory's `fundament_classes`,
[inventory.md#the-projection](inventory.md#the-projection); one `class`
label cannot hold several). The scraper is the provider of the product type
`prometheus`, and its flows derive ([policy.md#derived-flows](policy.md#derived-flows)).
Which hosts a host's change must refresh, the scraper among them:
[inventory.md#hubs](inventory.md#hubs).

## Jobs

A job is a host's scheduled command (`jobs.yml`). Each schedule becomes one
unit `<job>[-<mode>]`, so two schedules need a mode each. The job's units
join `monitored_units`. Each `dns-zone` service adds its sync job,
`dns-zone-<service>`, on its host; a declared job of that name does not load.
