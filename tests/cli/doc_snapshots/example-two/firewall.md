<!-- firewall/desk1.md -->
# Firewall: desk1

The host's inbound rule set as `policy.flows_to` derives it for every host firewall
(fundament.linux.ufw_base); ICMP stays with the firewall's own defaults where the renderer has them.

No flow reaches this host.
<!-- firewall/fw.md -->
# Firewall: fw

The appliance's plan as its converge derives it (`fundament.network.opnsense_converge`):
rules in sequence, first match wins.

## Rules

| # | Action | Interface | Family | Proto | Source | Destination | Port | ICMP | Source | Item |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | pass | opt3 (guest) | inet | TCP/UDP | 198.51.100.128/26 | 198.51.100.10/32 | 53 |  | explicit | [fundament] clients-resolve guest tcp/udp-53 |
| 2 | pass | opt2 (office) | inet46 | TCP/UDP | clients_resolve_d3294162 | clients_resolve_7358064a | 53 |  | explicit | [fundament] clients-resolve office tcp/udp-53 |
| 3 | pass | opt3 (guest) | inet | UDP | 198.51.100.128/26 | 198.51.100.10/32 | 123 |  | explicit | [fundament] clients-time guest udp-123 |
| 4 | pass | opt2 (office) | inet46 | UDP | clients_time_d3294162 | clients_time_7358064a | 123 |  | explicit | [fundament] clients-time office udp-123 |
| 5 | pass | enc0 (roam) | inet | TCP/UDP | 192.0.2.128/27 | 198.51.100.10/32 | 53 |  | explicit | [fundament] roam-resolve roam tcp/udp-53 |
| 6 | pass | enc0 (roam) | inet | TCP | 192.0.2.128/27 | 198.51.100.66/32 | 445 |  | explicit | [fundament] roam-files roam tcp-445 |
| 7 | pass | opt3 (guest) | inet | TCP | 198.51.100.128/26 | 192.0.2.74/32 | 9100 |  | explicit | [fundament] clients-metrics guest tcp-9100 |
| 8 | pass | opt2 (office) | inet | TCP | 198.51.100.64/26 | 192.0.2.74/32 | 9100 |  | explicit | [fundament] clients-metrics office tcp-9100 |
| 9 | pass | opt1 (admin) | inet | TCP | 198.51.100.0/26 | 192.0.2.74/32 | 9100 |  | explicit | [fundament] admin-metrics admin tcp-9100 |
| 10 | pass | opt1 (admin) | inet | UDP | 198.51.100.0/26 | 198.51.100.1/32 | 67 |  | implicit dhcp | [fundament] dhcp-admin-fw admin udp-67 |
| 11 | pass | opt2 (office) | inet | UDP | 198.51.100.64/26 | 198.51.100.65/32 | 67 |  | implicit dhcp | [fundament] dhcp-office-fw office udp-67 |
| 12 | pass | opt3 (guest) | inet | UDP | 198.51.100.128/26 | 198.51.100.129/32 | 67 |  | implicit dhcp | [fundament] dhcp-guest-fw guest udp-67 |
| 13 | pass | opt1 (admin) | inet | ICMP | 198.51.100.0/26 | 198.51.100.1/32 |  | echoreq | implicit gateway-echo | [fundament] ping-admin-fw admin icmp |
| 14 | pass | opt1 (admin) | inet6 | IPV6-ICMP | 2001:db8:1:10::/64 | 2001:db8:1:10::1/128 |  | echoreq | implicit gateway-echo | [fundament] ping-admin-fw admin icmpv6 |
| 15 | pass | opt2 (office) | inet | ICMP | 198.51.100.64/26 | 198.51.100.65/32 |  | echoreq | implicit gateway-echo | [fundament] ping-office-fw office icmp |
| 16 | pass | opt2 (office) | inet6 | IPV6-ICMP | 2001:db8:1:20::/64 | 2001:db8:1:20::65/128 |  | echoreq | implicit gateway-echo | [fundament] ping-office-fw office icmpv6 |
| 17 | pass | opt3 (guest) | inet | ICMP | 198.51.100.128/26 | 198.51.100.129/32 |  | echoreq | implicit gateway-echo | [fundament] ping-guest-fw guest icmp |
| 18 | pass | opt4 (remote) | inet | ICMP | 192.0.2.64/26 | 192.0.2.65/32 |  | echoreq | implicit gateway-echo | [fundament] ping-remote-fw remote icmp |
| 19 | pass | enc0 (roam) | inet | ICMP | 192.0.2.128/27 | 192.0.2.129/32 |  | echoreq | implicit gateway-echo | [fundament] ping-roam-fw roam icmp |
| 20 | pass | opt2 (office) | inet46 | TCP/UDP | dns_zone_cloud_names_hv_7be715be | dns_zone_cloud_names_hv_8d26866a | 53 |  | implicit dns-zone | [fundament] dns-zone-cloud-names-hv1 office tcp/udp-53 |
| 21 | pass | opt2 (office) | inet46 | TCP/UDP | dns_zone_lab_names_hv1_7be715be | dns_zone_lab_names_hv1_8d26866a | 53 |  | implicit dns-zone | [fundament] dns-zone-lab-names-hv1 office tcp/udp-53 |
| 22 | pass | opt4 (remote) | inet | TCP | 192.0.2.64/26 | 198.51.100.12/32 | 443 |  | implicit ca | [fundament] ca-signer-remote remote tcp-443 |
| 23 | pass | enc0 (roam) | inet | TCP | 192.0.2.128/27 | 198.51.100.12/32 | 443 |  | implicit ca | [fundament] ca-signer-roam roam tcp-443 |
| 24 | pass | opt2 (office) | inet46 | TCP | ca_signer_desk1_d9e645c8 | ca_signer_desk1_8d26866a | 443 |  | implicit ca | [fundament] ca-signer-desk1 office tcp-443 |
| 25 | pass | opt2 (office) | inet46 | TCP | ca_signer_store_7bf68bc5 | ca_signer_store_8d26866a | 443 |  | implicit ca | [fundament] ca-signer-store office tcp-443 |
| 26 | pass | opt2 (office) | inet46 | TCP | syslog_logs_managed_003e0c9b | syslog_logs_managed_7358064a | 514 |  | implicit syslog | [fundament] syslog-logs-managed office tcp-514 |
| 27 | pass | opt1 (admin) | inet | TCP | 198.51.100.10/32 | 192.0.2.74/32 | license_cloud_license_j_2be2a2bb |  | implicit license | [fundament] license-cloud-license-jump admin tcp-5053,5054 |
| 28 | pass | opt2 (office) | inet | TCP | 198.51.100.67/32 | 192.0.2.74/32 | license_cloud_license_j_2be2a2bb |  | implicit license | [fundament] license-cloud-license-jump office tcp-5053,5054 |
| 29 | pass | opt1 (admin),opt2 (office),opt3 (guest),opt4 (remote),enc0 (roam) | inet | TCP | 0.0.0.0/0 | 192.0.2.74/32 | forward_cloud_license_a_2be2a2bb |  | implicit forward-internet | [fundament] forward-cloud-license-any any tcp-5053,5054 |
| 30 | pass | wan (uplink) | inet | ESP | 0.0.0.0/0 | 192.0.2.194/32 |  |  | implicit listener | [fundament] listener-ike uplink esp |
| 31 | pass | wan (uplink) | inet | UDP | 0.0.0.0/0 | 192.0.2.194/32 | listener_ike_ports_3793056c |  | implicit listener | [fundament] listener-ike uplink udp-500,4500 |
| 32 | pass | opt1 (admin) | inet46 | any | egress_admin_d59b2664 | not egress_admin_not_1d6eb5c2 |  |  | implicit egress | [fundament] egress-admin admin any |
| 33 | pass | opt2 (office) | inet46 | any | egress_office_d3294162 | not egress_office_not_1d6eb5c2 |  |  | implicit egress | [fundament] egress-office office any |
| 34 | pass | opt4 (remote) | inet | any | 192.0.2.64/26 | not egress_remote_not_86ce9a48 |  |  | implicit egress | [fundament] egress-remote remote any |

