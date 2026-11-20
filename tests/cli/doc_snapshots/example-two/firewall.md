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

| # | Action | Interface | Family | Proto | Source | Destination | Port | ICMP | Item |
|---|---|---|---|---|---|---|---|---|---|
| 1 | pass | opt3 (guest) | inet | TCP | 198.51.100.128/26 | 198.51.100.10/32 | 53 |  | [fundament] clients-resolve guest tcp-53 |
| 2 | pass | opt3 (guest) | inet | UDP | 198.51.100.128/26 | 198.51.100.10/32 | 53 |  | [fundament] clients-resolve guest udp-53 |
| 3 | pass | opt2 (office) | inet | TCP | 198.51.100.64/26 | 198.51.100.10/32 | 53 |  | [fundament] clients-resolve office tcp-53 |
| 4 | pass | opt2 (office) | inet | UDP | 198.51.100.64/26 | 198.51.100.10/32 | 53 |  | [fundament] clients-resolve office udp-53 |
| 5 | pass | opt2 (office) | inet6 | TCP | 2001:db8:1:20::/64 | 2001:db8:1:10::10/128 | 53 |  | [fundament] clients-resolve office tcp-53 |
| 6 | pass | opt2 (office) | inet6 | UDP | 2001:db8:1:20::/64 | 2001:db8:1:10::10/128 | 53 |  | [fundament] clients-resolve office udp-53 |
| 7 | pass | opt3 (guest) | inet | UDP | 198.51.100.128/26 | 198.51.100.10/32 | 123 |  | [fundament] clients-time guest udp-123 |
| 8 | pass | opt2 (office) | inet | UDP | 198.51.100.64/26 | 198.51.100.10/32 | 123 |  | [fundament] clients-time office udp-123 |
| 9 | pass | opt2 (office) | inet6 | UDP | 2001:db8:1:20::/64 | 2001:db8:1:10::10/128 | 123 |  | [fundament] clients-time office udp-123 |
| 10 | pass | enc0 (roam) | inet | TCP | 192.0.2.128/27 | 198.51.100.10/32 | 53 |  | [fundament] roam-resolve roam tcp-53 |
| 11 | pass | enc0 (roam) | inet | UDP | 192.0.2.128/27 | 198.51.100.10/32 | 53 |  | [fundament] roam-resolve roam udp-53 |
| 12 | pass | enc0 (roam) | inet | TCP | 192.0.2.128/27 | 198.51.100.66/32 | 445 |  | [fundament] roam-files roam tcp-445 |
| 13 | pass | wan (uplink) | inet | ESP | 0.0.0.0/0 | 192.0.2.194/32 |  |  | [fundament] ike-in uplink esp |
| 14 | pass | wan (uplink) | inet | UDP | 0.0.0.0/0 | 192.0.2.194/32 | 500 |  | [fundament] ike-in uplink udp-500 |
| 15 | pass | wan (uplink) | inet | UDP | 0.0.0.0/0 | 192.0.2.194/32 | 4500 |  | [fundament] ike-in uplink udp-4500 |
| 16 | pass | opt3 (guest) | inet | TCP | 198.51.100.128/26 | 192.0.2.74/32 | 9100 |  | [fundament] clients-metrics guest tcp-9100 |
| 17 | pass | opt2 (office) | inet | TCP | 198.51.100.64/26 | 192.0.2.74/32 | 9100 |  | [fundament] clients-metrics office tcp-9100 |
| 18 | pass | opt1 (admin) | inet | TCP | 198.51.100.0/26 | 192.0.2.74/32 | 9100 |  | [fundament] admin-metrics admin tcp-9100 |
| 19 | pass | opt2 (office) | inet | TCP | 198.51.100.64/26 | 192.0.2.74/32 | 5053 |  | [fundament] seat-license office tcp-5053 |
| 20 | pass | opt2 (office) | inet | TCP | 198.51.100.64/26 | 192.0.2.74/32 | 5054 |  | [fundament] seat-license office tcp-5054 |
| 21 | pass | opt1 (admin) | inet | UDP | 198.51.100.0/26 | 198.51.100.1/32 | 67 |  | [fundament] dhcp-admin-fw admin udp-67 |
| 22 | pass | opt2 (office) | inet | UDP | 198.51.100.64/26 | 198.51.100.65/32 | 67 |  | [fundament] dhcp-office-fw office udp-67 |
| 23 | pass | opt3 (guest) | inet | UDP | 198.51.100.128/26 | 198.51.100.129/32 | 67 |  | [fundament] dhcp-guest-fw guest udp-67 |
| 24 | pass | opt1 (admin) | inet | ICMP | 198.51.100.0/26 | 198.51.100.1/32 |  | echoreq | [fundament] ping-admin-fw admin icmp |
| 25 | pass | opt1 (admin) | inet6 | IPV6-ICMP | 2001:db8:1:10::/64 | 2001:db8:1:10::1/128 |  | echoreq | [fundament] ping-admin-fw admin icmpv6 |
| 26 | pass | opt2 (office) | inet | ICMP | 198.51.100.64/26 | 198.51.100.65/32 |  | echoreq | [fundament] ping-office-fw office icmp |
| 27 | pass | opt2 (office) | inet6 | IPV6-ICMP | 2001:db8:1:20::/64 | 2001:db8:1:20::65/128 |  | echoreq | [fundament] ping-office-fw office icmpv6 |
| 28 | pass | opt3 (guest) | inet | ICMP | 198.51.100.128/26 | 198.51.100.129/32 |  | echoreq | [fundament] ping-guest-fw guest icmp |
| 29 | pass | opt4 (remote) | inet | ICMP | 192.0.2.64/26 | 192.0.2.65/32 |  | echoreq | [fundament] ping-remote-fw remote icmp |
| 30 | pass | enc0 (roam) | inet | ICMP | 192.0.2.128/27 | 192.0.2.129/32 |  | echoreq | [fundament] ping-roam-fw roam icmp |
| 31 | pass | opt2 (office) | inet | TCP | 198.51.100.69/32 | 198.51.100.12/32 | 53 |  | [fundament] dns-zone-cloud-names-hv1 office tcp-53 |
| 32 | pass | opt2 (office) | inet | UDP | 198.51.100.69/32 | 198.51.100.12/32 | 53 |  | [fundament] dns-zone-cloud-names-hv1 office udp-53 |
| 33 | pass | opt2 (office) | inet6 | TCP | 2001:db8:1:20::69/128 | 2001:db8:1:10::12/128 | 53 |  | [fundament] dns-zone-cloud-names-hv1 office tcp-53 |
| 34 | pass | opt2 (office) | inet6 | UDP | 2001:db8:1:20::69/128 | 2001:db8:1:10::12/128 | 53 |  | [fundament] dns-zone-cloud-names-hv1 office udp-53 |
| 35 | pass | opt2 (office) | inet | TCP | 198.51.100.69/32 | 198.51.100.12/32 | 53 |  | [fundament] dns-zone-lab-names-hv1 office tcp-53 |
| 36 | pass | opt2 (office) | inet | UDP | 198.51.100.69/32 | 198.51.100.12/32 | 53 |  | [fundament] dns-zone-lab-names-hv1 office udp-53 |
| 37 | pass | opt2 (office) | inet6 | TCP | 2001:db8:1:20::69/128 | 2001:db8:1:10::12/128 | 53 |  | [fundament] dns-zone-lab-names-hv1 office tcp-53 |
| 38 | pass | opt2 (office) | inet6 | UDP | 2001:db8:1:20::69/128 | 2001:db8:1:10::12/128 | 53 |  | [fundament] dns-zone-lab-names-hv1 office udp-53 |
| 39 | pass | opt1 (admin) | inet | any | 198.51.100.0/26 | not egress_admin_not_86ce9a48 |  |  | [fundament] egress-admin admin any |
| 40 | pass | opt1 (admin) | inet6 | any | 2001:db8:1:10::/64 | not egress_admin_not_c0185a92 |  |  | [fundament] egress-admin admin any |
| 41 | pass | opt2 (office) | inet | any | 198.51.100.64/26 | not egress_office_not_86ce9a48 |  |  | [fundament] egress-office office any |
| 42 | pass | opt2 (office) | inet6 | any | 2001:db8:1:20::/64 | not egress_office_not_c0185a92 |  |  | [fundament] egress-office office any |
| 43 | pass | opt4 (remote) | inet | any | 192.0.2.64/26 | not egress_remote_not_86ce9a48 |  |  | [fundament] egress-remote remote any |

