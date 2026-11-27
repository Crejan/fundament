<!-- network/admin.md -->
# admin

| | |
|---|---|
| Role | management |
| Prefix | 198.51.100.0/26, 2001:db8:1:10::/64 |
| VLAN | 110 |
| Gateway | 198.51.100.1 on [fw](../hosts/fw.md); IPv6 2001:db8:1:10::1; routed by the appliance |
| Zone | admin |
| Leases | the site's DHCP service |
| Egress | allow |
| In source groups | [admin-sources](../flows/index.md#group-admin-sources) |

## Hosts

| Host | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| [fw](../hosts/fw.md) | vlan10 | 198.51.100.1/26 | 2001:db8:1:10::1/64 | fw |
| [hv1](../hosts/hv1.md) | vmbr0 | 198.51.100.10/26 | 2001:db8:1:10::10/64 | hv1 |
| [hv1](../hosts/hv1.md) | bmc | 198.51.100.11/26 | 2001:db8:1:10::11/64 | hv1-bmc |
| [hv2](../hosts/hv2.md) | vmbr0 | 198.51.100.12/26 | 2001:db8:1:10::12/64 | hv2 |
| [ups1](../hosts/ups1.md) |  | 198.51.100.40/26 | 2001:db8:1:10::40/64 | ups1 |
| [quorum](../hosts/quorum.md) | net0 | 198.51.100.50/26 | 2001:db8:1:10::50/64 | quorum |

## Flows

The flows that name the segment: itself, an address on it, or a source group it is in.

| Flow | From | To | Action | Ports | At |
|---|---|---|---|---|---|
| [admin-ssh](../flows/general.md#flow-admin-ssh) | group [admin-sources](../flows/index.md#group-admin-sources) | segment admin | allow | any | host [quorum](../hosts/quorum.md) |
| [admin-metrics](../flows/general.md#flow-admin-metrics) | group [admin-sources](../flows/index.md#group-admin-sources) | service [spoke-metrics](../services.md#service-spoke-metrics) | allow | tcp/9100 | router [fw](../hosts/fw.md) |
| [dhcp-admin-fw](../flows/dhcp.md#flow-dhcp-admin-fw) | segment admin | service [dhcp](../services.md#service-dhcp) | allow | udp/67 | router [fw](../hosts/fw.md) |
| [pxe-admin-hv1](../flows/index.md#flow-pxe-admin-hv1) | segment admin | service [netboot](../services.md#service-netboot) | allow | tcp/8080 udp/4011 udp/50000-50100 udp/67 udp/69 | nowhere |
| [dns-admin-hv1](../flows/index.md#flow-dns-admin-hv1) | segment admin | service [resolver](../services.md#service-resolver) | allow | tcp/53 udp/53 | nowhere |
| [ntp-admin-hv1](../flows/index.md#flow-ntp-admin-hv1) | segment admin | service [time](../services.md#service-time) | allow | udp/123 | nowhere |
| [ping-admin-fw](../flows/gateway-echo.md#flow-ping-admin-fw) | segment admin | segment admin | allow | icmp echo-request icmpv6 echo-request | router [fw](../hosts/fw.md) |
| [cluster-pair-hv2-hv1](../flows/index.md#flow-cluster-pair-hv2-hv1) | address [hv2](../hosts/hv2.md)/admin | segment admin | allow | udp/5405-5412 tcp/22 tcp/8006 | nowhere |
| [cluster-pair-hv1-hv2](../flows/index.md#flow-cluster-pair-hv1-hv2) | address [hv1](../hosts/hv1.md)/admin | segment admin | allow | udp/5405-5412 tcp/22 tcp/8006 | nowhere |
| [cluster-pair-hv1-quorum](../flows/index.md#flow-cluster-pair-hv1-quorum) | address [hv1](../hosts/hv1.md)/admin | service [quorum](../services.md#service-quorum) | allow | tcp/5403 | nowhere |
| [cluster-pair-hv2-quorum](../flows/index.md#flow-cluster-pair-hv2-quorum) | address [hv2](../hosts/hv2.md)/admin | service [quorum](../services.md#service-quorum) | allow | tcp/5403 | nowhere |
| [pve-management-hv1-admin](../flows/index.md#flow-pve-management-hv1-admin) | segment admin | segment admin | allow | tcp/3128 tcp/5900-5999 tcp/60000-60050 | nowhere |
| [pve-management-hv1-admin-sources](../flows/index.md#flow-pve-management-hv1-admin-sources) | group [admin-sources](../flows/index.md#group-admin-sources) | segment admin | allow | tcp/3128 tcp/5900-5999 tcp/60000-60050 | nowhere |
| [pve-management-hv2-admin](../flows/index.md#flow-pve-management-hv2-admin) | segment admin | segment admin | allow | tcp/3128 tcp/5900-5999 tcp/60000-60050 | nowhere |
| [pve-management-hv2-admin-sources](../flows/index.md#flow-pve-management-hv2-admin-sources) | group [admin-sources](../flows/index.md#group-admin-sources) | segment admin | allow | tcp/3128 tcp/5900-5999 tcp/60000-60050 | nowhere |
| [egress-admin](../flows/egress.md#flow-egress-admin) | segment admin | internet | allow | any | router [fw](../hosts/fw.md) |
<!-- network/backend.md -->
# backend

| | |
|---|---|
| Role | backend |
| Prefix | 192.0.2.0/26 |
| Gateway | 192.0.2.1 on [hv1](../hosts/hv1.md) |
| Masquerade | through its gateway host |

## Hosts

| Host | Interface | IPv4 | Label |
|---|---|---|---|
| [hv1](../hosts/hv1.md) | vmbr1 | 192.0.2.1/26 | hv1 |
| [store](../hosts/store.md) | net1 | 192.0.2.2/26 | store |
| [jump](../hosts/jump.md) | net1 | 192.0.2.3/26 | jump |

## Flows

The flows that name the segment: itself, an address on it, or a source group it is in.

None.
<!-- network/guest.md -->
# guest

| | |
|---|---|
| Role | guest |
| Prefix | 198.51.100.128/26 |
| VLAN | 130 |
| Gateway | 198.51.100.129 on [fw](../hosts/fw.md); routed by the appliance |
| Zone | guest |
| Leases | the site's DHCP service |
| Egress | deny |
| In source groups | [clients](../flows/index.md#group-clients) |

## Hosts

| Host | Interface | IPv4 | Label |
|---|---|---|---|
| [fw](../hosts/fw.md) | vlan30 | 198.51.100.129/26 | fw |
| [lab1](../hosts/lab1.md) | lan1 | 198.51.100.158/26 | lab1 |

## Flows

The flows that name the segment: itself, an address on it, or a source group it is in.

| Flow | From | To | Action | Ports | At |
|---|---|---|---|---|---|
| [clients-resolve](../flows/general.md#flow-clients-resolve) | group [clients](../flows/index.md#group-clients) | service [resolver](../services.md#service-resolver) | allow | tcp/53 udp/53 | router [fw](../hosts/fw.md) |
| [clients-time](../flows/general.md#flow-clients-time) | group [clients](../flows/index.md#group-clients) | service [time](../services.md#service-time) | allow | udp/123 | router [fw](../hosts/fw.md) |
| [clients-metrics](../flows/general.md#flow-clients-metrics) | group [clients](../flows/index.md#group-clients) | service [spoke-metrics](../services.md#service-spoke-metrics) | allow | tcp/9100 | router [fw](../hosts/fw.md) |
| [dhcp-guest-fw](../flows/dhcp.md#flow-dhcp-guest-fw) | segment guest | service [dhcp](../services.md#service-dhcp) | allow | udp/67 | router [fw](../hosts/fw.md) |
| [ping-guest-fw](../flows/gateway-echo.md#flow-ping-guest-fw) | segment guest | segment guest | allow | icmp echo-request icmpv6 echo-request | router [fw](../hosts/fw.md) |

## Entries

Forwards (a port on another host's address) and exposures (an address of the service's own)
entered on this segment.

| Service | Endpoint | Port | Entered at | Who may come | Provider |
|---|---|---|---|---|---|
| [portal-login](../services.md#service-portal-login) | https | tcp/443 | [fw](../hosts/fw.md): 198.51.100.129 | anyone | [fw](../hosts/fw.md) |
<!-- network/index.md -->
# Network

## Segments

```mermaid
flowchart LR
  host_fw["fw<br/>appliance"]
  host_hv1["hv1<br/>machine"]
  host_probe["probe<br/>machine"]
  segment_admin["admin<br/>management<br/>198.51.100.0/26<br/>2001:db8:1:10::/64<br/>VLAN 110"]
  segment_backend["backend<br/>backend<br/>192.0.2.0/26"]
  segment_guest["guest<br/>guest<br/>198.51.100.128/26<br/>VLAN 130"]
  segment_office["office<br/>internal<br/>198.51.100.64/26<br/>2001:db8:1:20::/64<br/>VLAN 120"]
  segment_remote["remote<br/>vpn<br/>192.0.2.64/26"]
  segment_roam["roam<br/>vpn<br/>192.0.2.128/27"]
  segment_spoke_net_bce835["spoke-net<br/>backend<br/>192.0.2.160/28"]
  segment_uplink["uplink<br/>public<br/>192.0.2.192/28"]
  host_fw ---|".1"| segment_admin
  host_fw ---|".1"| segment_guest
  host_fw ---|".1"| segment_office
  host_fw ---|".1"| segment_remote
  host_fw ---|".1"| segment_roam
  host_hv1 ---|".1"| segment_backend
  host_probe ---|".1"| segment_spoke_net_bce835
  classDef host fill:#f5f5f4,stroke:#57534e
  classDef segment fill:#eef6ff,stroke:#3b82f6
  class host_fw,host_hv1,host_probe host
  class segment_admin,segment_backend,segment_guest,segment_office,segment_remote,segment_roam,segment_spoke_net_bce835,segment_uplink segment
```

Each segment's page lists the hosts on it, the flows that name it and the forwards entered on
it.

| Segment | Role | Prefix | IPv6 | VLAN | Gateway | Router | Zone | DHCP | Egress |
|---|---|---|---|---|---|---|---|---|---|
| [admin](admin.md) | management | 198.51.100.0/26 | 2001:db8:1:10::/64 | 110 | 198.51.100.1 | [fw](../hosts/fw.md) | admin | yes | allow |
| [backend](backend.md) | backend | 192.0.2.0/26 |  |  | 192.0.2.1 | [hv1](../hosts/hv1.md) |  |  |  |
| [guest](guest.md) | guest | 198.51.100.128/26 |  | 130 | 198.51.100.129 | [fw](../hosts/fw.md) | guest | yes | deny |
| [office](office.md) | internal | 198.51.100.64/26 | 2001:db8:1:20::/64 | 120 | 198.51.100.65 | [fw](../hosts/fw.md) | office | yes | allow |
| [remote](remote.md) | vpn | 192.0.2.64/26 |  |  | 192.0.2.65 | [fw](../hosts/fw.md) |  |  | allow |
| [roam](roam.md) | vpn | 192.0.2.128/27 |  |  | 192.0.2.129 | [fw](../hosts/fw.md) |  |  | deny |
| [spoke-net](spoke-net.md) | backend | 192.0.2.160/28 |  |  | 192.0.2.161 | [probe](../hosts/probe.md) |  |  |  |
| [uplink](uplink.md) | public | 192.0.2.192/28 |  |  | 192.0.2.193 |  |  |  |  |

## Tunnels and cloud

```mermaid
flowchart LR
  host_fw["fw<br/>wg0"]
  host_probe["probe<br/>wg0"]
  segment_roam["roam<br/>192.0.2.128/27"]
  host_fw ---|"wireguard 192.0.2.64/26"| host_probe
  host_fw ---|"IKEv2 pool"| segment_roam
  host_probe ---|"wireguard 198.51.100.0/26 2001:db8:1:10::/64"| host_fw
  classDef host fill:#f5f5f4,stroke:#57534e
  classDef segment fill:#eef6ff,stroke:#3b82f6
  class host_fw,host_probe host
  class segment_roam segment
```
<!-- network/office.md -->
# office

| | |
|---|---|
| Role | internal |
| Prefix | 198.51.100.64/26, 2001:db8:1:20::/64 |
| VLAN | 120 |
| Gateway | 198.51.100.65 on [fw](../hosts/fw.md); IPv6 2001:db8:1:20::65; routed by the appliance |
| Zone | office |
| Leases | the site's DHCP service |
| Egress | allow |
| In source groups | [clients](../flows/index.md#group-clients) |

## Hosts

| Host | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| [fw](../hosts/fw.md) | vlan20 | 198.51.100.65/26 | 2001:db8:1:20::65/64 | fw |
| [store](../hosts/store.md) | net0 | 198.51.100.66/26 | 2001:db8:1:20::66/64 | store |
| [jump](../hosts/jump.md) | net0 | 198.51.100.67/26 | 2001:db8:1:20::a/64 | jump |
| [hv1](../hosts/hv1.md) | vmbr2 | 198.51.100.69/26 | 2001:db8:1:20::69/64 | hv1 |
| [desk1](../hosts/desk1.md) | lan0 | 198.51.100.84/26 | 2001:db8:1:20::84/64 | desk1 |
| [lab1](../hosts/lab1.md) | lan0 | 198.51.100.94/26 | 2001:db8:1:20::94/64 | lab1 |

## Flows

The flows that name the segment: itself, an address on it, or a source group it is in.

| Flow | From | To | Action | Ports | At |
|---|---|---|---|---|---|
| [clients-resolve](../flows/general.md#flow-clients-resolve) | group [clients](../flows/index.md#group-clients) | service [resolver](../services.md#service-resolver) | allow | tcp/53 udp/53 | router [fw](../hosts/fw.md) |
| [clients-time](../flows/general.md#flow-clients-time) | group [clients](../flows/index.md#group-clients) | service [time](../services.md#service-time) | allow | udp/123 | router [fw](../hosts/fw.md) |
| [clients-metrics](../flows/general.md#flow-clients-metrics) | group [clients](../flows/index.md#group-clients) | service [spoke-metrics](../services.md#service-spoke-metrics) | allow | tcp/9100 | router [fw](../hosts/fw.md) |
| [dhcp-office-fw](../flows/dhcp.md#flow-dhcp-office-fw) | segment office | service [dhcp](../services.md#service-dhcp) | allow | udp/67 | router [fw](../hosts/fw.md) |
| [ping-office-fw](../flows/gateway-echo.md#flow-ping-office-fw) | segment office | segment office | allow | icmp echo-request icmpv6 echo-request | router [fw](../hosts/fw.md) |
| [share-family](../flows/share.md#flow-share-family) | segment office | service [smbfiles](../services.md#service-smbfiles) | allow | tcp/445 | host [store](../hosts/store.md) |
| [share-family-nfs](../flows/share.md#flow-share-family-nfs) | segment office | service [nfsfiles](../services.md#service-nfsfiles) | allow | tcp/2049 | host [store](../hosts/store.md) |
| [egress-office](../flows/egress.md#flow-egress-office) | segment office | internet | allow | any | router [fw](../hosts/fw.md) |
<!-- network/remote.md -->
# remote

| | |
|---|---|
| Role | vpn |
| Prefix | 192.0.2.64/26 |
| Gateway | 192.0.2.65 on [fw](../hosts/fw.md); routed by the appliance |
| Egress | allow |
| Members | identity group [family](../people.md#identity-family) |

## Hosts

| Host | Interface | IPv4 | Label |
|---|---|---|---|
| [fw](../hosts/fw.md) | wg0 | 192.0.2.65/26 | fw |
| [probe](../hosts/probe.md) | wg0 | 192.0.2.74/26 | probe |

## Flows

The flows that name the segment: itself, an address on it, or a source group it is in.

| Flow | From | To | Action | Ports | At |
|---|---|---|---|---|---|
| [ping-remote-fw](../flows/gateway-echo.md#flow-ping-remote-fw) | segment remote | segment remote | allow | icmp echo-request icmpv6 echo-request | router [fw](../hosts/fw.md) |
| [ca-signer-remote](../flows/ca.md#flow-ca-signer-remote) | segment remote | service [signer](../services.md#service-signer) | allow | tcp/443 | router [fw](../hosts/fw.md) |
| [egress-remote](../flows/egress.md#flow-egress-remote) | segment remote | internet | allow | any | router [fw](../hosts/fw.md) |

## Entries

Forwards (a port on another host's address) and exposures (an address of the service's own)
entered on this segment.

| Service | Endpoint | Port | Entered at | Who may come | Provider |
|---|---|---|---|---|---|
| [cloud-license](../services.md#service-cloud-license) | rlm | tcp/5053 | [probe](../hosts/probe.md): 192.0.2.74 | anyone | [rlm](../hosts/rlm.md) |
| [cloud-license](../services.md#service-cloud-license) | isv | tcp/5054 | [probe](../hosts/probe.md): 192.0.2.74 | anyone | [rlm](../hosts/rlm.md) |
<!-- network/roam.md -->
# roam

| | |
|---|---|
| Role | vpn |
| Prefix | 192.0.2.128/27 |
| Gateway | 192.0.2.129 on [fw](../hosts/fw.md); routed by the appliance |
| Egress | deny |
| Members | identity group [family](../people.md#identity-family) |
| In source groups | [roamers](../flows/index.md#group-roamers) |

## Hosts

| Host | Interface | IPv4 | Label |
|---|---|---|---|
| [fw](../hosts/fw.md) | ipsec0 | 192.0.2.129/27 | fw |

## Flows

The flows that name the segment: itself, an address on it, or a source group it is in.

| Flow | From | To | Action | Ports | At |
|---|---|---|---|---|---|
| [roam-resolve](../flows/general.md#flow-roam-resolve) | group [roamers](../flows/index.md#group-roamers) | service [resolver](../services.md#service-resolver) | allow | tcp/53 udp/53 | router [fw](../hosts/fw.md) |
| [roam-files](../flows/general.md#flow-roam-files) | group [roamers](../flows/index.md#group-roamers) | service [smbfiles](../services.md#service-smbfiles) | allow | tcp/445 | router [fw](../hosts/fw.md); host [store](../hosts/store.md) |
| [ping-roam-fw](../flows/gateway-echo.md#flow-ping-roam-fw) | segment roam | segment roam | allow | icmp echo-request icmpv6 echo-request | router [fw](../hosts/fw.md) |
| [ca-signer-roam](../flows/ca.md#flow-ca-signer-roam) | segment roam | service [signer](../services.md#service-signer) | allow | tcp/443 | router [fw](../hosts/fw.md) |
<!-- network/spoke-net.md -->
# spoke-net

| | |
|---|---|
| Role | backend |
| Prefix | 192.0.2.160/28 |
| Gateway | 192.0.2.161 on [probe](../hosts/probe.md) |

## Hosts

| Host | Interface | IPv4 | Label |
|---|---|---|---|
| [probe](../hosts/probe.md) | br0 | 192.0.2.161/28 | probe |
| [rlm](../hosts/rlm.md) |  | 192.0.2.170/28 | rlm |

## Flows

The flows that name the segment: itself, an address on it, or a source group it is in.

None.
<!-- network/uplink.md -->
# uplink

| | |
|---|---|
| Role | public |
| Prefix | 192.0.2.192/28 |
| Gateway | 192.0.2.193 |

## Hosts

| Host | Interface | IPv4 | Label |
|---|---|---|---|
| [fw](../hosts/fw.md) | wan0 | 192.0.2.194/28 | fw |

## Flows

The flows that name the segment: itself, an address on it, or a source group it is in.

None.
