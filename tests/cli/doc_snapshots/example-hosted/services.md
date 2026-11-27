<!-- people.md -->
# People and access

## Identity groups

| Group | Tier | GID | Watched | What |
|---|---|---|---|---|
| admins-it | role | 20002 | yes |  |
| engineers | role | 20001 |  |  |
| ent-realtime | entitlement |  |  | Run realtime-scheduled code - RT priorities, locked memory, negative nice. |

## Who logs in where

| Class | Groups |
|---|---|
| all | admins-it |
| workstation | engineers |

## Memberships

The model holds no memberships: they live at the hosted directory workspace-ldap
(`ldaps://ldap.example.org`, groups under `ou=Groups,dc=example,dc=org`), and the persons below
list no groups for that reason. The product offers no command that lists them:
`fundament play <site> identity.onboard -e person=<login>` adds a person to the groups of their
profile, and the provider's own admin console, which the model does not name, shows the
members.

## Grants

| Grant | Who | As | Commands | On | From |
|---|---|---|---|---|---|
| infra-root | admins-it | root | ALL | infrastructure | site |
| it-admin | admins-it | any | /usr/bin/apt, /usr/bin/systemctl | every host | site |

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
| ann | Ann Sample | key |
<!-- services.md -->
# Services

| Service | Type | Providers | Endpoints | TLS | Published |
|---|---|---|---|---|---|
| chat | zulip | docs | https tcp/443 on office | none | chat.example.org via self, auth none |
| dashboards | dashboards | docs | http tcp/3000 on office | none | dash.example.org via self, auth none |
| handbook | static-site | docs | http tcp/8445 on office | none | handbook.example.org via self, auth oidc (engineers) |
| nfsfiles | nfs | docs | nfs tcp/2049 on office | none |  |
| sshd | ssh | desk1, docs | ssh tcp/22 | none |  |
