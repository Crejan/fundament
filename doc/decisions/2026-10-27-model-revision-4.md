# Model revision 4

Branch `agent/model-rev4`. Layout and format: `../conventions/index.md`.
Revises `2026-10-27-model-revision-3.md`, cited as
`2026-10-27-model-revision-3.md#<n>`.

## Change

`fundament-model` 0.5.0: role parameters read from argument specs, the
profile table with role lists, parameter values and tiers; play targets,
parked hosts, host keys, hubs and the inventory projection; cloud
providers, cloud VM placement, the template registry, booking estates and
the node tunnel; accounts with uid, home and `known_by`, local service and
shared users; persons with names, key rows, login method, profile and
departure, person profiles, deliveries and person slots, `realm.hbac`; the
IdP type, `sso` blocks, relying parties and derived clients; one `zfspool`
storage across nodes; per-class guest images. Mechanism:
[../model/index.md](../model/index.md); schema: `model/README.md`.

## Decisions

### Parameters and the profile table

1. **A parameter is declared once, at its role**, in
   `meta/argument_specs.yml`, per-host options in `meta/fundament.yml`;
   `make catalogue/roles` generates the untracked `catalogue/roles.yml`
   before tests and wheel. Reason: `load_site(site_dir)` stays the one
   entry with one argument (role specs as a loader argument rejected), and
   a role's specs are the one declaration Ansible already checks. The file
   ships or the build fails: `make wheels` builds the model wheel after it,
   a hatch build hook refuses a wheel or sdist without it (editable installs
   exempt, so a fresh checkout bootstraps), a source checkout generates it
   in memory from `collections/`, an installed package without it is
   refused naming both ways out. Reason: an untracked file left out of a
   clean, sdist or git-URL build made every load and secret command fail
   outside a checkout that ran make. Home:
   [../model/roles.md#a-parameter-is-declared-once-at-its-role](../model/roles.md#a-parameter-is-declared-once-at-its-role).
2. **Class parameter declarations are withdrawn**; a class gives values in
   the profile table only. Revises `2026-10-27-model-revision-3.md#3`:
   types, rule packs, deliveries and roles declare, classes do not. Reason:
   a declaration on the class is a second home of the role's parameter.
   Home: [../model/catalogue.md#typed-parameters](../model/catalogue.md#typed-parameters).
3. **One declaration form and validator for every parameter (K2)**, with
   `record` beside `map`; `str` admits the empty string. Reason: the IdP's
   settings are structures; Ansible admits `""` and the host kit declares
   it as a default. Home: [../model/catalogue.md#typed-parameters](../model/catalogue.md#typed-parameters).
4. **A site catalogue may carry its own `roles.yml`**, built by the same
   program; a site role named like a product role is refused. Reason:
   without it a site profile could name none of the site's roles. Home:
   [../model/roles.md#a-parameter-is-declared-once-at-its-role](../model/roles.md#a-parameter-is-declared-once-at-its-role).
5. **Every role option starts with `<role>_` (the role's short name) and
   is never an `ansible_*`, `fundament_*` or magic variable name**,
   checked by the build and at load for every `roles.yml`. Reason: the
   resolved value is a host variable under the option's name, written after
   the connection and product variables, which an unprefixed option could
   silently replace; the prefix also keeps two roles from sharing a name.
   Home: same.
6. **The profile table is product structure with site rows** (decision 36
   C3): fixed phases, then table order, then `after` with a reason, checked
   table-wide (every row of the earlier role ahead of every row of the
   later). Class `profiles` is optional; a product class names only
   profiles that ship rows. Reason: a per-host check would pass a table a
   future host's profile combination breaks. The predicate vocabulary is
   the functions in `profile_table.PREDICATES`, whose names the load check
   reads; a second name list could admit a row `role_list` cannot
   evaluate. Home:
   [../model/roles.md#the-profile-table](../model/roles.md#the-profile-table).
7. **`params_for` resolves host, hardware, CPU, site class, product class,
   default**, host values only for per-host options (decision 36 C4);
   disagreeing classes with nothing above and an unset required option are
   refused at load. Reason: a board's need outranks a class's; a host is a
   deviation, never a second place to configure a role. Home:
   [../model/roles.md#parameter-values](../model/roles.md#parameter-values).
8. **Tiers derive from the services a host provides** (K3); `reboot_tiers`
   is that order reversed, the hypervisor never, `maintenance.yml tiers`
   the override. Revises `2026-10-27-model-revision-3.md#26`: the
   consumption derivation (`operations.dependents`) is deleted. The
   product marks a host's own agents (ssh, node exporter, log source)
   `client` and the hubs `hub`. Reason: what a host provides says what it
   is to the others; without the agent marking every managed host would be
   `shared` (the note's "earliest tier provided" contradicted itself there).
   Tier per profile rejected. Home:
   [../model/roles.md#tiers](../model/roles.md#tiers),
   [../model/operations.md#maintenance](../model/operations.md#maintenance).

### Hosts and inventory

9. **The inventory is a model query**, `inventory(site)`, pure and
   byte-stable; the plugin only wraps it and adds the site directory, the
   run's identity and the jump's ProxyCommand. Reason: those three are no
   model data; everything else is, and a query is testable without
   Ansible. Home: [../model/inventory.md#the-projection](../model/inventory.md#the-projection).
10. **Play targets outside the converge are model hosts without `managed`,
    with `login` and `reach`** (decision 36 C5); `sudo-password` derives a
    `stop` slot. Reason: the model is the one owner of names. Home:
    [../model/inventory.md#play-targets-outside-the-converge](../model/inventory.md#play-targets-outside-the-converge).
11. **A parked host leaves every derived host set** (`hosts_with_class`),
    not each consumer separately. Reason: one switch instead of a check
    every consumer must remember. Home:
    [../model/inventory.md#parked-hosts](../model/inventory.md#parked-hosts).
12. **Every managed host has an `ssh-host-key` slot** (decision 36 C2),
    found by its generator. Home:
    [../model/inventory.md#host-keys](../model/inventory.md#host-keys).
13. **A managed host no connection derives for, and a play target whose
    carrier has none, is listed as unreachable, not refused at load.**
    Reason: refusing would add a requirement every site must meet before
    its model loads, and one such host must not make the whole projection
    raise; whether to require it is open below. Home:
    [../model/inventory.md#unreachable-hosts](../model/inventory.md#unreachable-hosts).
14. **`fundament_tier` is a host variable.** Reason: the converge plays
    per tier read it. Home: same page.
15. **Scrape targets' `classes` are the implied-included classes, sorted,
    the inventory's set.** Revises `2026-10-27-model-revision-3.md#27`
    (declared classes) and closes revision 3's open point. Home:
    [../model/operations.md#observability](../model/operations.md#observability).
16. **`realm_member` is a class flag on a directory site**, the product's
    `directory-client` (implied by workstation, bastion, file-server), and
    lands with the profile table, whose predicate needs it. Home:
    [../model/inventory.md#realm-members](../model/inventory.md#realm-members).
17. **`hubs_of` names hubs with reasons** for the one-host converge
    (decision 37). Home: [../model/inventory.md#hubs](../model/inventory.md#hubs).
18. **`connection` gains play targets and cloud VMs ahead of the
    rule-based ssh**, with a user and a bootstrap marker. Extends
    `2026-10-27-model-revision-3.md#18`; the rule-based step is the
    controller check of `2026-10-27-model-revision-3-fixes.md`, judged
    without caller flows (`2026-10-27-model-revision-3-fixes-2.md#2`). Their
    reach is declared, so they connect on a site without a controller too.
    Home:
    [../model/virt.md#connection](../model/virt.md#connection).

### Cloud

19. **The cloud provider entry has accounts by purpose, each with its own
    credential slot**, replacing the provider token; `ipv4_only` and
    `ingress` are off in the product (decision 32 C2). Replaces the interim
    "driver and region" of `2026-10-27-model-revision-3.md#30`. No check ties
    a placement or estate to an account purpose: no rule says which. Home:
    [../model/cloud.md#the-provider-entry](../model/cloud.md#the-provider-entry).
20. **A `cloud_vm` requires a placement; no public address is stored; a
    data volume is a `storage.yml` volume with the provider's `type`** (K5).
    Home: [../model/cloud.md#cloud-vm-placement](../model/cloud.md#cloud-vm-placement).
21. **`cloud.yml` owns the template registry; `virt.yml` `templates` is
    deleted** (K4). Reason: one registry for service VMs and nodes, one
    reader. Home:
    [../model/cloud.md#the-template-registry](../model/cloud.md#the-template-registry).
22. **The bake ledger is not model data.** Reason: only the bake program
    and the operator read it; no query or converge does. It stays with the
    image builder. Home: same.
23. **A booking estate is model data, its nodes are not hosts**; the
    standby is cold with no tunnel row (decision 33); the timing fields take
    the booking specification's defaults, the wait ceiling in days. Home:
    [../model/cloud.md#booking-estates](../model/cloud.md#booking-estates).
24. **The anchor endpoint is a derived public record marked `dynamic`,
    filled by the provider driver.** Reason: the anchor's address changes
    on a rebuild; nodes dial a stable name. Home:
    [../model/edge.md#public-records](../model/edge.md#public-records).
25. **A `node-tunnel` segment holds two rows, anchor and the one management
    peer** (decision 33); destinations come from allow flows sourced at the
    tunnel segment or a group holding it, never from `any` or a host's own
    /32. Reason: consumption is a flow, and a site-wide rule must not route
    every node everywhere. Home:
    [../model/cloud.md#the-node-tunnel](../model/cloud.md#the-node-tunnel).
26. **A command account may name a grant of its own block** (K6), the
    anchor reconciler's privilege. The reconciler is `from: {type:
    cloud-booking}`, callers the model fixes, so it needs no
    `command_callers` entry and stays active with the anchor; it fits
    `2026-10-27-model-revision-3-fixes-2.md#1` unchanged. Home:
    [../model/people.md#command-accounts](../model/people.md#command-accounts).

### Accounts and people

27. **Accounts gain `uid`, `home` as a path and `known_by`; a type or class
    may contribute `accounts`** (K6; decision 38 C1). A local site's
    service and shared accounts are local users. An account's keys are its
    `pubkey`, else its `pubkeys_from_group` persons' keys; a person's
    local home is the renderer's default, the model holds none. Home:
    [../model/people.md#accounts](../model/people.md#accounts),
    [../model/people.md#local-users](../model/people.md#local-users).
28. **`given`, `family` and `display` replace `name`** (K8); keys are rows
    with a verification date, bare strings refused; `left` set exactly
    when disabled. Reason: a single name beside the two would be a second
    home; a recorded comparison date belongs beside the key. Home:
    [../model/people.md#persons](../model/people.md#persons).
29. **Person profiles live in `people.yml`, apart from the role table's
    profiles** (K1), with the retention and recovery numbers and retired
    ids. The recovery group's one home is the IdP binding (K10), read by
    the profile check before the IdP type existed. Home:
    [../model/people.md#person-profiles](../model/people.md#person-profiles).
30. **Deliveries are a type block, active with the type**, with unique
    names and orders; a bare YAML `on:` key is read as `on`. Home:
    [../model/people.md#deliveries](../model/people.md#deliveries).
31. **Person slots per backend** (K9): local `password` where the login
    uses one or a persons-serving type is active; directory initial
    password, bundle salt and certificate (the store's `record` kind;
    a certificate store kind rejected; its field list is a `slots.yml`
    comment, since the store's slot has no field contract to enforce). Revises
    `2026-10-27-model-revision-3.md#34`: a directory person now derives the
    people unit's slots, and a local person's password is narrowed to where
    it is used. Home:
    [../model/secrets.md#person-and-account-slots](../model/secrets.md#person-and-account-slots).
32. **Slot generations are rejected: the automation key is two slots,
    current and previous.** Reason: a rotation keeps exactly one
    predecessor, which two fixed refs express without a generation
    mechanism in the store. The slots follow the person's own estate (its
    group: the person's `groups` on a local site, the profile's seeded
    groups on a directory site), not any estate taking keys. Home: same.
33. **`realm.hbac` is declared, required on a directory site, no default;
    the identity converge asserts it with the enforcement preflight**
    (decision 41, answering the note's question 6). `allow-all` beside a
    profile whose role group no access rule names is refused. Reason: a
    default `enforced` locks out every host no access rule names on a realm
    running allow-all today; a default `allow-all` makes the unsafe state
    the unstated one; HBAC only reported is a silently wrong model. Home:
    [../model/people.md#realm-and-access](../model/people.md#realm-and-access).
34. **A person with `login: none` gets no shell.** Home:
    [../model/people.md#local-users](../model/people.md#local-users).

### IdP

35. **The IdP is a product type, refused on a site without a directory**
    (decision 35 C4), one per site, publicly published; the identity type's
    `directory` flag becomes a block with user and group containers.
    Revises `2026-10-27-model-revision-3.md#22` in form only: the backend
    is still derived from the active directory type. Home:
    [../model/idp.md#the-idp-type](../model/idp.md#the-idp-type).
36. **`backchannel_logout` and `session_revoke` are one contract** (K7):
    `session_revoke` exactly where back-channel logout is off. Home:
    [../model/idp.md#consumers-the-sso-block](../model/idp.md#consumers-the-sso-block).
37. **Clients derive; a site declares none.** One gate client per proxy;
    a portal's secret is a site slot (no service owns a portal); without
    an IdP no client derives, and an `sso` block or portal `sso` is inert,
    not refused. One `oidc-<service>` flow per consumer host, named after
    its first consumer. Reason: one secret per gate on one host; a type
    ships its block to every site; two consumers on one host would derive
    two identical flows. Home:
    [../model/idp.md#derived-clients](../model/idp.md#derived-clients).
38. **`publish_defaults` lie under the publication, which wins**; the
    `idp` row sets no root redirect, since its target depends on the
    binding's realm. Home:
    [../model/idp.md#publish-defaults](../model/idp.md#publish-defaults).

### Storage and virt

39. **A pool takes a `name` on its host; one `zfspool` storage spans every
    node carrying a pool of that name**, a backing path a declared dataset
    on each node's pool. Lifts the one-host rule of
    `2026-10-27-model-revision-3.md#39`, keeping its typo guard per node.
    Pools keyed by host rejected (every dataset key would churn). Datasets
    keep the site key; `zfs_dataset` derives the on-host name and
    mountpoint every host-facing query uses. Home:
    [../model/virt.md#virtyml](../model/virt.md#virtyml),
    [../model/storage.md#pools-and-datasets](../model/storage.md#pools-and-datasets).
40. **An image row may name the classes it is the default of**; implied
    classes count, the image's kind must fit the guest's, a named image
    wins, two candidates are refused. Closes revision 3's open point. Home:
    [../model/virt.md#virtyml](../model/virt.md#virtyml).
41. **Estates, relying parties and person profiles have stable keys.**
    Home: [model/README.md#identifiers-and-export](../../model/README.md#identifiers-and-export).
42. **Revision 4's files join the closed layout**: `cloud.yml` and
    `people.yml` in `loader.SITE_FILES`, `roles.yml`, `profiles.yml` and
    `cpus.yml` in `catalogue.CATALOGUE_FILES`. Extends
    `2026-10-27-model-revision-3-fixes-2.md#7`. A board's `memory` and
    `memory_reserve` (`2026-10-27-model-revision-3-fixes-2.md#10`) stay the
    memory budget's; the profile table reads neither. Home:
    [../model/index.md#loading](../model/index.md#loading),
    [../model/roles.md#predicates](../model/roles.md#predicates).

## Consequences

- A site sets class role values in `catalogue/profiles.yml`, not on
  classes; CPU rows in `catalogue/cpus.yml`; host `params` only for
  per-host options. A site with its own roles builds its `roles.yml` with
  `fundament-catalogue-roles` and prefixes every option with its role's
  name; a site installs the model from the wheel `make wheels` builds or a
  release. A role author declares options in argument specs and runs
  `make catalogue/roles`
  ([../host/kit.md#for-a-consumer-role](../host/kit.md#for-a-consumer-role)).
- Reboot order follows tiers; a site declares `maintenance.yml tiers` only
  where that order must differ.
- Hand-managed play targets become model hosts with `login` and `reach`;
  the operator imports their become passwords; the gate generates host
  keys; a kept but unconverged host is `parked`.
- A cloud provider states accounts and image prefix, and the operator
  imports one credential per account and each estate's notifier; every
  `cloud_vm` states a placement; `virt.yml` `templates` move to `cloud.yml`.
- `home` on an account is a path; a local site gives service and shared
  accounts a uid; shared password logins may name `known_by`.
- Persons are rewritten: `given` and `family` for `name`, keys as rows,
  `left` on every disabled person; `people.yml` with profiles and the two
  numbers once a person exists; `realm.hbac` on a directory site.
- A directory site with single sign-on binds `idp` with its required
  parameters; relying parties move into `identity.yml`; external OIDC
  parties' secrets are imported.
- One `zfspool` storage may span nodes; repeated placement images may move
  to the image row's `classes`.

## Open

- Not verified: no converge, renderer, driver or plugin consumes any
  revision 4 query; the inventory plugin does not exist; the `pct`
  connection names are unrun; the gate callback path is the edge unit's to
  confirm; an install of the model from a git URL end to end.
- Left open by the revision: `bind_*` functions and the product's
  delivery, profile and observability rows come with their units; the
  writer of the dynamic anchor record; whether a managed host without a
  derivable connection should be refused at load (decision 13 above, the
  orchestrator's question); entitlements nothing reads and mutually
  exclusive entitlements (need metadata the model does not carry).
