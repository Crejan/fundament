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

| Segment | Role | Prefix | IPv6 | VLAN | Gateway | Router | Zone | DHCP | Egress |
|---|---|---|---|---|---|---|---|---|---|
| admin | management | 198.51.100.0/26 | 2001:db8:1:10::/64 | 110 | 198.51.100.1 | fw | admin | yes | allow |
| backend | backend | 192.0.2.0/26 |  |  | 192.0.2.1 | hv1 |  |  |  |
| guest | guest | 198.51.100.128/26 |  | 130 | 198.51.100.129 | fw | guest | yes | deny |
| office | internal | 198.51.100.64/26 | 2001:db8:1:20::/64 | 120 | 198.51.100.65 | fw | office | yes | allow |
| remote | vpn | 192.0.2.64/26 |  |  | 192.0.2.65 | fw |  |  | allow |
| roam | vpn | 192.0.2.128/27 |  |  | 192.0.2.129 | fw |  |  | deny |
| spoke-net | backend | 192.0.2.160/28 |  |  | 192.0.2.161 | probe |  |  |  |
| uplink | public | 192.0.2.192/28 |  |  | 192.0.2.193 |  |  |  |  |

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