## Aliases

| Alias | Type | Content |
|---|---|---|
| ca_signer_desk1_8d26866a | network | 198.51.100.12/32, 2001:db8:1:10::12/128 |
| ca_signer_desk1_d9e645c8 | network | 198.51.100.84/32, 2001:db8:1:20::84/128 |
| ca_signer_store_7bf68bc5 | network | 198.51.100.66/32, 2001:db8:1:20::66/128 |
| ca_signer_store_8d26866a | network | 198.51.100.12/32, 2001:db8:1:10::12/128 |
| clients_resolve_7358064a | network | 198.51.100.10/32, 2001:db8:1:10::10/128 |
| clients_resolve_d3294162 | network | 198.51.100.64/26, 2001:db8:1:20::/64 |
| clients_time_7358064a | network | 198.51.100.10/32, 2001:db8:1:10::10/128 |
| clients_time_d3294162 | network | 198.51.100.64/26, 2001:db8:1:20::/64 |
| dns_zone_cloud_names_hv_7be715be | network | 198.51.100.69/32, 2001:db8:1:20::69/128 |
| dns_zone_cloud_names_hv_8d26866a | network | 198.51.100.12/32, 2001:db8:1:10::12/128 |
| dns_zone_lab_names_hv1_7be715be | network | 198.51.100.69/32, 2001:db8:1:20::69/128 |
| dns_zone_lab_names_hv1_8d26866a | network | 198.51.100.12/32, 2001:db8:1:10::12/128 |
| egress_admin_d59b2664 | network | 198.51.100.0/26, 2001:db8:1:10::/64 |
| egress_admin_f3c44c60 | network | 0.0.0.0/0, ::/0 |
| egress_admin_not_1d6eb5c2 | network | 192.0.2.0/26, 192.0.2.64/26, 192.0.2.128/27, 192.0.2.160/28, 192.0.2.192/28, 198.51.100.0/26, 198.51.100.64/26, 198.51.100.128/26, 2001:db8:1:10::/64, 2001:db8:1:20::/64 |
| egress_office_d3294162 | network | 198.51.100.64/26, 2001:db8:1:20::/64 |
| egress_office_f3c44c60 | network | 0.0.0.0/0, ::/0 |
| egress_office_not_1d6eb5c2 | network | 192.0.2.0/26, 192.0.2.64/26, 192.0.2.128/27, 192.0.2.160/28, 192.0.2.192/28, 198.51.100.0/26, 198.51.100.64/26, 198.51.100.128/26, 2001:db8:1:10::/64, 2001:db8:1:20::/64 |
| egress_remote_not_86ce9a48 | network | 192.0.2.0/26, 192.0.2.64/26, 192.0.2.128/27, 192.0.2.160/28, 192.0.2.192/28, 198.51.100.0/26, 198.51.100.64/26, 198.51.100.128/26 |
| forward_cloud_license_a_2be2a2bb | port | 5053, 5054 |
| license_cloud_license_j_2be2a2bb | port | 5053, 5054 |
| listener_ike_ports_3793056c | port | 500, 4500 |
| syslog_logs_managed_003e0c9b | network | 198.51.100.66/32, 198.51.100.67/32, 198.51.100.69/32, 198.51.100.84/32, 2001:db8:1:20::a/128, 2001:db8:1:20::66/128, 2001:db8:1:20::69/128, 2001:db8:1:20::84/128 |
| syslog_logs_managed_7358064a | network | 198.51.100.10/32, 2001:db8:1:10::10/128 |

