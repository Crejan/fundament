<!-- people.md -->
# People and access

## Identity groups

| Group | Tier | GID | Watched | What |
|---|---|---|---|---|
| admins | role |  | yes | Operators of the site |
| directory-admins | builtin | 1500 |  |  |
| ent-cloud | entitlement | 1600 |  | May book cloud nodes and log in on them |
| ent-realtime | entitlement |  |  | Run realtime-scheduled code - RT priorities, locked memory, negative nice. |
| ent-recovery | entitlement |  | yes | An open passkey recovery window |
| ent-remote | entitlement |  | yes | A remote access certificate may be issued |
| files-users | entitlement |  |  | May mount the shared homes |
| team | role |  | yes | Everyone who works at the site |

## Who logs in where

| Class | Groups |
|---|---|
| all | admins |
| bastion | team, admins |
| hypervisor | admins |
| workstation | team, admins |

## Memberships

The model holds no memberships: they live in the directory, and the persons below list no
groups for that reason.
The directory is the service directory (identity) on dir1; look the members up in its
web console at https://dir1.office.example.org/ ([where is what](where.md)), or on the
host with the directory's own tools (`ipa group-show <group>`).
No product command lists them; the directory's access exporter reports
the members of the 4 watched groups (Watched above) as metrics.

## Grants

| Grant | Who | As | Commands | On | From |
|---|---|---|---|---|---|
| anchor-apply | anchor-sync | root | /usr/local/sbin/fundament-anchor-apply | every host | service type node-anchor |
| cert-install | cert-push | root | /usr/local/sbin/fundament-cert-receive | every host | service type acme-issuer |
| journal | admins | root | /usr/bin/journalctl | every host | site |
| restart-wiki | team | root | /usr/bin/systemctl restart wiki.service | bastion | site |
| wiki-admin | admins | root | /usr/local/bin/wiki-admin | every host | service type wiki |

## Root

Break-glass root login: alice.

| Host | Runs commands as root (grant) |
|---|---|
| [anchor1](hosts/anchor1.md) | admins (journal), anchor-sync (anchor-apply) |
| [desk1](hosts/desk1.md) | admins (journal) |
| [dir1](hosts/dir1.md) | admins (journal) |
| [hv1](hosts/hv1.md) | admins (journal) |
| [jump](hosts/jump.md) | admins (journal), admins (wiki-admin), team (restart-wiki) |
| [spoke1](hosts/spoke1.md) | admins (journal), cert-push (cert-install) |
| [store](hosts/store.md) | admins (journal) |

## Persons

"Host login" is how a person logs in on the hosts (`login:` in `persons.yml`; `none`, no shell
login).

| Login | Name | Host login |
|---|---|---|
| alice | Alice Example | key |
<!-- services.md -->
# Services

| Service | Type | Providers | Endpoints | TLS | Published |
|---|---|---|---|---|---|
| anchor | node-anchor | anchor1 | wireguard udp/51820 | none |  |
| bastion | ssh-bastion | jump | ssh tcp/22 on office, echo icmp on office, echo6 icmpv6 on office | none |  |
| booking | cloud-booking | spoke1 |  | none |  |
| dhcp | dhcp | fw | dhcp udp/67 on admin,office,guest | none |  |
| directory | identity | dir1 | kerberos-tcp tcp/88 on office, kerberos-udp udp/88 on office, kpasswd-tcp tcp/464 on office, ldaps tcp/636 on office, https tcp/443 on office, access-metrics tcp/9105 on office | none |  |
| files | nfs | store | nfs tcp/2049 on office | none |  |
| handbook | static-site | store | http tcp/8445 on backend | none | handbook.example.org via proxy, auth oidc (team) |
| issuer | acme-issuer | acme1 |  | none |  |
| login | idp | store | http tcp/8080 on backend, management tcp/9000 on backend | none | id.example.org via proxy, auth none |
| logs | syslog | store | plain tcp/514 on office, tls tcp/6514 on office | none |  |
| metrics | prometheus | store | http tcp/9090 on office | none |  |
| netboot | pxe | hv1 | dhcp-proxy udp/67 on admin, pxe-alt udp/4011 on admin, tftp udp/69 on admin, tftp-data udp/50000-50100 on admin, http tcp/8080 on admin | none |  |
| node-metrics | node-exporter | anchor1, desk1, dir1, hv1, jump, spoke1, store | metrics tcp/9100 | none |  |
| pages | static-site | spoke1 | http tcp/8080 on remote | acme | pages.example.org via self, auth none |
| proxy | reverse-proxy | jump | http tcp/80 on office, https tcp/443 on office | acme |  |
| resolver | dns | fw | dns-udp udp/53 on admin,office,guest, dns-tcp tcp/53 on admin,office,guest | none |  |
| seats | seat-manager | jump | http tcp/8444 on office | none | seats.example.org via proxy, auth none |
| sshd | ssh | anchor1, desk1, dir1, hv1, jump, spoke1, store | ssh tcp/22 | none |  |
| time | ntp | fw | ntp udp/123 on admin,office | none |  |
| wg-listen | wireguard | fw | wireguard udp/51820 on uplink | none |  |
| wiki | wiki | jump | https tcp/8443 on office, echo icmp on office | none | wiki.example.org via proxy, auth none |
