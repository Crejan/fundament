<!-- firewall/desk1.md -->
# Firewall: desk1

The inbound rule set of the host [desk1](../hosts/desk1.md) as `policy.flows_to` derives it for
every host firewall (fundament.linux.ufw_base); ICMP stays with the firewall's own defaults where the
renderer has them.

No flow reaches this host.
<!-- firewall/fw.md -->
# Firewall: fw

The plan of the appliance [fw](../hosts/fw.md) as its converge derives it
(`fundament.network.opnsense_converge`): rules in sequence, first match wins.

## Rules

| # | Action | Interface | Family | Proto | Source | Destination | Port | ICMP | Flow | Source | Item |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | pass | opt3 ([guest](../network/guest.md)) | inet | TCP/UDP | 198.51.100.128/26 | 198.51.100.10/32 | 53 |  | [clients-resolve](../flows/general.md#flow-clients-resolve) | explicit | [fundament] clients-resolve guest tcp/udp-53 |
| 2 | pass | opt2 ([office](../network/office.md)) | inet46 | TCP/UDP | clients_resolve_d3294162 | clients_resolve_7358064a | 53 |  | [clients-resolve](../flows/general.md#flow-clients-resolve) | explicit | [fundament] clients-resolve office tcp/udp-53 |
| 3 | pass | opt3 ([guest](../network/guest.md)) | inet | UDP | 198.51.100.128/26 | 198.51.100.10/32 | 123 |  | [clients-time](../flows/general.md#flow-clients-time) | explicit | [fundament] clients-time guest udp-123 |
| 4 | pass | opt2 ([office](../network/office.md)) | inet46 | UDP | clients_time_d3294162 | clients_time_7358064a | 123 |  | [clients-time](../flows/general.md#flow-clients-time) | explicit | [fundament] clients-time office udp-123 |
| 5 | pass | enc0 ([roam](../network/roam.md)) | inet | TCP/UDP | 192.0.2.128/27 | 198.51.100.10/32 | 53 |  | [roam-resolve](../flows/general.md#flow-roam-resolve) | explicit | [fundament] roam-resolve roam tcp/udp-53 |
| 6 | pass | enc0 ([roam](../network/roam.md)) | inet | TCP | 192.0.2.128/27 | 198.51.100.66/32 | 445 |  | [roam-files](../flows/general.md#flow-roam-files) | explicit | [fundament] roam-files roam tcp-445 |
| 7 | pass | opt3 ([guest](../network/guest.md)) | inet | TCP | 198.51.100.128/26 | 192.0.2.74/32 | 9100 |  | [clients-metrics](../flows/general.md#flow-clients-metrics) | explicit | [fundament] clients-metrics guest tcp-9100 |
| 8 | pass | opt2 ([office](../network/office.md)) | inet | TCP | 198.51.100.64/26 | 192.0.2.74/32 | 9100 |  | [clients-metrics](../flows/general.md#flow-clients-metrics) | explicit | [fundament] clients-metrics office tcp-9100 |
| 9 | pass | opt1 ([admin](../network/admin.md)) | inet | TCP | 198.51.100.0/26 | 192.0.2.74/32 | 9100 |  | [admin-metrics](../flows/general.md#flow-admin-metrics) | explicit | [fundament] admin-metrics admin tcp-9100 |
| 10 | pass | opt1 ([admin](../network/admin.md)),opt2 ([office](../network/office.md)),opt3 ([guest](../network/guest.md)),opt4 ([remote](../network/remote.md)),enc0 ([roam](../network/roam.md)) | inet | TCP | 203.0.113.128/26 | mesh_ssh_bcf8f164 | 22 |  | [mesh-ssh](../flows/general.md#flow-mesh-ssh) | explicit | [fundament] mesh-ssh any tcp-22 |
| 11 | pass | opt1 ([admin](../network/admin.md)),opt2 ([office](../network/office.md)),opt3 ([guest](../network/guest.md)),opt4 ([remote](../network/remote.md)),enc0 ([roam](../network/roam.md)) | inet | TCP/UDP | 203.0.113.128/26 | 198.51.100.10/32 | 53 |  | [mesh-resolve](../flows/general.md#flow-mesh-resolve) | explicit | [fundament] mesh-resolve any tcp/udp-53 |
| 12 | pass | opt1 ([admin](../network/admin.md)) | inet | UDP | 198.51.100.0/26 | 198.51.100.1/32 | 67 |  | [dhcp-admin-fw](../flows/dhcp.md#flow-dhcp-admin-fw) | implicit dhcp | [fundament] dhcp-admin-fw admin udp-67 |
| 13 | pass | opt2 ([office](../network/office.md)) | inet | UDP | 198.51.100.64/26 | 198.51.100.65/32 | 67 |  | [dhcp-office-fw](../flows/dhcp.md#flow-dhcp-office-fw) | implicit dhcp | [fundament] dhcp-office-fw office udp-67 |
| 14 | pass | opt3 ([guest](../network/guest.md)) | inet | UDP | 198.51.100.128/26 | 198.51.100.129/32 | 67 |  | [dhcp-guest-fw](../flows/dhcp.md#flow-dhcp-guest-fw) | implicit dhcp | [fundament] dhcp-guest-fw guest udp-67 |
| 15 | pass | opt1 ([admin](../network/admin.md)) | inet | ICMP | 198.51.100.0/26 | 198.51.100.1/32 |  | echoreq | [ping-admin-fw](../flows/gateway-echo.md#flow-ping-admin-fw) | implicit gateway-echo | [fundament] ping-admin-fw admin icmp |
| 16 | pass | opt1 ([admin](../network/admin.md)) | inet6 | IPV6-ICMP | 2001:db8:1:10::/64 | 2001:db8:1:10::1/128 |  | echoreq | [ping-admin-fw](../flows/gateway-echo.md#flow-ping-admin-fw) | implicit gateway-echo | [fundament] ping-admin-fw admin icmpv6 |
| 17 | pass | opt2 ([office](../network/office.md)) | inet | ICMP | 198.51.100.64/26 | 198.51.100.65/32 |  | echoreq | [ping-office-fw](../flows/gateway-echo.md#flow-ping-office-fw) | implicit gateway-echo | [fundament] ping-office-fw office icmp |
| 18 | pass | opt2 ([office](../network/office.md)) | inet6 | IPV6-ICMP | 2001:db8:1:20::/64 | 2001:db8:1:20::65/128 |  | echoreq | [ping-office-fw](../flows/gateway-echo.md#flow-ping-office-fw) | implicit gateway-echo | [fundament] ping-office-fw office icmpv6 |
| 19 | pass | opt3 ([guest](../network/guest.md)) | inet | ICMP | 198.51.100.128/26 | 198.51.100.129/32 |  | echoreq | [ping-guest-fw](../flows/gateway-echo.md#flow-ping-guest-fw) | implicit gateway-echo | [fundament] ping-guest-fw guest icmp |
| 20 | pass | opt4 ([remote](../network/remote.md)) | inet | ICMP | 192.0.2.64/26 | 192.0.2.65/32 |  | echoreq | [ping-remote-fw](../flows/gateway-echo.md#flow-ping-remote-fw) | implicit gateway-echo | [fundament] ping-remote-fw remote icmp |
| 21 | pass | enc0 ([roam](../network/roam.md)) | inet | ICMP | 192.0.2.128/27 | 192.0.2.129/32 |  | echoreq | [ping-roam-fw](../flows/gateway-echo.md#flow-ping-roam-fw) | implicit gateway-echo | [fundament] ping-roam-fw roam icmp |
| 22 | pass | opt2 ([office](../network/office.md)) | inet46 | TCP/UDP | dns_zone_cloud_names_hv_7be715be | dns_zone_cloud_names_hv_8d26866a | 53 |  | [dns-zone-cloud-names-hv1](../flows/dns-zone.md#flow-dns-zone-cloud-names-hv1) | implicit dns-zone | [fundament] dns-zone-cloud-names-hv1 office tcp/udp-53 |
| 23 | pass | opt2 ([office](../network/office.md)) | inet46 | TCP/UDP | dns_zone_lab_names_hv1_7be715be | dns_zone_lab_names_hv1_8d26866a | 53 |  | [dns-zone-lab-names-hv1](../flows/dns-zone.md#flow-dns-zone-lab-names-hv1) | implicit dns-zone | [fundament] dns-zone-lab-names-hv1 office tcp/udp-53 |
| 24 | pass | opt4 ([remote](../network/remote.md)) | inet | TCP | 192.0.2.64/26 | 198.51.100.12/32 | 443 |  | [ca-signer-remote](../flows/ca.md#flow-ca-signer-remote) | implicit ca | [fundament] ca-signer-remote remote tcp-443 |
| 25 | pass | enc0 ([roam](../network/roam.md)) | inet | TCP | 192.0.2.128/27 | 198.51.100.12/32 | 443 |  | [ca-signer-roam](../flows/ca.md#flow-ca-signer-roam) | implicit ca | [fundament] ca-signer-roam roam tcp-443 |
| 26 | pass | opt2 ([office](../network/office.md)) | inet46 | TCP | ca_signer_desk1_d9e645c8 | ca_signer_desk1_8d26866a | 443 |  | [ca-signer-desk1](../flows/ca.md#flow-ca-signer-desk1) | implicit ca | [fundament] ca-signer-desk1 office tcp-443 |
| 27 | pass | opt2 ([office](../network/office.md)) | inet46 | TCP | ca_signer_store_7bf68bc5 | ca_signer_store_8d26866a | 443 |  | [ca-signer-store](../flows/ca.md#flow-ca-signer-store) | implicit ca | [fundament] ca-signer-store office tcp-443 |
| 28 | pass | opt2 ([office](../network/office.md)) | inet46 | TCP | syslog_logs_managed_003e0c9b | syslog_logs_managed_7358064a | 514 |  | [syslog-logs-managed](../flows/syslog.md#flow-syslog-logs-managed) | implicit syslog | [fundament] syslog-logs-managed office tcp-514 |
| 29 | pass | opt1 ([admin](../network/admin.md)) | inet | TCP | 198.51.100.10/32 | 192.0.2.74/32 | license_cloud_license_j_2be2a2bb |  | [license-cloud-license-jump](../flows/license.md#flow-license-cloud-license-jump) | implicit license | [fundament] license-cloud-license-jump admin tcp-5053,5054 |
| 30 | pass | opt2 ([office](../network/office.md)) | inet | TCP | 198.51.100.67/32 | 192.0.2.74/32 | license_cloud_license_j_2be2a2bb |  | [license-cloud-license-jump](../flows/license.md#flow-license-cloud-license-jump) | implicit license | [fundament] license-cloud-license-jump office tcp-5053,5054 |
| 31 | pass | opt1 ([admin](../network/admin.md)),opt2 ([office](../network/office.md)),opt3 ([guest](../network/guest.md)),opt4 ([remote](../network/remote.md)),enc0 ([roam](../network/roam.md)) | inet | TCP | 0.0.0.0/0 | 192.0.2.74/32 | forward_cloud_license_a_2be2a2bb |  | [forward-cloud-license-any](../flows/forward-internet.md#flow-forward-cloud-license-any) | implicit forward-internet | [fundament] forward-cloud-license-any any tcp-5053,5054 |
| 32 | pass | wan ([uplink](../network/uplink.md)) | inet | ESP | 0.0.0.0/0 | 192.0.2.194/32 |  |  | [listener-ike](../flows/listener.md#flow-listener-ike) | implicit listener | [fundament] listener-ike uplink esp |
| 33 | pass | wan ([uplink](../network/uplink.md)) | inet | UDP | 0.0.0.0/0 | 192.0.2.194/32 | listener_ike_ports_3793056c |  | [listener-ike](../flows/listener.md#flow-listener-ike) | implicit listener | [fundament] listener-ike uplink udp-500,4500 |
| 34 | pass | opt1 ([admin](../network/admin.md)) | inet46 | any | egress_admin_d59b2664 | not egress_admin_not_1d6eb5c2 |  |  | [egress-admin](../flows/egress.md#flow-egress-admin) | implicit egress | [fundament] egress-admin admin any |
| 35 | pass | opt2 ([office](../network/office.md)) | inet46 | any | egress_office_d3294162 | not egress_office_not_1d6eb5c2 |  |  | [egress-office](../flows/egress.md#flow-egress-office) | implicit egress | [fundament] egress-office office any |
| 36 | pass | opt4 ([remote](../network/remote.md)) | inet | any | 192.0.2.64/26 | not egress_remote_not_86ce9a48 |  |  | [egress-remote](../flows/egress.md#flow-egress-remote) | implicit egress | [fundament] egress-remote remote any |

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
| mesh_ssh_bcf8f164 | network | 198.51.100.10/32, 198.51.100.12/32, 198.51.100.50/32 |
| syslog_logs_managed_003e0c9b | network | 198.51.100.66/32, 198.51.100.67/32, 198.51.100.69/32, 198.51.100.84/32, 2001:db8:1:20::a/128, 2001:db8:1:20::66/128, 2001:db8:1:20::69/128, 2001:db8:1:20::84/128 |
| syslog_logs_managed_7358064a | network | 198.51.100.10/32, 2001:db8:1:10::10/128 |

## Outbound NAT

| # | Interface | Proto | Source | Destination | Item |
|---|---|---|---|---|---|
| 1 | wan ([uplink](../network/uplink.md)) | any | 198.51.100.0/26 | any | [fundament] admin out uplink |
| 2 | wan ([uplink](../network/uplink.md)) | any | 198.51.100.64/26 | any | [fundament] office out uplink |
| 3 | wan ([uplink](../network/uplink.md)) | any | 192.0.2.64/26 | any | [fundament] remote out uplink |
| 4 | opt4 ([remote](../network/remote.md)) | any | 198.51.100.128/26 | 192.0.2.74/32 | [fundament] clients-metrics 198.51.100.128/26 into opt4 |
| 5 | opt4 ([remote](../network/remote.md)) | any | 198.51.100.64/26 | 192.0.2.74/32 | [fundament] clients-metrics 198.51.100.64/26 into opt4 |
| 6 | opt4 ([remote](../network/remote.md)) | any | 198.51.100.67/32 | 192.0.2.74/32 | [fundament] license-cloud-license-jump 198.51.100.67/32 into opt4 |

## Port forwards

| # | Interface | Proto | Source | Address | Port | Target | Target port | Item |
|---|---|---|---|---|---|---|---|---|
| 1 | opt3 ([guest](../network/guest.md)) | tcp | any | 198.51.100.129 | 443 | 198.51.100.129 | 9000 | [fundament] portal-login tcp 443 on guest |
| 2 | opt2 ([office](../network/office.md)) | tcp | any | 198.51.100.129 | 443 | 198.51.100.129 | 9000 | [fundament] portal-login tcp 443 on office |
| 3 | enc0 ([roam](../network/roam.md)) | tcp | any | 198.51.100.129 | 443 | 198.51.100.129 | 9000 | [fundament] portal-login tcp 443 on roam |
<!-- firewall/hv1.md -->
# Firewall: hv1

The inbound rule set of the host [hv1](../hosts/hv1.md) as `policy.flows_to` derives it for
every host firewall (fundament.virt.proxmox_firewall); ICMP stays with the firewall's own defaults where the
renderer has them.

Not enforced: the firewall is off. `policy.lock` holds these rules and a `firewall off` line.

| Flow | Action | Family | Proto | Ports | From | To | Order | Source |
|---|---|---|---|---|---|---|---|---|
| [clients-resolve](../flows/general.md#flow-clients-resolve) | allow | 4 | tcp | 53 | 198.51.100.64/26, 198.51.100.128/26 | 198.51.100.10/32 | normal | explicit |
| [clients-resolve](../flows/general.md#flow-clients-resolve) | allow | 4 | udp | 53 | 198.51.100.64/26, 198.51.100.128/26 | 198.51.100.10/32 | normal | explicit |
| [clients-resolve](../flows/general.md#flow-clients-resolve) | allow | 6 | tcp | 53 | 2001:db8:1:20::/64 | 2001:db8:1:10::10/128 | normal | explicit |
| [clients-resolve](../flows/general.md#flow-clients-resolve) | allow | 6 | udp | 53 | 2001:db8:1:20::/64 | 2001:db8:1:10::10/128 | normal | explicit |
| [clients-time](../flows/general.md#flow-clients-time) | allow | 4 | udp | 123 | 198.51.100.64/26, 198.51.100.128/26 | 198.51.100.10/32 | normal | explicit |
| [clients-time](../flows/general.md#flow-clients-time) | allow | 6 | udp | 123 | 2001:db8:1:20::/64 | 2001:db8:1:10::10/128 | normal | explicit |
| [roam-resolve](../flows/general.md#flow-roam-resolve) | allow | 4 | tcp | 53 | 192.0.2.128/27 | 198.51.100.10/32 | normal | explicit |
| [roam-resolve](../flows/general.md#flow-roam-resolve) | allow | 4 | udp | 53 | 192.0.2.128/27 | 198.51.100.10/32 | normal | explicit |
| [admin-ssh](../flows/general.md#flow-admin-ssh) | allow | 4 | any |  | 198.51.100.0/26 | 198.51.100.10/32 | normal | explicit |
| [admin-ssh](../flows/general.md#flow-admin-ssh) | allow | 6 | any |  | 2001:db8:1:10::/64 | 2001:db8:1:10::10/128 | normal | explicit |
| [mesh-ssh](../flows/general.md#flow-mesh-ssh) | allow | 4 | tcp | 22 | 203.0.113.128/26 | 198.51.100.10/32 | normal | explicit |
| [mesh-resolve](../flows/general.md#flow-mesh-resolve) | allow | 4 | tcp | 53 | 203.0.113.128/26 | 198.51.100.10/32 | normal | explicit |
| [mesh-resolve](../flows/general.md#flow-mesh-resolve) | allow | 4 | udp | 53 | 203.0.113.128/26 | 198.51.100.10/32 | normal | explicit |
| [syslog-logs-managed](../flows/syslog.md#flow-syslog-logs-managed) | allow | 4 | tcp | 514 | 192.0.2.1/32, 192.0.2.2/32, 192.0.2.3/32, 198.51.100.10/32, 198.51.100.12/32, 198.51.100.50/32, 198.51.100.66/32, 198.51.100.67/32, 198.51.100.69/32, 198.51.100.84/32 | 198.51.100.10/32 | normal | implicit syslog |
| [syslog-logs-managed](../flows/syslog.md#flow-syslog-logs-managed) | allow | 6 | tcp | 514 | 2001:db8:1:10::10/128, 2001:db8:1:10::12/128, 2001:db8:1:10::50/128, 2001:db8:1:20::a/128, 2001:db8:1:20::66/128, 2001:db8:1:20::69/128, 2001:db8:1:20::84/128 | 2001:db8:1:10::10/128 | normal | implicit syslog |

## NAT

| Kind | Segment | Match | To |
|---|---|---|---|
| masquerade | [backend](../network/backend.md) | 192.0.2.0/26 | vmbr0 |
<!-- firewall/hv2.md -->
# Firewall: hv2

The inbound rule set of the host [hv2](../hosts/hv2.md) as `policy.flows_to` derives it for
every host firewall (fundament.virt.proxmox_firewall); ICMP stays with the firewall's own defaults where the
renderer has them.

Not enforced: the firewall is off. `policy.lock` holds these rules and a `firewall off` line.

| Flow | Action | Family | Proto | Ports | From | To | Order | Source |
|---|---|---|---|---|---|---|---|---|
| [admin-ssh](../flows/general.md#flow-admin-ssh) | allow | 4 | any |  | 198.51.100.0/26 | 198.51.100.12/32 | normal | explicit |
| [admin-ssh](../flows/general.md#flow-admin-ssh) | allow | 6 | any |  | 2001:db8:1:10::/64 | 2001:db8:1:10::12/128 | normal | explicit |
| [mesh-ssh](../flows/general.md#flow-mesh-ssh) | allow | 4 | tcp | 22 | 203.0.113.128/26 | 198.51.100.12/32 | normal | explicit |
| [dns-zone-cloud-names-hv1](../flows/dns-zone.md#flow-dns-zone-cloud-names-hv1) | allow | 4 | tcp | 53 | 198.51.100.10/32, 198.51.100.69/32 | 198.51.100.12/32 | normal | implicit dns-zone |
| [dns-zone-cloud-names-hv1](../flows/dns-zone.md#flow-dns-zone-cloud-names-hv1) | allow | 4 | udp | 53 | 198.51.100.10/32, 198.51.100.69/32 | 198.51.100.12/32 | normal | implicit dns-zone |
| [dns-zone-cloud-names-hv1](../flows/dns-zone.md#flow-dns-zone-cloud-names-hv1) | allow | 6 | tcp | 53 | 2001:db8:1:10::10/128, 2001:db8:1:20::69/128 | 2001:db8:1:10::12/128 | normal | implicit dns-zone |
| [dns-zone-cloud-names-hv1](../flows/dns-zone.md#flow-dns-zone-cloud-names-hv1) | allow | 6 | udp | 53 | 2001:db8:1:10::10/128, 2001:db8:1:20::69/128 | 2001:db8:1:10::12/128 | normal | implicit dns-zone |
| [dns-zone-lab-names-hv1](../flows/dns-zone.md#flow-dns-zone-lab-names-hv1) | allow | 4 | tcp | 53 | 198.51.100.10/32, 198.51.100.69/32 | 198.51.100.12/32 | normal | implicit dns-zone |
| [dns-zone-lab-names-hv1](../flows/dns-zone.md#flow-dns-zone-lab-names-hv1) | allow | 4 | udp | 53 | 198.51.100.10/32, 198.51.100.69/32 | 198.51.100.12/32 | normal | implicit dns-zone |
| [dns-zone-lab-names-hv1](../flows/dns-zone.md#flow-dns-zone-lab-names-hv1) | allow | 6 | tcp | 53 | 2001:db8:1:10::10/128, 2001:db8:1:20::69/128 | 2001:db8:1:10::12/128 | normal | implicit dns-zone |
| [dns-zone-lab-names-hv1](../flows/dns-zone.md#flow-dns-zone-lab-names-hv1) | allow | 6 | udp | 53 | 2001:db8:1:10::10/128, 2001:db8:1:20::69/128 | 2001:db8:1:10::12/128 | normal | implicit dns-zone |
| [ca-signer-remote](../flows/ca.md#flow-ca-signer-remote) | allow | 4 | tcp | 443 | 192.0.2.64/26 | 198.51.100.12/32 | normal | implicit ca |
| [ca-signer-roam](../flows/ca.md#flow-ca-signer-roam) | allow | 4 | tcp | 443 | 192.0.2.128/27 | 198.51.100.12/32 | normal | implicit ca |
| [ca-signer-desk1](../flows/ca.md#flow-ca-signer-desk1) | allow | 4 | tcp | 443 | 198.51.100.84/32 | 198.51.100.12/32 | normal | implicit ca |
| [ca-signer-desk1](../flows/ca.md#flow-ca-signer-desk1) | allow | 6 | tcp | 443 | 2001:db8:1:20::84/128 | 2001:db8:1:10::12/128 | normal | implicit ca |
| [ca-signer-store](../flows/ca.md#flow-ca-signer-store) | allow | 4 | tcp | 443 | 198.51.100.10/32, 198.51.100.66/32 | 198.51.100.12/32 | normal | implicit ca |
| [ca-signer-store](../flows/ca.md#flow-ca-signer-store) | allow | 6 | tcp | 443 | 2001:db8:1:20::66/128 | 2001:db8:1:10::12/128 | normal | implicit ca |
<!-- firewall/jump.md -->
# Firewall: jump

The inbound rule set of the host [jump](../hosts/jump.md) as `policy.flows_to` derives it for
every host firewall (fundament.virt.lxc_container); ICMP stays with the firewall's own defaults where the
renderer has them.

No flow reaches this host.
<!-- firewall/quorum.md -->
# Firewall: quorum

The inbound rule set of the host [quorum](../hosts/quorum.md) as `policy.flows_to` derives it for
every host firewall (fundament.virt.lxc_container); ICMP stays with the firewall's own defaults where the
renderer has them.

| Flow | Action | Family | Proto | Ports | From | To | Order | Source |
|---|---|---|---|---|---|---|---|---|
| [admin-ssh](../flows/general.md#flow-admin-ssh) | allow | 4 | any |  | 198.51.100.0/26 | 198.51.100.50/32 | normal | explicit |
| [admin-ssh](../flows/general.md#flow-admin-ssh) | allow | 6 | any |  | 2001:db8:1:10::/64 | 2001:db8:1:10::50/128 | normal | explicit |
| [mesh-ssh](../flows/general.md#flow-mesh-ssh) | allow | 4 | tcp | 22 | 203.0.113.128/26 | 198.51.100.50/32 | normal | explicit |
<!-- firewall/store.md -->
# Firewall: store

The inbound rule set of the host [store](../hosts/store.md) as `policy.flows_to` derives it for
every host firewall (fundament.virt.lxc_container); ICMP stays with the firewall's own defaults where the
renderer has them.

| Flow | Action | Family | Proto | Ports | From | To | Order | Source |
|---|---|---|---|---|---|---|---|---|
| [roam-files](../flows/general.md#flow-roam-files) | allow | 4 | tcp | 445 | 192.0.2.128/27 | 198.51.100.66/32 | normal | explicit |
| [share-family](../flows/share.md#flow-share-family) | allow | 4 | tcp | 445 | 198.51.100.64/26 | 198.51.100.66/32 | normal | implicit share |
| [share-family](../flows/share.md#flow-share-family) | allow | 6 | tcp | 445 | 2001:db8:1:20::/64 | 2001:db8:1:20::66/128 | normal | implicit share |
| [share-family-nfs](../flows/share.md#flow-share-family-nfs) | allow | 4 | tcp | 2049 | 198.51.100.64/26 | 198.51.100.66/32 | normal | implicit share |
| [share-family-nfs](../flows/share.md#flow-share-family-nfs) | allow | 6 | tcp | 2049 | 2001:db8:1:20::/64 | 2001:db8:1:20::66/128 | normal | implicit share |
