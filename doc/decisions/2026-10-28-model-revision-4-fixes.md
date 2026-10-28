# Model revision 4 fixes

Branch `agent/model-rev4-fixes`. Layout and format:
`../conventions/index.md`. Revises `2026-10-27-model-revision-4.md`, cited
as `2026-10-27-model-revision-4.md#<n>`, and earlier model records by
their own names.

## Change

`fundament-model` 0.5.1: the projected variables reserved, the role
catalogue built from `collections/` in a checkout and checked by the build,
carriers restricted to direct ssh hops, decision 43's findings on the
loaded site, the distributions' system accounts as product data, tier
`hub` reachable, play-target host keys, and the load checks the review of
0.5.0 found missing. Mechanism: [../model/index.md](../model/index.md);
schema: `model/README.md`.

## Decisions

### Roles and the projection

1. **`inventory.PROJECTED` is the one list of every variable the
   projection and its plugin write, and a role option named like one is
   refused**, beside the `ansible_*`/`fundament_*` prefixes and the magic
   names, by `rolespecs.option_problem`, the one test the build program,
   the build hook and the load check share. Extends
   `2026-10-27-model-revision-4.md#5`. Reason: the projection writes names
   outside the two prefixes (the `pct` guest id), and an option of that
   name overwrote it, sending the converge as root into another guest. The
   list is a literal in a leaf module (deriving it from the projection code
   would make the role catalogue import the inventory, which reads the
   catalogue); a test holds every key the fixtures project inside it, so a
   new projected variable without an entry fails. Home:
   [../model/roles.md#a-parameter-is-declared-once-at-its-role](../model/roles.md#a-parameter-is-declared-once-at-its-role).
2. **A source checkout never reads `roles.yml`; the build hook refuses a
   file that is not the build of `collections/`.** In a checkout the
   product role catalogue is generated from `collections/` on every load;
   only an installed package reads the file. The hook refuses a wheel or
   sdist whose file is missing, unparsable or no mapping, and, with
   `collections/` beside the package, one that differs from a regeneration;
   the comparison imports the model package from the build environment, so
   a comparing build runs without isolation (`make wheels`), and a build
   from an sdist checks the parse only. Revises
   `2026-10-27-model-revision-4.md#1` (a checkout generated the file only
   where it was missing). Reason: an argument spec edited without
   `make catalogue/roles` loaded stale in a checkout, and a stale or
   invalid file shipped in a wheel. Home: same.
3. **A site layer without `roles.yml` that names roles the product does not
   ship is refused once, naming `fundament-catalogue-roles`.** Extends
   `2026-10-27-model-revision-4.md#4`. Reason: the site got one refusal per
   profile row and class value without the way out; a layer that only sets
   values for product roles needs no file. Home: same.
4. **A host named like a fixed inventory group (`all`, `ungrouped`,
   `managed`, `parked`; `inventory.FIXED_GROUPS`) is refused.** Reason: an
   Ansible pattern of that name matches the group and the host at once, so
   a play meant for converged hosts reaches an unconverged one. Computed
   `<axis>_<name>` groups need no such check: a host name is a slug without
   `_`. Home:
   [../model/inventory.md#the-projection](../model/inventory.md#the-projection).
5. **The core collection declares `community.proxmox`**, version range in
   `galaxy.yml` with its reason. Reason: the projection names that
   collection's `pct` connection and guest id variable, and nothing
   declared it. The collection version is not bumped on this branch: the
   converge runner theme moves `fundament.core` to its next version and
   rebases onto this one. Home:
   [../model/inventory.md#the-projection](../model/inventory.md#the-projection).

### Reach and findings

6. **A carrier is a direct ssh hop on a segment of its target.** What the
   files alone get wrong is refused at load by name: a host as its own
   carrier, a carrier with `reach` of its own (a chain, or a cycle where it
   returns), a carrier holding no segment of the target. What the flows
   decide is a finding on the target (decision 7): a carrier without a
   derivable connection, and one the controller reaches only by `pct`;
   such a target is projected without `ansible_host` and `fundament_jump`.
   `connection` no longer falls back to the target's first address.
   Revises `2026-10-27-model-revision-4.md#18`. Reason: the jump's
   ProxyCommand is built from the carrier's connection without its method,
   so a `pct` carrier landed as root on its node and a second hop was
   dropped; a carrier sharing no segment had no address to land on and the
   fallback hid that. A container carrier is `pct` whenever a flow denies
   its ssh, so refusing it would let one deny flow block every reader of
   the site, which decision 43 rules out. Home:
   [../model/inventory.md#play-targets-outside-the-converge](../model/inventory.md#play-targets-outside-the-converge),
   [../model/virt.md#connection](../model/virt.md#connection).
7. **Decision 43 holds through the model's findings.** A managed host or
   play target without a derivable connection, its carrier's or node's
   included (an unreachable or `pct`-only carrier), loads;
   `unreachable_targets(site)` is the one home, a
   `Finding(host, via, rule, line)` per such host, `via` the carrier or
   node that failed, which the runner's
   pre-flight reads to refuse a run whose targets hold one. `Site.findings`
   (filled by `load_site`, so every reader of the loaded site has them) and
   the projection's `unreachable` are its text, derived. Closes
   `2026-10-27-model-revision-4.md#13` and that record's open item on
   refusing at load. Reason: loading serves the secret CLI, the state
   report and every query while a flow is still being declared, so one
   undeclared flow must not block them; the converge needs the connection,
   so its pre-flight refuses. Home:
   [../model/inventory.md#unreachable-hosts](../model/inventory.md#unreachable-hosts).
8. **Play targets get an `ssh-host-key` slot too, gate `stop`, kind
   `text`**, the host's public key lines, imported by the operator; on
   first contact with an empty slot the runner scans through the carrier,
   reports the fingerprint and refuses the host. Nothing records a key by
   itself and no host is accepted unchecked. `host_keys` returns
   `HostKey(ref, public)`; `public` says what kind of key the slot is
   (true: generated, its public half the store's public file; false: the
   value is the public lines), never whether a value exists, since the
   model does not read the store. Revises decision 36 C2 (a host without a
   slot got accept-new and its key recorded) and
   `2026-10-27-model-revision-4.md#12` (managed hosts only). Reason: the
   hosts the product does not build were exactly the ones with no host-key
   checking. Home: [../model/inventory.md#host-keys](../model/inventory.md#host-keys).

### Operations

9. **Tier `hub` is reachable: `tier_of` takes the earliest tier other than
   `client` among the services a host provides, else `client`.** Revises
   `2026-10-27-model-revision-4.md#8`. Reason: every managed host provides
   the `client` agents, and `client` ranks before `hub`, so no scraper,
   log store, alerting or dashboards host ever landed in `hub` and they
   converged and rebooted with the clients. Home:
   [../model/roles.md#tiers](../model/roles.md#tiers).

### Accounts and people

10. **The targeted distributions' static system logins and groups are
    product data**, `catalogue/system-accounts.yml` (logins, groups, the
    package prefixes), the union over both mirror families with its
    sources in the file's header, product layer only, read by
    `system_accounts()`. A person, account or command account whose login
    is a system login or group or carries a prefix, and an identity group
    named like a system group, are refused on both backends.
    `entities.RESERVED_LOGINS` and `RESERVED_GROUPS` are deleted, `rlm`
    with them. Revises `2026-10-27-model-revision-3.md#36`,
    `2026-10-27-model-revision-3-fixes.md#15` and
    `2026-10-27-model-revision-3-fixes-2.md#9` (the product roles' own
    accounts only, not a distribution's list). Reason: a site `daemon`
    rendered with a site uid and a password login over the system one; a
    host's family is no model data, hence the union; `rlm` was a reference
    leftover no product unit ships. Home:
    [../model/people.md#system-logins-and-groups](../model/people.md#system-logins-and-groups).
11. **`realm.hbac: enforced` is refused while a realm member is named by no
    non-empty access entry for one of its classes or `all`**, listing the
    hosts; the converge preflight stays the live check. Extends
    `2026-10-27-model-revision-4.md#33`. Reason: with the built-in rule off
    such a host admits nobody, and the preflight passed vacuously on rules
    that name nothing. Home:
    [../model/people.md#realm-and-access](../model/people.md#realm-and-access).
12. **Real calendar dates; a uid listed twice in `retired_uids`,
    `realm.hbac` on a site without a directory, and on a local site a uid
    equal to a group's gid are refused.** Reason: each loaded and was wrong
    on the host (a local user's private group takes its uid as gid). Home:
    [../model/people.md#persons](../model/people.md#persons).
13. **`rbac_role` only on a `bind` account and, on a directory site, from
    the directory type's `directory.roles`; `home` absolute, normalized,
    not `/`, never on a `bind` account.** Extends
    `2026-10-27-model-revision-4.md#27`. `rbac_role` stays optional.
    Reason: both were accepted on any kind and never checked. Home:
    [../model/people.md#accounts](../model/people.md#accounts).
14. **A person's delivery slots derive only while the person is enabled and
    the profile switches the delivery on; a departed person derives no
    `generate` slot**, while minted slots stay until the retirement.
    Revises `2026-10-27-model-revision-4.md#31` and `#32` (slots from the
    parameter alone). Reason: an off delivery derived automation keys, and
    the store's generate step would have filled a first password for a
    person who left; a revocation still reads the certificate. Home:
    [../model/secrets.md#person-and-account-slots](../model/secrets.md#person-and-account-slots).

### IdP

15. **An OIDC relying party declares `redirect_uris`, required; `acs` and
    the other SAML keys are SAML's only; every ACS and redirect URI is an
    https URL with a host.** Revises `2026-10-27-model-revision-4.md#37`
    for relying parties. Reason: an OIDC party derived a client with no
    redirect, and `acs` was any string; no loopback redirects for native
    applications. Home:
    [../model/idp.md#relying-parties](../model/idp.md#relying-parties).
16. **The `idp` type carries the engine's built-in client ids
    (`clients.reserved`) as product data; a derived or declared client with
    one is refused.** Reason: the converge would stamp the built-in as its
    own and delete it once the row went. Home:
    [../model/idp.md#derived-clients](../model/idp.md#derived-clients).
17. **An `sso` service account is confidential and holds only the roles in
    the `idp` type's `clients.service_account_roles`**, the read roles; a
    manage role joins the list when a type needs it. Reason: a public
    client carried service-account roles, the realm admin role included.
    Home: [../model/idp.md#consumers-the-sso-block](../model/idp.md#consumers-the-sso-block).
18. **The recovery group holds no grant.** Reason: a recovery window opens
    a login path, never a command. Home:
    [../model/idp.md#the-recovery-group](../model/idp.md#the-recovery-group).

### Cloud and storage

19. **`instance_name` is unique per provider and account.** Reason: a
    name-keyed driver would converge two hosts onto one instance. Home:
    [../model/cloud.md#cloud-vm-placement](../model/cloud.md#cloud-vm-placement).
20. **Estate and tunnel shapes are checked: the two-row and WireGuard
    checks on every `node-tunnel` segment, the prefix leaving a node
    address; `warm` and `per_pair` at most `max`; `standby` a host of a
    machine kind; `node_class` admitting `cloud_vm`; a template name under
    its provider's `image_prefix`; one template row per provider, family
    and region.** Extends `2026-10-27-model-revision-4.md#21`, `#23` and
    `#25` (the tunnel checks ran only on a segment an estate named).
    Reason: each shape loaded and broke the booking or the bake. Home:
    [../model/cloud.md#booking-estates](../model/cloud.md#booking-estates),
    [../model/cloud.md#the-node-tunnel](../model/cloud.md#the-node-tunnel),
    [../model/cloud.md#the-template-registry](../model/cloud.md#the-template-registry).
21. **`zfs_dataset` answers for a pool root** (host, on-host name, the ZFS
    default mountpoint); backups and replicas keep site keys. Extends
    `2026-10-27-model-revision-4.md#39`. Reason: a replication renderer had
    no query for a root's on-host name. Home:
    [../model/storage.md#pools-and-datasets](../model/storage.md#pools-and-datasets).

### Tests

22. **The fixtures' identity group `staff` is renamed `team`.** Reason:
    `staff` is a static system group of the targeted distributions and is
    now refused (decision 10); the person profile and the policy source
    group of that name are no identity groups and keep it.
23. **The test session generates the fixture sites' `roles.yml`**
    (`tests/conftest.py`). Reason: a bare `pytest` on a fresh checkout
    failed on the missing files.
24. **The wheel tests take `hatchling` from the project environment
    (`UV_PROJECT_ENVIRONMENT`, else `.venv`) and skip without it**, and
    compare the wheel's file to a regeneration, not to the checkout's
    file. Reason: they failed instead of skipping without the dev backend,
    and comparing two copies of one stale file proved nothing.
25. **The projection's byte-stability test runs across processes and hash
    seeds.** Reason: two loads in one process share a hash seed, so a set
    order could not show.

## Consequences

- A site role option named like a projected variable is renamed with its
  role's prefix. A site that ships roles builds its `roles.yml` or gets one
  refusal naming the command; builders of the model wheel use
  `make wheels`.
- A play target names a carrier that shares a segment with it and that the
  controller reaches by ssh (else the runner refuses the target, naming
  the carrier), and its host key is imported once as its
  public key lines before its first play.
- Readers of a loaded site see `findings`; the runner's pre-flight, the
  secret CLI and the state report are to print or refuse on them.
- A host providing a hub type converges and reboots in tier `hub`.
- Persons, accounts and identity groups named like a distribution's system
  login or group are renamed; `rlm` is free.
- A directory site with `hbac: enforced` names every realm member's class
  (or `all`) in `access`; a local site drops `realm.hbac` and keeps uids
  off gids.
- An OIDC relying party states `redirect_uris`; a SAML `acs` is https;
  relying parties and services avoid the engine's built-in client ids.
- Cloud template names carry the provider's image prefix, one row per
  provider, family and region; every `node-tunnel` segment holds the
  anchor and management peer rows on WireGuard interfaces.
- A store holding a departed person's generated values reports them as
  orphans.
- Installing `fundament.core` pulls `community.proxmox`.

## Open

- Not verified: no reader outside the model consumes `findings` or
  `unreachable_targets`; no ProxyCommand through a real carrier and no
  `pct` connection ran; the runner's host-key scan and refusal; an
  `ansible-galaxy` install of the core collection; an isolated `uv build`
  refusing with the import reason, and a wheel built from the sdist; the
  system account list against current base-passwd and setup packages on a
  host; the engine's built-in client list against a running IdP release;
  the identity converge preflight; no replication renderer reads
  `zfs_dataset` for a root; no provider driver checked instance names or
  the image prefix.
- `fundament.core` declares a new dependency without a version bump
  (decision 5), against the house rule that a behaviour change bumps on
  the branch that makes it; it rests on the runner theme's rebase.
- The runner's compatibility module reads `HostKey.public` as "a value
  exists" and must take the static meaning on rebase (decision 8).
