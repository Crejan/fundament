<!-- flows/ca.md -->
# Flows: ca

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  host_desk1["desk1<br/>host"]
  host_store["store<br/>host"]
  segment_remote["remote<br/>192.0.2.64/26"]
  segment_roam["roam<br/>192.0.2.128/27"]
  service_signer["signer<br/>ca on hv2"]
  host_desk1 -->|"ca-signer-desk1: tcp/443"| service_signer
  host_store -->|"ca-signer-store: tcp/443"| service_signer
  segment_remote -->|"ca-signer-remote: tcp/443"| service_signer
  segment_roam -->|"ca-signer-roam: tcp/443"| service_signer
  classDef host fill:#f5f5f4,stroke:#57534e
  classDef segment fill:#eef6ff,stroke:#3b82f6
  classDef service fill:#ecfdf5,stroke:#059669
  class host_desk1,host_store host
  class segment_remote,segment_roam segment
  class service_signer service
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| ca-signer-remote | segment remote | service signer | allow | tcp/443 | router fw | ca | remote reaches the signer signer. |
| ca-signer-roam | segment roam | service signer | allow | tcp/443 | router fw | ca | roam reaches the signer signer. |
| ca-signer-desk1 | host desk1 | service signer | allow | tcp/443 | router fw | ca | desk1 reaches the signer signer. |
| ca-signer-store | host store | service signer | allow | tcp/443 | router fw | ca | store reaches the signer signer. |
<!-- flows/dhcp.md -->
# Flows: dhcp

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  segment_admin["admin<br/>198.51.100.0/26"]
  segment_guest["guest<br/>198.51.100.128/26"]
  segment_office["office<br/>198.51.100.64/26"]
  service_dhcp["dhcp<br/>dhcp on fw"]
  segment_admin -->|"dhcp-admin-fw: udp/67"| service_dhcp
  segment_guest -->|"dhcp-guest-fw: udp/67"| service_dhcp
  segment_office -->|"dhcp-office-fw: udp/67"| service_dhcp
  classDef segment fill:#eef6ff,stroke:#3b82f6
  classDef service fill:#ecfdf5,stroke:#059669
  class segment_admin,segment_guest,segment_office segment
  class service_dhcp service
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| dhcp-admin-fw | segment admin | service dhcp | allow | udp/67 | router fw | dhcp | Clients on admin reach their dhcp provider. |
| dhcp-office-fw | segment office | service dhcp | allow | udp/67 | router fw | dhcp | Clients on office reach their dhcp provider. |
| dhcp-guest-fw | segment guest | service dhcp | allow | udp/67 | router fw | dhcp | Clients on guest reach their dhcp provider. |
<!-- flows/dns-zone.md -->
# Flows: dns-zone

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  host_hv1["hv1<br/>host"]
  service_cloud_names_a294d4["cloud-names<br/>dns-zone on hv2"]
  service_lab_names_01bb71["lab-names<br/>dns-zone on hv2"]
  host_hv1 -->|"dns-zone-cloud-names-hv1: tcp/53 udp/53"| service_cloud_names_a294d4
  host_hv1 -->|"dns-zone-lab-names-hv1: tcp/53 udp/53"| service_lab_names_01bb71
  classDef host fill:#f5f5f4,stroke:#57534e
  classDef service fill:#ecfdf5,stroke:#059669
  class host_hv1 host
  class service_cloud_names_a294d4,service_lab_names_01bb71 service
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| dns-zone-cloud-names-hv1 | host hv1 | service cloud-names | allow | tcp/53 udp/53 | router fw | dns-zone | The resolver on hv1 asks cloud-names for its zone. |
| dns-zone-lab-names-hv1 | host hv1 | service lab-names | allow | tcp/53 udp/53 | router fw | dns-zone | The resolver on hv1 asks lab-names for its zone. |
<!-- flows/egress.md -->
# Flows: egress

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  external_internet_internet_05b2e5["internet<br/>internet"]
  segment_admin["admin<br/>198.51.100.0/26"]
  segment_office["office<br/>198.51.100.64/26"]
  segment_remote["remote<br/>192.0.2.64/26"]
  segment_admin -->|"egress-admin: any"| external_internet_internet_05b2e5
  segment_office -->|"egress-office: any"| external_internet_internet_05b2e5
  segment_remote -->|"egress-remote: any"| external_internet_internet_05b2e5
  classDef external fill:#fdf2f8,stroke:#db2777,stroke-dasharray:4 2
  classDef segment fill:#eef6ff,stroke:#3b82f6
  class external_internet_internet_05b2e5 external
  class segment_admin,segment_office,segment_remote segment
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| egress-admin | segment admin | internet | allow | any | router fw | egress | admin reaches the internet; its egress is allow. |
| egress-office | segment office | internet | allow | any | router fw | egress | office reaches the internet; its egress is allow. |
| egress-remote | segment remote | internet | allow | any | router fw | egress | remote reaches the internet; its egress is allow. |
<!-- flows/forward-internet.md -->
# Flows: forward-internet

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  group_any["any<br/>source group"]
  service_cloud_license_cbcf7d["cloud-license<br/>dcv-license on rlm"]
  group_any -->|"forward-cloud-license-any: tcp/5053 tcp/5054"| service_cloud_license_cbcf7d
  classDef group fill:#fefce8,stroke:#ca8a04
  classDef service fill:#ecfdf5,stroke:#059669
  class group_any group
  class service_cloud_license_cbcf7d service
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| forward-cloud-license-any | group any | service cloud-license | allow | tcp/5053 tcp/5054 | router fw | forward-internet | The forward of cloud-license admits any. |
<!-- flows/gateway-echo.md -->
# Flows: gateway-echo

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  segment_admin["admin<br/>198.51.100.0/26"]
  segment_guest["guest<br/>198.51.100.128/26"]
  segment_office["office<br/>198.51.100.64/26"]
  segment_remote["remote<br/>192.0.2.64/26"]
  segment_roam["roam<br/>192.0.2.128/27"]
  segment_admin -->|"ping-admin-fw: icmp echo-request icmpv6 echo-request"| segment_admin
  segment_guest -->|"ping-guest-fw: icmp echo-request icmpv6 echo-request"| segment_guest
  segment_office -->|"ping-office-fw: icmp echo-request icmpv6 echo-request"| segment_office
  segment_remote -->|"ping-remote-fw: icmp echo-request icmpv6 echo-request"| segment_remote
  segment_roam -->|"ping-roam-fw: icmp echo-request icmpv6 echo-request"| segment_roam
  classDef segment fill:#eef6ff,stroke:#3b82f6
  class segment_admin,segment_guest,segment_office,segment_remote,segment_roam segment
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| ping-admin-fw | segment admin | segment admin | allow | icmp echo-request icmpv6 echo-request | router fw | gateway-echo | Clients on admin ping their gateway. |
| ping-office-fw | segment office | segment office | allow | icmp echo-request icmpv6 echo-request | router fw | gateway-echo | Clients on office ping their gateway. |
| ping-guest-fw | segment guest | segment guest | allow | icmp echo-request icmpv6 echo-request | router fw | gateway-echo | Clients on guest ping their gateway. |
| ping-remote-fw | segment remote | segment remote | allow | icmp echo-request icmpv6 echo-request | router fw | gateway-echo | Clients on remote ping their gateway. |
| ping-roam-fw | segment roam | segment roam | allow | icmp echo-request icmpv6 echo-request | router fw | gateway-echo | Clients on roam ping their gateway. |
<!-- flows/general.md -->
# Flows: general

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  group_admin_sources_3812d0["admin-sources<br/>source group"]
  group_clients["clients<br/>source group"]
  group_roamers["roamers<br/>source group"]
  segment_admin["admin<br/>198.51.100.0/26"]
  service_resolver["resolver<br/>dns on hv1"]
  service_smbfiles["smbfiles<br/>smb on store"]
  service_spoke_metrics_238b81["spoke-metrics<br/>http-app on probe"]
  service_time["time<br/>ntp on hv1"]
  group_admin_sources_3812d0 -->|"admin-ssh: any"| segment_admin
  group_admin_sources_3812d0 -->|"admin-metrics: tcp/9100"| service_spoke_metrics_238b81
  group_clients -->|"clients-resolve: tcp/53 udp/53"| service_resolver
  group_clients -->|"clients-metrics: tcp/9100"| service_spoke_metrics_238b81
  group_clients -->|"clients-time: udp/123"| service_time
  group_roamers -->|"roam-resolve: tcp/53 udp/53"| service_resolver
  group_roamers -->|"roam-files: tcp/445"| service_smbfiles
  classDef group fill:#fefce8,stroke:#ca8a04
  classDef segment fill:#eef6ff,stroke:#3b82f6
  classDef service fill:#ecfdf5,stroke:#059669
  class group_admin_sources_3812d0,group_clients,group_roamers group
  class segment_admin segment
  class service_resolver,service_smbfiles,service_spoke_metrics_238b81,service_time service
