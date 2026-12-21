# The site model

*Explanation.*

## What the model is

- One model per site: YAML in the site's own repository, loaded as one `Site` by the
  package `fundament-model` (`python/model`, import name `fundament_model`).
- A site declares entities; everything else is derived by the package and never
  written down ([model/README.md#declared-and-derived](../../model/README.md#declared-and-derived)).
- A module never stores a site fact; it asks a query, a pure function of the loaded site
  ([loading.md#queries-over-a-loaded-site](loading.md#queries-over-a-loaded-site)).
- The rule is `.claude/rules/model-first.md`; the schema, every file and field with its
  default, is [model/README.md](../../model/README.md); the terms are [terms.md](terms.md).

## The nouns

```mermaid
flowchart LR
  site[site] --> seg[segment]
  site --> host[host]
  att[attachment] -->|index on| seg
  att -->|owner| host
  host -->|lists| cls[class]
  cls -->|implies| cls
  cls -->|profiles, rows| role[role]
  svc[service binding] -->|of| type[service type]
  svc -->|provided_by| host
  svc -->|provided_by| cls
  type -->|declares| slot[slot]
  cls -->|declares| slot
  flow[flow] -->|source| sg[source group, segment, host]
  flow -->|target| svc
  flow -->|target| seg
  person[person] -->|member of| grp[identity group]
  grp -->|access, grants on| cls
```

A host holds addresses through its attachments and runs the roles its classes' profiles
name. A service binds a catalogue type to its providers, a host or every host of a class.
Flows admit sources to services or segments. Persons reach hosts through identity groups
named on classes. Types and classes declare the secret slots their entities need.
Definitions: [terms.md#base-terms](terms.md#base-terms); the list of entities:
[terms.md#the-entities-of-a-site](terms.md#the-entities-of-a-site).

## What the model derives

The short form of
[model/README.md#declared-and-derived](../../model/README.md#declared-and-derived):

| Derived | From |
|---|---|
| addresses, DNS names, DHCP reservations and pools | segments, attachments, zones, the base domain |
| a host's classes, role list, parameter values, tier | its classes, hardware row, the catalogue |
| guests, mounts, routes, connection | placement, `virt.yml`, interfaces, mount rows |
| a service's providers and endpoints | the binding and its type |
| host firewall rules, appliance rules, NAT, the derived flows | flows, source groups, services |
| scrape targets, observability contributions, reboot tiers | services, catalogue blocks, tiers |
| secret refs | catalogue slots and the entities they apply to |
| the inventory | all of the above ([inventory.md#the-projection](inventory.md#the-projection)) |

## Read in this order

1. [terms.md](terms.md): the base terms, the entities, the words with more than one meaning.
2. [segments.md](segments.md), [hosts.md](hosts.md) and [names.md](names.md): the address plan; interfaces, hardware, the OS; where names come from.
3. [catalogue.md](catalogue.md): the two layers, blocks, typed parameters.
4. [services.md](services.md): types, bindings, names, DHCP.
5. [roles.md](roles.md): the profile table, parameter values, tiers.
6. [policy.md](policy.md): flows, derived flows, policy modes.
7. [people.md](people.md) and [groups.md](groups.md): persons, accounts, groups.
8. [secrets.md](secrets.md) and [certificates.md](certificates.md): slots and refs; the CAs.
9. [inventory.md](inventory.md): play targets, hubs, the projection.
10. [loading.md](loading.md): the load stages, problems and findings.

## Concept pages

| Theme | Terms | Page |
|---|---|---|
| the base terms, the entities of a site, words with more than one meaning | class, host kind, segment, attachment, provider, managed, controller, runner, child, entity | [terms.md](terms.md) |
| the load stages, load problems, findings, the public halves, whole-name patterns | load problem, finding, stage, public half | [loading.md](loading.md) |
| load problems, findings and run refusals: what each stops, the finding sources, exit codes | load problem, finding, run refusal, pre-flight, `stop` gate, OS gate | [findings.md](findings.md) |
| product and site catalogue, the OS table, typed parameters, the active rule | class, `implies`, class value, layer, product row, site row, block, active, typed parameter, OS definition, family | [catalogue.md](catalogue.md) |
| role parameters, the profile table, role lists, parameter values, tiers | role, option, profile, row, phase, predicate, binding, bound option, level, role list, tier | [roles.md](roles.md) |
| a site's own roles: layout, load rules, the tree check, what a site role is | site role, tree check, entity-set binding | [site-roles.md](site-roles.md) |
| a part of a site that travels: its file, the two loads, twins, travelling machines, what follows from the site | part, twin, travelling machine | [part.md](part.md) |
| segments, addresses, segment roles, the gateway row, attachments, zones, pools, the hex-octet rule | segment, segment role, attachment, index, gateway row, zone, DHCP pool | [segments.md](segments.md) |
| DNS and public names: where a name comes from, inside against the public zone, who resolves | base domain, attachment name, plain name, extra name, suffix, FQDN, public zone, dynamic zone, name pool | [names.md](names.md) |
| certificates: the issuers, where each key lives, delivery, trust, revocation, expiry | site CA, online signer, approvals CA, realm CA, ACME, certificate delivery | [certificates.md](certificates.md) |
| interfaces, host network attributes, hardware profiles, a host's OS | interface, uplink, hardware profile, BIOS policy, FQDN | [hosts.md](hosts.md) |
| play targets, parked hosts, host keys, hubs, the inventory projection | play target, carrier, parked, hub, projection | [inventory.md](inventory.md) |
| service types and bindings, names, DHCP | service type, service, binding, provider, `provided_by`, endpoint, forward, search list, resolver | [services.md](services.md) |
| flows, egress, masquerade, derived flows, Aerleon | flow, source group, target, declared flow, implicit (derived) flow, kind, relation, policy mode, `implicit_off`, rendered flows, proposed row, `policy.lock`, `fundament flows` | [policy.md](policy.md) |
| guests, `virt.yml`, mount rows, clusters, connection | placement, guest, mount row, cluster, connection | [virt.md](virt.md) |
| cloud providers, cloud VMs, the template registry, booking estates, the node tunnel | cloud VM, estate, template, node tunnel | [cloud.md](cloud.md) |
| pools, datasets, snapshots, volumes, shares, `backups.yml` | pool, dataset, share, volume, backup entry | [storage.md](storage.md) |
| persons, person profiles, deliveries, the derived backend, grants, accounts, local users | person, login, person profile, delivery, account backend, account kind, converged host, grant, local user, command account | [people.md](people.md) |
| rights of a group of persons (login, sudo, what a role input grants): group tiers, memberships per backend, how a group reaches a host, what it carries there | identity group, group tier, entitlement, membership | [groups.md](groups.md) |
| the `idp` type, `sso` blocks, relying parties, derived clients | IdP, external issuer, `sso` block, relying party | [idp.md](idp.md) |
| the approval broker, services for agents, the approvals CA, the broker's two files, setting up a person's machine | broker, service for agents, approvals CA, invitation | [approvals.md](approvals.md) |
| presence, install layout, maintenance, observability, jobs | presence, install layout, reboot tier, contribution, diag identity, receiver, `delivery` label, job | [operations.md](operations.md) |
| publications, TLS delivery, edge providers, public records | publication, TLS mode, certificate delivery, public record | [edge.md](edge.md) |
| the secret store's site view: slots, refs, pointers | slot, ref, pointer, site CA | [secrets.md](secrets.md) |

## Loading

`load_site(site_dir)` is the one entry; it runs nine named stages, from the link check
to the findings, and a site that loads is a site every query can answer:
[loading.md#the-stages](loading.md#the-stages).
<a id="the-realm-cas-public-file"></a>The public files it reads, the realm CA's among them:
[loading.md#the-public-halves](loading.md#the-public-halves).
<a id="whole-name-patterns"></a>Every pattern check matches the whole value:
[loading.md#whole-name-patterns](loading.md#whole-name-patterns).

## Notes on entries

A host, a segment, a service, a source group, a flow and a person take an optional `note`: a
sentence or two of Markdown for the reader of the site's handbook, administrator or user, on
what the model does not show (what the entry is for, why it is there, whom to ask). Longer
text is a page under the site's own `doc/`, which the note links, written from the site
directory: `note: Racked as [the plan](doc/racks.md#row-b) shows.` A URL stays as written. The
load refuses a relative link that leaves `doc/` or names no Markdown page there, with the
entry named (`notes.check_notes`). `fundament doc` shows the note on the entry's page (host,
segment) or in its row (service, source group, flow, person), its links pointed at the copies
under `site/doc/`. Nothing else reads a note: no role input, rule or check depends on it. A
flow's `description` is another thing, the comment its rules carry on the firewall. Classes
and profiles state their `description` in the catalogue and take no note.

## Beyond the model

| What | Page |
|---|---|
| the tasks of a site's administrator and of an agent working in a site: the task map, and which existing thing to use | [../operate/index.md](../operate/index.md), [build-site.md](../operate/build-site.md) |
| the converge: [a run from start to end](../converge/index.md#a-run-from-start-to-end), runner and child, the phases, the commands, a run's steps, the boundary, the snapshot, exit codes | [../converge/index.md](../converge/index.md) |
| the secret store: refs, kinds, slots and gates, providers, the command | [../secret-store/index.md](../secret-store/index.md), [cli.md](../secret-store/cli.md), [ansible.md](../secret-store/ansible.md), [providers.md](../secret-store/providers.md) |
| the collections, one page each | [core](../core.md), [linux](../linux.md), [network](../network.md), [identity](../identity.md), [edge](../edge.md), [storage](../storage.md), [virt](../virt.md), [cloud](../cloud.md), [observability](../observability.md), [workstation](../workstation.md), [enroll](../enroll.md) |
| enrolment: intake, name pools, adopt, boot | [../enroll.md#intake](../enroll.md#intake) |
| releases and the pin: `release` in `site.yml`, installing the CLI, what a release carries | [the release pin](../converge/index.md#the-release-pin), [installing the CLI](../converge/index.md#installing-the-cli), [what the release carries](../converge/index.md#what-the-release-carries) |

## Reference

- The schema: [model/README.md](../../model/README.md), every site file and field with
  its default.
- Generated, untracked, built by `make docs` (which needs the docratchet plugin's
  checkout, `DOCRATCHET=<path>`, by default found beside `BEADS_DIR`, and the environment
  of `make sync`): one page per product role with its inputs
  ([../generated/reference/roles/index.md](../generated/reference/roles/index.md)), the
  playbooks ([../generated/reference/playbooks.md](../generated/reference/playbooks.md)),
  the concepts index and the ADR index
  ([../generated/adr-index.md](../generated/adr-index.md)).
- The catalogue reference, generated by the same target and by `fundament doc`: every
  class, service type, profile, predicate and binding with what it is for
  ([../generated/reference/catalogue/index.md](../generated/reference/catalogue/index.md)).
- The decisions: one ADR per file under `doc/adr/`, named by its slug; the ADR index above
  lists them with date, title and status.

## What a site provides

A site repository is one directory per site
([model/README.md#a-site-directory-sitessite](../../model/README.md#a-site-directory-sitessite)).
Only `site.yml` and `segments.yml` are required; every other file is read
when present.

| File | Holds | Mechanism |
|---|---|---|
| `site.yml` | name, base domain, realm, `release`, `release_sha256`, `release_source`, time zone, locale, contact, mirrors, `default_os`, providers, secrets binding, `shared_slots`, `controller`, `search`, `site_roles`, `policy` | [edge.md#providers](edge.md#providers), [../converge/index.md#the-release-pin](../converge/index.md#the-release-pin), [secrets.md](secrets.md), [../secret-store/index.md](../secret-store/index.md), [policy.md#the-controller](policy.md#the-controller), [policy.md#policy-modes](policy.md#policy-modes), [hosts.md#the-operating-system](hosts.md#the-operating-system), [../linux.md#base](../linux.md#base), [site-roles.md#shared-between-the-sites-of-one-repository](site-roles.md#shared-between-the-sites-of-one-repository) |
| `parts/<part>.yml` | a part of the site that travels: its node, twins, travelling classes, ranges and own rows; read by the part's load alone | [part.md#the-file-partsnameyml](part.md#the-file-partsnameyml) |
| `public/` | the store's public halves; the loader reads the ones [loading.md#the-public-halves](loading.md#the-public-halves) lists, among them the automation key's and the site CA's (`site/ca/x509.pub`, `site/ca/ssh.pub`, [secrets.md#the-site-ca](secrets.md#the-site-ca)); the realm CA's file | [loading.md#the-automation-keys-public-half](loading.md#the-automation-keys-public-half), [loading.md#the-realm-cas-public-file](loading.md#the-realm-cas-public-file) |
| `catalogue/` | the site's own types and classes, every hardware profile it uses | [catalogue.md](catalogue.md) |
| `catalogue/profiles.yml`, `cpus.yml` | the site's profiles and class values; CPU rows | [roles.md](roles.md) |
| `catalogue/os.yml` | the site's own operating systems, optional | [catalogue.md#a-sites-own-operating-systems](catalogue.md#a-sites-own-operating-systems) |
| `collections/` | the site's own roles; or `site.yml site_roles` naming the directory the sites of one repository share, never both | [site-roles.md](site-roles.md) |
| `segments.yml`, `attachments/` | the address plan, egress and NAT per segment, VPN members | [segments.md](segments.md), [policy.md](policy.md), [people.md#vpn-identities](people.md#vpn-identities) |
| `hosts/` | one file per host: `os` (with `managed` and no `site.yml` `default_os` to take), interfaces, routes, placement, BIOS policy, role values, login and reach, parked | [hosts.md](hosts.md), [virt.md](virt.md), [inventory.md](inventory.md), [cloud.md](cloud.md) |
| `services.yml` | bindings with params, forwards, publications, TLS | [services.md](services.md), [edge.md](edge.md), [idp.md](idp.md) |
| `policy.yml` | source groups (with `admin-sources`), declared flows, command callers | [policy.md](policy.md) |
| `policy.lock`, `policy.proposed.yml` | the applied rule set and the rows that would admit what a check or manual kind leaves out, both written by `fundament flows`, never read by the loader | [policy.md#policylock](policy.md#policylock), [policy.md#proposed-rows](policy.md#proposed-rows) |
| `identity.yml`, `persons.yml` | realm with `hbac`, groups, access, grants, accounts, relying parties; persons | [people.md](people.md), [groups.md](groups.md), [idp.md#relying-parties](idp.md#relying-parties) |
| `people.yml` | person profiles, retention, recovery window, retired ids | [people.md#person-profiles](people.md#person-profiles) |
| `storage.yml`, `backups.yml` | pools, datasets, snapshots, volumes, shares; backups | [storage.md](storage.md) |
| `virt.yml` | Proxmox storages, guest images (with their `os`), clusters | [virt.md](virt.md) |
| `cloud.yml` | the template registry, booking estates | [cloud.md](cloud.md) |
| `jobs.yml`, `maintenance.yml`, `observability.yml` | jobs, update policy, alert routing and pack parameters | [operations.md](operations.md) |
| `dns-records.yml` | declared and withdrawn public records | [edge.md#public-records](edge.md#public-records) |
| `names.yml` | the name pools, the default pool, retired names with where each went | [../enroll.md#names](../enroll.md#names) |
| `vulnerabilities.yml` | the acknowledged findings of the vulnerability scan, each with its reason and `until` | [operations.md](operations.md), [../operate/accept-vulnerability.md](../operate/accept-vulnerability.md) |
| `acknowledged.yml` | the findings of `fundament check` the site accepts, each with its reason; never read by the load | [../operate/read-findings.md](../operate/read-findings.md#acknowledge-a-finding) |
| `doc/` | the site's hand-written pages, which `fundament doc` copies; never read by the load | [../operate/site-pages.md](../operate/site-pages.md) |
