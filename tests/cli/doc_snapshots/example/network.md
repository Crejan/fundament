<!-- network/admin.md -->
# admin

Management only; the bastion is the one way in.

| | |
|---|---|
| Role | management |
| Prefix | 192.0.2.0/26, 2001:db8:0:10::/64 |
| VLAN | 10 |
| Gateway | 192.0.2.1 on [fw](../hosts/fw.md); IPv6 2001:db8:0:10::1; routed by the appliance |
| Zone | admin |
| Leases | the site's DHCP service |
| Egress | deny |
| In source groups | [admin-sources](../flows/index.md#group-admin-sources), [operators](../flows/index.md#group-operators), [ssh-forwarding-open](../flows/index.md#group-ssh-forwarding-open), [staff](../flows/index.md#group-staff) |

## Hosts

| Host | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| [fw](../hosts/fw.md) | vlan10 | 192.0.2.1/26 | 2001:db8:0:10::1/64 | fw |
| [hv1](../hosts/hv1.md) | vmbr0 | 192.0.2.10/26 | 2001:db8:0:10::10/64 | hv1 |
| [hv1](../hosts/hv1.md) | bmc | 192.0.2.11/26 | 2001:db8:0:10::11/64 | hv1-bmc |
| [anchor1](../hosts/anchor1.md) | eth0 | 192.0.2.20/26 | 2001:db8:0:10::20/64 | anchor1 |
| [ups1](../hosts/ups1.md) |  | 192.0.2.40/26 | 2001:db8:0:10::40/64 | ups1 |
| [acme1](../hosts/acme1.md) | net0 | 192.0.2.42/26 | 2001:db8:0:10::42/64 | acme1 |

## Flows

The flows that name the segment: itself, an address on it, or a source group it is in.

| Flow | From | To | Action | Ports | At |
|---|---|---|---|---|---|
| [manage](../flows/general.md#flow-manage) | group [operators](../flows/index.md#group-operators) | segment admin | allow | any | router [fw](../hosts/fw.md); host [anchor1](../hosts/anchor1.md) |
| [staff-to-files](../flows/general.md#flow-staff-to-files) | group [staff](../flows/index.md#group-staff) | service [files](../services.md#service-files) | allow | tcp/2049 | router [fw](../hosts/fw.md); host [store](../hosts/store.md) |
| [scrape](../flows/general.md#flow-scrape) | group [operators](../flows/index.md#group-operators) | service [node-metrics](../services.md#service-node-metrics) | allow | tcp/9100 | router [fw](../hosts/fw.md); 6 hosts |
| [visitors-not-admin](../flows/general.md#flow-visitors-not-admin) | group [visitors](../flows/index.md#group-visitors) | segment admin | deny | any | router [fw](../hosts/fw.md); host [anchor1](../hosts/anchor1.md) |
| [admin-updates](../flows/egress.md#flow-admin-updates) | segment admin | internet | allow | any | router [fw](../hosts/fw.md) |
| [ping-wiki](../flows/general.md#flow-ping-wiki) | group [staff](../flows/index.md#group-staff) | service [wiki](../services.md#service-wiki) | allow | icmp echo-request tcp/8443 | router [fw](../hosts/fw.md); host [jump](../hosts/jump.md) |
| [admin-ssh](../flows/general.md#flow-admin-ssh) | group [admin-sources](../flows/index.md#group-admin-sources) | segment admin | allow | any | router [fw](../hosts/fw.md); host [anchor1](../hosts/anchor1.md) |
| [admin-bastion](../flows/general.md#flow-admin-bastion) | group [admin-sources](../flows/index.md#group-admin-sources) | service [bastion](../services.md#service-bastion) | allow | icmp icmpv6 tcp/22 | router [fw](../hosts/fw.md); host [jump](../hosts/jump.md) |
| [operators-office](../flows/general.md#flow-operators-office) | group [operators](../flows/index.md#group-operators) | segment [office](office.md) | allow | any | router [fw](../hosts/fw.md) |
| [dhcp-admin-fw](../flows/dhcp.md#flow-dhcp-admin-fw) | segment admin | service [dhcp](../services.md#service-dhcp) | allow | udp/67 | router [fw](../hosts/fw.md) |
| [pxe-admin-hv1](../flows/index.md#flow-pxe-admin-hv1) | segment admin | service [netboot](../services.md#service-netboot) | allow | tcp/8080 udp/4011 udp/50000-50100 udp/67 udp/69 | nowhere |
| [dns-admin-fw](../flows/index.md#flow-dns-admin-fw) | segment admin | service [resolver](../services.md#service-resolver) | allow | tcp/53 udp/53 | nowhere |
| [ntp-admin-fw](../flows/index.md#flow-ntp-admin-fw) | segment admin | service [time](../services.md#service-time) | allow | udp/123 | nowhere |
| [ping-admin-fw](../flows/gateway-echo.md#flow-ping-admin-fw) | segment admin | segment admin | allow | icmp echo-request icmpv6 echo-request | router [fw](../hosts/fw.md) |
| [command-wiki-mirror-jump](../flows/index.md#flow-command-wiki-mirror-jump) | group [operators](../flows/index.md#group-operators) | service [bastion](../services.md#service-bastion) | allow | tcp/22 | nowhere |
| [command-diag-agent-anchor1](../flows/command-account.md#flow-command-diag-agent-anchor1) | segment admin | service [sshd](../services.md#service-sshd) | allow | tcp/22 | host [anchor1](../hosts/anchor1.md) |
| [command-diag-agent-desk1](../flows/command-account.md#flow-command-diag-agent-desk1) | segment admin | service [sshd](../services.md#service-sshd) | allow | tcp/22 | router [fw](../hosts/fw.md); host [desk1](../hosts/desk1.md) |
| [command-diag-agent-dir1](../flows/command-account.md#flow-command-diag-agent-dir1) | segment admin | service [sshd](../services.md#service-sshd) | allow | tcp/22 | router [fw](../hosts/fw.md); host [dir1](../hosts/dir1.md) |
| [command-diag-agent-hv1](../flows/command-account.md#flow-command-diag-agent-hv1) | segment admin | service [sshd](../services.md#service-sshd) | allow | tcp/22 | router [fw](../hosts/fw.md) |
| [command-diag-agent-jump](../flows/index.md#flow-command-diag-agent-jump) | segment admin | service [bastion](../services.md#service-bastion) | allow | tcp/22 | nowhere |
| [command-diag-agent-spoke1](../flows/command-account.md#flow-command-diag-agent-spoke1) | segment admin | service [sshd](../services.md#service-sshd) | allow | tcp/22 | router [fw](../hosts/fw.md); host [spoke1](../hosts/spoke1.md) |
| [command-diag-agent-store](../flows/command-account.md#flow-command-diag-agent-store) | segment admin | service [sshd](../services.md#service-sshd) | allow | tcp/22 | router [fw](../hosts/fw.md); host [store](../hosts/store.md) |
| [share-homes](../flows/index.md#flow-share-homes) | group [staff](../flows/index.md#group-staff) | service [files](../services.md#service-files) | allow | tcp/2049 | nowhere |
| [pve-management-hv1-admin](../flows/index.md#flow-pve-management-hv1-admin) | segment admin | segment admin | allow | tcp/3128 tcp/5900-5999 tcp/60000-60050 | nowhere |
| [pve-management-hv1-admin-sources](../flows/index.md#flow-pve-management-hv1-admin-sources) | group [admin-sources](../flows/index.md#group-admin-sources) | segment admin | allow | tcp/3128 tcp/5900-5999 tcp/60000-60050 | nowhere |

## Entries

Forwards (a port on another host's address) and exposures (an address of the service's own)
entered on this segment.

| Service | Endpoint | Port | Entered at | Who may come | Provider |
|---|---|---|---|---|---|
| [logs](../services.md#service-logs) | tls | tcp/16514 | [hv1](../hosts/hv1.md): 192.0.2.10 | segment [office](office.md); arrives as 192.0.2.69, [hv1](../hosts/hv1.md) translates it | [store](../hosts/store.md) |
<!-- network/backend.md -->
# backend

| | |
|---|---|
| Role | backend |
| Prefix | 198.51.100.0/26 |
| Gateway | 198.51.100.1 on [hv1](../hosts/hv1.md) |
| Masquerade | through its gateway host |

## Hosts

| Host | Interface | IPv4 | Label |
|---|---|---|---|
| [hv1](../hosts/hv1.md) | vmbr1 | 198.51.100.1/26 | hv1 |
| [store](../hosts/store.md) | net1 | 198.51.100.2/26 | store |
| [jump](../hosts/jump.md) | net1 | 198.51.100.3/26 | jump |
| [robot1](../hosts/robot1.md) |  | 198.51.100.10/26 | robot1 |

## Flows

The flows that name the segment: itself, an address on it, or a source group it is in.

None.
<!-- network/guest.md -->
# guest

| | |
|---|---|
| Role | guest |
| Prefix | 192.0.2.128/26 |
| VLAN | 30 |
| Gateway | 192.0.2.129 on [fw](../hosts/fw.md); routed by the appliance |
| Zone | guest |
| Leases | the site's DHCP service |
| Egress | allow |
| In source groups | [visitors](../flows/index.md#group-visitors) |

## Hosts

| Host | Interface | IPv4 | Label |
|---|---|---|---|
| [fw](../hosts/fw.md) | vlan30 | 192.0.2.129/26 | fw |
| [vm1](../hosts/vm1.md) | net1 | 192.0.2.158/26 | vm1 |

## Flows

The flows that name the segment: itself, an address on it, or a source group it is in.

| Flow | From | To | Action | Ports | At |
|---|---|---|---|---|---|
| [visitors-to-bastion](../flows/general.md#flow-visitors-to-bastion) | group [visitors](../flows/index.md#group-visitors) | service [bastion](../services.md#service-bastion) | allow | icmp icmpv6 tcp/22 | router [fw](../hosts/fw.md); host [jump](../hosts/jump.md) |
| [visitors-not-admin](../flows/general.md#flow-visitors-not-admin) | group [visitors](../flows/index.md#group-visitors) | segment [admin](admin.md) | deny | any | router [fw](../hosts/fw.md); host [anchor1](../hosts/anchor1.md) |
| [visitors-time](../flows/general.md#flow-visitors-time) | group [visitors](../flows/index.md#group-visitors) | service [time](../services.md#service-time) | allow | udp/123 | router [fw](../hosts/fw.md) |
| [visitors-not-partner](../flows/general.md#flow-visitors-not-partner) | group [visitors](../flows/index.md#group-visitors) | foreign partner | deny | any | router [fw](../hosts/fw.md) |
| [visitors-demo](../flows/general.md#flow-visitors-demo) | group [visitors](../flows/index.md#group-visitors) | segment [office](office.md) | allow | tcp/8443 | router [fw](../hosts/fw.md); host [desk1](../hosts/desk1.md), [dir1](../hosts/dir1.md), [jump](../hosts/jump.md), [store](../hosts/store.md) |
| [visitors-not-tracker](../flows/general.md#flow-visitors-not-tracker) | group [visitors](../flows/index.md#group-visitors) | fqdn tracker.example.net | deny | any | router [fw](../hosts/fw.md) |
| [portal-wiki](../flows/general.md#flow-portal-wiki) | portal guest | service [wiki](../services.md#service-wiki) | allow | icmp echo-request tcp/8443 | router [fw](../hosts/fw.md) |
| [dhcp-guest-fw](../flows/dhcp.md#flow-dhcp-guest-fw) | segment guest | service [dhcp](../services.md#service-dhcp) | allow | udp/67 | router [fw](../hosts/fw.md) |
| [dns-guest-fw](../flows/dns.md#flow-dns-guest-fw) | segment guest | service [resolver](../services.md#service-resolver) | allow | tcp/53 udp/53 | router [fw](../hosts/fw.md) |
| [ping-guest-fw](../flows/gateway-echo.md#flow-ping-guest-fw) | segment guest | segment guest | allow | icmp echo-request icmpv6 echo-request | router [fw](../hosts/fw.md) |
| [egress-guest](../flows/egress.md#flow-egress-guest) | segment guest | internet | allow | any | router [fw](../hosts/fw.md) |
<!-- network/index.md -->
# Network

## Segments

```mermaid
flowchart LR
  host_fw["fw<br/>appliance"]
  host_hv1["hv1<br/>machine"]
  segment_admin["admin<br/>management<br/>192.0.2.0/26<br/>2001:db8:0:10::/64<br/>VLAN 10"]
  segment_backend["backend<br/>backend<br/>198.51.100.0/26"]
  segment_guest["guest<br/>guest<br/>192.0.2.128/26<br/>VLAN 30"]
  segment_nodes["nodes<br/>node-tunnel<br/>198.51.100.64/27"]
  segment_office["office<br/>internal<br/>192.0.2.64/26<br/>2001:db8:0:20::/64<br/>VLAN 20"]
  segment_remote["remote<br/>vpn<br/>198.51.100.128/26<br/>2001:db8:0:40::/64"]
  segment_uplink["uplink<br/>public<br/>198.51.100.192/28"]
  host_fw ---|".1"| segment_admin
  host_fw ---|".1"| segment_guest
  host_fw ---|".1"| segment_office
  host_fw ---|".1"| segment_remote
  host_hv1 ---|".1"| segment_backend
  classDef host fill:#f5f5f4,stroke:#57534e
  classDef segment fill:#eef6ff,stroke:#3b82f6
  class host_fw,host_hv1 host
  class segment_admin,segment_backend,segment_guest,segment_nodes,segment_office,segment_remote,segment_uplink segment
```

Each segment's page lists the hosts on it, the flows that name it and the forwards entered on
it.

| Segment | Role | Prefix | IPv6 | VLAN | Gateway | Router | Zone | DHCP | Egress |
|---|---|---|---|---|---|---|---|---|---|
| [admin](admin.md) | management | 192.0.2.0/26 | 2001:db8:0:10::/64 | 10 | 192.0.2.1 | [fw](../hosts/fw.md) | admin | yes | deny |
| [backend](backend.md) | backend | 198.51.100.0/26 |  |  | 198.51.100.1 | [hv1](../hosts/hv1.md) |  |  |  |
| [guest](guest.md) | guest | 192.0.2.128/26 |  | 30 | 192.0.2.129 | [fw](../hosts/fw.md) | guest | yes | allow |
| [nodes](nodes.md) | node-tunnel | 198.51.100.64/27 |  |  |  |  |  |  |  |
| [office](office.md) | internal | 192.0.2.64/26 | 2001:db8:0:20::/64 | 20 | 192.0.2.65 | [fw](../hosts/fw.md) | office | yes | allow |
| [remote](remote.md) | vpn | 198.51.100.128/26 | 2001:db8:0:40::/64 |  | 198.51.100.129 | [fw](../hosts/fw.md) |  |  | deny |
| [uplink](uplink.md) | public | 198.51.100.192/28 |  |  | 198.51.100.193 |  |  |  |  |

## Tunnels and cloud

```mermaid
flowchart LR
  external_cloud_cloudy_917357["cloudy<br/>cloud provider"]
  external_estate_lab_9a7be6["lab<br/>cloudy estate"]
  host_anchor1["anchor1<br/>anchor"]
  host_fw["fw<br/>wg0 :51820"]
  host_spoke1["spoke1<br/>wg0"]
  segment_nodes["nodes<br/>node tunnel"]
  external_cloud_cloudy_917357 ---|"small-2 eu-1"| host_spoke1
  external_estate_lab_9a7be6 ---|"nodes"| segment_nodes
  host_anchor1 ---|"anchor"| segment_nodes
  host_fw ---|"wireguard 198.51.100.128/26 2001:db8:0:40::/64"| host_spoke1
  host_spoke1 ---|"wireguard 192.0.2.0/26 2001:db8:0:10::/64 192.0.2.64/26 2001:db8:0:20::/64"| host_fw
  classDef external fill:#fdf2f8,stroke:#db2777,stroke-dasharray:4 2
  classDef host fill:#f5f5f4,stroke:#57534e
  classDef segment fill:#eef6ff,stroke:#3b82f6
  class external_cloud_cloudy_917357,external_estate_lab_9a7be6 external
  class host_anchor1,host_fw,host_spoke1 host
  class segment_nodes segment
```
<!-- network/nodes.md -->
# nodes

| | |
|---|---|
| Role | node-tunnel |
| Prefix | 198.51.100.64/27 |
| Gateway | - |

## Hosts

| Host | Interface | IPv4 | Label |
|---|---|---|---|
| [anchor1](../hosts/anchor1.md) | wgn | 198.51.100.65/27 | anchor1 |
| [spoke1](../hosts/spoke1.md) | wgb | 198.51.100.66/27 | spoke1 |

## Flows

The flows that name the segment: itself, an address on it, or a source group it is in.

| Flow | From | To | Action | Ports | At |
|---|---|---|---|---|---|
| [nodes-to-wiki](../flows/general.md#flow-nodes-to-wiki) | segment nodes | service [wiki](../services.md#service-wiki) | allow | icmp echo-request tcp/8443 | host [jump](../hosts/jump.md) |
<!-- network/office.md -->
# office

| | |
|---|---|
| Role | internal |
| Prefix | 192.0.2.64/26, 2001:db8:0:20::/64 |
| VLAN | 20 |
| Gateway | 192.0.2.65 on [fw](../hosts/fw.md); IPv6 2001:db8:0:20::65; routed by the appliance |
| Zone | office |
| Leases | the site's DHCP service |
| Egress | allow |
| In source groups | [staff](../flows/index.md#group-staff) |

## Hosts

| Host | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| [fw](../hosts/fw.md) | vlan20 | 192.0.2.65/26 | 2001:db8:0:20::65/64 | fw |
| [store](../hosts/store.md) | net0 | 192.0.2.66/26 | 2001:db8:0:20::66/64 | store |
| [jump](../hosts/jump.md) | net0 | 192.0.2.67/26 | 2001:db8:0:20::a/64 | jump |
| [dir1](../hosts/dir1.md) | net0 | 192.0.2.68/26 | 2001:db8:0:20::68/64 | dir1 |
| [hv1](../hosts/hv1.md) | vmbr2 | 192.0.2.69/26 | 2001:db8:0:20::69/64 | hv1 |
| [desk1](../hosts/desk1.md) | lan0 | 192.0.2.84/26 | 2001:db8:0:20::84/64 | desk1 |
| [vm1](../hosts/vm1.md) | net0 | 192.0.2.94/26 | 2001:db8:0:20::94/64 | vm1 |

## Flows

The flows that name the segment: itself, an address on it, or a source group it is in.

| Flow | From | To | Action | Ports | At |
|---|---|---|---|---|---|
| [staff-to-files](../flows/general.md#flow-staff-to-files) | group [staff](../flows/index.md#group-staff) | service [files](../services.md#service-files) | allow | tcp/2049 | router [fw](../hosts/fw.md); host [store](../hosts/store.md) |
| [ping-wiki](../flows/general.md#flow-ping-wiki) | group [staff](../flows/index.md#group-staff) | service [wiki](../services.md#service-wiki) | allow | icmp echo-request tcp/8443 | router [fw](../hosts/fw.md); host [jump](../hosts/jump.md) |
| [operators-office](../flows/general.md#flow-operators-office) | group [operators](../flows/index.md#group-operators) | segment office | allow | any | router [fw](../hosts/fw.md) |
| [visitors-demo](../flows/general.md#flow-visitors-demo) | group [visitors](../flows/index.md#group-visitors) | segment office | allow | tcp/8443 | router [fw](../hosts/fw.md); host [desk1](../hosts/desk1.md), [dir1](../hosts/dir1.md), [jump](../hosts/jump.md), [store](../hosts/store.md) |
| [mdns-office](../flows/general.md#flow-mdns-office) | segment office | multicast 224.0.0.251 | allow | udp/5353 | router [fw](../hosts/fw.md) |
| [office-mirror](../flows/general.md#flow-office-mirror) | segment office | fqdn mirror.example.org | allow | tcp/443 | router [fw](../hosts/fw.md) |
| [office-logs](../flows/general.md#flow-office-logs) | segment office | service [logs](../services.md#service-logs) | allow | tcp/514 tcp/6514 | router [fw](../hosts/fw.md); host [store](../hosts/store.md) |
| [dhcp-office-fw](../flows/dhcp.md#flow-dhcp-office-fw) | segment office | service [dhcp](../services.md#service-dhcp) | allow | udp/67 | router [fw](../hosts/fw.md) |
| [dns-office-fw](../flows/dns.md#flow-dns-office-fw) | segment office | service [resolver](../services.md#service-resolver) | allow | tcp/53 udp/53 | router [fw](../hosts/fw.md) |
| [ntp-office-fw](../flows/ntp.md#flow-ntp-office-fw) | segment office | service [time](../services.md#service-time) | allow | udp/123 | router [fw](../hosts/fw.md) |
| [ping-office-fw](../flows/gateway-echo.md#flow-ping-office-fw) | segment office | segment office | allow | icmp echo-request icmpv6 echo-request | router [fw](../hosts/fw.md) |
| [share-homes](../flows/index.md#flow-share-homes) | group [staff](../flows/index.md#group-staff) | service [files](../services.md#service-files) | allow | tcp/2049 | nowhere |
| [share-scratch](../flows/index.md#flow-share-scratch) | segment office | service [files](../services.md#service-files) | allow | tcp/2049 | nowhere |
| [forward-logs-office](../flows/index.md#flow-forward-logs-office) | segment office | service [logs](../services.md#service-logs) | allow | tcp/6514 | nowhere |
| [egress-office](../flows/egress.md#flow-egress-office) | segment office | internet | allow | any | router [fw](../hosts/fw.md) |
<!-- network/remote.md -->
# remote

| | |
|---|---|
| Role | vpn |
| Prefix | 198.51.100.128/26, 2001:db8:0:40::/64 |
| Gateway | 198.51.100.129 on [fw](../hosts/fw.md); IPv6 fe80::1; routed by the appliance |
| Egress | deny |
| Members | identity group [admins](../people.md#identity-admins) |
| In source groups | [admin-sources](../flows/index.md#group-admin-sources), [operators](../flows/index.md#group-operators), [ssh-forwarding-closed](../flows/index.md#group-ssh-forwarding-closed), [staff](../flows/index.md#group-staff) |

## Hosts

| Host | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| [fw](../hosts/fw.md) | wg0 | 198.51.100.129/26 | 2001:db8:0:40::129/64 | fw |
| [spoke1](../hosts/spoke1.md) | wg0 | 198.51.100.138/26 | 2001:db8:0:40::138/64 | spoke1 |

## Flows

The flows that name the segment: itself, an address on it, or a source group it is in.

| Flow | From | To | Action | Ports | At |
|---|---|---|---|---|---|
| [manage](../flows/general.md#flow-manage) | group [operators](../flows/index.md#group-operators) | segment [admin](admin.md) | allow | any | router [fw](../hosts/fw.md); host [anchor1](../hosts/anchor1.md) |
| [staff-to-files](../flows/general.md#flow-staff-to-files) | group [staff](../flows/index.md#group-staff) | service [files](../services.md#service-files) | allow | tcp/2049 | router [fw](../hosts/fw.md); host [store](../hosts/store.md) |
| [scrape](../flows/general.md#flow-scrape) | group [operators](../flows/index.md#group-operators) | service [node-metrics](../services.md#service-node-metrics) | allow | tcp/9100 | router [fw](../hosts/fw.md); 6 hosts |
| [ping-wiki](../flows/general.md#flow-ping-wiki) | group [staff](../flows/index.md#group-staff) | service [wiki](../services.md#service-wiki) | allow | icmp echo-request tcp/8443 | router [fw](../hosts/fw.md); host [jump](../hosts/jump.md) |
| [admin-ssh](../flows/general.md#flow-admin-ssh) | group [admin-sources](../flows/index.md#group-admin-sources) | segment [admin](admin.md) | allow | any | router [fw](../hosts/fw.md); host [anchor1](../hosts/anchor1.md) |
| [admin-bastion](../flows/general.md#flow-admin-bastion) | group [admin-sources](../flows/index.md#group-admin-sources) | service [bastion](../services.md#service-bastion) | allow | icmp icmpv6 tcp/22 | router [fw](../hosts/fw.md); host [jump](../hosts/jump.md) |
| [operators-office](../flows/general.md#flow-operators-office) | group [operators](../flows/index.md#group-operators) | segment [office](office.md) | allow | any | router [fw](../hosts/fw.md) |
| [ping-remote-fw](../flows/gateway-echo.md#flow-ping-remote-fw) | segment remote | segment remote | allow | icmp echo-request icmpv6 echo-request | router [fw](../hosts/fw.md) |
| [command-wiki-mirror-jump](../flows/index.md#flow-command-wiki-mirror-jump) | group [operators](../flows/index.md#group-operators) | service [bastion](../services.md#service-bastion) | allow | tcp/22 | nowhere |
| [share-homes](../flows/index.md#flow-share-homes) | group [staff](../flows/index.md#group-staff) | service [files](../services.md#service-files) | allow | tcp/2049 | nowhere |
| [pve-management-hv1-admin-sources](../flows/index.md#flow-pve-management-hv1-admin-sources) | group [admin-sources](../flows/index.md#group-admin-sources) | segment [admin](admin.md) | allow | tcp/3128 tcp/5900-5999 tcp/60000-60050 | nowhere |
<!-- network/uplink.md -->
# uplink

| | |
|---|---|
| Role | public |
| Prefix | 198.51.100.192/28 |
| Gateway | 198.51.100.193 |

## Hosts

| Host | Interface | IPv4 | Label |
|---|---|---|---|
| [fw](../hosts/fw.md) | wan0 | 198.51.100.194/28 | fw |

## Flows

The flows that name the segment: itself, an address on it, or a source group it is in.

None.

## Entries

Forwards (a port on another host's address) and exposures (an address of the service's own)
entered on this segment.

| Service | Endpoint | Port | Entered at | Who may come | Provider |
|---|---|---|---|---|---|
| [bastion](../services.md#service-bastion) | ssh, echo, echo6 | tcp/22 | [fw](../hosts/fw.md): 198.51.100.194 | as the flows admit | [jump](../hosts/jump.md) |
| [pages](../services.md#service-pages) | http | tcp/8080 | [fw](../hosts/fw.md): vpn.example.org | foreign partner; arrives as 198.51.100.129, [fw](../hosts/fw.md) translates it | [spoke1](../hosts/spoke1.md) |
| [proxy](../services.md#service-proxy) | https | tcp/443 | [fw](../hosts/fw.md): vpn.example.org | anyone | [jump](../hosts/jump.md) |
| [proxy](../services.md#service-proxy) | http, https | tcp/80, tcp/443 | [fw](../hosts/fw.md): 198.51.100.194 | as the flows admit | [jump](../hosts/jump.md) |