## Aliases

| Alias | Type | Content |
|---|---|---|
| egress_admin_not_86ce9a48 | network | 192.0.2.0/26, 192.0.2.64/26, 192.0.2.128/27, 192.0.2.160/28, 192.0.2.192/28, 198.51.100.0/26, 198.51.100.64/26, 198.51.100.128/26 |
| egress_admin_not_c0185a92 | network | 2001:db8:1:10::/64, 2001:db8:1:20::/64 |
| egress_office_not_86ce9a48 | network | 192.0.2.0/26, 192.0.2.64/26, 192.0.2.128/27, 192.0.2.160/28, 192.0.2.192/28, 198.51.100.0/26, 198.51.100.64/26, 198.51.100.128/26 |
| egress_office_not_c0185a92 | network | 2001:db8:1:10::/64, 2001:db8:1:20::/64 |
| egress_remote_not_86ce9a48 | network | 192.0.2.0/26, 192.0.2.64/26, 192.0.2.128/27, 192.0.2.160/28, 192.0.2.192/28, 198.51.100.0/26, 198.51.100.64/26, 198.51.100.128/26 |

## Outbound NAT

| # | Interface | Proto | Source | Destination | Item |
|---|---|---|---|---|---|
| 1 | wan (uplink) | any | 198.51.100.0/26 | any | [fundament] admin out uplink |
| 2 | wan (uplink) | any | 198.51.100.64/26 | any | [fundament] office out uplink |
| 3 | wan (uplink) | any | 192.0.2.64/26 | any | [fundament] remote out uplink |
| 4 | opt4 (remote) | any | 198.51.100.128/26 | 192.0.2.74/32 | [fundament] clients-metrics 198.51.100.128/26 into opt4 |
| 5 | opt4 (remote) | any | 198.51.100.64/26 | 192.0.2.74/32 | [fundament] clients-metrics 198.51.100.64/26 into opt4 |
| 6 | opt4 (remote) | any | 198.51.100.64/26 | 192.0.2.74/32 | [fundament] seat-license 198.51.100.64/26 into opt4 |

