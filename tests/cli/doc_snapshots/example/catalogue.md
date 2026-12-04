<!-- classes -->
# Classes

A host lists its classes; a class says what the host is for. A class may imply others,
restrict the host kinds it applies to, and name the profiles that bind it to roles; a host
gets the profiles of every class it has, implied ones included. A site adds its own classes
in its `catalogue/classes.yml` and never redefines one listed here.

## kiosk

A shared display terminal in a public room.

- Kinds: machine
- Implies: workstation
- Profiles: kiosk
- Presence: on-demand
- Secret slots: host kiosk-token (text, generate); host autologin-password (text, generate)

## laptop

A workstation that travels; its disk is encrypted.

- Kinds: machine
- Implies: workstation
- Profiles: laptop
- Flags: encrypted layout
- Secret slots: host disk-passphrase (text, generate)

## edge-node

A cloud node at the edge; it receives its certificate by push.

- Kinds: cloud_vm
- Implies: managed
- Profiles: edge

## rack-server

A rack machine with the site's tuning and its hardware's exporters.

- Kinds: machine
- Implies: managed
- Profiles: rack
<!-- entitlements -->
# Entitlements

A right held person by person: the group that stands for it, what it brings on a host, what a
holder reads in the user guide, the class or service type that contributes it and where it
lands. A site maps an entitlement to a group of its own and states its own limits values in
`identity.yml`.

## Rights

What a `right` effect names, and the role that delivers it.

| Right | Delivered by |
|---|---|
| approval-broker-administration | fundament.identity.approval_broker |
| fieldbus-ports | fundament.workstation.ethercat_cap |
| network-connections | fundament.network.workstation_network |
| place-administration | fundament.workstation.place |
| remote-console-administration | fundament.enroll.meshcentral |
| thread-scheduling | fundament.workstation.player |
<!-- grants -->
# Grants and accounts

What the catalogue ships beside the roles: privilege rules, accounts, and the accounts that
exist to receive one forced command over SSH. Each lands with the class or service type that
contributes it.

## Grants

| Grant | What for | Who | Commands | As | Where | Contributed by |
|---|---|---|---|---|---|---|
| wiki-admin | Admins run the wiki's admin tool | group admins | /usr/local/bin/wiki-admin | root | providers of type wiki | service type wiki |

## Accounts

| Account | Kind | Auth | Where | Contributed by |
|---|---|---|---|---|
| wiki-bind | bind | password | providers of type wiki | service type wiki |

## Command accounts

| Account | Command | Callers | Where | Contributed by |
|---|---|---|---|---|
| wiki-mirror | /usr/local/bin/wiki-export | the site's (policy.yml command_callers) | providers of type wiki | service type wiki |
<!-- profiles -->
# Profiles

A profile is a list of rows: a role, the phase it runs in, the predicate that must hold on the
host (`When`), the bindings that compute its inputs from the model, the OS families it runs
on and the roles it follows. A class names its profiles; a host runs the rows of every
profile its classes name, sorted by phase. An action row is run by its playbook, never by a
converge.

## kiosk

Selected by: kiosk.

| Role | Phase | Binding |
|---|---|---|
| `example.site.kiosk` | service | base |

## laptop

Selected by: laptop.

| Role | Phase | When |
|---|---|---|
| `example.site.journal` | os |  |
| `example.site.gpu_driver` | os | hardware_gpu |
| `example.site.nic_module` | os | hardware_module |
| `example.site.dir_client` | identity | realm_member |

## edge

Selected by: edge-node.

| Role | Phase |
|---|---|
| `example.site.edge_agent` | service |

## rack

Selected by: rack-server.

| Role | Phase | When | After |
|---|---|---|---|
| `example.site.realtime` | os |  |  |
| `example.site.vault_agent` | storage | backups |  |
| `example.site.site_psu` | storage | hardware_psu_sensors |  |
| `example.site.site_diag` | observe | diag | site_psu |
<!-- service-types -->
# Service types

A site's service names a type and inherits its endpoints, units, slots and contributions; the
service sets the type's params. `Tier` places a provider in the converge order; `derived`
follows from the type (the directory identity, a type that exports shares storage, else
shared). A site adds its own types in its `catalogue/service-types.yml`.

## wiki

The site's wiki, served by one of its containers.

- Tier: derived
- Endpoints: https 8443/tcp
- Units: wiki.service
- Flags: authenticates its own users, trusts the proxy's headers, signs in at the IdP, has a restore
- Deliveries: wiki-account
- For its users: The site's wiki; you sign in with your site account.
- Rights by param: `editors`: You may edit the wiki.
- Secret slots: service admin-password (text, generate)
- Grants: wiki-admin
- Accounts: wiki-bind
- Command accounts: wiki-mirror
- Observability: rules wiki; dashboards wiki; diag verbs wiki; units wiki-index.timer

| Param | Type | Default | Required |
|---|---|---|---|
| theme | enum light, dark | light |  |
| editors | list |  | yes |
| max_upload_mb | int | 20 |  |
