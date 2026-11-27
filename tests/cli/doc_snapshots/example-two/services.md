<!-- people.md -->
# People and access

## Identity groups

| Group | Tier | GID | Watched | What |
|---|---|---|---|---|
| ent-media | entitlement | 2002 |  |  |
| ent-realtime | entitlement |  |  | Run realtime-scheduled code - RT priorities, locked memory, negative nice. |
| family | role | 2000 | yes |  |
| team | role | 2001 |  |  |

## Who logs in where

| Class | Groups |
|---|---|
| all | team |
| workstation | family |

## Grants

None.

## Root

Break-glass root login: carol.

## Persons

"Host login" is how a person logs in on the hosts (`login:` in `persons.yml`; `none`, no shell
login); "Service accounts" are the services where every person has an account
of its own, and how it signs in.

| Login | Name | Groups | Host login | Service accounts |
|---|---|---|---|---|
| carol | Carol Sample | team, family | key+password | smbfiles (smb, password) |
| dave | Dave Sample | family, ent-media | password | smbfiles (smb, password) |
<!-- services.md -->
# Services

| Service | Type | Providers | Endpoints | TLS | Published |
|---|---|---|---|---|---|
| chat | chat | store | https tcp/8448 on office | none |  |
| cloud-license | dcv-license | rlm | rlm tcp/5053, isv tcp/5054 | none |  |
| cloud-names | dns-zone | hv2 | dns-udp udp/53 on admin, dns-tcp tcp/53 on admin | none |  |
| dhcp | dhcp | fw | dhcp udp/67 on admin,office,guest | none |  |
| ike | ikev2 | fw | ike udp/500 on uplink, nat-t udp/4500 on uplink, esp esp on uplink | none |  |
| jump-seat | dcv | jump | https tcp/8443, quic udp/8443 | none |  |
| lab-names | dns-zone | hv2 | dns-udp udp/53 on admin, dns-tcp tcp/53 on admin | none |  |
| logs | syslog | hv1 | plain tcp/514 on admin, tls tcp/6514 on admin | none |  |
| mesh | mesh-peer | hv1 | mesh udp/51820 | none |  |
| netboot | pxe | hv1 | dhcp-proxy udp/67 on admin, pxe-alt udp/4011 on admin, tftp udp/69 on admin, tftp-data udp/50000-50100 on admin, http tcp/8080 on admin | none |  |
| nfsfiles | nfs | store | nfs tcp/2049 on office | none |  |
| portal-login | http-app | fw | https tcp/9000 on guest | none |  |
| quorum | qnetd | quorum | qnetd tcp/5403 on admin | none |  |
| resolver | dns | hv1 | dns-udp udp/53 on admin, dns-tcp tcp/53 on admin | none |  |
| signer | ca | hv2 | https tcp/443 on admin | none |  |
| smbfiles | smb | store | smb tcp/445 on office | none |  |
| spoke-metrics | http-app | probe | https tcp/9100 on remote | none |  |
| sshd | ssh | desk1, hv1, hv2, jump, quorum, store | ssh tcp/22 | none |  |
| time | ntp | hv1 | ntp udp/123 on admin | none |  |