## Outbound NAT

| # | Interface | Proto | Source | Destination | Item |
|---|---|---|---|---|---|
| 1 | wan (uplink) | any | 198.51.100.0/26 | any | [fundament] admin out uplink |
| 2 | wan (uplink) | any | 198.51.100.64/26 | any | [fundament] office out uplink |
| 3 | wan (uplink) | any | 192.0.2.64/26 | any | [fundament] remote out uplink |
| 4 | opt4 (remote) | any | 198.51.100.128/26 | 192.0.2.74/32 | [fundament] clients-metrics 198.51.100.128/26 into opt4 |
| 5 | opt4 (remote) | any | 198.51.100.64/26 | 192.0.2.74/32 | [fundament] clients-metrics 198.51.100.64/26 into opt4 |
| 6 | opt4 (remote) | any | 198.51.100.67/32 | 192.0.2.74/32 | [fundament] license-cloud-license-jump 198.51.100.67/32 into opt4 |

## Port forwards

| # | Interface | Proto | Source | Address | Port | Target | Target port | Item |
|---|---|---|---|---|---|---|---|---|
| 1 | opt3 (guest) | tcp | any | 198.51.100.129 | 443 | 198.51.100.129 | 9000 | [fundament] portal-login tcp 443 on guest |
| 2 | opt2 (office) | tcp | any | 198.51.100.129 | 443 | 198.51.100.129 | 9000 | [fundament] portal-login tcp 443 on office |
| 3 | enc0 (roam) | tcp | any | 198.51.100.129 | 443 | 198.51.100.129 | 9000 | [fundament] portal-login tcp 443 on roam |
<!-- firewall/hv1.md -->
# Firewall: hv1

