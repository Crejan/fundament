<!-- firewall/anchor1.md -->
# Firewall: anchor1

The inbound rule set of the host [anchor1](../hosts/anchor1.md) as the model derives it for
every host firewall (fundament.linux.ufw_base); ICMP stays with the firewall's own defaults where the
renderer has them.

| Flow | Action | Family | Proto | Ports | From | To | Order | Source |
|---|---|---|---|---|---|---|---|---|
| [visitors-not-admin](../flows/general.md#flow-visitors-not-admin) | deny | 4 | any |  | 192.0.2.128/26 | 192.0.2.20/32 | early | explicit |
| [manage](../flows/general.md#flow-manage) | allow | 4 | any |  | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.20/32 | normal | explicit |
| [manage](../flows/general.md#flow-manage) | allow | 6 | any |  | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:10::20/128 | normal | explicit |
| [scrape](../flows/general.md#flow-scrape) | allow | 4 | tcp | 9100 | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.20/32, 198.51.100.65/32 | normal | explicit |
| [scrape](../flows/general.md#flow-scrape) | allow | 6 | tcp | 9100 | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:10::20/128 | normal | explicit |
| [admin-ssh](../flows/general.md#flow-admin-ssh) | allow | 4 | any |  | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.20/32 | normal | explicit |
| [admin-ssh](../flows/general.md#flow-admin-ssh) | allow | 6 | any |  | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:10::20/128 | normal | explicit |
| [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics) | allow | 4 | tcp | 9100 | 192.0.2.10/32, 192.0.2.66/32 | 192.0.2.20/32 | normal | implicit scrape |
| [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics) | allow | 6 | tcp | 9100 | 2001:db8:0:20::66/128 | 2001:db8:0:10::20/128 | normal | implicit scrape |
| [command-anchor-sync-anchor1-spoke1](../flows/command-account.md#flow-command-anchor-sync-anchor1-spoke1) | allow | 4 | tcp | 22 | 198.51.100.66/32, 198.51.100.138/32 | 192.0.2.20/32, 198.51.100.65/32 | normal | implicit command-account |
| [command-anchor-sync-anchor1-spoke1](../flows/command-account.md#flow-command-anchor-sync-anchor1-spoke1) | allow | 6 | tcp | 22 | 2001:db8:0:40::138/128 | 2001:db8:0:10::20/128 | normal | implicit command-account |
| [command-diag-agent-anchor1](../flows/command-account.md#flow-command-diag-agent-anchor1) | allow | 4 | tcp | 22 | 192.0.2.0/26 | 192.0.2.20/32, 198.51.100.65/32 | normal | implicit command-account |
| [command-diag-agent-anchor1](../flows/command-account.md#flow-command-diag-agent-anchor1) | allow | 6 | tcp | 22 | 2001:db8:0:10::/64 | 2001:db8:0:10::20/128 | normal | implicit command-account |
| [command-inventory-pull-anchor1-store](../flows/command-account.md#flow-command-inventory-pull-anchor1-store) | allow | 4 | tcp | 22 | 192.0.2.10/32, 192.0.2.66/32 | 192.0.2.20/32, 198.51.100.65/32 | normal | implicit command-account |
| [command-inventory-pull-anchor1-store](../flows/command-account.md#flow-command-inventory-pull-anchor1-store) | allow | 6 | tcp | 22 | 2001:db8:0:20::66/128 | 2001:db8:0:10::20/128 | normal | implicit command-account |
<!-- firewall/desk1.md -->
# Firewall: desk1

The inbound rule set of the host [desk1](../hosts/desk1.md) as the model derives it for
every host firewall (fundament.linux.ufw_base); ICMP stays with the firewall's own defaults where the
renderer has them.

| Flow | Action | Family | Proto | Ports | Interface | From | To | Order | Source |
|---|---|---|---|---|---|---|---|---|---|
| [scrape](../flows/general.md#flow-scrape) | allow | 4 | tcp | 9100 |  | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.84/32 | normal | explicit |
| [scrape](../flows/general.md#flow-scrape) | allow | 6 | tcp | 9100 |  | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:20::84/128 | normal | explicit |
| [fieldbus](../flows/field.md#flow-fieldbus) | allow | 4 | any |  | fb0 | 192.0.2.10/32, 192.0.2.69/32, 198.51.100.1/32 |  | normal | explicit |
| [fieldbus](../flows/field.md#flow-fieldbus) | allow | 6 | any |  | fb0 | 2001:db8:0:10::10/128, 2001:db8:0:20::69/128 |  | normal | explicit |
| [visitors-demo](../flows/general.md#flow-visitors-demo) | allow | 4 | tcp | 8443 |  | 192.0.2.128/26 | 192.0.2.84/32 | normal | explicit |
| [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics) | allow | 4 | tcp | 9100 |  | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.84/32 | normal | implicit scrape |
| [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics) | allow | 6 | tcp | 9100 |  | 2001:db8:0:20::66/128 | 2001:db8:0:20::84/128 | normal | implicit scrape |
| [command-diag-agent-desk1](../flows/command-account.md#flow-command-diag-agent-desk1) | allow | 4 | tcp | 22 |  | 192.0.2.0/26 | 192.0.2.84/32 | normal | implicit command-account |
| [command-diag-agent-desk1](../flows/command-account.md#flow-command-diag-agent-desk1) | allow | 6 | tcp | 22 |  | 2001:db8:0:10::/64 | 2001:db8:0:20::84/128 | normal | implicit command-account |
| [command-inventory-pull-desk1-store](../flows/command-account.md#flow-command-inventory-pull-desk1-store) | allow | 4 | tcp | 22 |  | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.84/32 | normal | implicit command-account |
| [command-inventory-pull-desk1-store](../flows/command-account.md#flow-command-inventory-pull-desk1-store) | allow | 6 | tcp | 22 |  | 2001:db8:0:20::66/128 | 2001:db8:0:20::84/128 | normal | implicit command-account |
<!-- firewall/dir1.md -->
# Firewall: dir1

The inbound rule set of the host [dir1](../hosts/dir1.md) as the model derives it for
every host firewall (fundament.virt.lxc_container); ICMP stays with the firewall's own defaults where the
renderer has them.

| Flow | Action | Family | Proto | Ports | From | To | Order | Source |
|---|---|---|---|---|---|---|---|---|
| [scrape](../flows/general.md#flow-scrape) | allow | 4 | tcp | 9100 | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.68/32 | normal | explicit |
| [scrape](../flows/general.md#flow-scrape) | allow | 6 | tcp | 9100 | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:20::68/128 | normal | explicit |
| [visitors-demo](../flows/general.md#flow-visitors-demo) | allow | 4 | tcp | 8443 | 192.0.2.128/26 | 192.0.2.68/32 | normal | explicit |
| [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics) | allow | 4 | tcp | 9100 | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.68/32 | normal | implicit scrape |
| [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics) | allow | 6 | tcp | 9100 | 2001:db8:0:20::66/128 | 2001:db8:0:20::68/128 | normal | implicit scrape |
| [scrape-store-directory](../flows/scrape.md#flow-scrape-store-directory) | allow | 4 | tcp | 9105 | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.68/32 | normal | implicit scrape |
| [scrape-store-directory](../flows/scrape.md#flow-scrape-store-directory) | allow | 6 | tcp | 9105 | 2001:db8:0:20::66/128 | 2001:db8:0:20::68/128 | normal | implicit scrape |
| [command-diag-agent-dir1](../flows/command-account.md#flow-command-diag-agent-dir1) | allow | 4 | tcp | 22 | 192.0.2.0/26 | 192.0.2.68/32 | normal | implicit command-account |
| [command-diag-agent-dir1](../flows/command-account.md#flow-command-diag-agent-dir1) | allow | 6 | tcp | 22 | 2001:db8:0:10::/64 | 2001:db8:0:20::68/128 | normal | implicit command-account |
| [command-inventory-pull-dir1-store](../flows/command-account.md#flow-command-inventory-pull-dir1-store) | allow | 4 | tcp | 22 | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.68/32 | normal | implicit command-account |
| [command-inventory-pull-dir1-store](../flows/command-account.md#flow-command-inventory-pull-dir1-store) | allow | 6 | tcp | 22 | 2001:db8:0:20::66/128 | 2001:db8:0:20::68/128 | normal | implicit command-account |
| [idp-federation](../flows/idp-federation.md#flow-idp-federation) | allow | 4 | tcp | 636 | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.68/32 | normal | implicit idp-federation |
| [idp-federation](../flows/idp-federation.md#flow-idp-federation) | allow | 6 | tcp | 636 | 2001:db8:0:20::66/128 | 2001:db8:0:20::68/128 | normal | implicit idp-federation |
| [directory-directory-directory-client](../flows/directory.md#flow-directory-directory-directory-client) | allow | 4 | tcp | 88 | 192.0.2.66/32, 192.0.2.67/32, 192.0.2.84/32, 198.51.100.2/32, 198.51.100.3/32 | 192.0.2.68/32 | normal | implicit directory |
| [directory-directory-directory-client](../flows/directory.md#flow-directory-directory-directory-client) | allow | 4 | tcp | 443 | 192.0.2.66/32, 192.0.2.67/32, 192.0.2.84/32, 198.51.100.2/32, 198.51.100.3/32 | 192.0.2.68/32 | normal | implicit directory |
| [directory-directory-directory-client](../flows/directory.md#flow-directory-directory-directory-client) | allow | 4 | tcp | 464 | 192.0.2.66/32, 192.0.2.67/32, 192.0.2.84/32, 198.51.100.2/32, 198.51.100.3/32 | 192.0.2.68/32 | normal | implicit directory |
| [directory-directory-directory-client](../flows/directory.md#flow-directory-directory-directory-client) | allow | 4 | tcp | 636 | 192.0.2.66/32, 192.0.2.67/32, 192.0.2.84/32, 198.51.100.2/32, 198.51.100.3/32 | 192.0.2.68/32 | normal | implicit directory |
| [directory-directory-directory-client](../flows/directory.md#flow-directory-directory-directory-client) | allow | 4 | udp | 88 | 192.0.2.66/32, 192.0.2.67/32, 192.0.2.84/32, 198.51.100.2/32, 198.51.100.3/32 | 192.0.2.68/32 | normal | implicit directory |
| [directory-directory-directory-client](../flows/directory.md#flow-directory-directory-directory-client) | allow | 6 | tcp | 88 | 2001:db8:0:20::a/128, 2001:db8:0:20::66/128, 2001:db8:0:20::84/128 | 2001:db8:0:20::68/128 | normal | implicit directory |
| [directory-directory-directory-client](../flows/directory.md#flow-directory-directory-directory-client) | allow | 6 | tcp | 443 | 2001:db8:0:20::a/128, 2001:db8:0:20::66/128, 2001:db8:0:20::84/128 | 2001:db8:0:20::68/128 | normal | implicit directory |
| [directory-directory-directory-client](../flows/directory.md#flow-directory-directory-directory-client) | allow | 6 | tcp | 464 | 2001:db8:0:20::a/128, 2001:db8:0:20::66/128, 2001:db8:0:20::84/128 | 2001:db8:0:20::68/128 | normal | implicit directory |
| [directory-directory-directory-client](../flows/directory.md#flow-directory-directory-directory-client) | allow | 6 | tcp | 636 | 2001:db8:0:20::a/128, 2001:db8:0:20::66/128, 2001:db8:0:20::84/128 | 2001:db8:0:20::68/128 | normal | implicit directory |
| [directory-directory-directory-client](../flows/directory.md#flow-directory-directory-directory-client) | allow | 6 | udp | 88 | 2001:db8:0:20::a/128, 2001:db8:0:20::66/128, 2001:db8:0:20::84/128 | 2001:db8:0:20::68/128 | normal | implicit directory |
<!-- firewall/fw.md -->
# Firewall: fw

The plan of the appliance [fw](../hosts/fw.md) as its converge derives it
(`fundament.network.opnsense_converge`): rules in sequence, first match wins.

Inactive: trust: inactive: no site CA; ipsec: inactive: no site CA

## Rules

| # | Action | Interface | Family | Proto | Source | Destination | Port | ICMP | Log | Flow | Origin | Item |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | block | opt3 ([guest](../network/guest.md)) | inet | any | 192.0.2.128/26 | 192.0.2.0/26 |  |  | log | [visitors-not-admin](../flows/general.md#flow-visitors-not-admin) | explicit | [fundament] visitors-not-admin guest any |
| 2 | block | opt3 ([guest](../network/guest.md)) | inet46 | any | visitors_not_partner_16e00420 | visitors_not_partner_ecc80801 |  |  | log | [visitors-not-partner](../flows/general.md#flow-visitors-not-partner) | explicit | [fundament] visitors-not-partner guest any |
| 3 | block | opt3 ([guest](../network/guest.md)) | inet | any | 192.0.2.128/26 | visitors_not_tracker_38d1d7ec |  |  |  | [visitors-not-tracker](../flows/general.md#flow-visitors-not-tracker) | explicit | [fundament] visitors-not-tracker guest any |
| 4 | pass | opt4 ([remote](../network/remote.md)) | inet46 | any | manage_8ece0a6c | manage_6b8e326e |  |  |  | [manage](../flows/general.md#flow-manage) | explicit | [fundament] manage remote any |
| 5 | pass | opt3 ([guest](../network/guest.md)) | inet | ICMP | 192.0.2.128/26 | 192.0.2.67/32 |  |  | log | [visitors-to-bastion](../flows/general.md#flow-visitors-to-bastion) | explicit | [fundament] visitors-to-bastion guest icmp |
| 6 | pass | opt3 ([guest](../network/guest.md)) | inet | TCP | 192.0.2.128/26 | 192.0.2.67/32 | 22 |  | log | [visitors-to-bastion](../flows/general.md#flow-visitors-to-bastion) | explicit | [fundament] visitors-to-bastion guest tcp-22 |
| 7 | pass | opt1 ([admin](../network/admin.md)) | inet46 | TCP | staff_to_files_6b8e326e | staff_to_files_30869ebe | 2049 |  |  | [staff-to-files](../flows/general.md#flow-staff-to-files) | explicit | [fundament] staff-to-files admin tcp-2049 |
| 8 | pass | opt4 ([remote](../network/remote.md)) | inet46 | TCP | staff_to_files_8ece0a6c | staff_to_files_30869ebe | 2049 |  |  | [staff-to-files](../flows/general.md#flow-staff-to-files) | explicit | [fundament] staff-to-files remote tcp-2049 |
| 9 | pass | opt1 ([admin](../network/admin.md)) | inet46 | TCP | scrape_6b8e326e | scrape_bbf73533 | 9100 |  |  | [scrape](../flows/general.md#flow-scrape) | explicit | [fundament] scrape admin tcp-9100 |
| 10 | pass | opt4 ([remote](../network/remote.md)) | inet46 | TCP | scrape_8ece0a6c | scrape_d3147361 | 9100 |  |  | [scrape](../flows/general.md#flow-scrape) | explicit | [fundament] scrape remote tcp-9100 |
| 11 | pass | opt1 ([admin](../network/admin.md)) | inet46 | any | admin_updates_6b8e326e | not admin_updates_not_ee0cd4d3 |  |  |  | [admin-updates](../flows/egress.md#flow-admin-updates) | explicit | [fundament] admin-updates admin any |
| 12 | pass | opt1 ([admin](../network/admin.md)) | inet | ICMP | 192.0.2.0/26 | 192.0.2.67/32 |  | echoreq |  | [ping-wiki](../flows/general.md#flow-ping-wiki) | explicit | [fundament] ping-wiki admin icmp |
| 13 | pass | opt1 ([admin](../network/admin.md)) | inet46 | TCP | ping_wiki_6b8e326e | ping_wiki_0630b206 | 8443 |  |  | [ping-wiki](../flows/general.md#flow-ping-wiki) | explicit | [fundament] ping-wiki admin tcp-8443 |
| 14 | pass | opt4 ([remote](../network/remote.md)) | inet | ICMP | 198.51.100.128/26 | 192.0.2.67/32 |  | echoreq |  | [ping-wiki](../flows/general.md#flow-ping-wiki) | explicit | [fundament] ping-wiki remote icmp |
| 15 | pass | opt4 ([remote](../network/remote.md)) | inet46 | TCP | ping_wiki_8ece0a6c | ping_wiki_0630b206 | 8443 |  |  | [ping-wiki](../flows/general.md#flow-ping-wiki) | explicit | [fundament] ping-wiki remote tcp-8443 |
| 16 | pass | opt4 ([remote](../network/remote.md)) | inet46 | any | admin_ssh_8ece0a6c | admin_ssh_6b8e326e |  |  |  | [admin-ssh](../flows/general.md#flow-admin-ssh) | explicit | [fundament] admin-ssh remote any |
| 17 | pass | opt1 ([admin](../network/admin.md)) | inet | ICMP | 192.0.2.0/26 | 192.0.2.67/32 |  |  |  | [admin-bastion](../flows/general.md#flow-admin-bastion) | explicit | [fundament] admin-bastion admin icmp |
| 18 | pass | opt1 ([admin](../network/admin.md)) | inet46 | TCP | admin_bastion_6b8e326e | admin_bastion_0630b206 | 22 |  |  | [admin-bastion](../flows/general.md#flow-admin-bastion) | explicit | [fundament] admin-bastion admin tcp-22 |
| 19 | pass | opt1 ([admin](../network/admin.md)) | inet6 | IPV6-ICMP | 2001:db8:0:10::/64 | 2001:db8:0:20::a/128 |  |  |  | [admin-bastion](../flows/general.md#flow-admin-bastion) | explicit | [fundament] admin-bastion admin icmpv6 |
| 20 | pass | opt4 ([remote](../network/remote.md)) | inet | ICMP | 198.51.100.128/26 | 192.0.2.67/32 |  |  |  | [admin-bastion](../flows/general.md#flow-admin-bastion) | explicit | [fundament] admin-bastion remote icmp |
| 21 | pass | opt4 ([remote](../network/remote.md)) | inet46 | TCP | admin_bastion_8ece0a6c | admin_bastion_0630b206 | 22 |  |  | [admin-bastion](../flows/general.md#flow-admin-bastion) | explicit | [fundament] admin-bastion remote tcp-22 |
| 22 | pass | opt4 ([remote](../network/remote.md)) | inet6 | IPV6-ICMP | 2001:db8:0:40::/64 | 2001:db8:0:20::a/128 |  |  |  | [admin-bastion](../flows/general.md#flow-admin-bastion) | explicit | [fundament] admin-bastion remote icmpv6 |
| 23 | pass | opt3 ([guest](../network/guest.md)) | inet | UDP | 192.0.2.128/26 | visitors_time_b40acbc9 | 123 |  |  | [visitors-time](../flows/general.md#flow-visitors-time) | explicit | [fundament] visitors-time guest udp-123 |
| 24 | pass | opt1 ([admin](../network/admin.md)) | inet46 | any | operators_office_6b8e326e | operators_office_522db19a |  |  |  | [operators-office](../flows/general.md#flow-operators-office) | explicit | [fundament] operators-office admin any |
| 25 | pass | opt4 ([remote](../network/remote.md)) | inet46 | any | operators_office_8ece0a6c | operators_office_522db19a |  |  |  | [operators-office](../flows/general.md#flow-operators-office) | explicit | [fundament] operators-office remote any |
| 26 | pass | opt3 ([guest](../network/guest.md)) | inet | TCP | 192.0.2.128/26 | 192.0.2.64/26 | 8443 |  |  | [visitors-demo](../flows/general.md#flow-visitors-demo) | explicit | [fundament] visitors-demo guest tcp-8443 |
| 27 | pass | opt2 ([office](../network/office.md)) | inet | UDP | 192.0.2.64/26 | 224.0.0.251/32 | 5353 |  |  | [mdns-office](../flows/general.md#flow-mdns-office) | explicit | [fundament] mdns-office office udp-5353 |
| 28 | pass | opt2 ([office](../network/office.md)) | inet46 | TCP | office_mirror_522db19a | office_mirror_87f81c02 | 443 |  |  | [office-mirror](../flows/general.md#flow-office-mirror) | explicit | [fundament] office-mirror office tcp-443 |
| 29 | pass | opt2 ([office](../network/office.md)) | inet | TCP | 192.0.2.64/26 | 192.0.2.10/32 | 16514 |  |  | [office-logs](../flows/general.md#flow-office-logs) | explicit | [fundament] office-logs office tcp-16514 |
| 30 | pass | opt3 ([guest](../network/guest.md)) | inet | ICMP | __captiveportal_zone_0 | 192.0.2.67/32 |  | echoreq |  | [portal-wiki](../flows/general.md#flow-portal-wiki) | explicit | [fundament] portal-wiki guest icmp |
| 31 | pass | opt3 ([guest](../network/guest.md)) | inet | TCP | __captiveportal_zone_0 | 192.0.2.67/32 | 8443 |  |  | [portal-wiki](../flows/general.md#flow-portal-wiki) | explicit | [fundament] portal-wiki guest tcp-8443 |
| 32 | pass | opt1 ([admin](../network/admin.md)) | inet | UDP | 192.0.2.0/26 | 192.0.2.1/32 | 67 |  |  | [dhcp-admin-fw](../flows/dhcp.md#flow-dhcp-admin-fw) | implicit dhcp | [fundament] dhcp-admin-fw admin udp-67 |
| 33 | pass | opt2 ([office](../network/office.md)) | inet | UDP | 192.0.2.64/26 | 192.0.2.65/32 | 67 |  |  | [dhcp-office-fw](../flows/dhcp.md#flow-dhcp-office-fw) | implicit dhcp | [fundament] dhcp-office-fw office udp-67 |
| 34 | pass | opt2 ([office](../network/office.md)) | inet46 | TCP/UDP | dns_office_fw_522db19a | dns_office_fw_001f13e9 | 53 |  |  | [dns-office-fw](../flows/dns.md#flow-dns-office-fw) | implicit dns | [fundament] dns-office-fw office tcp/udp-53 |
| 35 | pass | opt2 ([office](../network/office.md)) | inet46 | UDP | ntp_office_fw_522db19a | ntp_office_fw_001f13e9 | 123 |  |  | [ntp-office-fw](../flows/ntp.md#flow-ntp-office-fw) | implicit ntp | [fundament] ntp-office-fw office udp-123 |
| 36 | pass | opt3 ([guest](../network/guest.md)) | inet | UDP | 192.0.2.128/26 | 192.0.2.129/32 | 67 |  |  | [dhcp-guest-fw](../flows/dhcp.md#flow-dhcp-guest-fw) | implicit dhcp | [fundament] dhcp-guest-fw guest udp-67 |
| 37 | pass | opt3 ([guest](../network/guest.md)) | inet | TCP/UDP | 192.0.2.128/26 | 192.0.2.129/32 | 53 |  |  | [dns-guest-fw](../flows/dns.md#flow-dns-guest-fw) | implicit dns | [fundament] dns-guest-fw guest tcp/udp-53 |
| 38 | pass | opt1 ([admin](../network/admin.md)) | inet | ICMP | 192.0.2.0/26 | 192.0.2.1/32 |  | echoreq |  | [ping-admin-fw](../flows/gateway-echo.md#flow-ping-admin-fw) | implicit gateway-echo | [fundament] ping-admin-fw admin icmp |
| 39 | pass | opt1 ([admin](../network/admin.md)) | inet6 | IPV6-ICMP | 2001:db8:0:10::/64 | 2001:db8:0:10::1/128 |  | echoreq |  | [ping-admin-fw](../flows/gateway-echo.md#flow-ping-admin-fw) | implicit gateway-echo | [fundament] ping-admin-fw admin icmpv6 |
| 40 | pass | opt2 ([office](../network/office.md)) | inet | ICMP | 192.0.2.64/26 | 192.0.2.65/32 |  | echoreq |  | [ping-office-fw](../flows/gateway-echo.md#flow-ping-office-fw) | implicit gateway-echo | [fundament] ping-office-fw office icmp |
| 41 | pass | opt2 ([office](../network/office.md)) | inet6 | IPV6-ICMP | 2001:db8:0:20::/64 | 2001:db8:0:20::65/128 |  | echoreq |  | [ping-office-fw](../flows/gateway-echo.md#flow-ping-office-fw) | implicit gateway-echo | [fundament] ping-office-fw office icmpv6 |
| 42 | pass | opt3 ([guest](../network/guest.md)) | inet | ICMP | 192.0.2.128/26 | 192.0.2.129/32 |  | echoreq |  | [ping-guest-fw](../flows/gateway-echo.md#flow-ping-guest-fw) | implicit gateway-echo | [fundament] ping-guest-fw guest icmp |
| 43 | pass | opt4 ([remote](../network/remote.md)) | inet | ICMP | 198.51.100.128/26 | 198.51.100.129/32 |  | echoreq |  | [ping-remote-fw](../flows/gateway-echo.md#flow-ping-remote-fw) | implicit gateway-echo | [fundament] ping-remote-fw remote icmp |
| 44 | pass | opt4 ([remote](../network/remote.md)) | inet6 | IPV6-ICMP | 2001:db8:0:40::/64 | 2001:db8:0:40::129/128 |  | echoreq |  | [ping-remote-fw](../flows/gateway-echo.md#flow-ping-remote-fw) | implicit gateway-echo | [fundament] ping-remote-fw remote icmpv6 |
| 45 | pass | opt1 ([admin](../network/admin.md)) | inet | TCP | 192.0.2.10/32 | 198.51.100.138/32 | 9100 |  |  | [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics) | implicit scrape | [fundament] scrape-store-node-metrics admin tcp-9100 |
| 46 | pass | opt2 ([office](../network/office.md)) | inet46 | TCP | scrape_store_node_metri_30869ebe | scrape_store_node_metri_eda871fc | 9100 |  |  | [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics) | implicit scrape | [fundament] scrape-store-node-metrics office tcp-9100 |
| 47 | pass | opt1 ([admin](../network/admin.md)) | inet46 | TCP | command_cert_push_spoke_abf77250 | command_cert_push_spoke_825a8a86 | 22 |  |  | [command-cert-push-spoke1-acme1](../flows/command-account.md#flow-command-cert-push-spoke1-acme1) | implicit command-account | [fundament] command-cert-push-spoke1-acme1 admin tcp-22 |
| 48 | pass | opt4 ([remote](../network/remote.md)) | inet46 | TCP | command_anchor_sync_anc_825a8a86 | command_anchor_sync_anc_a61ba924 | 22 |  |  | [command-anchor-sync-anchor1-spoke1](../flows/command-account.md#flow-command-anchor-sync-anchor1-spoke1) | implicit command-account | [fundament] command-anchor-sync-anchor1-spoke1 remote tcp-22 |
| 49 | pass | opt1 ([admin](../network/admin.md)) | inet46 | TCP | command_diag_agent_desk_6b8e326e | command_diag_agent_desk_3a2100ad | 22 |  |  | [command-diag-agent-desk1](../flows/command-account.md#flow-command-diag-agent-desk1) | implicit command-account | [fundament] command-diag-agent-desk1 admin tcp-22 |
| 50 | pass | opt1 ([admin](../network/admin.md)) | inet46 | TCP | command_diag_agent_dir1_6b8e326e | command_diag_agent_dir1_d5cbf3b4 | 22 |  |  | [command-diag-agent-dir1](../flows/command-account.md#flow-command-diag-agent-dir1) | implicit command-account | [fundament] command-diag-agent-dir1 admin tcp-22 |
| 51 | pass | opt1 ([admin](../network/admin.md)) | inet46 | TCP | command_diag_agent_hv1_6b8e326e | command_diag_agent_hv1_b3795dec | 22 |  |  | [command-diag-agent-hv1](../flows/command-account.md#flow-command-diag-agent-hv1) | implicit command-account | [fundament] command-diag-agent-hv1 admin tcp-22 |
| 52 | pass | opt1 ([admin](../network/admin.md)) | inet46 | TCP | command_diag_agent_spok_6b8e326e | command_diag_agent_spok_825a8a86 | 22 |  |  | [command-diag-agent-spoke1](../flows/command-account.md#flow-command-diag-agent-spoke1) | implicit command-account | [fundament] command-diag-agent-spoke1 admin tcp-22 |
| 53 | pass | opt1 ([admin](../network/admin.md)) | inet46 | TCP | command_diag_agent_stor_6b8e326e | command_diag_agent_stor_30869ebe | 22 |  |  | [command-diag-agent-store](../flows/command-account.md#flow-command-diag-agent-store) | implicit command-account | [fundament] command-diag-agent-store admin tcp-22 |
| 54 | pass | opt2 ([office](../network/office.md)) | inet46 | TCP | command_inventory_pull__30869ebe | command_inventory_pull__a61ba924 | 22 |  |  | [command-inventory-pull-anchor1-store](../flows/command-account.md#flow-command-inventory-pull-anchor1-store) | implicit command-account | [fundament] command-inventory-pull-anchor1-store office tcp-22 |
| 55 | pass | opt2 ([office](../network/office.md)) | inet46 | TCP | command_inventory_pull__30869ebe | command_inventory_pull__904affcc | 22 |  |  | [command-inventory-pull-hv1-store](../flows/command-account.md#flow-command-inventory-pull-hv1-store) | implicit command-account | [fundament] command-inventory-pull-hv1-store office tcp-22 |
| 56 | pass | opt1 ([admin](../network/admin.md)) | inet | TCP | 192.0.2.10/32 | 198.51.100.138/32 | 22 |  |  | [command-inventory-pull-spoke1-store](../flows/command-account.md#flow-command-inventory-pull-spoke1-store) | implicit command-account | [fundament] command-inventory-pull-spoke1-store admin tcp-22 |
| 57 | pass | opt2 ([office](../network/office.md)) | inet46 | TCP | command_inventory_pull__30869ebe | command_inventory_pull__825a8a86 | 22 |  |  | [command-inventory-pull-spoke1-store](../flows/command-account.md#flow-command-inventory-pull-spoke1-store) | implicit command-account | [fundament] command-inventory-pull-spoke1-store office tcp-22 |
| 58 | pass | opt1 ([admin](../network/admin.md)) | inet46 | TCP | syslog_logs_managed_cf68e462 | syslog_logs_managed_30869ebe | 6514 |  |  | [syslog-logs-managed](../flows/syslog.md#flow-syslog-logs-managed) | implicit syslog | [fundament] syslog-logs-managed admin tcp-6514 |
| 59 | pass | opt2 ([office](../network/office.md)) | inet | TCP | syslog_logs_managed_90ece8a9 | 192.0.2.10/32 | 16514 |  |  | [syslog-logs-managed](../flows/syslog.md#flow-syslog-logs-managed) | implicit syslog | [fundament] syslog-logs-managed office tcp-16514 |
| 60 | pass | opt4 ([remote](../network/remote.md)) | inet46 | TCP | syslog_logs_managed_825a8a86 | syslog_logs_managed_30869ebe | 6514 |  |  | [syslog-logs-managed](../flows/syslog.md#flow-syslog-logs-managed) | implicit syslog | [fundament] syslog-logs-managed remote tcp-6514 |
| 61 | pass | opt4 ([remote](../network/remote.md)) | inet | TCP | 198.51.100.138/32 | 192.0.2.10/32 | 16514 |  |  | [syslog-logs-managed](../flows/syslog.md#flow-syslog-logs-managed) | implicit syslog | [fundament] syslog-logs-managed remote tcp-16514 |
| 62 | pass | wan ([uplink](../network/uplink.md)) | inet | UDP | 0.0.0.0/0 | 198.51.100.194/32 | 51820 |  |  | [listener-wg-listen](../flows/listener.md#flow-listener-wg-listen) | implicit listener | [fundament] listener-wg-listen uplink udp-51820 |
| 63 | pass | opt2 ([office](../network/office.md)) | inet46 | any | egress_office_522db19a | not egress_office_not_ee0cd4d3 |  |  |  | [egress-office](../flows/egress.md#flow-egress-office) | implicit egress | [fundament] egress-office office any |
| 64 | pass | opt3 ([guest](../network/guest.md)) | inet | any | 192.0.2.128/26 | not egress_guest_not_67b5ee58 |  |  |  | [egress-guest](../flows/egress.md#flow-egress-guest) | implicit egress | [fundament] egress-guest guest any |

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
| command_inventory_pull__30869ebe | network | 192.0.2.66/32, 2001:db8:0:20::66/128 |
| command_inventory_pull__825a8a86 | network | 198.51.100.138/32, 2001:db8:0:40::138/128 |
| command_inventory_pull__904affcc | network | 192.0.2.10/32, 2001:db8:0:10::10/128 |
| command_inventory_pull__a61ba924 | network | 192.0.2.20/32, 2001:db8:0:10::20/128 |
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
| syslog_logs_managed_30869ebe | network | 192.0.2.66/32, 2001:db8:0:20::66/128 |
| syslog_logs_managed_825a8a86 | network | 198.51.100.138/32, 2001:db8:0:40::138/128 |
| syslog_logs_managed_90ece8a9 | network | 192.0.2.66/32, 192.0.2.67/32, 192.0.2.68/32, 192.0.2.69/32, 192.0.2.84/32 |
| syslog_logs_managed_cf68e462 | network | 192.0.2.10/32, 192.0.2.20/32, 2001:db8:0:10::10/128, 2001:db8:0:10::20/128 |
| visitors_not_partner_16e00420 | network | 192.0.2.128/26, ::/0 |
| visitors_not_partner_ecc80801 | network | 203.0.113.128/25, 2001:db8:ff::/48 |
| visitors_not_tracker_38d1d7ec | host | tracker.example.net |
| visitors_time_b40acbc9 | network | 192.0.2.1/32, 192.0.2.65/32 |

## Outbound NAT

| # | Interface | Proto | Source | Destination | Port | Item |
|---|---|---|---|---|---|---|
| 1 | wan ([uplink](../network/uplink.md)) | any | 192.0.2.0/26 | any |  | [fundament] admin out uplink |
| 2 | wan ([uplink](../network/uplink.md)) | any | 192.0.2.64/26 | any |  | [fundament] office out uplink |
| 3 | wan ([uplink](../network/uplink.md)) | any | 192.0.2.128/26 | any |  | [fundament] guest out uplink |
| 4 | opt4 ([remote](../network/remote.md)) | TCP | 203.0.113.128/25 | 198.51.100.138 | 8080 | [fundament] pages tcp 8080 into opt4 |

## Port forwards

| # | Interface | Proto | Source | Address | Port | Target | Target port | Item |
|---|---|---|---|---|---|---|---|---|
| 1 | wan ([uplink](../network/uplink.md)) | tcp | any | 198.51.100.194 | 443 | 192.0.2.67 | 443 | [fundament] proxy tcp 443 |
| 2 | wan ([uplink](../network/uplink.md)) | tcp | 203.0.113.128/25 | 198.51.100.194 | 8080 | 198.51.100.138 | 8080 | [fundament] pages tcp 8080 |
<!-- firewall/hv1.md -->
# Firewall: hv1

The inbound rule set of the host [hv1](../hosts/hv1.md) as the model derives it for
every host firewall (fundament.virt.proxmox_firewall); ICMP stays with the firewall's own defaults where the
renderer has them.

Not enforced: the firewall is off. `policy.lock` holds these rules and a `firewall off` line.

| Flow | Action | Family | Proto | Ports | From | To | Order | Source |
|---|---|---|---|---|---|---|---|---|
| [visitors-not-admin](../flows/general.md#flow-visitors-not-admin) | deny | 4 | any |  | 192.0.2.128/26 | 192.0.2.10/32 | early | explicit |
| [manage](../flows/general.md#flow-manage) | allow | 4 | any |  | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.10/32 | normal | explicit |
| [manage](../flows/general.md#flow-manage) | allow | 6 | any |  | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:10::10/128 | normal | explicit |
| [scrape](../flows/general.md#flow-scrape) | allow | 4 | tcp | 9100 | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.10/32, 192.0.2.69/32, 198.51.100.1/32 | normal | explicit |
| [scrape](../flows/general.md#flow-scrape) | allow | 6 | tcp | 9100 | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:10::10/128, 2001:db8:0:20::69/128 | normal | explicit |
| [admin-ssh](../flows/general.md#flow-admin-ssh) | allow | 4 | any |  | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.10/32 | normal | explicit |
| [admin-ssh](../flows/general.md#flow-admin-ssh) | allow | 6 | any |  | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:10::10/128 | normal | explicit |
| [visitors-demo](../flows/general.md#flow-visitors-demo) | allow | 4 | tcp | 8443 | 192.0.2.128/26 | 192.0.2.69/32 | normal | explicit |
| [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics) | allow | 4 | tcp | 9100 | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.10/32, 192.0.2.69/32 | normal | implicit scrape |
| [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics) | allow | 6 | tcp | 9100 | 2001:db8:0:20::66/128 | 2001:db8:0:10::10/128, 2001:db8:0:20::69/128 | normal | implicit scrape |
| [command-diag-agent-hv1](../flows/command-account.md#flow-command-diag-agent-hv1) | allow | 4 | tcp | 22 | 192.0.2.0/26 | 192.0.2.10/32, 192.0.2.69/32, 198.51.100.1/32 | normal | implicit command-account |
| [command-diag-agent-hv1](../flows/command-account.md#flow-command-diag-agent-hv1) | allow | 6 | tcp | 22 | 2001:db8:0:10::/64 | 2001:db8:0:10::10/128, 2001:db8:0:20::69/128 | normal | implicit command-account |
| [command-inventory-pull-hv1-store](../flows/command-account.md#flow-command-inventory-pull-hv1-store) | allow | 4 | tcp | 22 | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.10/32, 192.0.2.69/32, 198.51.100.1/32 | normal | implicit command-account |
| [command-inventory-pull-hv1-store](../flows/command-account.md#flow-command-inventory-pull-hv1-store) | allow | 6 | tcp | 22 | 2001:db8:0:20::66/128 | 2001:db8:0:10::10/128, 2001:db8:0:20::69/128 | normal | implicit command-account |

## NAT

| Kind | Segment | Match | To |
|---|---|---|---|
| masquerade | [backend](../network/backend.md) | 198.51.100.0/26 | vmbr0 |
| dnat | [admin](../network/admin.md) | 192.0.2.10 tcp/16514 | 192.0.2.66:6514 as 192.0.2.69 |
<!-- firewall/jump.md -->
# Firewall: jump

The inbound rule set of the host [jump](../hosts/jump.md) as the model derives it for
every host firewall (fundament.virt.lxc_container); ICMP stays with the firewall's own defaults where the
renderer has them.

| Flow | Action | Family | Proto | Ports | From | To | Order | Source |
|---|---|---|---|---|---|---|---|---|
| [visitors-to-bastion](../flows/general.md#flow-visitors-to-bastion) | allow | 4 | icmp |  | 192.0.2.128/26 | 192.0.2.67/32 | normal | explicit |
| [visitors-to-bastion](../flows/general.md#flow-visitors-to-bastion) | allow | 4 | tcp | 22 | 192.0.2.128/26 | 192.0.2.67/32 | normal | explicit |
| [scrape](../flows/general.md#flow-scrape) | allow | 4 | tcp | 9100 | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.67/32, 198.51.100.3/32 | normal | explicit |
| [scrape](../flows/general.md#flow-scrape) | allow | 6 | tcp | 9100 | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:20::a/128 | normal | explicit |
| [ping-wiki](../flows/general.md#flow-ping-wiki) | allow | 4 | icmp |  | 192.0.2.0/26, 192.0.2.64/26, 198.51.100.128/26 | 192.0.2.67/32 | normal | explicit |
| [ping-wiki](../flows/general.md#flow-ping-wiki) | allow | 4 | tcp | 8443 | 192.0.2.0/26, 192.0.2.64/26, 198.51.100.128/26 | 192.0.2.67/32 | normal | explicit |
| [ping-wiki](../flows/general.md#flow-ping-wiki) | allow | 6 | tcp | 8443 | 2001:db8:0:10::/64, 2001:db8:0:20::/64, 2001:db8:0:40::/64 | 2001:db8:0:20::a/128 | normal | explicit |
| [admin-bastion](../flows/general.md#flow-admin-bastion) | allow | 4 | icmp |  | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.67/32 | normal | explicit |
| [admin-bastion](../flows/general.md#flow-admin-bastion) | allow | 4 | tcp | 22 | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.67/32 | normal | explicit |
| [admin-bastion](../flows/general.md#flow-admin-bastion) | allow | 6 | icmpv6 |  | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:20::a/128 | normal | explicit |
| [admin-bastion](../flows/general.md#flow-admin-bastion) | allow | 6 | tcp | 22 | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:20::a/128 | normal | explicit |
| [nodes-to-wiki](../flows/general.md#flow-nodes-to-wiki) | allow | 4 | icmp |  | 198.51.100.64/27 | 192.0.2.67/32 | normal | explicit |
| [nodes-to-wiki](../flows/general.md#flow-nodes-to-wiki) | allow | 4 | tcp | 8443 | 198.51.100.64/27 | 192.0.2.67/32 | normal | explicit |
| [visitors-demo](../flows/general.md#flow-visitors-demo) | allow | 4 | tcp | 8443 | 192.0.2.128/26 | 192.0.2.67/32 | normal | explicit |
| [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics) | allow | 4 | tcp | 9100 | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.67/32 | normal | implicit scrape |
| [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics) | allow | 6 | tcp | 9100 | 2001:db8:0:20::66/128 | 2001:db8:0:20::a/128 | normal | implicit scrape |
| [command-inventory-pull-jump-store](../flows/command-account.md#flow-command-inventory-pull-jump-store) | allow | 4 | tcp | 22 | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.67/32 | normal | implicit command-account |
| [command-inventory-pull-jump-store](../flows/command-account.md#flow-command-inventory-pull-jump-store) | allow | 6 | tcp | 22 | 2001:db8:0:20::66/128 | 2001:db8:0:20::a/128 | normal | implicit command-account |
| [oidc-handbook](../flows/oidc.md#flow-oidc-handbook) | allow | 4 | tcp | 443 | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.67/32 | normal | implicit oidc |
| [oidc-handbook](../flows/oidc.md#flow-oidc-handbook) | allow | 6 | tcp | 443 | 2001:db8:0:20::66/128 | 2001:db8:0:20::a/128 | normal | implicit oidc |
| [forward-proxy-any](../flows/forward-internet.md#flow-forward-proxy-any) | allow | 4 | tcp | 443 | 0.0.0.0/0 | 192.0.2.67/32 | normal | implicit forward-internet |
| [forward-proxy-any](../flows/forward-internet.md#flow-forward-proxy-any) | allow | 6 | tcp | 443 | ::/0 | 2001:db8:0:20::a/128 | normal | implicit forward-internet |
<!-- firewall/spoke1.md -->
# Firewall: spoke1

The inbound rule set of the host [spoke1](../hosts/spoke1.md) as the model derives it for
every host firewall (fundament.linux.ufw_base); ICMP stays with the firewall's own defaults where the
renderer has them.

| Flow | Action | Family | Proto | Ports | From | To | Order | Source |
|---|---|---|---|---|---|---|---|---|
| [scrape](../flows/general.md#flow-scrape) | allow | 4 | tcp | 9100 | 192.0.2.0/26, 198.51.100.128/26 | 198.51.100.66/32, 198.51.100.138/32 | normal | explicit |
| [scrape](../flows/general.md#flow-scrape) | allow | 6 | tcp | 9100 | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:40::138/128 | normal | explicit |
| [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics) | allow | 4 | tcp | 9100 | 192.0.2.10/32, 192.0.2.66/32 | 198.51.100.138/32 | normal | implicit scrape |
| [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics) | allow | 6 | tcp | 9100 | 2001:db8:0:20::66/128 | 2001:db8:0:40::138/128 | normal | implicit scrape |
| [command-cert-push-spoke1-acme1](../flows/command-account.md#flow-command-cert-push-spoke1-acme1) | allow | 4 | tcp | 22 | 192.0.2.42/32 | 198.51.100.66/32, 198.51.100.138/32 | normal | implicit command-account |
| [command-cert-push-spoke1-acme1](../flows/command-account.md#flow-command-cert-push-spoke1-acme1) | allow | 6 | tcp | 22 | 2001:db8:0:10::42/128 | 2001:db8:0:40::138/128 | normal | implicit command-account |
| [command-diag-agent-spoke1](../flows/command-account.md#flow-command-diag-agent-spoke1) | allow | 4 | tcp | 22 | 192.0.2.0/26 | 198.51.100.66/32, 198.51.100.138/32 | normal | implicit command-account |
| [command-diag-agent-spoke1](../flows/command-account.md#flow-command-diag-agent-spoke1) | allow | 6 | tcp | 22 | 2001:db8:0:10::/64 | 2001:db8:0:40::138/128 | normal | implicit command-account |
| [command-inventory-pull-spoke1-store](../flows/command-account.md#flow-command-inventory-pull-spoke1-store) | allow | 4 | tcp | 22 | 192.0.2.10/32, 192.0.2.66/32 | 198.51.100.66/32, 198.51.100.138/32 | normal | implicit command-account |
| [command-inventory-pull-spoke1-store](../flows/command-account.md#flow-command-inventory-pull-spoke1-store) | allow | 6 | tcp | 22 | 2001:db8:0:20::66/128 | 2001:db8:0:40::138/128 | normal | implicit command-account |
| [forward-pages-partner](../flows/forward-internet.md#flow-forward-pages-partner) | allow | 4 | tcp | 8080 | 198.51.100.129/32, 203.0.113.128/25 | 198.51.100.138/32 | normal | implicit forward-internet |
| [forward-pages-partner](../flows/forward-internet.md#flow-forward-pages-partner) | allow | 6 | tcp | 8080 | 2001:db8:ff::/48 | 2001:db8:0:40::138/128 | normal | implicit forward-internet |
<!-- firewall/store.md -->
# Firewall: store

The inbound rule set of the host [store](../hosts/store.md) as the model derives it for
every host firewall (fundament.virt.lxc_container); ICMP stays with the firewall's own defaults where the
renderer has them.

| Flow | Action | Family | Proto | Ports | From | To | Order | Source |
|---|---|---|---|---|---|---|---|---|
| [staff-to-files](../flows/general.md#flow-staff-to-files) | allow | 4 | tcp | 2049 | 192.0.2.0/26, 192.0.2.64/26, 198.51.100.128/26 | 192.0.2.66/32 | normal | explicit |
| [staff-to-files](../flows/general.md#flow-staff-to-files) | allow | 6 | tcp | 2049 | 2001:db8:0:10::/64, 2001:db8:0:20::/64, 2001:db8:0:40::/64 | 2001:db8:0:20::66/128 | normal | explicit |
| [scrape](../flows/general.md#flow-scrape) | allow | 4 | tcp | 9100 | 192.0.2.0/26, 198.51.100.128/26 | 192.0.2.66/32, 198.51.100.2/32 | normal | explicit |
| [scrape](../flows/general.md#flow-scrape) | allow | 6 | tcp | 9100 | 2001:db8:0:10::/64, 2001:db8:0:40::/64 | 2001:db8:0:20::66/128 | normal | explicit |
| [visitors-demo](../flows/general.md#flow-visitors-demo) | allow | 4 | tcp | 8443 | 192.0.2.128/26 | 192.0.2.66/32 | normal | explicit |
| [office-logs](../flows/general.md#flow-office-logs) | allow | 4 | tcp | 514 | 192.0.2.64/26 | 192.0.2.66/32 | normal | explicit |
| [office-logs](../flows/general.md#flow-office-logs) | allow | 4 | tcp | 6514 | 192.0.2.64/26, 192.0.2.69/32 | 192.0.2.66/32 | normal | explicit |
| [office-logs](../flows/general.md#flow-office-logs) | allow | 6 | tcp | 514 | 2001:db8:0:20::/64 | 2001:db8:0:20::66/128 | normal | explicit |
| [office-logs](../flows/general.md#flow-office-logs) | allow | 6 | tcp | 6514 | 2001:db8:0:20::/64 | 2001:db8:0:20::66/128 | normal | explicit |
| [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics) | allow | 4 | tcp | 9100 | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.66/32 | normal | implicit scrape |
| [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics) | allow | 6 | tcp | 9100 | 2001:db8:0:20::66/128 | 2001:db8:0:20::66/128 | normal | implicit scrape |
| [scrape-store-metrics](../flows/scrape.md#flow-scrape-store-metrics) | allow | 4 | tcp | 9090 | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.66/32 | normal | implicit scrape |
| [scrape-store-metrics](../flows/scrape.md#flow-scrape-store-metrics) | allow | 6 | tcp | 9090 | 2001:db8:0:20::66/128 | 2001:db8:0:20::66/128 | normal | implicit scrape |
| [command-diag-agent-store](../flows/command-account.md#flow-command-diag-agent-store) | allow | 4 | tcp | 22 | 192.0.2.0/26 | 192.0.2.66/32, 198.51.100.2/32 | normal | implicit command-account |
| [command-diag-agent-store](../flows/command-account.md#flow-command-diag-agent-store) | allow | 6 | tcp | 22 | 2001:db8:0:10::/64 | 2001:db8:0:20::66/128 | normal | implicit command-account |
| [command-inventory-pull-store-store](../flows/command-account.md#flow-command-inventory-pull-store-store) | allow | 4 | tcp | 22 | 192.0.2.66/32, 198.51.100.2/32 | 192.0.2.66/32, 198.51.100.2/32 | normal | implicit command-account |
| [command-inventory-pull-store-store](../flows/command-account.md#flow-command-inventory-pull-store-store) | allow | 6 | tcp | 22 | 2001:db8:0:20::66/128 | 2001:db8:0:20::66/128 | normal | implicit command-account |
| [proxy-proxy-handbook](../flows/proxy.md#flow-proxy-proxy-handbook) | allow | 4 | tcp | 8445 | 192.0.2.67/32, 198.51.100.3/32 | 198.51.100.2/32 | normal | implicit proxy |
| [proxy-proxy-login](../flows/proxy.md#flow-proxy-proxy-login) | allow | 4 | tcp | 8080 | 192.0.2.67/32, 198.51.100.3/32 | 198.51.100.2/32 | normal | implicit proxy |
| [syslog-logs-managed](../flows/syslog.md#flow-syslog-logs-managed) | allow | 4 | tcp | 6514 | 192.0.2.10/32, 192.0.2.20/32, 192.0.2.66/32, 192.0.2.67/32, 192.0.2.68/32, 192.0.2.69/32, 192.0.2.84/32, 198.51.100.1/32, 198.51.100.2/32, 198.51.100.3/32, 198.51.100.65/32, 198.51.100.66/32, 198.51.100.138/32 | 192.0.2.66/32 | normal | implicit syslog |
| [syslog-logs-managed](../flows/syslog.md#flow-syslog-logs-managed) | allow | 6 | tcp | 6514 | 2001:db8:0:10::10/128, 2001:db8:0:10::20/128, 2001:db8:0:20::a/128, 2001:db8:0:20::66/128, 2001:db8:0:20::68/128, 2001:db8:0:20::69/128, 2001:db8:0:20::84/128, 2001:db8:0:40::138/128 | 2001:db8:0:20::66/128 | normal | implicit syslog |
