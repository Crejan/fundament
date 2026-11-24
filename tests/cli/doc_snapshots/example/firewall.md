<!-- firewall/anchor1.md -->
# Firewall: anchor1

The host's inbound rule set as `policy.flows_to` derives it for every host firewall
(fundament.linux.ufw_base); ICMP stays with the firewall's own defaults where the renderer has them.

| Flow | Action | Family | Proto | Ports | From | To | Order |
|---|---|---|---|---|---|---|---|
| visitors-not-admin | deny | 4 | any |  | 192.0.2.128/26 | 192.0.2.20/32 | early |
| manage | allow | 4 | any |  | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.20/32 | normal |
| manage | allow | 6 | any |  | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:10::20/128 | normal |
| scrape | allow | 4 | tcp | 9100 | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.20/32, 198.51.100.65/32 | normal |
| scrape | allow | 6 | tcp | 9100 | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:10::20/128 | normal |
| admin-ssh | allow | 4 | any |  | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.20/32 | normal |
| admin-ssh | allow | 6 | any |  | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:10::20/128 | normal |
| scrape-store-node-metrics | allow | 4 | tcp | 9100 | 192.0.2.10/32, 192.0.2.66/32 | 192.0.2.20/32 | normal |
| scrape-store-node-metrics | allow | 6 | tcp | 9100 | 2001:db8:0:20::66/128 | 2001:db8:0:10::20/128 | normal |
| command-anchor-sync-anchor1-spoke1 | allow | 4 | tcp | 22 | 198.51.100.66/32, 198.51.100.138/32 | 192.0.2.20/32, 198.51.100.65/32 | normal |
| command-anchor-sync-anchor1-spoke1 | allow | 6 | tcp | 22 | 2001:db8:0:40::138/128 | 2001:db8:0:10::20/128 | normal |
| command-diag-agent-anchor1 | allow | 4 | tcp | 22 | 192.0.2.0/26 | 192.0.2.20/32, 198.51.100.65/32 | normal |
| command-diag-agent-anchor1 | allow | 6 | tcp | 22 | 2001:db8:0:10::/64 | 2001:db8:0:10::20/128 | normal |
<!-- firewall/desk1.md -->
# Firewall: desk1

The host's inbound rule set as `policy.flows_to` derives it for every host firewall
(fundament.linux.ufw_base); ICMP stays with the firewall's own defaults where the renderer has them.

| Flow | Action | Family | Proto | Ports | Interface | From | To | Order |
|---|---|---|---|---|---|---|---|---|
| scrape | allow | 4 | tcp | 9100 |  | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.84/32 | normal |
| scrape | allow | 6 | tcp | 9100 |  | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:20::84/128 | normal |
| fieldbus | allow | 4 | any |  | fb0 | 192.0.2.10/32, 192.0.2.69/32, 198.51.100.1/32 |  | normal |
| fieldbus | allow | 6 | any |  | fb0 | 2001:db8:0:10::10/128, 2001:db8:0:20::69/128 |  | normal |
| visitors-demo | allow | 4 | tcp | 8443 |  | 192.0.2.128/26 | 192.0.2.84/32 | normal |
| scrape-store-node-metrics | allow | 4 | tcp | 9100 |  | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.84/32 | normal |
| scrape-store-node-metrics | allow | 6 | tcp | 9100 |  | 2001:db8:0:20::66/128 | 2001:db8:0:20::84/128 | normal |
| command-diag-agent-desk1 | allow | 4 | tcp | 22 |  | 192.0.2.0/26 | 192.0.2.84/32 | normal |
| command-diag-agent-desk1 | allow | 6 | tcp | 22 |  | 2001:db8:0:10::/64 | 2001:db8:0:20::84/128 | normal |
<!-- firewall/dir1.md -->
# Firewall: dir1