The host's inbound rule set as `policy.flows_to` derives it for every host firewall
(no role); ICMP stays with the firewall's own defaults where the renderer has them.

Not enforced: no role writes this host's firewall. `policy.lock` leaves these rules out.

| Flow | Action | Family | Proto | Ports | From | To | Order | Source |
|---|---|---|---|---|---|---|---|---|
| clients-resolve | allow | 4 | tcp | 53 | 198.51.100.64/26, 198.51.100.128/26 | 198.51.100.10/32 | normal | explicit |
| clients-resolve | allow | 4 | udp | 53 | 198.51.100.64/26, 198.51.100.128/26 | 198.51.100.10/32 | normal | explicit |
| clients-resolve | allow | 6 | tcp | 53 | 2001:db8:1:20::/64 | 2001:db8:1:10::10/128 | normal | explicit |
| clients-resolve | allow | 6 | udp | 53 | 2001:db8:1:20::/64 | 2001:db8:1:10::10/128 | normal | explicit |
| clients-time | allow | 4 | udp | 123 | 198.51.100.64/26, 198.51.100.128/26 | 198.51.100.10/32 | normal | explicit |
| clients-time | allow | 6 | udp | 123 | 2001:db8:1:20::/64 | 2001:db8:1:10::10/128 | normal | explicit |
| roam-resolve | allow | 4 | tcp | 53 | 192.0.2.128/27 | 198.51.100.10/32 | normal | explicit |
| roam-resolve | allow | 4 | udp | 53 | 192.0.2.128/27 | 198.51.100.10/32 | normal | explicit |
| admin-ssh | allow | 4 | any |  | 198.51.100.0/26 | 198.51.100.10/32 | normal | explicit |
| admin-ssh | allow | 6 | any |  | 2001:db8:1:10::/64 | 2001:db8:1:10::10/128 | normal | explicit |
| syslog-logs-managed | allow | 4 | tcp | 514 | 192.0.2.1/32, 192.0.2.2/32, 192.0.2.3/32, 198.51.100.10/32, 198.51.100.12/32, 198.51.100.50/32, 198.51.100.66/32, 198.51.100.67/32, 198.51.100.69/32, 198.51.100.84/32 | 198.51.100.10/32 | normal | implicit syslog |
| syslog-logs-managed | allow | 6 | tcp | 514 | 2001:db8:1:10::10/128, 2001:db8:1:10::12/128, 2001:db8:1:10::50/128, 2001:db8:1:20::a/128, 2001:db8:1:20::66/128, 2001:db8:1:20::69/128, 2001:db8:1:20::84/128 | 2001:db8:1:10::10/128 | normal | implicit syslog |

## NAT

| Kind | Segment | Match | To |
|---|---|---|---|
| masquerade | backend | 192.0.2.0/26 | vmbr0 |
<!-- firewall/hv2.md -->
# Firewall: hv2

The host's inbound rule set as `policy.flows_to` derives it for every host firewall
(no role); ICMP stays with the firewall's own defaults where the renderer has them.

Not enforced: no role writes this host's firewall. `policy.lock` leaves these rules out.

