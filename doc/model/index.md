# The site model

*Explanation.*

One model per site and the query layer over it, the package
`fundament-model` (`python/model`, import name `fundament_model`). A module
never stores a site fact; it asks a query. The rule is
`.claude/rules/model-first.md`; the schema, every file and field with its
default, is [model/README.md](../../model/README.md). These pages are the
mechanism: what the loader checks in which order, what each query derives
from which entities, which assumption is load-bearing.

| Theme | Page |
|---|---|
| product and site catalogue, the OS table, typed parameters, the active rule | [catalogue.md](catalogue.md) |
| role parameters, the profile table, role lists, parameter values, tiers | [roles.md](roles.md) |
| a site's own roles: layout, load rules, the tree check, what a site role is | [site-roles.md](site-roles.md) |
| interfaces, host network attributes, hardware profiles, a host's OS | [hosts.md](hosts.md) |
| play targets, parked hosts, host keys, hubs, the inventory projection | [inventory.md](inventory.md) |
| service types and bindings, names, DHCP | [services.md](services.md) |
| flows, egress, masquerade, derived flows, Aerleon | [policy.md](policy.md) |
| guests, `virt.yml`, mount rows, clusters, connection | [virt.md](virt.md) |
| cloud providers, cloud VMs, the template registry, booking estates, the node tunnel | [cloud.md](cloud.md) |
| pools, datasets, snapshots, volumes, shares, `backups.yml` | [storage.md](storage.md) |
| persons, person profiles, deliveries, the derived backend, grants, accounts, local users | [people.md](people.md) |
| group tiers, memberships per backend, how a group reaches a host, what it carries there | [groups.md](groups.md) |
| the `idp` type, `sso` blocks, relying parties, derived clients | [idp.md](idp.md) |
| the approval broker, services for agents, the approvals CA, the broker's two files | [approvals.md](approvals.md) |
| presence, install layout, maintenance, observability, jobs | [operations.md](operations.md) |
| publications, TLS delivery, edge providers, public records | [edge.md](edge.md) |
| the secret store's site view: slots, refs, pointers | [secrets.md](secrets.md) |

## Loading

`load_site(site_dir)` is the one entry; it runs nine named stages, from the link check
to the findings, and a site that loads is a site every query can answer:
[loading.md#the-stages](loading.md#the-stages).
<a id="the-realm-cas-public-file"></a>The public files it reads, the realm CA's among them:
[loading.md#the-public-halves](loading.md#the-public-halves).
<a id="whole-name-patterns"></a>Every pattern check matches the whole value:
[loading.md#whole-name-patterns](loading.md#whole-name-patterns).

## What a site provides

A site repository is one directory per site
([model/README.md#a-site-directory-sitessite](../../model/README.md#a-site-directory-sitessite)).
Only `site.yml` and `segments.yml` are required; every other file is read
when present.

| File | Holds | Mechanism |
|---|---|---|
| `site.yml` | name, base domain, realm, time zone, locale, contact, mirrors, providers, secrets binding, `shared_slots`, `controller`, `search`, `site_roles` | [edge.md#providers](edge.md#providers), [secrets.md](secrets.md), [../secret-store/index.md](../secret-store/index.md), [policy.md#the-controller](policy.md#the-controller), [../linux.md#base](../linux.md#base), [site-roles.md#shared-between-the-sites-of-one-repository](site-roles.md#shared-between-the-sites-of-one-repository) |
| `public/` | the store's public halves, the loader reads the automation key's and the site CA's (`site/ca/x509.pub`, `site/ca/ssh.pub`, [secrets.md#the-site-ca](secrets.md#the-site-ca)); the realm CA's file | [loading.md#the-automation-keys-public-half](loading.md#the-automation-keys-public-half), [loading.md#the-realm-cas-public-file](loading.md#the-realm-cas-public-file) |
| `catalogue/` | the site's own types and classes, every hardware profile it uses | [catalogue.md](catalogue.md) |
| `catalogue/profiles.yml`, `cpus.yml` | the site's profiles and class values; CPU rows | [roles.md](roles.md) |
| `catalogue/os.yml` | the site's own operating systems, optional | [catalogue.md#what-a-site-adds](catalogue.md#what-a-site-adds) |
| `collections/` | the site's own roles; or `site.yml site_roles` naming the directory the sites of one repository share, never both | [site-roles.md](site-roles.md) |
| `segments.yml`, `attachments/` | the address plan, egress and NAT per segment, VPN members | [hosts.md](hosts.md), [policy.md](policy.md), [people.md#vpn-identities](people.md#vpn-identities) |
| `hosts/` | one file per host: `os` (required with `managed`), interfaces, routes, placement, BIOS policy, role values, login and reach, parked | [hosts.md](hosts.md), [virt.md](virt.md), [inventory.md](inventory.md), [cloud.md](cloud.md) |
| `services.yml` | bindings with params, forwards, publications, TLS | [services.md](services.md), [edge.md](edge.md), [idp.md](idp.md) |
| `policy.yml` | source groups (with `admin-sources`), declared flows, command callers | [policy.md](policy.md) |
| `identity.yml`, `persons.yml` | realm with `hbac`, groups, access, grants, accounts, relying parties; persons | [people.md](people.md), [idp.md#relying-parties](idp.md#relying-parties) |
| `people.yml` | person profiles, retention, recovery window, retired ids | [people.md#person-profiles](people.md#person-profiles) |
| `storage.yml`, `backups.yml` | pools, datasets, snapshots, volumes, shares; backups | [storage.md](storage.md) |
| `virt.yml` | Proxmox storages, guest images (with their `os`), clusters | [virt.md](virt.md) |
| `cloud.yml` | the template registry, booking estates | [cloud.md](cloud.md) |
| `jobs.yml`, `maintenance.yml`, `observability.yml` | jobs, update policy, alert routing and pack parameters | [operations.md](operations.md) |
| `dns-records.yml` | declared and withdrawn public records | [edge.md#public-records](edge.md#public-records) |
| `names.yml` | the name pools, the default pool, retired names with where each went | [../enroll.md#names](../enroll.md#names) |

