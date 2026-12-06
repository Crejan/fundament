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
| <a id="identity-admins"></a>admins | role |  |  | yes | Operators of the site | may log in on every host; may log in on classes `hypervisor`, `workstation`, `bastion`; sudo grants `journal`, `wiki-admin`; VPN segment [remote](network/remote.md) |
| <a id="identity-directory-admins"></a>directory-admins | builtin |  | 1500 |  |  |  |
| <a id="identity-ent-cloud"></a>ent-cloud | entitlement | named by the site | 1600 |  | May book cloud nodes and log in on them | person profile `staff` |
| <a id="identity-ent-network-admin"></a>ent-network-admin | entitlement | product entitlement network-admin |  |  | Change the network connections of a machine's other ports through NetworkManager without authentication; the uplink is not NetworkManager's. | entitlement `network-admin` |
| <a id="identity-ent-realtime-use"></a>ent-realtime-use | entitlement | product entitlement realtime-use |  |  | Run realtime-scheduled code - RT priorities, locked memory, negative nice. | entitlement `realtime-use` |
| <a id="identity-ent-recovery"></a>ent-recovery | entitlement | named by the site |  | yes | An open passkey recovery window | service [login](services.md#service-login), input `recovery_group` |
| <a id="identity-ent-remote"></a>ent-remote | entitlement | named by the site |  | yes | A remote access certificate may be issued | certificate profile `remote` |
| <a id="identity-files-users"></a>files-users | entitlement | named by the site |  |  | May mount the shared homes | person profile `staff`; account `demo` |
| <a id="identity-team"></a>team | role |  |  | yes | Everyone who works at the site | 4 entries, listed below the table |

- team, Used by: may log in on classes `workstation`, `bastion`; sudo grant `restart-wiki`; service [wiki](services.md#service-wiki), input `editors`; sign-in to [handbook](services.md#service-handbook)'s published name; service [seats](services.md#service-seats), input `entitled_group`; person profile `staff`; person profile `visitor`; account `svc-desktops`; account `demo`

## Entitlements

| Entitlement | From | Group | What a holder gets | Brings | Lands on |
|---|---|---|---|---|---|
| network-admin | product | [ent-network-admin](#identity-ent-network-admin) | You may change network connections without a password. The machine's own wired connection is not among them, but what you set up can still redirect the machine's traffic and name lookups. | right network-connections | [desk1](hosts/desk1.md) |
| realtime-use | product | [ent-realtime-use](#identity-ent-realtime-use) | You may run realtime-scheduled code - realtime priorities, locked memory, a negative nice value. | limits rtprio 90, nice -20, memlock unlimited | [desk1](hosts/desk1.md) |

## Who logs in where

| Class | Groups |
|---|---|
| all | [admins](#identity-admins) |
| bastion | [team](#identity-team), [admins](#identity-admins) |
| hypervisor | [admins](#identity-admins) |
| workstation | [team](#identity-team), [admins](#identity-admins) |

## Memberships

The model holds no memberships: they live in the directory, and the persons below list no
groups for that reason. `fundament play identity.onboard -e person=<login>` creates a
person's entry with the groups of their profile; every membership after that is the directory's.
The directory is the service [directory](services.md#service-directory) (identity) on [dir1](hosts/dir1.md); look the members up in its
web console at https://dir1.office.example.org/ ([where is what](where.md)), or on the
host with the directory's own tools (`ipa group-show <group>`).
No product command lists them; the directory's access exporter reports
the members of the 4 watched groups (Watched above) as metrics.

## Grants

| Grant | Who | As | Commands | On | From |
|---|---|---|---|---|---|
| anchor-apply | anchor-sync | root | /usr/local/sbin/fundament-anchor-apply | every host | service type node-anchor |
| cert-install | cert-push | root | /usr/local/sbin/fundament-cert-receive | every host | service type acme-issuer |
| journal | [admins](#identity-admins) | root | /usr/bin/journalctl | every host | site |
| restart-wiki | [team](#identity-team) | root | /usr/bin/systemctl restart wiki.service | bastion | site |
| wiki-admin | [admins](#identity-admins) | root | /usr/local/bin/wiki-admin | every host | service type wiki |

## Root

Break-glass root login: [alice](#person-alice).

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

| Login | Name | Host login | Note |
|---|---|---|---|
| <a id="person-alice"></a>alice | Alice Example | key | Holds the break-glass key. |
<!-- services.md -->
# Services

| Service | Type | Providers | Endpoints | TLS | Published | Note |
|---|---|---|---|---|---|---|
| <a id="service-anchor"></a>anchor | node-anchor | [anchor1](hosts/anchor1.md) | wireguard udp/51820 | none |  |  |
| <a id="service-bastion"></a>bastion | ssh-bastion | [jump](hosts/jump.md) | ssh tcp/22 on [office](network/office.md), echo icmp on [office](network/office.md), echo6 icmpv6 on [office](network/office.md) | none |  | The one ssh entry from outside. |
| <a id="service-booking"></a>booking | cloud-booking | [spoke1](hosts/spoke1.md) |  | none |  |  |
| <a id="service-dhcp"></a>dhcp | dhcp | [fw](hosts/fw.md) | dhcp udp/67 on [admin](network/admin.md),[office](network/office.md),[guest](network/guest.md) | none |  |  |
| <a id="service-directory"></a>directory | identity | [dir1](hosts/dir1.md) | kerberos-tcp tcp/88 on [office](network/office.md), kerberos-udp udp/88 on [office](network/office.md), kpasswd-tcp tcp/464 on [office](network/office.md), ldaps tcp/636 on [office](network/office.md), https tcp/443 on [office](network/office.md), access-metrics tcp/9105 on [office](network/office.md) | none |  |  |
| <a id="service-files"></a>files | nfs | [store](hosts/store.md) | nfs tcp/2049 on [office](network/office.md) | none |  |  |
| <a id="service-handbook"></a>handbook | static-site | [store](hosts/store.md) | http tcp/8445 on [backend](network/backend.md) | none | handbook.example.org via [proxy](#service-proxy), auth oidc (team) |  |
| <a id="service-issuer"></a>issuer | acme-issuer | [acme1](hosts/acme1.md) |  | none |  |  |
| <a id="service-login"></a>login | idp | [store](hosts/store.md) | http tcp/8080 on [backend](network/backend.md), management tcp/9000 on [backend](network/backend.md) | none | id.example.org via [proxy](#service-proxy), auth none |  |
| <a id="service-logs"></a>logs | syslog | [store](hosts/store.md) | plain tcp/514 on [office](network/office.md), tls tcp/6514 on [office](network/office.md) | none |  |  |
| <a id="service-metrics"></a>metrics | prometheus | [store](hosts/store.md) | http tcp/9090 on [office](network/office.md) | none |  |  |
| <a id="service-netboot"></a>netboot | pxe | [hv1](hosts/hv1.md) | dhcp-proxy udp/67 on [admin](network/admin.md), pxe-alt udp/4011 on [admin](network/admin.md), tftp udp/69 on [admin](network/admin.md), tftp-data udp/50000-50100 on [admin](network/admin.md), http tcp/8080 on [admin](network/admin.md) | none |  |  |
| <a id="service-node-metrics"></a>node-metrics | node-exporter | 7 hosts, listed below the table | metrics tcp/9100 | none |  |  |
| <a id="service-pages"></a>pages | static-site | [spoke1](hosts/spoke1.md) | http tcp/8080 on [remote](network/remote.md) | acme | pages.example.org via self, auth none |  |
| <a id="service-proxy"></a>proxy | reverse-proxy | [jump](hosts/jump.md) | http tcp/80 on [office](network/office.md), https tcp/443 on [office](network/office.md) | acme |  |  |
| <a id="service-resolver"></a>resolver | dns | [fw](hosts/fw.md) | dns-udp udp/53 on [admin](network/admin.md),[office](network/office.md),[guest](network/guest.md), dns-tcp tcp/53 on [admin](network/admin.md),[office](network/office.md),[guest](network/guest.md) | none |  |  |
| <a id="service-seats"></a>seats | seat-manager | [jump](hosts/jump.md) | http tcp/8444 on [office](network/office.md) | none | seats.example.org via [proxy](#service-proxy), auth none |  |
| <a id="service-sshd"></a>sshd | ssh | 7 hosts, listed below the table | ssh tcp/22 | none |  |  |
| <a id="service-time"></a>time | ntp | [fw](hosts/fw.md) | ntp udp/123 on [admin](network/admin.md),[office](network/office.md) | none |  |  |
| <a id="service-wg-listen"></a>wg-listen | wireguard | [fw](hosts/fw.md) | wireguard udp/51820 on [uplink](network/uplink.md) | none |  |  |
| <a id="service-wiki"></a>wiki | wiki | [jump](hosts/jump.md) | https tcp/8443 on [office](network/office.md), echo icmp on [office](network/office.md) | none | wiki.example.org via [proxy](#service-proxy), auth none |  |

The providers of a service on more than six hosts:

- node-metrics: [anchor1](hosts/anchor1.md), [desk1](hosts/desk1.md), [dir1](hosts/dir1.md), [hv1](hosts/hv1.md), [jump](hosts/jump.md), [spoke1](hosts/spoke1.md), [store](hosts/store.md)
- sshd: [anchor1](hosts/anchor1.md), [desk1](hosts/desk1.md), [dir1](hosts/dir1.md), [hv1](hosts/hv1.md), [jump](hosts/jump.md), [spoke1](hosts/spoke1.md), [store](hosts/store.md)