| Flow | Action | Family | Proto | Ports | From | To | Order | Source |
|---|---|---|---|---|---|---|---|---|
| admin-ssh | allow | 4 | any |  | 198.51.100.0/26 | 198.51.100.12/32 | normal | explicit |
| admin-ssh | allow | 6 | any |  | 2001:db8:1:10::/64 | 2001:db8:1:10::12/128 | normal | explicit |
| dns-zone-cloud-names-hv1 | allow | 4 | tcp | 53 | 198.51.100.10/32, 198.51.100.69/32 | 198.51.100.12/32 | normal | implicit dns-zone |
| dns-zone-cloud-names-hv1 | allow | 4 | udp | 53 | 198.51.100.10/32, 198.51.100.69/32 | 198.51.100.12/32 | normal | implicit dns-zone |
| dns-zone-cloud-names-hv1 | allow | 6 | tcp | 53 | 2001:db8:1:10::10/128, 2001:db8:1:20::69/128 | 2001:db8:1:10::12/128 | normal | implicit dns-zone |
| dns-zone-cloud-names-hv1 | allow | 6 | udp | 53 | 2001:db8:1:10::10/128, 2001:db8:1:20::69/128 | 2001:db8:1:10::12/128 | normal | implicit dns-zone |
| dns-zone-lab-names-hv1 | allow | 4 | tcp | 53 | 198.51.100.10/32, 198.51.100.69/32 | 198.51.100.12/32 | normal | implicit dns-zone |
| dns-zone-lab-names-hv1 | allow | 4 | udp | 53 | 198.51.100.10/32, 198.51.100.69/32 | 198.51.100.12/32 | normal | implicit dns-zone |
| dns-zone-lab-names-hv1 | allow | 6 | tcp | 53 | 2001:db8:1:10::10/128, 2001:db8:1:20::69/128 | 2001:db8:1:10::12/128 | normal | implicit dns-zone |
| dns-zone-lab-names-hv1 | allow | 6 | udp | 53 | 2001:db8:1:10::10/128, 2001:db8:1:20::69/128 | 2001:db8:1:10::12/128 | normal | implicit dns-zone |
| ca-signer-remote | allow | 4 | tcp | 443 | 192.0.2.64/26 | 198.51.100.12/32 | normal | implicit ca |
| ca-signer-roam | allow | 4 | tcp | 443 | 192.0.2.128/27 | 198.51.100.12/32 | normal | implicit ca |
| ca-signer-desk1 | allow | 4 | tcp | 443 | 198.51.100.84/32 | 198.51.100.12/32 | normal | implicit ca |
| ca-signer-desk1 | allow | 6 | tcp | 443 | 2001:db8:1:20::84/128 | 2001:db8:1:10::12/128 | normal | implicit ca |
| ca-signer-store | allow | 4 | tcp | 443 | 198.51.100.10/32, 198.51.100.66/32 | 198.51.100.12/32 | normal | implicit ca |
| ca-signer-store | allow | 6 | tcp | 443 | 2001:db8:1:20::66/128 | 2001:db8:1:10::12/128 | normal | implicit ca |
<!-- firewall/jump.md -->
# Firewall: jump

The host's inbound rule set as `policy.flows_to` derives it for every host firewall
(fundament.virt.lxc_container); ICMP stays with the firewall's own defaults where the renderer has them.

No flow reaches this host.
<!-- firewall/quorum.md -->
# Firewall: quorum

The host's inbound rule set as `policy.flows_to` derives it for every host firewall
(fundament.virt.lxc_container); ICMP stays with the firewall's own defaults where the renderer has them.

| Flow | Action | Family | Proto | From | To | Order | Source |
|---|---|---|---|---|---|---|---|
| admin-ssh | allow | 4 | any | 198.51.100.0/26 | 198.51.100.50/32 | normal | explicit |
| admin-ssh | allow | 6 | any | 2001:db8:1:10::/64 | 2001:db8:1:10::50/128 | normal | explicit |
<!-- firewall/store.md -->
# Firewall: store

The host's inbound rule set as `policy.flows_to` derives it for every host firewall
(fundament.virt.lxc_container); ICMP stays with the firewall's own defaults where the renderer has them.

| Flow | Action | Family | Proto | Ports | From | To | Order | Source |
|---|---|---|---|---|---|---|---|---|
| roam-files | allow | 4 | tcp | 445 | 192.0.2.128/27 | 198.51.100.66/32 | normal | explicit |
| share-family | allow | 4 | tcp | 445 | 198.51.100.64/26 | 198.51.100.66/32 | normal | implicit share |
| share-family | allow | 6 | tcp | 445 | 2001:db8:1:20::/64 | 2001:db8:1:20::66/128 | normal | implicit share |
| share-family-nfs | allow | 4 | tcp | 2049 | 198.51.100.64/26 | 198.51.100.66/32 | normal | implicit share |
| share-family-nfs | allow | 6 | tcp | 2049 | 2001:db8:1:20::/64 | 2001:db8:1:20::66/128 | normal | implicit share |
