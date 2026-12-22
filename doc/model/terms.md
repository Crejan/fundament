# Terms

*Explanation.*

One line per term with the page that defines it, the entities a site declares, and
every word that carries more than one meaning. A term whose home is this page has no
page of its own yet; its defining sentence stands under [Base terms](#base-terms).
Field lists: [model/README.md](../../model/README.md).

## Base terms

- **Entity.** An entity is one thing a site declares in its files, parsed by the loader
  into a frozen dataclass of `fundament_model.entities`; what the model derives from
  entities is no entity and is never written down.
- **Site.** A site is one directory of a site repository (`sites/<site>/`), the model of
  one place, loaded whole as one `Site`; its name is the directory's.
- **Segment.** A segment is an address plan and nothing else: an IPv4 prefix, optionally
  an IPv6 prefix and a VLAN, exactly one segment role, and optionally a gateway index, a
  zone and a pool, declared in `segments.yml`; code selects segments by role, never by
  name.
- **Segment role.** A segment's role is one of `management`, `internal`, `guest`,
  `backend`, `vpn`, `public`, `node-tunnel` (`entities.SEGMENT_ROLES`); a VPN pool is a
  segment of role `vpn`, public addresses a segment of role `public`.
- **Attachment.** An attachment is one row of `attachments/<segment>.yml`: an owner host,
  and one of its interfaces, holding an index on a segment; the address is (segment,
  index), and the host's IPv4 and IPv6 addresses and DNS name on the segment derive from
  it. The row at the gateway index is the segment's router.
- **Host.** A host is one file `hosts/<host>.yml`: a machine, guest, appliance, device or
  cloud VM of the site, named by its file; its kind, classes and attachments are what
  every derivation about it starts from.
- **Host kind.** A host's kind is what it is, one of `machine`, `container`, `vm`,
  `appliance`, `device`, `cloud_vm` (`entities.HOST_KINDS`); it decides what the host may
  declare (a `placement` for a container, a VM or a cloud VM), which
  classes may apply to it (a class's `kinds`), the `appliance` tier, and that a device is
  never projected into the inventory.
- **Class.** A host class is a named catalogue row (`classes.yml`, product or site layer)
  that a host lists in `classes`; with the classes it implies, it selects the host's
  profiles and so its roles, its class values, the catalogue blocks that apply (slots,
  grants, accounts, observability), its flags (`guests`, `realm`, `encrypted`,
  `presence`), and it may provide a service (`provided_by: {class}`) and name a run's
  `--limit`.
- **Managed, converged.** A host is managed, or converged, when its classes, implied ones
  included, contain the product class `managed` (`entities.MANAGED`,
  `people.converged`): the product converges it, and only such a host carries grants
  and local users. A parked host keeps its classes, but no converge reaches it.
  The two words name one set.
- **Service.** A service is a binding in `services.yml`: a catalogue service type bound
  to its providers, with the type's parameters set.
- **Provider.** A service's providers are the hosts that run it: the one host of
  `provided_by: {host}`, or every host carrying the class of `provided_by: {class}`
  (`query.providers`).
- **Controller.** The controller is the operator's machine that runs the installed
  `fundament` release and Ansible's controller side; `site.yml` `controller` names where
  it sits in the network, a source group or a segment, so flows can admit it.
- **Runner.** The runner is the `fundament converge` or `fundament play` process on the
  controller: it pins the site commit, takes the snapshot, loads the site, plans a
  converge's tiers and starts the child.
- **Child.** The child is the `ansible-playbook` process the runner starts, which loads
  the site again through the inventory plugin and the pre-flight.
- **Profile layer.** The profile layer is the one place where the model becomes a role's
  inputs: the profile table, the bindings and the parameter values
  (`profile_table.py`, `bindings.py`, [roles.md](roles.md)); the rule file and the ADR
  `role-reads-only-its-inputs` use the word.

## The terms

| Term | Meaning | Home |
|---|---|---|
| ADR | one decision, one file under `doc/adr/` named by its slug | [../generated/adr-index.md](../generated/adr-index.md), built by `make docs` |
| account, account kind | a non-person account, of kind `bind`, `service` or `shared` | [people.md#accounts](people.md#accounts) |
| account backend | `directory`, `hosted-ldap` or `local`, derived from `services.yml` and `site.yml`, never declared | [people.md#which-backend-a-site-has](people.md#which-backend-a-site-has) |
| active | a block whose type has a provider or whose class has a host | [catalogue.md#blocks-and-the-active-rule](catalogue.md#blocks-and-the-active-rule) |
| approvals CA | the CA of a site with an approval broker, which signs SSH user certificates | [certificates.md#the-issuers](certificates.md#the-issuers) |
| attachment | a host's index on a segment | [segments.md#attachments](segments.md#attachments) |
| automation key | the key every run logs in with, slot of class `managed` | [loading.md#the-automation-keys-public-half](loading.md#the-automation-keys-public-half) |
| base domain | `site.yml` `base_domain`, the domain a site's inside names live under | [names.md#the-names-of-a-host](names.md#the-names-of-a-host) |
| binding (service) | a service: a type bound to providers | [services.md#types-and-bindings](services.md#types-and-bindings) |
| binding (row) | a `bind_<name>(site, host)` function a profile row names | [roles.md#bindings](roles.md#bindings) |
| block | a type's or class's contract with the consumer that renders it | [catalogue.md#blocks-and-the-active-rule](catalogue.md#blocks-and-the-active-rule) |
| boundary | what the runner refuses in the site and product checkouts | [../converge/index.md#the-boundary](../converge/index.md#the-boundary) |
| carrier | the managed host a play target is reached through (`reach`) | [inventory.md#play-targets-outside-the-converge](inventory.md#play-targets-outside-the-converge) |
| catalogue | types, classes, hardware, profiles, CPU rows, OS table, in two layers | [catalogue.md#two-layers](catalogue.md#two-layers) |
| certificate delivery | how a service certificate reaches its consumer: `share`, `push`, `self` or `site-ca` | [certificates.md#delivery-of-a-service-certificate](certificates.md#delivery-of-a-service-certificate) |
| child | the `ansible-playbook` process the runner starts | [Base terms](#base-terms) |
| class | a host class | [catalogue.md#classes](catalogue.md#classes) |
| command account | a local account that receives one forced command over SSH, declared by a catalogue block | [people.md#command-accounts](people.md#command-accounts) |
| connection | how a play reaches a host | [virt.md#connection](virt.md#connection) |
| controller | the operator's machine | [Base terms](#base-terms) |
| converge | `fundament converge`: one run of `converge.yml` against a site | [../converge/index.md#fundament-converge](../converge/index.md#fundament-converge) |
| converged host | a managed host | [hosts.md#the-states](hosts.md#the-states) |
| declared, derived | what a site writes against what the package computes | [model/README.md#declared-and-derived](../../model/README.md#declared-and-derived) |
| delivery | one step of a people event (onboard, offboard, retire) for a person, declared by a type | [people.md#deliveries](people.md#deliveries) |
| declared flow | a row of `policy.yml` `flows` | [policy.md#a-flow](policy.md#a-flow) |
| derived flow, implicit flow | a flow the model derives, by kind; the two words name one thing, and policy.md says implicit | [policy.md#declared-implicit-rendered](policy.md#declared-implicit-rendered) |
| dynamic zone | a zone a `dns-zone` service fills from a source between two converges | [names.md#dynamic-zones](names.md#dynamic-zones) |
| entitlement | a group tier: a right held person by person | [groups.md#the-three-tiers](groups.md#the-three-tiers) |
| entity | one declared thing of a site | [Base terms](#base-terms) |
| estate | one booking deployment | [cloud.md#booking-estates](cloud.md#booking-estates) |
| finding | a line a loaded site lists; some stop a run that targets their host | [findings.md#the-three-outcomes](findings.md#the-three-outcomes) |
| flow | a declared or implicit `allow`, `deny` or `reject` from a source to a target | [policy.md#a-flow](policy.md#a-flow) |
| FQDN | a host's name on its first own attachment on a zoned segment | [names.md#which-name-is-the-host](names.md#which-name-is-the-host) |
| `fundament flows` | the command that compares `policy.lock` and the proposed rows with the model and writes them | [policy.md#fundament-flows](policy.md#fundament-flows) |
| gate (slot) | what an absent slot does in phase 0: `stop`, `generate` or `mint` | [secrets.md](secrets.md) |
| grant | a sudo rule: who may run which commands as whom, on which hosts | [people.md#grants](people.md#grants) |
| group tier | `role`, `entitlement` or `builtin` | [groups.md#the-three-tiers](groups.md#the-three-tiers) |
| hardware profile | a site row of board facts a host names in `hardware` | [catalogue.md#hardware-profiles-are-site-rows](catalogue.md#hardware-profiles-are-site-rows) |
| host | one file under `hosts/` | [hosts.md#what-a-host-is](hosts.md#what-a-host-is) |
| host kind | `machine`, `container`, `vm`, `appliance`, `device`, `cloud_vm` | [hosts.md#the-kinds](hosts.md#the-kinds) |
| `implicit_off` | the `policy.yml` list of implicit flows that render nowhere | [policy.md#declared-implicit-rendered](policy.md#declared-implicit-rendered) |
| hub | a host whose derived data includes another host | [inventory.md#hubs](inventory.md#hubs) |
| `hub_only` | a hub a limited run adds: phase 0 and its tier play, no role | [../converge/index.md#targets-and-hubs](../converge/index.md#targets-and-hubs) |
| identity group | a row of `identity.yml` `groups` | [groups.md](groups.md) |
| interface | a host's network interface, from its `interfaces` table | [hosts.md#interfaces](hosts.md#interfaces) |
| kind (implicit flow) | what an implicit flow follows from, one of `derived.KINDS` | [policy.md#the-kinds](policy.md#the-kinds) |
| load problem, load refusal | a problem of load stages 0 to 7: the load fails; the two words name one thing, as does "refused at load" | [findings.md#the-three-outcomes](findings.md#the-three-outcomes) |
| load stage | one of the nine named stages of `load_site` | [loading.md#the-stages](loading.md#the-stages) |
| login | a person's name, the Unix login on every host | [people.md#a-persons-name-is-the-login](people.md#a-persons-name-is-the-login) |
| managed host | a host with the class `managed` | [hosts.md#the-states](hosts.md#the-states) |
| mount row | a directory mounted into a host from a dataset or a share | [virt.md#mount-rows](virt.md#mount-rows) |
| name pool | the names a new machine draws from, `names.yml` | [names.md#name-pools](names.md#name-pools) |
| OS definition, family | the key a host writes as `os`, and its family | [catalogue.md#operating-systems](catalogue.md#operating-systems) |
| OS gate | the assert opening every tier play | [../converge/index.md#the-os-gate](../converge/index.md#the-os-gate) |
| online signer | the `ca` service's step-ca, an intermediate under the site CA | [certificates.md#the-issuers](certificates.md#the-issuers) |
| parameter value, level | an option's value and the level it comes from | [roles.md#parameter-values](roles.md#parameter-values) |
| parked | kept in the model, reached by no converge | [inventory.md#parked-hosts](inventory.md#parked-hosts) |
| part | a setup of a site that travels, described in `parts/<part>.yml` and loaded as `<site>/<part>` | [part.md](part.md) |
| person | a row of `persons.yml`, keyed by the login | [people.md#persons](people.md#persons) |
| person profile | what onboarding applies to a person: one role group, entitlements, deliveries, quotas; a row of `people.yml` | [people.md#person-profiles](people.md#person-profiles) |
| phase | one of the seven ordered phases a profile row runs in | [roles.md#the-profile-table](roles.md#the-profile-table) |
| phase 0 | the pre-flight and the secret gate, first on every host of a run | [../converge/index.md#convergeyml](../converge/index.md#convergeyml) |
| placement | where a guest runs: parent, vmid, chassis | [virt.md#placement](virt.md#placement) |
| play target | a host without the class `managed` that a play reaches with its own login | [inventory.md#play-targets-outside-the-converge](inventory.md#play-targets-outside-the-converge) |
| pointer | an entity's slot pointing at another ref | [secrets.md#pointers](secrets.md#pointers) |
| policy mode | `auto`, `check` or `manual`, per kind of implicit flow; `auto` by default | [policy.md#policy-modes](policy.md#policy-modes) |
| `policy.lock`, lock | the applied rule set as sorted lines, tracked in the site | [policy.md#policylock](policy.md#policylock) |
| predicate | a profile row's `when` | [roles.md#predicates](roles.md#predicates) |
| presence | `always`, `on-demand` or `ephemeral`: whether a host is expected up | [operations.md#presence](operations.md#presence) |
| profile (table) | a named list of rows in `profiles.yml`; a class names the profiles it runs | [roles.md#the-profile-table](roles.md#the-profile-table) |
| profile layer | where the model becomes a role's inputs | [Base terms](#base-terms) |
| projection | the inventory as data, `inventory(site)` | [inventory.md#the-projection](inventory.md#the-projection) |
| proposed row | the `policy.yml` row `explicit-<flow>` that would admit an implicit flow not applied | [policy.md#proposed-rows](policy.md#proposed-rows) |
| provider (service) | a host that runs a service | [services.md#providers](services.md#providers) |
| public half | the public part of a secret, written under `public/` | [../secret-store/index.md#public-halves](../secret-store/index.md#public-halves) |
| public zone | the zone a `public-dns` provider holds, its records derived and declared | [names.md#inside-and-public](names.md#inside-and-public) |
| query | a pure function of the loaded site | [loading.md#queries-over-a-loaded-site](loading.md#queries-over-a-loaded-site) |
| realm CA | the directory's own CA | [certificates.md#the-issuers](certificates.md#the-issuers) |
| realm member | a directory site's host with a class carrying the directory client | [inventory.md#realm-members](inventory.md#realm-members) |
| ref | the one name of a secret | [secrets.md](secrets.md) |
| relation | one implicit flow seen as the fact it states, a source reaching a target, which a declared row may hold | [policy.md#declared-implicit-rendered](policy.md#declared-implicit-rendered) |
| rendered flows | every flow but the implicit ones not applied: what every renderer reads | [policy.md#declared-implicit-rendered](policy.md#declared-implicit-rendered) |
| release pin | `site.yml` `release`, the exact release a site runs on | [../converge/index.md#the-release-pin](../converge/index.md#the-release-pin) |
| role | an Ansible role of a collection, with its declared options | [roles.md#how-a-host-gets-its-roles-and-their-inputs](roles.md#how-a-host-gets-its-roles-and-their-inputs) |
| role list | the roles a host runs, in order, from its classes' profiles | [roles.md#the-role-list](roles.md#the-role-list) |
| runner | the `fundament converge` or `fundament play` process | [Base terms](#base-terms) |
| segment | an address plan | [segments.md#a-segment](segments.md#a-segment) |
| segment role | the one role a segment has | [segments.md#segment-roles](segments.md#segment-roles) |
| service | a binding of a type to providers | [services.md#types-and-bindings](services.md#types-and-bindings) |
| service type | a catalogue row: endpoints, units, parameters, blocks | [services.md#what-a-type-carries](services.md#what-a-type-carries) |
| site | one directory of a site repository | [Base terms](#base-terms) |
| site CA | the site's own X.509 and SSH CA in the secret store | [certificates.md#the-issuers](certificates.md#the-issuers), [secrets.md#the-site-ca](secrets.md#the-site-ca) |
| site role | a site's own role, run on its hosts | [site-roles.md#what-a-site-role-is](site-roles.md#what-a-site-role-is) |
| slot | what a catalogue entry declares and refs derive from | [secrets.md](secrets.md) |
| snapshot (run) | the read-only copy of the pinned site commit every reader of a run reads | [../converge/index.md#the-snapshot](../converge/index.md#the-snapshot) |
| source group | a `policy.yml` `groups` row: segments, hosts, groups | [policy.md#a-flow](policy.md#a-flow) |
| target (flow) | what a flow admits to: a service, a segment, a class, an interface, `internet`, a foreign row, a multicast group or a host name | [policy.md#a-flow](policy.md#a-flow) |
| tier | the order hosts converge in, reversed for reboots | [roles.md#tiers](roles.md#tiers) |
| travelling machine | a machine of a site of a listed class, a device of the site's part at its index plus an offset, never converged from the part | [part.md#travelling-machines](part.md#travelling-machines) |
| tree check | the converge's check of a site's `collections/` | [site-roles.md#the-tree-check](site-roles.md#the-tree-check) |
| twin | a guest of a site its part runs a copy of: the site's host whole on the part's node and twin storage, converged from the part | [part.md#twins](part.md#twins) |
| typed parameter | a parameter with a declared type, default and choices | [catalogue.md#typed-parameters](catalogue.md#typed-parameters) |

## The entities of a site

The declared entities, as `keys.entity_keys` names them for export
([model/README.md#identifiers-and-export](../../model/README.md#identifiers-and-export)):

| Entity | Declared in |
|---|---|
| site | `site.yml` |
| segment | `segments.yml` |
| attachment | `attachments/<segment>.yml` |
| host, interface | `hosts/<host>.yml` |
| service, endpoint | `services.yml` |
| source group, flow | `policy.yml` |
| identity group, grant, account, relying party | `identity.yml` |
| person | `persons.yml` |
| person profile | `people.yml` |
| pool, dataset, share, snapshot policy, volume | `storage.yml` |
| repository, pool class, backup entry | `backups.yml` |
| job | `jobs.yml` |
| Proxmox storage, image, cluster | `virt.yml` |
| estate | `cloud.yml` |

Declared as well, without an export key: foreign prefixes and command callers
(`policy.yml`), forwards and publications (`services.yml`), the realm and access
(`identity.yml`), mount rows, scratch blocks and guest backups, cloud templates, alert
receivers (`observability.yml`), the maintenance policy, public records
(`dns-records.yml`), name pools (`names.yml`), and the providers (`site.yml`).

The catalogue's rows, product and site layer: service types, classes, hardware profiles,
CPU rows, profiles with their rows, OS families and definitions, role specs
([catalogue.md](catalogue.md)).

## Words with more than one meaning

Each sense with where it is used. Qualify the word where the context does not.

- **account.** An identity account of kind `bind`, `service` or `shared`
  ([people.md#accounts](people.md#accounts)); a command account, a catalogue block
  ([people.md#command-accounts](people.md#command-accounts)); a cloud provider account
  with a purpose ([cloud.md](cloud.md)); the login of a `web-hosting` provider or a backup
  repository (`account` in `site.yml` providers and `backups.yml`); a `dns-zone` source's
  provider account ([../network.md#dynamic-zones](../network.md#dynamic-zones)).
- **area.** An area of the appliance's converge (`rule`, `outbound`, `forward`, `trust`),
  one part of its configuration ([../network.md#the-appliance](../network.md#the-appliance));
  in two sentences, a domain of the product ("the base and observability areas",
  [operations.md](operations.md), [services.md](services.md)).
- **backend.** The account backend ([people.md#the-backend-is-derived](people.md#the-backend-is-derived));
  the segment role `backend`, a segment reached through its gateway host.
- **binding, bind.** A service, a type bound to providers
  ([services.md#types-and-bindings](services.md#types-and-bindings)); a profile row's
  `bind` function and its bound options ([roles.md#bindings](roles.md#bindings)); the
  secrets binding, `site.yml` `secrets`, the store's provider type and routes
  ([../secret-store/providers.md](../secret-store/providers.md)); a bind account, an
  account kind ([people.md#accounts](people.md#accounts)); a share's `binds`, mount rows
  on a guest's parent ([virt.md#mount-rows](virt.md#mount-rows)).
- **class.** A host class ([Base terms](#base-terms)); a flow's order class
  ([model/README.md#policyyml](../../model/README.md#policyyml)); a backup pool class, a
  rotating pool's prefix and numbers (`backups.yml`, [../storage.md](../storage.md)); a
  proxy's rate class ([idp.md#publish-defaults](idp.md#publish-defaults)). An estate's
  node class is a host class.
- **controller.** The operator's machine ([Base terms](#base-terms)); in "the controller
  process", Ansible's process on it; `site.yml` `controller`, the machine's place in the
  network ([policy.md#the-controller](policy.md#the-controller)).
- **delivery.** A people delivery, what an event does for a person
  ([people.md#deliveries](people.md#deliveries)); a certificate delivery, how a
  certificate reaches a service (`share`, `push`, `self`, `site-ca`;
  [certificates.md#delivery-of-a-service-certificate](certificates.md#delivery-of-a-service-certificate)); an alert
  rule's `delivery` label, which routes it ([../observability.md](../observability.md)).
- **gate.** A slot's gate and the `secret_gate` step of phase 0
  ([../secret-store/index.md#slots-and-gates](../secret-store/index.md#slots-and-gates));
  the OS gate ([../converge/index.md#the-os-gate](../converge/index.md#the-os-gate)); the
  role `login_gate` ([../linux.md#login_gate](../linux.md#login_gate)); the repository's
  gates, `make check` and the token check (`CLAUDE.md`).
- **group.** An identity group ([groups.md](groups.md)); a source group
  ([model/README.md#policyyml](../../model/README.md#policyyml)); an inventory group of
  the projection, such as `parked` ([inventory.md#the-projection](inventory.md#the-projection)).
- **hub.** A host whose derived data includes another ([inventory.md#hubs](inventory.md#hubs));
  `hub_only`, such a host added to a limited run
  ([../converge/index.md#targets-and-hubs](../converge/index.md#targets-and-hubs)); the
  tier `hub` ([roles.md#tiers](roles.md#tiers)); the class `cloud-hub`, the host ending
  the node tunnel ([../cloud.md](../cloud.md)); the hub roles of observability, which
  render what the catalogue contributes ([../observability.md#the-hub-mechanism](../observability.md#the-hub-mechanism)).
- **kind.** A host kind ([Base terms](#base-terms)); an implicit flow's kind, its origin
  ([policy.md#the-kinds](policy.md#the-kinds)); a `policy.lock` line's kind
  ([policy.md#policylock](policy.md#policylock)); a secret's kind
  ([../secret-store/index.md#kinds](../secret-store/index.md#kinds)); an account's kind
  ([people.md#accounts](people.md#accounts)); an image's kind ([virt.md#virtyml](virt.md#virtyml));
  a receiver's kind (`chat`, `mail`, `issues`); an offsite-backup provider's kind
  ([storage.md#backups](storage.md#backups)); a dataset's quota kind
  ([storage.md#pools-and-datasets](storage.md#pools-and-datasets)); a flow reference's
  kind (group, segment, host, service, ...; `entities.Ref`).
- **mode.** A policy mode ([policy.md#policy-modes](policy.md#policy-modes)); a TLS mode,
  `tls: {mode}` ([edge.md#tls-and-certificate-delivery](edge.md#tls-and-certificate-delivery));
  a bond's mode; a job schedule's mode, the unit suffix `<job>-<mode>`; a share
  directory's file mode; an NFS export's `xprtsec` mode; Ansible's check mode and the
  report's `mode: check (diff)` ([../converge/index.md#the-command](../converge/index.md#the-command)).
- **origin.** What an implicit flow derives
  from, its kind ([policy.md#the-kinds](policy.md#the-kinds)); the catalogue entry that
  contributes a grant, an account or an entitlement ([people.md#grants](people.md#grants)).
- **phase.** A profile row's phase ([roles.md#the-profile-table](roles.md#the-profile-table));
  phase 0 of a run, before the tier plays; a stretch of a `fundament ssh` or `cp` session
  in its record's `timing`. All three side by side:
  [../converge/index.md#phases-and-tiers](../converge/index.md#phases-and-tiers).
- **pool.** A ZFS pool ([storage.md#pools-and-datasets](storage.md#pools-and-datasets)); a
  segment's DHCP pool (`dhcp`) or a device's lease range (`pool`,
  [services.md#dhcp](services.md#dhcp)); a VPN pool, a segment of role `vpn`; a name pool
  ([../enroll.md#names](../enroll.md#names)); an estate's warm pool
  ([cloud.md#booking-estates](cloud.md#booking-estates)); a backup pool class.
- **profile.** A profile of the profile table ([roles.md#the-profile-table](roles.md#the-profile-table));
  a hardware profile ([catalogue.md#hardware-profiles-are-site-rows](catalogue.md#hardware-profiles-are-site-rows));
  a person profile ([people.md#person-profiles](people.md#person-profiles)); the profile
  layer ([Base terms](#base-terms)).
- **provider.** A service's provider ([Base terms](#base-terms)); a `site.yml` providers
  entry, an outside service of a provider type (`public-dns`, `acme`, `web-hosting`,
  `mesh`, `offsite-backup`, `cloud`, `hosted-ldap`, `oidc-issuer`, `smtp-relay`;
  [edge.md#providers](edge.md#providers)), a cloud provider among them; the secret store's
  provider type ([../secret-store/providers.md](../secret-store/providers.md)); the device
  a segment's `pool` names ([services.md#dhcp](services.md#dhcp)).
- **realm.** The realm, named by `site.yml` `realm` with its attributes in `identity.yml`
  `realm` ([people.md#realm-and-access](people.md#realm-and-access)); a host's `realm`
  block, its name in the realm; a class's `realm` flag, the directory client; the IdP's
  realm in Keycloak ([../observability.md](../observability.md)).
- **role.** An Ansible role ([roles.md](roles.md)); a site role
  ([site-roles.md](site-roles.md)); a segment role ([Base terms](#base-terms)); an
  interface's `role` (`field`, `test-pair`) on an interface without attachment; the group
  tier `role`, a role group ([groups.md#the-three-tiers](groups.md#the-three-tiers));
  Grafana's dashboard roles, mapped to identity groups
  ([operations.md#observability](operations.md#observability)); the site's role address,
  `site.yml` `contact`.
- **snapshot.** The run's snapshot of the pinned site commit
  ([../converge/index.md#the-snapshot](../converge/index.md#the-snapshot)); a ZFS snapshot
  and a snapshot policy ([storage.md#snapshots](storage.md#snapshots)); a DNS zone role's
  read of the zone it plans against ([../cloud.md](../cloud.md)).
- **target.** A flow's target ([policy.md#targets](policy.md#targets)); a run's target,
  a host the converge runs on ([../converge/index.md#targets-and-hubs](../converge/index.md#targets-and-hubs));
  a play target ([inventory.md#play-targets-outside-the-converge](inventory.md#play-targets-outside-the-converge));
  a scrape target ([operations.md#observability](operations.md#observability)).
- **tier.** The converge tier, also what a service type's `tier` field places its
  providers in, and reversed the derived reboot order ([roles.md#tiers](roles.md#tiers));
  the reboot tiers a site declares in `maintenance.yml`, host lists that replace the
  derived ones ([operations.md#maintenance](operations.md#maintenance)); a group tier
  ([groups.md#the-three-tiers](groups.md#the-three-tiers)); a collector tier, `fast` or
  `slow` ([../observability.md#the-hub-mechanism](../observability.md#the-hub-mechanism)).
- **unit.** A systemd unit (a type's `units`, a job's units); in a few sentences, a
  piece of work of the port ("the people unit", [secrets.md](secrets.md),
  [roles.md](roles.md)).
- **zone.** A segment's zone, the label under the base domain its names live in
  ([names.md](names.md), [model/README.md#segmentsyml](../../model/README.md#segmentsyml),
  [hosts.md#the-fqdn-and-a-hosts-name-on-a-segment](hosts.md#the-fqdn-and-a-hosts-name-on-a-segment));
  the public zone a `public-dns` provider holds
  ([edge.md#public-records](edge.md#public-records)); a `dns-zone` service's zone, filled
  by a source ([../network.md#dynamic-zones](../network.md#dynamic-zones)).

Two words for one thing: managed host and converged host; derived flow and implicit
flow; load problem, load refusal and "refused at load".
