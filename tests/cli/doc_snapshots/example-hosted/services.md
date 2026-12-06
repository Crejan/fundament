<!-- people.md -->
# People and access

## Identity groups

"Entitlement" names two things here. A *product entitlement* is a right a catalogue entry
declares (what it brings on the hosts it applies to, and what a holder reads in the user
guide); the group that stands for it is `ent-<name>` unless the site maps another. A group of
tier `entitlement` that the site names itself is only a group something else refers to. "Used
by" lists what names each group: the access entries, grants, VPN segments, portals, published
names, service inputs, entitlements, certificate and person profiles, accounts.

| Group | Tier | Entitlement | GID | Watched | What | Used by |
|---|---|---|---|---|---|---|
| <a id="identity-admins-it"></a>admins-it | role |  | 20002 | yes |  | may log in on every host; sudo grants `it-admin`, `infra-root` |
| <a id="identity-engineers"></a>engineers | role |  | 20001 |  |  | may log in on class `workstation`; sign-in to [handbook](services.md#service-handbook)'s published name; person profile `engineer` |
| <a id="identity-ent-network-admin"></a>ent-network-admin | entitlement | product entitlement network-admin |  |  | Change the network connections of a machine's other ports through NetworkManager without authentication; the uplink is not NetworkManager's. | entitlement `network-admin` |
| <a id="identity-ent-realtime-use"></a>ent-realtime-use | entitlement | product entitlement realtime-use |  |  | Run realtime-scheduled code - RT priorities, locked memory, negative nice. | entitlement `realtime-use` |

## Entitlements

| Entitlement | From | Group | What a holder gets | Brings | Lands on |
|---|---|---|---|---|---|
| network-admin | product | [ent-network-admin](#identity-ent-network-admin) | You may change network connections without a password. The machine's own wired connection is not among them, but what you set up can still redirect the machine's traffic and name lookups. | right network-connections | [desk1](hosts/desk1.md) |
| realtime-use | product | [ent-realtime-use](#identity-ent-realtime-use) | You may run realtime-scheduled code - realtime priorities, locked memory, a negative nice value. | limits rtprio 90, nice -20, memlock unlimited | [desk1](hosts/desk1.md) |

## Who logs in where

| Class | Groups |
|---|---|
| all | [admins-it](#identity-admins-it) |
| workstation | [engineers](#identity-engineers) |

## Memberships

The model holds no memberships: they live at the hosted directory workspace-ldap
(`ldaps://ldap.example.org`, groups under `ou=Groups,dc=example,dc=org`), and the persons below
list no groups for that reason. The product offers no command that lists them:
`fundament play identity.onboard -e person=<login>` adds a person to the groups of their
profile, and the provider's own admin console, which the model does not name, shows the
members.

## Grants

| Grant | Who | As | Commands | On | From |
|---|---|---|---|---|---|
| infra-root | [admins-it](#identity-admins-it) | root | ALL | infrastructure | site |
| it-admin | [admins-it](#identity-admins-it) | any | /usr/bin/apt, /usr/bin/systemctl | every host | site |

## Root

No person logs in as root.

| Host | Runs commands as root (grant) |
|---|---|
| [desk1](hosts/desk1.md) | admins-it (it-admin) |
| [docs](hosts/docs.md) | admins-it (infra-root), admins-it (it-admin) |

## Persons

"Host login" is how a person logs in on the hosts (`login:` in `persons.yml`; `none`, no shell
login).

| Login | Name | Host login |
|---|---|---|
| <a id="person-ann"></a>ann | Ann Sample | key |
<!-- services.md -->
# Services

| Service | Type | Providers | Endpoints | TLS | Published |
|---|---|---|---|---|---|
| <a id="service-chat"></a>chat | zulip | [docs](hosts/docs.md) | https tcp/443 on [office](network/office.md) | none | chat.example.org via self, auth none |
| <a id="service-dashboards"></a>dashboards | dashboards | [docs](hosts/docs.md) | http tcp/3000 on [office](network/office.md) | none | dash.example.org via self, auth none |
| <a id="service-handbook"></a>handbook | static-site | [docs](hosts/docs.md) | http tcp/8445 on [office](network/office.md) | none | handbook.example.org via self, auth oidc (engineers) |
| <a id="service-nfsfiles"></a>nfsfiles | nfs | [docs](hosts/docs.md) | nfs tcp/2049 on [office](network/office.md) | none |  |
| <a id="service-sshd"></a>sshd | ssh | [desk1](hosts/desk1.md), [docs](hosts/docs.md) | ssh tcp/22 | none |  |