The host's inbound rule set as `policy.flows_to` derives it for every host firewall
(the host's own renderer); ICMP stays with the firewall's own defaults where the renderer has them.

| Flow | Action | Family | Proto | Ports | From | To | Order |
|---|---|---|---|---|---|---|---|
| scrape | allow | 4 | tcp | 9100 | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.68/32 | normal |
| scrape | allow | 6 | tcp | 9100 | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:20::68/128 | normal |
| visitors-demo | allow | 4 | tcp | 8443 | 192.0.2.128/26 | 192.0.2.68/32 | normal |
| scrape-store-node-metrics | allow | 4 | tcp | 9100 | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.68/32 | normal |
| scrape-store-node-metrics | allow | 6 | tcp | 9100 | 2001:db8:0:20::66/128 | 2001:db8:0:20::68/128 | normal |
| scrape-store-directory | allow | 4 | tcp | 9105 | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.68/32 | normal |
| scrape-store-directory | allow | 6 | tcp | 9105 | 2001:db8:0:20::66/128 | 2001:db8:0:20::68/128 | normal |
| command-diag-agent-dir1 | allow | 4 | tcp | 22 | 192.0.2.0/26 | 192.0.2.68/32 | normal |
| command-diag-agent-dir1 | allow | 6 | tcp | 22 | 2001:db8:0:10::/64 | 2001:db8:0:20::68/128 | normal |
| idp-federation | allow | 4 | tcp | 636 | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.68/32 | normal |
| idp-federation | allow | 6 | tcp | 636 | 2001:db8:0:20::66/128 | 2001:db8:0:20::68/128 | normal |
<!-- firewall/fw.md -->
# Firewall: fw

The appliance's plan as its converge derives it (`fundament.network.opnsense_converge`):
rules in sequence, first match wins.

Inactive: trust: inactive: no site CA; ipsec: inactive: no site CA

## Rules

| # | Action | Interface | Family | Proto | Source | Destination | Port | ICMP | Log | Item |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | block | opt3 (guest) | inet | any | 192.0.2.128/26 | 192.0.2.0/26 |  |  | log | [fundament] visitors-not-admin guest any |
| 2 | block | opt3 (guest) | inet46 | any | visitors_not_partner_16e00420 | visitors_not_partner_ecc80801 |  |  | log | [fundament] visitors-not-partner guest any |
| 3 | block | opt3 (guest) | inet | any | 192.0.2.128/26 | visitors_not_tracker_38d1d7ec |  |  |  | [fundament] visitors-not-tracker guest any |
| 4 | pass | opt4 (remote) | inet46 | any | manage_8ece0a6c | manage_6b8e326e |  |  |  | [fundament] manage remote any |
| 5 | pass | opt3 (guest) | inet | ICMP | 192.0.2.128/26 | 192.0.2.67/32 |  |  | log | [fundament] visitors-to-bastion guest icmp |
| 6 | pass | opt3 (guest) | inet | TCP | 192.0.2.128/26 | 192.0.2.67/32 | 22 |  | log | [fundament] visitors-to-bastion guest tcp-22 |
| 7 | pass | opt1 (admin) | inet46 | TCP | staff_to_files_6b8e326e | staff_to_files_30869ebe | 2049 |  |  | [fundament] staff-to-files admin tcp-2049 |
| 8 | pass | opt4 (remote) | inet46 | TCP | staff_to_files_8ece0a6c | staff_to_files_30869ebe | 2049 |  |  | [fundament] staff-to-files remote tcp-2049 |
| 9 | pass | opt1 (admin) | inet46 | TCP | scrape_6b8e326e | scrape_bbf73533 | 9100 |  |  | [fundament] scrape admin tcp-9100 |
| 10 | pass | opt4 (remote) | inet46 | TCP | scrape_8ece0a6c | scrape_d3147361 | 9100 |  |  | [fundament] scrape remote tcp-9100 |
| 11 | pass | opt1 (admin) | inet46 | any | admin_updates_6b8e326e | not admin_updates_not_ee0cd4d3 |  |  |  | [fundament] admin-updates admin any |
| 12 | pass | opt1 (admin) | inet | ICMP | 192.0.2.0/26 | 192.0.2.67/32 |  | echoreq |  | [fundament] ping-wiki admin icmp |
| 13 | pass | opt1 (admin) | inet46 | TCP | ping_wiki_6b8e326e | ping_wiki_0630b206 | 8443 |  |  | [fundament] ping-wiki admin tcp-8443 |
| 14 | pass | opt4 (remote) | inet | ICMP | 198.51.100.128/26 | 192.0.2.67/32 |  | echoreq |  | [fundament] ping-wiki remote icmp |
| 15 | pass | opt4 (remote) | inet46 | TCP | ping_wiki_8ece0a6c | ping_wiki_0630b206 | 8443 |  |  | [fundament] ping-wiki remote tcp-8443 |
| 16 | pass | opt4 (remote) | inet46 | any | admin_ssh_8ece0a6c | admin_ssh_6b8e326e |  |  |  | [fundament] admin-ssh remote any |
| 17 | pass | opt1 (admin) | inet | ICMP | 192.0.2.0/26 | 192.0.2.67/32 |  |  |  | [fundament] admin-bastion admin icmp |
| 18 | pass | opt1 (admin) | inet46 | TCP | admin_bastion_6b8e326e | admin_bastion_0630b206 | 22 |  |  | [fundament] admin-bastion admin tcp-22 |
| 19 | pass | opt1 (admin) | inet6 | IPV6-ICMP | 2001:db8:0:10::/64 | 2001:db8:0:20::a/128 |  |  |  | [fundament] admin-bastion admin icmpv6 |
| 20 | pass | opt4 (remote) | inet | ICMP | 198.51.100.128/26 | 192.0.2.67/32 |  |  |  | [fundament] admin-bastion remote icmp |
| 21 | pass | opt4 (remote) | inet46 | TCP | admin_bastion_8ece0a6c | admin_bastion_0630b206 | 22 |  |  | [fundament] admin-bastion remote tcp-22 |
| 22 | pass | opt4 (remote) | inet6 | IPV6-ICMP | 2001:db8:0:40::/64 | 2001:db8:0:20::a/128 |  |  |  | [fundament] admin-bastion remote icmpv6 |
| 23 | pass | opt3 (guest) | inet | UDP | 192.0.2.128/26 | visitors_time_b40acbc9 | 123 |  |  | [fundament] visitors-time guest udp-123 |
| 24 | pass | opt1 (admin) | inet46 | any | operators_office_6b8e326e | operators_office_522db19a |  |  |  | [fundament] operators-office admin any |
| 25 | pass | opt4 (remote) | inet46 | any | operators_office_8ece0a6c | operators_office_522db19a |  |  |  | [fundament] operators-office remote any |
| 26 | pass | opt3 (guest) | inet | TCP | 192.0.2.128/26 | 192.0.2.64/26 | 8443 |  |  | [fundament] visitors-demo guest tcp-8443 |
| 27 | pass | opt2 (office) | inet | UDP | 192.0.2.64/26 | 224.0.0.251/32 | 5353 |  |  | [fundament] mdns-office office udp-5353 |
| 28 | pass | opt2 (office) | inet46 | TCP | office_mirror_522db19a | office_mirror_87f81c02 | 443 |  |  | [fundament] office-mirror office tcp-443 |
| 29 | pass | wan (uplink) | inet | UDP | 0.0.0.0/0 | 198.51.100.194/32 | 51820 |  |  | [fundament] wg-in uplink udp-51820 |
| 30 | pass | opt2 (office) | inet | TCP | 192.0.2.64/26 | 192.0.2.10/32 | 16514 |  |  | [fundament] office-logs office tcp-16514 |
| 31 | pass | opt3 (guest) | inet | ICMP | __captiveportal_zone_0 | 192.0.2.67/32 |  | echoreq |  | [fundament] portal-wiki guest icmp |
| 32 | pass | opt3 (guest) | inet | TCP | __captiveportal_zone_0 | 192.0.2.67/32 | 8443 |  |  | [fundament] portal-wiki guest tcp-8443 |
| 33 | pass | opt1 (admin) | inet | UDP | 192.0.2.0/26 | 192.0.2.1/32 | 67 |  |  | [fundament] dhcp-admin-fw admin udp-67 |
| 34 | pass | opt2 (office) | inet | UDP | 192.0.2.64/26 | 192.0.2.65/32 | 67 |  |  | [fundament] dhcp-office-fw office udp-67 |
| 35 | pass | opt2 (office) | inet46 | TCP/UDP | dns_office_fw_522db19a | dns_office_fw_001f13e9 | 53 |  |  | [fundament] dns-office-fw office tcp/udp-53 |
| 36 | pass | opt2 (office) | inet46 | UDP | ntp_office_fw_522db19a | ntp_office_fw_001f13e9 | 123 |  |  | [fundament] ntp-office-fw office udp-123 |
| 37 | pass | opt3 (guest) | inet | UDP | 192.0.2.128/26 | 192.0.2.129/32 | 67 |  |  | [fundament] dhcp-guest-fw guest udp-67 |
| 38 | pass | opt3 (guest) | inet | TCP/UDP | 192.0.2.128/26 | 192.0.2.129/32 | 53 |  |  | [fundament] dns-guest-fw guest tcp/udp-53 |
| 39 | pass | opt1 (admin) | inet | ICMP | 192.0.2.0/26 | 192.0.2.1/32 |  | echoreq |  | [fundament] ping-admin-fw admin icmp |
| 40 | pass | opt1 (admin) | inet6 | IPV6-ICMP | 2001:db8:0:10::/64 | 2001:db8:0:10::1/128 |  | echoreq |  | [fundament] ping-admin-fw admin icmpv6 |
| 41 | pass | opt2 (office) | inet | ICMP | 192.0.2.64/26 | 192.0.2.65/32 |  | echoreq |  | [fundament] ping-office-fw office icmp |
| 42 | pass | opt2 (office) | inet6 | IPV6-ICMP | 2001:db8:0:20::/64 | 2001:db8:0:20::65/128 |  | echoreq |  | [fundament] ping-office-fw office icmpv6 |
| 43 | pass | opt3 (guest) | inet | ICMP | 192.0.2.128/26 | 192.0.2.129/32 |  | echoreq |  | [fundament] ping-guest-fw guest icmp |
| 44 | pass | opt4 (remote) | inet | ICMP | 198.51.100.128/26 | 198.51.100.129/32 |  | echoreq |  | [fundament] ping-remote-fw remote icmp |
| 45 | pass | opt4 (remote) | inet6 | IPV6-ICMP | 2001:db8:0:40::/64 | 2001:db8:0:40::129/128 |  | echoreq |  | [fundament] ping-remote-fw remote icmpv6 |
| 46 | pass | opt2 (office) | inet46 | TCP | scrape_store_node_metri_30869ebe | scrape_store_node_metri_eda871fc | 9100 |  |  | [fundament] scrape-store-node-metrics office tcp-9100 |
| 47 | pass | opt1 (admin) | inet46 | TCP | command_cert_push_spoke_abf77250 | command_cert_push_spoke_825a8a86 | 22 |  |  | [fundament] command-cert-push-spoke1-acme1 admin tcp-22 |
| 48 | pass | opt4 (remote) | inet46 | TCP | command_anchor_sync_anc_825a8a86 | command_anchor_sync_anc_a61ba924 | 22 |  |  | [fundament] command-anchor-sync-anchor1-spoke1 remote tcp-22 |
| 49 | pass | opt1 (admin) | inet46 | TCP | command_diag_agent_desk_6b8e326e | command_diag_agent_desk_3a2100ad | 22 |  |  | [fundament] command-diag-agent-desk1 admin tcp-22 |
| 50 | pass | opt1 (admin) | inet46 | TCP | command_diag_agent_dir1_6b8e326e | command_diag_agent_dir1_d5cbf3b4 | 22 |  |  | [fundament] command-diag-agent-dir1 admin tcp-22 |
| 51 | pass | opt1 (admin) | inet46 | TCP | command_diag_agent_hv1_6b8e326e | command_diag_agent_hv1_b3795dec | 22 |  |  | [fundament] command-diag-agent-hv1 admin tcp-22 |
| 52 | pass | opt1 (admin) | inet46 | TCP | command_diag_agent_spok_6b8e326e | command_diag_agent_spok_825a8a86 | 22 |  |  | [fundament] command-diag-agent-spoke1 admin tcp-22 |
| 53 | pass | opt1 (admin) | inet46 | TCP | command_diag_agent_stor_6b8e326e | command_diag_agent_stor_30869ebe | 22 |  |  | [fundament] command-diag-agent-store admin tcp-22 |
| 54 | pass | opt2 (office) | inet46 | any | egress_office_522db19a | not egress_office_not_ee0cd4d3 |  |  |  | [fundament] egress-office office any |
| 55 | pass | opt3 (guest) | inet | any | 192.0.2.128/26 | not egress_guest_not_67b5ee58 |  |  |  | [fundament] egress-guest guest any |

## Aliases

| Alias | Type | Content |
|---|---|---|
| admin_bastion_0630b206 | network | 192.0.2.67/32, 2001:db8:0:20::a/128 |
| admin_bastion_6b8e326e | network | 192.0.2.0/26, 2001:db8:0:10::/64 |
| admin_bastion_8ece0a6c | network | 198.51.100.128/26, 2001:db8:0:40::/64 |
| admin_ssh_6b8e326e | network | 192.0.2.0/26, 2001:db8:0:10::/64 |
| admin_ssh_8ece0a6c | network | 198.51.100.128/26, 2001:db8:0:40::/64 |
| admin_updates_6b8e326e | network | 192.0.2.0/26, 2001:db8:0:10::/64 |
| admin_updates_f3c44c60 | network | 0.0.0.0/0, ::/0 |
| admin_updates_not_ee0cd4d3 | network | 192.0.2.0/26, 192.0.2.64/26, 192.0.2.128/26, 198.51.100.0/26, 198.51.100.64/27, 198.51.100.128/26, 198.51.100.192/28, 2001:db8:0:10::/64, 2001:db8:0:20::/64, 2001:db8:0:40::/64 |
| command_anchor_sync_anc_825a8a86 | network | 198.51.100.138/32, 2001:db8:0:40::138/128 |
| command_anchor_sync_anc_a61ba924 | network | 192.0.2.20/32, 2001:db8:0:10::20/128 |
| command_cert_push_spoke_825a8a86 | network | 198.51.100.138/32, 2001:db8:0:40::138/128 |
| command_cert_push_spoke_abf77250 | network | 192.0.2.42/32, 2001:db8:0:10::42/128 |
| command_diag_agent_desk_3a2100ad | network | 192.0.2.84/32, 2001:db8:0:20::84/128 |
| command_diag_agent_desk_6b8e326e | network | 192.0.2.0/26, 2001:db8:0:10::/64 |
| command_diag_agent_dir1_6b8e326e | network | 192.0.2.0/26, 2001:db8:0:10::/64 |
| command_diag_agent_dir1_d5cbf3b4 | network | 192.0.2.68/32, 2001:db8:0:20::68/128 |
| command_diag_agent_hv1_6b8e326e | network | 192.0.2.0/26, 2001:db8:0:10::/64 |
| command_diag_agent_hv1_b3795dec | network | 192.0.2.69/32, 2001:db8:0:20::69/128 |
| command_diag_agent_spok_6b8e326e | network | 192.0.2.0/26, 2001:db8:0:10::/64 |
| command_diag_agent_spok_825a8a86 | network | 198.51.100.138/32, 2001:db8:0:40::138/128 |
| command_diag_agent_stor_30869ebe | network | 192.0.2.66/32, 2001:db8:0:20::66/128 |
| command_diag_agent_stor_6b8e326e | network | 192.0.2.0/26, 2001:db8:0:10::/64 |
| dns_office_fw_001f13e9 | network | 192.0.2.65/32, 2001:db8:0:20::65/128 |
| dns_office_fw_522db19a | network | 192.0.2.64/26, 2001:db8:0:20::/64 |
| egress_guest_not_67b5ee58 | network | 192.0.2.0/26, 192.0.2.64/26, 192.0.2.128/26, 198.51.100.0/26, 198.51.100.64/27, 198.51.100.128/26, 198.51.100.192/28 |
| egress_office_522db19a | network | 192.0.2.64/26, 2001:db8:0:20::/64 |
| egress_office_f3c44c60 | network | 0.0.0.0/0, ::/0 |
| egress_office_not_ee0cd4d3 | network | 192.0.2.0/26, 192.0.2.64/26, 192.0.2.128/26, 198.51.100.0/26, 198.51.100.64/27, 198.51.100.128/26, 198.51.100.192/28, 2001:db8:0:10::/64, 2001:db8:0:20::/64, 2001:db8:0:40::/64 |
| manage_6b8e326e | network | 192.0.2.0/26, 2001:db8:0:10::/64 |
| manage_8ece0a6c | network | 198.51.100.128/26, 2001:db8:0:40::/64 |
| ntp_office_fw_001f13e9 | network | 192.0.2.65/32, 2001:db8:0:20::65/128 |
| ntp_office_fw_522db19a | network | 192.0.2.64/26, 2001:db8:0:20::/64 |
| office_mirror_522db19a | network | 192.0.2.64/26, 2001:db8:0:20::/64 |
| office_mirror_87f81c02 | host | mirror.example.org |
| operators_office_522db19a | network | 192.0.2.64/26, 2001:db8:0:20::/64 |
| operators_office_6b8e326e | network | 192.0.2.0/26, 2001:db8:0:10::/64 |
| operators_office_8ece0a6c | network | 198.51.100.128/26, 2001:db8:0:40::/64 |
| ping_wiki_0630b206 | network | 192.0.2.67/32, 2001:db8:0:20::a/128 |
| ping_wiki_6b8e326e | network | 192.0.2.0/26, 2001:db8:0:10::/64 |
| ping_wiki_8ece0a6c | network | 198.51.100.128/26, 2001:db8:0:40::/64 |
| scrape_6b8e326e | network | 192.0.2.0/26, 2001:db8:0:10::/64 |
| scrape_8ece0a6c | network | 198.51.100.128/26, 2001:db8:0:40::/64 |
| scrape_bbf73533 | network | 192.0.2.66/32, 192.0.2.67/32, 192.0.2.68/32, 192.0.2.69/32, 192.0.2.84/32, 198.51.100.138/32, 2001:db8:0:20::a/128, 2001:db8:0:20::66/128, 2001:db8:0:20::68/128, 2001:db8:0:20::69/128, 2001:db8:0:20::84/128, 2001:db8:0:40::138/128 |
| scrape_d3147361 | network | 192.0.2.10/32, 192.0.2.20/32, 192.0.2.66/32, 192.0.2.67/32, 192.0.2.68/32, 192.0.2.69/32, 192.0.2.84/32, 2001:db8:0:10::10/128, 2001:db8:0:10::20/128, 2001:db8:0:20::a/128, 2001:db8:0:20::66/128, 2001:db8:0:20::68/128, 2001:db8:0:20::69/128, 2001:db8:0:20::84/128 |
| scrape_store_node_metri_30869ebe | network | 192.0.2.66/32, 2001:db8:0:20::66/128 |
| scrape_store_node_metri_eda871fc | network | 192.0.2.10/32, 192.0.2.20/32, 198.51.100.138/32, 2001:db8:0:10::10/128, 2001:db8:0:10::20/128, 2001:db8:0:40::138/128 |
| staff_to_files_30869ebe | network | 192.0.2.66/32, 2001:db8:0:20::66/128 |
| staff_to_files_6b8e326e | network | 192.0.2.0/26, 2001:db8:0:10::/64 |
| staff_to_files_8ece0a6c | network | 198.51.100.128/26, 2001:db8:0:40::/64 |
| visitors_not_partner_16e00420 | network | 192.0.2.128/26, ::/0 |
| visitors_not_partner_ecc80801 | network | 203.0.113.128/25, 2001:db8:ff::/48 |
| visitors_not_tracker_38d1d7ec | host | tracker.example.net |
| visitors_time_b40acbc9 | network | 192.0.2.1/32, 192.0.2.65/32 |

## Outbound NAT

| # | Interface | Proto | Source | Destination | Port | Item |
|---|---|---|---|---|---|---|
| 1 | wan (uplink) | any | 192.0.2.0/26 | any |  | [fundament] admin out uplink |
| 2 | wan (uplink) | any | 192.0.2.64/26 | any |  | [fundament] office out uplink |
| 3 | wan (uplink) | any | 192.0.2.128/26 | any |  | [fundament] guest out uplink |
| 4 | opt4 (remote) | TCP | 203.0.113.128/25 | 198.51.100.138 | 8080 | [fundament] pages tcp 8080 into opt4 |

## Port forwards

| # | Interface | Proto | Source | Address | Port | Target | Target port | Item |
|---|---|---|---|---|---|---|---|---|
| 1 | wan (uplink) | tcp | any | 198.51.100.194 | 443 | 192.0.2.67 | 443 | [fundament] proxy tcp 443 |
| 2 | wan (uplink) | tcp | 203.0.113.128/25 | 198.51.100.194 | 8080 | 198.51.100.138 | 8080 | [fundament] pages tcp 8080 |
<!-- firewall/hv1.md -->
# Firewall: hv1

The host's inbound rule set as `policy.flows_to` derives it for every host firewall
(the host's own renderer); ICMP stays with the firewall's own defaults where the renderer has them.

| Flow | Action | Family | Proto | Ports | From | To | Order |
|---|---|---|---|---|---|---|---|
| visitors-not-admin | deny | 4 | any |  | 192.0.2.128/26 | 192.0.2.10/32 | early |
| manage | allow | 4 | any |  | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.10/32 | normal |
| manage | allow | 6 | any |  | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:10::10/128 | normal |
| scrape | allow | 4 | tcp | 9100 | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.10/32, 192.0.2.69/32, 198.51.100.1/32 | normal |
| scrape | allow | 6 | tcp | 9100 | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:10::10/128, 2001:db8:0:20::69/128 | normal |
| admin-ssh | allow | 4 | any |  | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.10/32 | normal |
| admin-ssh | allow | 6 | any |  | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:10::10/128 | normal |
| visitors-demo | allow | 4 | tcp | 8443 | 192.0.2.128/26 | 192.0.2.69/32 | normal |
| scrape-store-node-metrics | allow | 4 | tcp | 9100 | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.10/32, 192.0.2.69/32 | normal |
| scrape-store-node-metrics | allow | 6 | tcp | 9100 | 2001:db8:0:20::66/128 | 2001:db8:0:10::10/128, 2001:db8:0:20::69/128 | normal |
| command-diag-agent-hv1 | allow | 4 | tcp | 22 | 192.0.2.0/26 | 192.0.2.10/32, 192.0.2.69/32, 198.51.100.1/32 | normal |
| command-diag-agent-hv1 | allow | 6 | tcp | 22 | 2001:db8:0:10::/64 | 2001:db8:0:10::10/128, 2001:db8:0:20::69/128 | normal |

## NAT

| Kind | Segment | Match | To |
|---|---|---|---|
| masquerade | backend | 198.51.100.0/26 | vmbr0 |
| dnat | admin | 192.0.2.10 tcp/16514 | 192.0.2.66:6514 |
<!-- firewall/jump.md -->
# Firewall: jump

The host's inbound rule set as `policy.flows_to` derives it for every host firewall
(the host's own renderer); ICMP stays with the firewall's own defaults where the renderer has them.

| Flow | Action | Family | Proto | Ports | From | To | Order |
|---|---|---|---|---|---|---|---|
| visitors-to-bastion | allow | 4 | icmp |  | 192.0.2.128/26 | 192.0.2.67/32 | normal |
| visitors-to-bastion | allow | 4 | tcp | 22 | 192.0.2.128/26 | 192.0.2.67/32 | normal |
| scrape | allow | 4 | tcp | 9100 | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.67/32, 198.51.100.3/32 | normal |
| scrape | allow | 6 | tcp | 9100 | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:20::a/128 | normal |
| ping-wiki | allow | 4 | icmp |  | 192.0.2.0/26, 192.0.2.64/26, 198.51.100.128/26 | 192.0.2.67/32 | normal |
| ping-wiki | allow | 4 | tcp | 8443 | 192.0.2.0/26, 192.0.2.64/26, 198.51.100.128/26 | 192.0.2.67/32 | normal |
| ping-wiki | allow | 6 | tcp | 8443 | 2001:db8:0:10::/64, 2001:db8:0:20::/64, 2001:db8:0:40::/64 | 2001:db8:0:20::a/128 | normal |
| admin-bastion | allow | 4 | icmp |  | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.67/32 | normal |
| admin-bastion | allow | 4 | tcp | 22 | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.67/32 | normal |
| admin-bastion | allow | 6 | icmpv6 |  | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:20::a/128 | normal |
| admin-bastion | allow | 6 | tcp | 22 | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:20::a/128 | normal |
| nodes-to-wiki | allow | 4 | icmp |  | 198.51.100.64/27 | 192.0.2.67/32 | normal |
| nodes-to-wiki | allow | 4 | tcp | 8443 | 198.51.100.64/27 | 192.0.2.67/32 | normal |
| visitors-demo | allow | 4 | tcp | 8443 | 192.0.2.128/26 | 192.0.2.67/32 | normal |
| scrape-store-node-metrics | allow | 4 | tcp | 9100 | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.67/32 | normal |
| scrape-store-node-metrics | allow | 6 | tcp | 9100 | 2001:db8:0:20::66/128 | 2001:db8:0:20::a/128 | normal |
| oidc-handbook | allow | 4 | tcp | 443 | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.67/32 | normal |
| oidc-handbook | allow | 6 | tcp | 443 | 2001:db8:0:20::66/128 | 2001:db8:0:20::a/128 | normal |
<!-- firewall/spoke1.md -->
# Firewall: spoke1

The host's inbound rule set as `policy.flows_to` derives it for every host firewall
(fundament.linux.ufw_base); ICMP stays with the firewall's own defaults where the renderer has them.

| Flow | Action | Family | Proto | Ports | From | To | Order |
|---|---|---|---|---|---|---|---|
| scrape | allow | 4 | tcp | 9100 | 192.0.2.0/26, 198.51.100.128/26 | 198.51.100.66/32, 198.51.100.138/32 | normal |
| scrape | allow | 6 | tcp | 9100 | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:40::138/128 | normal |
| partner-pages | allow | 4 | tcp | 8080 | 203.0.113.128/25 | 198.51.100.138/32 | normal |
| partner-pages | allow | 6 | tcp | 8080 | 2001:db8:ff::/48 | 2001:db8:0:40::138/128 | normal |
| scrape-store-node-metrics | allow | 4 | tcp | 9100 | 192.0.2.10/32, 192.0.2.66/32 | 198.51.100.138/32 | normal |
| scrape-store-node-metrics | allow | 6 | tcp | 9100 | 2001:db8:0:20::66/128 | 2001:db8:0:40::138/128 | normal |
| command-cert-push-spoke1-acme1 | allow | 4 | tcp | 22 | 192.0.2.42/32 | 198.51.100.66/32, 198.51.100.138/32 | normal |
| command-cert-push-spoke1-acme1 | allow | 6 | tcp | 22 | 2001:db8:0:10::42/128 | 2001:db8:0:40::138/128 | normal |
| command-diag-agent-spoke1 | allow | 4 | tcp | 22 | 192.0.2.0/26 | 198.51.100.66/32, 198.51.100.138/32 | normal |
| command-diag-agent-spoke1 | allow | 6 | tcp | 22 | 2001:db8:0:10::/64 | 2001:db8:0:40::138/128 | normal |
<!-- firewall/store.md -->
# Firewall: store

The host's inbound rule set as `policy.flows_to` derives it for every host firewall
(the host's own renderer); ICMP stays with the firewall's own defaults where the renderer has them.

| Flow | Action | Family | Proto | Ports | From | To | Order |
|---|---|---|---|---|---|---|---|
| staff-to-files | allow | 4 | tcp | 2049 | 192.0.2.0/26, 192.0.2.64/26, 198.51.100.128/26 | 192.0.2.66/32 | normal |
| staff-to-files | allow | 6 | tcp | 2049 | 2001:db8:0:10::/64, 2001:db8:0:20::/64, 2001:db8:0:40::/64 | 2001:db8:0:20::66/128 | normal |
| scrape | allow | 4 | tcp | 9100 | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.66/32, 198.51.100.2/32 | normal |
| scrape | allow | 6 | tcp | 9100 | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:20::66/128 | normal |
| visitors-demo | allow | 4 | tcp | 8443 | 192.0.2.128/26 | 192.0.2.66/32 | normal |
| office-logs | allow | 4 | tcp | 514 | 192.0.2.64/26 | 192.0.2.66/32 | normal |
| office-logs | allow | 4 | tcp | 6514 | 192.0.2.64/26 | 192.0.2.66/32 | normal |
| office-logs | allow | 6 | tcp | 514 | 2001:db8:0:20::/64 | 2001:db8:0:20::66/128 | normal |
| office-logs | allow | 6 | tcp | 6514 | 2001:db8:0:20::/64 | 2001:db8:0:20::66/128 | normal |
| scrape-store-node-metrics | allow | 4 | tcp | 9100 | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.66/32 | normal |
| scrape-store-node-metrics | allow | 6 | tcp | 9100 | 2001:db8:0:20::66/128 | 2001:db8:0:20::66/128 | normal |
| scrape-store-metrics | allow | 4 | tcp | 9090 | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.66/32 | normal |
| scrape-store-metrics | allow | 6 | tcp | 9090 | 2001:db8:0:20::66/128 | 2001:db8:0:20::66/128 | normal |
| command-diag-agent-store | allow | 4 | tcp | 22 | 192.0.2.0/26 | 192.0.2.66/32, 198.51.100.2/32 | normal |
| command-diag-agent-store | allow | 6 | tcp | 22 | 2001:db8:0:10::/64 | 2001:db8:0:20::66/128 | normal |
| proxy-proxy-handbook | allow | 4 | tcp | 8445 | 192.0.2.67/32, 198.51.100.3/32 | 198.51.100.2/32 | normal |
| proxy-proxy-login | allow | 4 | tcp | 8080 | 192.0.2.67/32, 198.51.100.3/32 | 198.51.100.2/32 | normal |
