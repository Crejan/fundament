<!-- classes -->
# Classes

A host lists its classes; a class says what the host is for. A class may imply others,
restrict the host kinds it applies to, and name the profiles that bind it to roles; a host
gets the profiles of every class it has, implied ones included. A site adds its own classes
in its `catalogue/classes.yml` and never redefines one listed here.

## family-desk

A shared desktop at home.

- Kinds: machine
- Implies: workstation
- Profiles: desk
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
<!-- profiles -->
# Profiles

A profile is a list of rows: a role, the phase it runs in, the predicate that must hold on the
host (`When`), the bindings that compute its inputs from the model, the OS families it runs
on and the roles it follows. A class names its profiles; a host runs the rows of every
profile its classes name, sorted by phase. An action row is run by its playbook, never by a
converge.

## desk

Selected by: family-desk.

| Role | Phase | When |
|---|---|---|
| `example.site.journal` | os |  |
| `example.site.kiosk` | service | hardware_gpu |
<!-- service-types -->
# Service types

A site's service names a type and inherits its endpoints, units, slots and contributions; the
service sets the type's params. `Tier` places a provider in the converge order; `derived`
follows from the type (the directory identity, a type that exports shares storage, else
shared). A site adds its own types in its `catalogue/service-types.yml`.

## chat

The household chat server.

- Tier: derived
- Endpoints: https 8448/tcp
- Units: chat.service
- Deliveries: chat
