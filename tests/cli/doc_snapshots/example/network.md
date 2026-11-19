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

| Segment | Role | Prefix | IPv6 | VLAN | Gateway | Router | Zone | DHCP | Egress |
|---|---|---|---|---|---|---|---|---|---|
| admin | management | 192.0.2.0/26 | 2001:db8:0:10::/64 | 10 | 192.0.2.1 | fw | admin | yes | deny |
| backend | backend | 198.51.100.0/26 |  |  | 198.51.100.1 | hv1 |  |  |  |
| guest | guest | 192.0.2.128/26 |  | 30 | 192.0.2.129 | fw | guest | yes | allow |
| nodes | node-tunnel | 198.51.100.64/27 |  |  |  |  |  |  |  |
| office | internal | 192.0.2.64/26 | 2001:db8:0:20::/64 | 20 | 192.0.2.65 | fw | office | yes | allow |
| remote | vpn | 198.51.100.128/26 | 2001:db8:0:40::/64 |  | 198.51.100.129 | fw |  |  | deny |
| uplink | public | 198.51.100.192/28 |  |  | 198.51.100.193 |  |  |  |  |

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