```

| Flow | From | To | Action | Ports | At |
|---|---|---|---|---|---|
| clients-resolve | group clients | service resolver | allow | tcp/53 udp/53 | router fw |
| clients-time | group clients | service time | allow | udp/123 | router fw |
| roam-resolve | group roamers | service resolver | allow | tcp/53 udp/53 | router fw |
| roam-files | group roamers | service smbfiles | allow | tcp/445 | router fw; host store |
| admin-ssh | group admin-sources | segment admin | allow | any | host quorum |
| clients-metrics | group clients | service spoke-metrics | allow | tcp/9100 | router fw |
| admin-metrics | group admin-sources | service spoke-metrics | allow | tcp/9100 | router fw |
<!-- flows/implicit.md -->
# Flows: implicit

Every flow the model derives, with its kind (site.yml `policy`), what it follows from, the
mode of its kind and its state: applied, covered by a declared flow, off (policy.yml
`implicit_off`), or not applied (its kind in check or manual). A declared allow that holds
an implicit one takes its place; a declared deny is matched before any implicit allow.

| Flow | Kind | From | To | Ports | Follows from | Mode | State |
|---|---|---|---|---|---|---|---|
| dhcp-admin-fw | dhcp | segment admin | service dhcp | udp/67 | Clients on admin reach their dhcp provider. | auto | applied |
| pxe-admin-hv1 | pxe | segment admin | service netboot | tcp/8080 udp/4011 udp/50000-50100 udp/67 udp/69 | Clients on admin reach their pxe provider. | auto | covered by admin-ssh |
| dns-admin-hv1 | dns | segment admin | service resolver | tcp/53 udp/53 | Clients on admin reach their dns provider. | auto | covered by admin-ssh |
| ntp-admin-hv1 | ntp | segment admin | service time | udp/123 | Clients on admin reach their ntp provider. | auto | covered by admin-ssh |
| dhcp-office-fw | dhcp | segment office | service dhcp | udp/67 | Clients on office reach their dhcp provider. | auto | applied |
| dhcp-guest-fw | dhcp | segment guest | service dhcp | udp/67 | Clients on guest reach their dhcp provider. | auto | applied |
| ping-admin-fw | gateway-echo | segment admin | segment admin | icmp echo-request icmpv6 echo-request | Clients on admin ping their gateway. | auto | applied |
| ping-office-fw | gateway-echo | segment office | segment office | icmp echo-request icmpv6 echo-request | Clients on office ping their gateway. | auto | applied |
| ping-guest-fw | gateway-echo | segment guest | segment guest | icmp echo-request icmpv6 echo-request | Clients on guest ping their gateway. | auto | applied |
| ping-remote-fw | gateway-echo | segment remote | segment remote | icmp echo-request icmpv6 echo-request | Clients on remote ping their gateway. | auto | applied |
| ping-roam-fw | gateway-echo | segment roam | segment roam | icmp echo-request icmpv6 echo-request | Clients on roam ping their gateway. | auto | applied |
| dns-zone-cloud-names-hv1 | dns-zone | host hv1 | service cloud-names | tcp/53 udp/53 | The resolver on hv1 asks cloud-names for its zone. | auto | applied |
| dns-zone-lab-names-hv1 | dns-zone | host hv1 | service lab-names | tcp/53 udp/53 | The resolver on hv1 asks lab-names for its zone. | auto | applied |
| ca-signer-remote | ca | segment remote | service signer | tcp/443 | remote reaches the signer signer. | auto | applied |
| ca-signer-roam | ca | segment roam | service signer | tcp/443 | roam reaches the signer signer. | auto | applied |
| ca-signer-desk1 | ca | host desk1 | service signer | tcp/443 | desk1 reaches the signer signer. | auto | applied |
| ca-signer-store | ca | host store | service signer | tcp/443 | store reaches the signer signer. | auto | applied |
| share-family | share | segment office | service smbfiles | tcp/445 | The clients of family mount from store. | auto | applied |
| share-family-nfs | share | segment office | service nfsfiles | tcp/2049 | The clients of family-nfs, scratch mount from store. | auto | applied |
| syslog-logs-managed | syslog | class managed | service logs | tcp/514 | The managed hosts deliver their logs to logs. | auto | applied |
| license-cloud-license-jump | license | host jump | service cloud-license | tcp/5053 tcp/5054 | The DCV seats of jump check out from cloud-license. | auto | applied |
| forward-cloud-license-any | forward-internet | group any | service cloud-license | tcp/5053 tcp/5054 | The forward of cloud-license admits any. | auto | applied |
| listener-ike | listener | group any | service ike | esp udp/4500 udp/500 | The internet reaches ike. | auto | applied |
| egress-admin | egress | segment admin | internet | any | admin reaches the internet; its egress is allow. | auto | applied |
| egress-office | egress | segment office | internet | any | office reaches the internet; its egress is allow. | auto | applied |
| egress-remote | egress | segment remote | internet | any | remote reaches the internet; its egress is allow. | auto | applied |

## Held by declared rows

A declared allow that holds implicit flows takes their place by rule, a wide row too. Without
the row, the implicit flows alone would admit less (or more) at these places
(`holders.held_rows`, the site re-derived without the row).

| Row | Holds | Without it, less at | Without it, more at |
|---|---|---|---|
| admin-ssh | pxe-admin-hv1 (pxe), dns-admin-hv1 (dns), ntp-admin-hv1 (ntp) | host quorum | - |

## Admits the internet

Implicit flows whose source is every address.

| Flow | Kind | To | Ports | State |
|---|---|---|---|---|
| forward-cloud-license-any | forward-internet | service cloud-license | tcp/5053 tcp/5054 | applied |
| listener-ike | listener | service ike | esp udp/4500 udp/500 | applied |
<!-- flows/index.md -->
# Flows

- [ca](ca.md): 4
- [dhcp](dhcp.md): 3
- [dns-zone](dns-zone.md): 2
- [egress](egress.md): 3
- [forward-internet](forward-internet.md): 1
- [gateway-echo](gateway-echo.md): 5
- [general](general.md): 7
- [license](license.md): 1
- [listener](listener.md): 1
- [share](share.md): 2
- [syslog](syslog.md): 1

## Every rendered flow

"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

| Flow | Category | From | To | Action | Ports | Order | At |
|---|---|---|---|---|---|---|---|
| ca-signer-remote | ca | segment remote | service signer | allow | tcp/443 | normal | router fw |
| ca-signer-roam | ca | segment roam | service signer | allow | tcp/443 | normal | router fw |
| ca-signer-desk1 | ca | host desk1 | service signer | allow | tcp/443 | normal | router fw |
| ca-signer-store | ca | host store | service signer | allow | tcp/443 | normal | router fw |
| dhcp-admin-fw | dhcp | segment admin | service dhcp | allow | udp/67 | normal | router fw |
| dhcp-office-fw | dhcp | segment office | service dhcp | allow | udp/67 | normal | router fw |
| dhcp-guest-fw | dhcp | segment guest | service dhcp | allow | udp/67 | normal | router fw |
| dns-zone-cloud-names-hv1 | dns-zone | host hv1 | service cloud-names | allow | tcp/53 udp/53 | normal | router fw |
| dns-zone-lab-names-hv1 | dns-zone | host hv1 | service lab-names | allow | tcp/53 udp/53 | normal | router fw |
| egress-admin | egress | segment admin | internet | allow | any | normal | router fw |
| egress-office | egress | segment office | internet | allow | any | normal | router fw |
| egress-remote | egress | segment remote | internet | allow | any | normal | router fw |
| forward-cloud-license-any | forward-internet | group any | service cloud-license | allow | tcp/5053 tcp/5054 | normal | router fw |
| ping-admin-fw | gateway-echo | segment admin | segment admin | allow | icmp echo-request icmpv6 echo-request | normal | router fw |
| ping-office-fw | gateway-echo | segment office | segment office | allow | icmp echo-request icmpv6 echo-request | normal | router fw |
| ping-guest-fw | gateway-echo | segment guest | segment guest | allow | icmp echo-request icmpv6 echo-request | normal | router fw |
| ping-remote-fw | gateway-echo | segment remote | segment remote | allow | icmp echo-request icmpv6 echo-request | normal | router fw |
| ping-roam-fw | gateway-echo | segment roam | segment roam | allow | icmp echo-request icmpv6 echo-request | normal | router fw |
| clients-resolve | general | group clients | service resolver | allow | tcp/53 udp/53 | normal | router fw |
| clients-time | general | group clients | service time | allow | udp/123 | normal | router fw |
| roam-resolve | general | group roamers | service resolver | allow | tcp/53 udp/53 | normal | router fw |
| roam-files | general | group roamers | service smbfiles | allow | tcp/445 | normal | router fw; host store |
| admin-ssh | general | group admin-sources | segment admin | allow | any | normal | host quorum |
| clients-metrics | general | group clients | service spoke-metrics | allow | tcp/9100 | normal | router fw |
| admin-metrics | general | group admin-sources | service spoke-metrics | allow | tcp/9100 | normal | router fw |
| license-cloud-license-jump | license | host jump | service cloud-license | allow | tcp/5053 tcp/5054 | normal | router fw |
| listener-ike | listener | group any | service ike | allow | esp udp/4500 udp/500 | normal | router fw |
| share-family | share | segment office | service smbfiles | allow | tcp/445 | normal | host store |
| share-family-nfs | share | segment office | service nfsfiles | allow | tcp/2049 | normal | host store |
| syslog-logs-managed | syslog | class managed | service logs | allow | tcp/514 | normal | router fw |

## Covered, rendered nowhere

| Flow | From | To | Ports | Derived |
|---|---|---|---|---|
| pxe-admin-hv1 | segment admin | service netboot | tcp/8080 udp/4011 udp/50000-50100 udp/67 udp/69 | pxe |
| dns-admin-hv1 | segment admin | service resolver | tcp/53 udp/53 | dns |
| ntp-admin-hv1 | segment admin | service time | udp/123 | ntp |
<!-- flows/license.md -->
# Flows: license

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  host_jump["jump<br/>host"]
  service_cloud_license_cbcf7d["cloud-license<br/>dcv-license on rlm"]
  host_jump -->|"license-cloud-license-jump: tcp/5053 tcp/5054"| service_cloud_license_cbcf7d
  classDef host fill:#f5f5f4,stroke:#57534e
  classDef service fill:#ecfdf5,stroke:#059669
  class host_jump host
  class service_cloud_license_cbcf7d service
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| license-cloud-license-jump | host jump | service cloud-license | allow | tcp/5053 tcp/5054 | router fw | license | The DCV seats of jump check out from cloud-license. |
<!-- flows/listener.md -->
# Flows: listener

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  group_any["any<br/>source group"]
  service_ike["ike<br/>ikev2 on fw"]
  group_any -->|"listener-ike: esp udp/4500 udp/500"| service_ike
  classDef group fill:#fefce8,stroke:#ca8a04
  classDef service fill:#ecfdf5,stroke:#059669
  class group_any group
  class service_ike service
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| listener-ike | group any | service ike | allow | esp udp/4500 udp/500 | router fw | listener | The internet reaches ike. |
<!-- flows/share.md -->
# Flows: share

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  segment_office["office<br/>198.51.100.64/26"]
  service_nfsfiles["nfsfiles<br/>nfs on store"]
  service_smbfiles["smbfiles<br/>smb on store"]
  segment_office -->|"share-family-nfs: tcp/2049"| service_nfsfiles
  segment_office -->|"share-family: tcp/445"| service_smbfiles
  classDef segment fill:#eef6ff,stroke:#3b82f6
  classDef service fill:#ecfdf5,stroke:#059669
  class segment_office segment
  class service_nfsfiles,service_smbfiles service
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| share-family | segment office | service smbfiles | allow | tcp/445 | host store | share | The clients of family mount from store. |
| share-family-nfs | segment office | service nfsfiles | allow | tcp/2049 | host store | share | The clients of family-nfs, scratch mount from store. |
<!-- flows/syslog.md -->
# Flows: syslog

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  external_class_managed_b3b65d["managed<br/>class"]
  service_logs["logs<br/>syslog on hv1"]
  external_class_managed_b3b65d -->|"syslog-logs-managed: tcp/514"| service_logs
  classDef external fill:#fdf2f8,stroke:#db2777,stroke-dasharray:4 2
  classDef service fill:#ecfdf5,stroke:#059669
  class external_class_managed_b3b65d external
  class service_logs service
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| syslog-logs-managed | class managed | service logs | allow | tcp/514 | router fw | syslog | The managed hosts deliver their logs to logs. |
