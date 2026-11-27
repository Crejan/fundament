<!-- people.md -->
# People and access

## Identity groups

| Group | Tier | GID | Watched | What |
|---|---|---|---|---|
| <a id="identity-ent-media"></a>ent-media | entitlement | 2002 |  |  |
| <a id="identity-ent-realtime"></a>ent-realtime | entitlement |  |  | Run realtime-scheduled code - RT priorities, locked memory, negative nice. |
| <a id="identity-family"></a>family | role | 2000 | yes |  |
| <a id="identity-team"></a>team | role | 2001 |  |  |

## Who logs in where

| Class | Groups |
|---|---|
| all | [team](#identity-team) |
| workstation | [family](#identity-family) |

## Grants

None.

## Root

Break-glass root login: [carol](#person-carol).

## Persons

"Host login" is how a person logs in on the hosts (`login:` in `persons.yml`; `none`, no shell
login); "Service accounts" are the services where every person has an account
of its own, and how it signs in.

| Login | Name | Groups | Host login | Service accounts |
|---|---|---|---|---|
| <a id="person-carol"></a>carol | Carol Sample | [team](#identity-team), [family](#identity-family) | key+password | [smbfiles](services.md#service-smbfiles) (smb, password) |
| <a id="person-dave"></a>dave | Dave Sample | [family](#identity-family), [ent-media](#identity-ent-media) | password | [smbfiles](services.md#service-smbfiles) (smb, password) |
<!-- services.md -->
# Services

| Service | Type | Providers | Endpoints | TLS | Published |
|---|---|---|---|---|---|
| <a id="service-chat"></a>chat | chat | [store](hosts/store.md) | https tcp/8448 on [office](network/office.md) | none |  |
| <a id="service-cloud-license"></a>cloud-license | dcv-license | [rlm](hosts/rlm.md) | rlm tcp/5053, isv tcp/5054 | none |  |
| <a id="service-cloud-names"></a>cloud-names | dns-zone | [hv2](hosts/hv2.md) | dns-udp udp/53 on [admin](network/admin.md), dns-tcp tcp/53 on [admin](network/admin.md) | none |  |
| <a id="service-dhcp"></a>dhcp | dhcp | [fw](hosts/fw.md) | dhcp udp/67 on [admin](network/admin.md),[office](network/office.md),[guest](network/guest.md) | none |  |
| <a id="service-ike"></a>ike | ikev2 | [fw](hosts/fw.md) | ike udp/500 on [uplink](network/uplink.md), nat-t udp/4500 on [uplink](network/uplink.md), esp esp on [uplink](network/uplink.md) | none |  |
| <a id="service-jump-seat"></a>jump-seat | dcv | [jump](hosts/jump.md) | https tcp/8443, quic udp/8443 | none |  |
| <a id="service-lab-names"></a>lab-names | dns-zone | [hv2](hosts/hv2.md) | dns-udp udp/53 on [admin](network/admin.md), dns-tcp tcp/53 on [admin](network/admin.md) | none |  |
| <a id="service-logs"></a>logs | syslog | [hv1](hosts/hv1.md) | plain tcp/514 on [admin](network/admin.md), tls tcp/6514 on [admin](network/admin.md) | none |  |
| <a id="service-mesh"></a>mesh | mesh-peer | [hv1](hosts/hv1.md) | mesh udp/51820 | none |  |
| <a id="service-netboot"></a>netboot | pxe | [hv1](hosts/hv1.md) | dhcp-proxy udp/67 on [admin](network/admin.md), pxe-alt udp/4011 on [admin](network/admin.md), tftp udp/69 on [admin](network/admin.md), tftp-data udp/50000-50100 on [admin](network/admin.md), http tcp/8080 on [admin](network/admin.md) | none |  |
| <a id="service-nfsfiles"></a>nfsfiles | nfs | [store](hosts/store.md) | nfs tcp/2049 on [office](network/office.md) | none |  |
| <a id="service-portal-login"></a>portal-login | http-app | [fw](hosts/fw.md) | https tcp/9000 on [guest](network/guest.md) | none |  |
| <a id="service-quorum"></a>quorum | qnetd | [quorum](hosts/quorum.md) | qnetd tcp/5403 on [admin](network/admin.md) | none |  |
| <a id="service-resolver"></a>resolver | dns | [hv1](hosts/hv1.md) | dns-udp udp/53 on [admin](network/admin.md), dns-tcp tcp/53 on [admin](network/admin.md) | none |  |
| <a id="service-signer"></a>signer | ca | [hv2](hosts/hv2.md) | https tcp/443 on [admin](network/admin.md) | none |  |
| <a id="service-smbfiles"></a>smbfiles | smb | [store](hosts/store.md) | smb tcp/445 on [office](network/office.md) | none |  |
| <a id="service-spoke-metrics"></a>spoke-metrics | http-app | [probe](hosts/probe.md) | https tcp/9100 on [remote](network/remote.md) | none |  |
| <a id="service-sshd"></a>sshd | ssh | [desk1](hosts/desk1.md), [hv1](hosts/hv1.md), [hv2](hosts/hv2.md), [jump](hosts/jump.md), [quorum](hosts/quorum.md), [store](hosts/store.md) | ssh tcp/22 | none |  |
| <a id="service-time"></a>time | ntp | [hv1](hosts/hv1.md) | ntp udp/123 on [admin](network/admin.md) | none |  |
