# Model revision 3

Branch `agent/model-rev3`. Layout and format: `../conventions/index.md`.

## Change

`fundament-model` 0.4.0: the catalogue in the package with a site layer,
typed parameters and the active rule; interface, host and hardware-profile
attributes; service types for every area, search lists, name flags, DHCP
options; egress, masquerade, internet and interface targets, derived
flows; guests, `virt.yml`, mount rows, clusters, connection; pools,
snapshots, volumes, shares per protocol, `backups.yml`; persons for both
account backends, grants, accounts, command accounts; presence,
maintenance, observability, jobs; publications, certificate delivery, edge
providers, public records; the secret store's site view with slots, refs,
entity names and pointers. Mechanism: [../model/index.md](../model/index.md);
schema: `model/README.md`.

## Decisions

1. **The product catalogue ships in the package; a site's rows live in
   `<site>/catalogue/` and never redefine a product row.** A site class may
   imply a product class. Reason: the store's entry point
   `fundament.secrets.site` receives only a site directory and needs the
   catalogue, so the catalogue cannot be a path argument (rejected). A
   refused redefinition keeps a product upgrade from being shadowed. Home:
   [../model/catalogue.md#two-layers](../model/catalogue.md#two-layers).
2. **Hardware profiles leave the product** (decision 21); the product ships
   their structure, the fixture sites their own rows. Reason: customers run
   different hardware; a shared board is copied between site repositories.
   Home: [../model/catalogue.md#hardware-profiles-are-site-rows](../model/catalogue.md#hardware-profiles-are-site-rows).
3. **One typed-parameter mechanism** for types, classes and rule packs,
   with `map` beside the scalar types. Reason: one binding and refusal
   rule everywhere; a proxy's redirects and a static site's sites are
   tables no scalar holds. Home:
   [../model/catalogue.md#typed-parameters](../model/catalogue.md#typed-parameters).
4. **A catalogue block is active while its type has a provider or its
   class a host**; every consumer reads active blocks only. Reason: a site
   switches a mechanism on by binding or assigning, never by a flag. Home:
   [../model/catalogue.md#blocks-and-the-active-rule](../model/catalogue.md#blocks-and-the-active-rule).
5. **A top-level `*.yml` that is no model file is refused.** Reason: a
   misspelt file would otherwise be ignored. Home:
   [../model/index.md#loading](../model/index.md#loading).
6. **`site.prefix` is dropped** (decision 31); `site.name` is the
   discriminator where sites must be told apart, and a site's own tag
   prefix lives in its export namespace. Reason: decision 1 fixed every
   derived name to the product's, so nothing read it. Revises
   `2026-10-26-host-core.md#1`, which kept `site.prefix` for export tags.
   Home: [../host/index.md#product-names](../host/index.md#product-names).
7. **`egress` is required on every segment an appliance gateways, refused
   elsewhere, with no product default** (decision 31); the query adds no
   rule. Reason: an egress policy is a site value and no single default
   fits every segment; a safety-relevant attribute is declared, never
   defaulted. Home: [../model/policy.md#egress](../model/policy.md#egress).
8. **`masquerade` on a backend segment is the one NAT mechanism**
   (decision 19), the gateway host NATing out of its default route.
   Reason: the other uplink mechanisms are one site's code (decision 19).
   Home: [../model/policy.md#nat](../model/policy.md#nat).
9. **One shape for a port rule and a guest's firewall** (collision network
   12 / virt 4): an interface target sets `Rule.interface`, and `flows_to`
   feeds a guest like any host. A flow to an addressed interface also
   crosses the appliance like one to the host's address there; an
   unaddressed interface is matched alone, on its host only. Home:
   [../model/policy.md#targets](../model/policy.md#targets).
10. **One mount row for dataset mounts and share binds** (collision storage
    5 / virt 4); the certificate share's mount derives into the same shape.
    Home: [../model/virt.md#mount-rows](../model/virt.md#mount-rows).
11. **Derived flows** (DHCP and PXE clients, each segment to its own `dns`
    and `ntp` providers, scraper, proxy, command-account callers) sort
    after the declared flows in `normal`; a declared duplicate
    is refused. The scraper is the provider of the product type
    `prometheus`. Reason: one fact, one home; a site cannot forget or
    contradict them. Home:
    [../model/policy.md#derived-flows](../model/policy.md#derived-flows).
12. **A segment-less static address is a one-row `backend` segment**; no new
    address kind (rejected). Home:
    [../model/hosts.md#interfaces](../model/hosts.md#interfaces).
13. **Host network rules where the note was silent:** default route
    precedence declared, then the uplink's lease, then the one static
    behind a gateway; `accept_ra` a host switch, the management interface
    the one that accepts; the BIOS key vocabulary in `entities.py`; a host
    with a BIOS policy needs a hardware profile. Home:
    [../model/hosts.md](../model/hosts.md).
14. **The search list is one list for `resolv.conf` and DHCP option 119**;
    no `domain_search` (rejected). `time_servers` joins `resolvers` under
    one rule. Reason: two lists drift. Home:
    [../model/services.md#search-list](../model/services.md#search-list).
15. **`syslog` `transport` has no default** (decision 23). Home:
    [../model/services.md#types-and-bindings](../model/services.md#types-and-bindings).
16. **A forward is not exposure and needs a host provider.** Reason: DNAT
    reaches one address. Home:
    [../model/services.md#forwards](../model/services.md#forwards).
17. **Guest keys sit on the placement with product defaults; the parent
    holds an attachment on every guest segment; an image declares Secure
    Boot (default false).** Reason: `chassis` stays the size; a guest
    without a parent attachment has no bridge. Home:
    [../model/virt.md#placement](../model/virt.md#placement).
18. **`connection` follows the effective rules:** ssh to the host's ssh
    endpoint where the first matching rule of its firewall and, if
    crossed, the appliance admits an `admin-sources` member (per member
    segment, IPv4), else `pct` for a container, else refused rather than
    guessed. Reason: an earlier deny must win, and a host without sshd has
    no ssh connection. Home:
    [../model/virt.md#connection](../model/virt.md#connection).
19. **A pool states its key (`file`, `prompt`, `none`) with no default; a
    prompt pool's guests derive `onboot: false`.** Drives are by-id paths;
    the cipher and creation-only properties are the product's; the quota
    kind follows the `parent` marker. Home:
    [../model/storage.md#pools-and-datasets](../model/storage.md#pools-and-datasets).
20. **A share's protocol is derived from its type's `exports`**, never
    stored; the export directory's owner, group and mode have no model
    default; a dataset mount's source is its `mountpoint` property. A share
    keeps only its declared export options; `export_options` derives the
    NFS defaults, an SMB share has none and states none. Home:
    [../model/storage.md#shares](../model/storage.md#shares).
21. **A service backup source needs its type's `restore` block; every
    `backup: true` dataset sits under an entry.** Reason: nothing is backed
    up that cannot be restored, nothing marked is silently missed. Home:
    [../model/storage.md#backups](../model/storage.md#backups).
22. **The account backend is derived from an active `directory` type**;
    `backend` in `site.yml` is rejected. Reason: binding the directory
    service is the switch; a second declaration could disagree. Home:
    [../model/people.md#the-backend-is-derived](../model/people.md#the-backend-is-derived).
23. **Memberships live on persons only on a local site**; on a directory
    site they are the directory's and refused; `group.members` is rejected
    (decision 20). Two groups with one gid are refused on both backends.
    Reason: one home per site for a membership; a pinned gid is as unique
    as a local one. Home:
    [../model/people.md#persons](../model/people.md#persons).
24. **Forced-command accounts are a catalogue block** (decision 29), not an
    `accounts` kind (rejected), on both backends. The product type `ssh`
    gives them an endpoint; the first `ssh` service of the account's host
    is the target; the callers' flow derives. Home:
    [../model/people.md#command-accounts](../model/people.md#command-accounts).
25. **Presence is a class default with a host override**; the product's
    workstation class is `on-demand`. Home:
    [../model/operations.md#presence](../model/operations.md#presence).
26. **Reboot tiers derive from dependency among converged hosts, never a
    hypervisor; declared tiers override but may not name a hypervisor**; no
    reboot field (decision 22). Tier n holds the hosts whose dependents all
    reboot earlier; a dependency cycle shares the last tier. Reason: the
    hypervisor tier is never automatic; "declare only where the model cannot
    derive" has no check a loader can run. Home:
    [../model/operations.md#maintenance](../model/operations.md#maintenance).
27. **Scrape targets carry `instance`, `placement` and `classes`**, not the
    note's single `class`. Reason: a host has several classes. Rule packs
    bind against typed parameters; a pack with a required parameter must be
    listed. Home:
    [../model/operations.md#observability](../model/operations.md#observability).
28. **A publication's `auth` is required; `none` only on an `own_auth` type
    or with `listen`; a plain upstream only on a backend segment or the
    proxy's host** (decision 24). Home:
    [../model/edge.md#publications](../model/edge.md#publications).
29. **Certificate delivery `share` or `push` derives; `self` is declared.**
    The issuer's store is a typed parameter feeding the derived mount.
    Home: [../model/edge.md#tls-and-certificate-delivery](../model/edge.md#tls-and-certificate-delivery).
30. **Public records hold published names, redirect names and public extra
    names; deletes happen only from `remove`, only where the provider
    allows.** A redirect name also answers at the proxy's address
    internally; `redirects` keys and targets are names, and a target is a
    name or alias published through the same proxy.
    Reason: a name the certificate covers must resolve. The `cloud` provider
    takes driver and region until the cloud area designs it. Home:
    [../model/edge.md#public-records](../model/edge.md#public-records).
31. **Secret slots are catalogue data** (type and class blocks, the
    product's `slots.yml` per entity), `{name}` in a key and `when` the one
    condition mechanism; slot keys in Python are rejected. A ref two
    entries derive differently is refused. Home:
    [../model/secrets.md#slots-are-catalogue-data](../model/secrets.md#slots-are-catalogue-data).
32. **An `encrypted` class declares the host slot `disk-passphrase`**
    (decision 26). Reason: one leaked value must not open every disk; the
    fleet-wide scope stays one `shared_slots` line. Home:
    [../model/secrets.md#the-disk-passphrase](../model/secrets.md#the-disk-passphrase).
33. **Pointers: `shared_slots` per key, an entity's `secrets:` per entity,
    the entity winning; the pointing ref leaves the slot list.** A shared
    key is refused only when no catalogue entry declares it, so a site may
    set it before its first encrypted host. Home:
    [../model/secrets.md#pointers](../model/secrets.md#pointers).
34. **A local person has one stored secret, `password`, generated; the crypt
    and SMB NT hashes derive from it at converge. A directory site's persons
    derive no slot from the model.** Replaces the note's `password-hash` and
    `smb-password`. Reason: no stored value can disagree with another; a
    generated value fits one the person is told; the directory's per-person
    secrets belong to the people unit. Narrows the NT-hash question of
    `2026-10-27-secret-store.md` (Open): nothing stores an NT hash; the
    scheme of the derivation stays open. Home:
    [../model/secrets.md#person-and-account-slots](../model/secrets.md#person-and-account-slots).

35. **A derived DNS or NTP server is one the flows admit**: a provider on
    the client's segment by the derived `dns-<segment>` or `ntp-<segment>`
    flow; off it, per provider the nearest address (routed segments first,
    then site order) that the first matching rule of the provider's
    firewall and, if crossed, the appliance allows on any of the binding's
    port endpoints; no matching rule drops. The ports come from the
    catalogue and the binding only.
    A pool whose clients reach no server of a type the site runs is
    refused. The server queries move to `fundament_model.servers`, names
    unchanged. Reason: the model must not hand out an address its own flows
    deny. Home:
    [../model/services.md#resolvers-and-time-servers](../model/services.md#resolvers-and-time-servers).
36. **One login, one account; reserved logins refused.** A person,
    identity account or command account named `root` or `nobody`
    (`entities.RESERVED_LOGINS`, the accounts the product renders or relies
    on), an account or person named like a command account, and two
    catalogue entries declaring one command account or contributing one
    grant are refused, and so is a group named `root`, `nobody` or
    `nogroup` (`entities.RESERVED_GROUPS`). On a site without a directory a
    gid starts at `entities.FIRST_ID`, the uid floor; a directory site's gid
    is not floored, it only pins a number in the directory's range. Reason:
    two entries silently merged or one silently won; a reserved name or a
    low gid collides with a system account the product relies on. Home:
    [../model/people.md#logins](../model/people.md#logins),
    [../model/people.md#persons](../model/people.md#persons).
37. **Grants and local users land on converged hosts only** (the product
    class `managed`); a grant without `hosts` applies by origin: a site's
    on every converged host, a type's on its providers, a class's on its
    hosts. Reason: a switch or an appliance gets no sudo rule, and no host
    gets a rule for a binary it never installs. Home:
    [../model/people.md#converged-hosts](../model/people.md#converged-hosts).
38. **Mount rows land in containers only; a VM relates to a pool through
    its storage.** Reason: mount slots are a container's. Home:
    [../model/virt.md#mount-rows](../model/virt.md#mount-rows).
39. **A Proxmox storage's backing is checked:** a `zfspool` names a pool or
    declared dataset and lives on that pool's host only; a `dir` backing is
    an absolute path; `lvmthin` stays unchecked (no LVM entity). Reason: a
    typo dropped a passphrase pool from `prompt_guests` silently. Home:
    [../model/virt.md#virtyml](../model/virt.md#virtyml).
40. **A received dataset inherits no snapshot policy**; one it states
    applies. Reason: local snapshots on a receive destination branch it on
    every sync. Home:
    [../model/storage.md#snapshots](../model/storage.md#snapshots).

41. **Mint slots keep `replace` false; a minted value rotates by delete and
    re-mint.** No row of `slots.yml` sets `replace`. Reason: the target that
    mints (a keytab) is re-run after the ref is deleted, as the source does
    it, so no play needs to overwrite a stored value. Home:
    [../model/secrets.md#person-and-account-slots](../model/secrets.md#person-and-account-slots).

## Consequences

- A site moves its hardware profiles into `<site>/catalogue/hardware/`,
  replaces `bmc.console` with `consoles`, drops `site.yml` `prefix` and
  renames provider types to the product vocabulary.
- Every segment an appliance gateways states `egress`; a backend segment
  that must reach out sets `masquerade`. DHCP, PXE, scrape, proxy and
  command-account flows are no longer written (writing one is refused).
- A host with static attachments on two gatewayed segments states
  `default_route`; a host leasing on two segments marks its uplink; a
  hypervisor holds an attachment on every segment its guests use;
  `chassis.startup` is a mapping.
- A site binds `dns` and `ntp` services to get resolvers and time servers
  derived; a `syslog` binding states its transport; a published service
  states `auth`; a site with ACME names an `acme` provider and an
  `acme-issuer` service; a `public-dns` provider states its driver.
- Every pool states `key`; an offsite provider states `kind`; a
  `backup: true` dataset needs a `backups.yml` entry.
- A directory site states its realm ticket policy; a site without a
  directory lists every person's groups and uid and every group's gid.
- `jobs.yml` rows state description, command and schedules; rule pack
  parameters live in `observability.yml`.
- A site writes no flow to a segment's own resolver or time server (one
  written is refused as a duplicate), only the flows that admit its DHCP
  clients to `dns` and `ntp` providers on other segments; a redirect targets
  a name published through its proxy; a host the controller reaches by ssh
  provides a service with an `ssh` endpoint. A site that already wrote
  per-segment flows to its own resolver or time server fails to load after
  this revision and drops those lines.
- A site renames a person or account called `root` or `nobody`, or named
  like a command account, a group called `root`, `nobody` or `nogroup`, and
  a group sharing another's gid; a local site renumbers every gid below
  `entities.FIRST_ID`; declared reboot tiers name no hypervisor; a VM
  mount moves to a container or the VM's storage; a `zfspool` storage's
  backing is declared in `storage.yml`.
- `fundament secret check` now checks every stored ref against the model.
  A site imports its `stop` slots (provider tokens and keys) before the
  gate passes; a local site's person passwords are generated by the gate,
  no hash is imported.

## Open

- Not verified: no renderer consumes any revision 3 attribute; the Aerleon
  `destination-exclude`, `source-interface` and `icmp-type` terms and the
  addressed-interface forward term were not rendered with `aclgen`; vmids
  are not checked against a live cluster; no live git-crypt or keychain
  store ran against the derived view; no converge derives the crypt or NT
  hash.
- Left open by the revision: the profile table (class parameters are
  declared, bound nowhere), the inventory plugin, per-class images, the
  NT-hash scheme, rotation archives against the orphan check.
- The derived-flow duplicate check compares source and target only. A
  site's own flow to its resolver that is broader than the derived one is
  refused as a duplicate, so dropping it can lose reach, while the same
  allow written through a group passes. The better rule, refusing only
  when the declared flow's effective rules are a subset of the derived
  one's, is a later theme.
- A site that explicitly denies its own segment access to the resolver
  still receives that resolver in `dhcp_options`: the on-segment case is
  not checked against declared denies.
- Superseded within the branch: the site-view commit's handoff has a site
  seed "password hashes" as stop slots; the branch head stores no hash.
  The record follows the head.
- The documentation commit's first files (`doc/model/index.md`,
  `catalogue.md`, `hosts.md`, `services.md`) landed in an intermediate
  state inside the builder's commit `fix(model): person slots: the local
  password only; ...`; the documentation commit completes them.