## Port forwards

| # | Interface | Proto | Source | Address | Port | Target | Target port | Item |
|---|---|---|---|---|---|---|---|---|
| 1 | opt3 (guest) | tcp | any | 198.51.100.129 | 443 | 198.51.100.129 | 9000 | [fundament] portal-login tcp 443 on guest |
| 2 | opt2 (office) | tcp | any | 198.51.100.129 | 443 | 198.51.100.129 | 9000 | [fundament] portal-login tcp 443 on office |
| 3 | enc0 (roam) | tcp | any | 198.51.100.129 | 443 | 198.51.100.129 | 9000 | [fundament] portal-login tcp 443 on roam |
<!-- firewall/hv1.md -->
# Firewall: hv1

The host's inbound rule set as `policy.flows_to` derives it for every host firewall
(the host's own renderer); ICMP stays with the firewall's own defaults where the renderer has them.

| Flow | Action | Family | Proto | Ports | From | To | Order |
|---|---|---|---|---|---|---|---|
| clients-resolve | allow | 4 | tcp | 53 | 198.51.100.64/26, 198.51.100.128/26 | 198.51.100.10/32 | normal |
| clients-resolve | allow | 4 | udp | 53 | 198.51.100.64/26, 198.51.100.128/26 | 198.51.100.10/32 | normal |
| clients-resolve | allow | 6 | tcp | 53 | 2001:db8:1:20::/64 | 2001:db8:1:10::10/128 | normal |
| clients-resolve | allow | 6 | udp | 53 | 2001:db8:1:20::/64 | 2001:db8:1:10::10/128 | normal |
| clients-time | allow | 4 | udp | 123 | 198.51.100.64/26, 198.51.100.128/26 | 198.51.100.10/32 | normal |
| clients-time | allow | 6 | udp | 123 | 2001:db8:1:20::/64 | 2001:db8:1:10::10/128 | normal |
| roam-resolve | allow | 4 | tcp | 53 | 192.0.2.128/27 | 198.51.100.10/32 | normal |
| roam-resolve | allow | 4 | udp | 53 | 192.0.2.128/27 | 198.51.100.10/32 | normal |
| admin-ssh | allow | 4 | any |  | 198.51.100.0/26 | 198.51.100.10/32 | normal |
| admin-ssh | allow | 6 | any |  | 2001:db8:1:10::/64 | 2001:db8:1:10::10/128 | normal |

## NAT

| Kind | Segment | Match | To |
|---|---|---|---|
| masquerade | backend | 192.0.2.0/26 | vmbr0 |
<!-- firewall/hv2.md -->
# Firewall: hv2

The host's inbound rule set as `policy.flows_to` derives it for every host firewall
(the host's own renderer); ICMP stays with the firewall's own defaults where the renderer has them.

| Flow | Action | Family | Proto | Ports | From | To | Order |
|---|---|---|---|---|---|---|---|
| admin-ssh | allow | 4 | any |  | 198.51.100.0/26 | 198.51.100.12/32 | normal |
| admin-ssh | allow | 6 | any |  | 2001:db8:1:10::/64 | 2001:db8:1:10::12/128 | normal |
| dns-zone-cloud-names-hv1 | allow | 4 | tcp | 53 | 192.0.2.1/32, 198.51.100.10/32, 198.51.100.69/32 | 198.51.100.12/32 | normal |
| dns-zone-cloud-names-hv1 | allow | 4 | udp | 53 | 192.0.2.1/32, 198.51.100.10/32, 198.51.100.69/32 | 198.51.100.12/32 | normal |
| dns-zone-cloud-names-hv1 | allow | 6 | tcp | 53 | 2001:db8:1:10::10/128, 2001:db8:1:20::69/128 | 2001:db8:1:10::12/128 | normal |
| dns-zone-cloud-names-hv1 | allow | 6 | udp | 53 | 2001:db8:1:10::10/128, 2001:db8:1:20::69/128 | 2001:db8:1:10::12/128 | normal |
| dns-zone-lab-names-hv1 | allow | 4 | tcp | 53 | 192.0.2.1/32, 198.51.100.10/32, 198.51.100.69/32 | 198.51.100.12/32 | normal |
| dns-zone-lab-names-hv1 | allow | 4 | udp | 53 | 192.0.2.1/32, 198.51.100.10/32, 198.51.100.69/32 | 198.51.100.12/32 | normal |
| dns-zone-lab-names-hv1 | allow | 6 | tcp | 53 | 2001:db8:1:10::10/128, 2001:db8:1:20::69/128 | 2001:db8:1:10::12/128 | normal |
| dns-zone-lab-names-hv1 | allow | 6 | udp | 53 | 2001:db8:1:10::10/128, 2001:db8:1:20::69/128 | 2001:db8:1:10::12/128 | normal |
<!-- firewall/jump.md -->
# Firewall: jump

The host's inbound rule set as `policy.flows_to` derives it for every host firewall
(the host's own renderer); ICMP stays with the firewall's own defaults where the renderer has them.

No flow reaches this host.
<!-- firewall/quorum.md -->
# Firewall: quorum

The host's inbound rule set as `policy.flows_to` derives it for every host firewall
(the host's own renderer); ICMP stays with the firewall's own defaults where the renderer has them.

| Flow | Action | Family | Proto | From | To | Order |
|---|---|---|---|---|---|---|
| admin-ssh | allow | 4 | any | 198.51.100.0/26 | 198.51.100.50/32 | normal |
| admin-ssh | allow | 6 | any | 2001:db8:1:10::/64 | 2001:db8:1:10::50/128 | normal |
<!-- firewall/store.md -->
# Firewall: store

The host's inbound rule set as `policy.flows_to` derives it for every host firewall
(the host's own renderer); ICMP stays with the firewall's own defaults where the renderer has them.

| Flow | Action | Family | Proto | Ports | From | To | Order |
|---|---|---|---|---|---|---|---|
| roam-files | allow | 4 | tcp | 445 | 192.0.2.128/27 | 198.51.100.66/32 | normal |
