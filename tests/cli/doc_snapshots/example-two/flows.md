<!-- flows/ca.md -->
# Flows: Certificate authority

VPN segments' people and hosts with a host certificate to the online signer.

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
| <a id="flow-ca-signer-remote"></a>ca-signer-remote | segment [remote](../network/remote.md) | service [signer](../services.md#service-signer) | allow | tcp/443 | router [fw](../hosts/fw.md) | ca | remote reaches the signer signer. |
| <a id="flow-ca-signer-roam"></a>ca-signer-roam | segment [roam](../network/roam.md) | service [signer](../services.md#service-signer) | allow | tcp/443 | router [fw](../hosts/fw.md) | ca | roam reaches the signer signer. |
| <a id="flow-ca-signer-desk1"></a>ca-signer-desk1 | host [desk1](../hosts/desk1.md) | service [signer](../services.md#service-signer) | allow | tcp/443 | router [fw](../hosts/fw.md) | ca | desk1 reaches the signer signer. |
| <a id="flow-ca-signer-store"></a>ca-signer-store | host [store](../hosts/store.md) | service [signer](../services.md#service-signer) | allow | tcp/443 | router [fw](../hosts/fw.md) | ca | store reaches the signer signer. |
<!-- flows/dhcp.md -->
# Flows: DHCP

A segment's DHCP clients to the provider that leases on it.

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
| <a id="flow-dhcp-admin-fw"></a>dhcp-admin-fw | segment [admin](../network/admin.md) | service [dhcp](../services.md#service-dhcp) | allow | udp/67 | router [fw](../hosts/fw.md) | dhcp | Clients on admin reach their dhcp provider. |
| <a id="flow-dhcp-office-fw"></a>dhcp-office-fw | segment [office](../network/office.md) | service [dhcp](../services.md#service-dhcp) | allow | udp/67 | router [fw](../hosts/fw.md) | dhcp | Clients on office reach their dhcp provider. |
| <a id="flow-dhcp-guest-fw"></a>dhcp-guest-fw | segment [guest](../network/guest.md) | service [dhcp](../services.md#service-dhcp) | allow | udp/67 | router [fw](../hosts/fw.md) | dhcp | Clients on guest reach their dhcp provider. |
<!-- flows/dns-zone.md -->
# Flows: DNS zones

Every resolver host to each DNS zone's server.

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
| <a id="flow-dns-zone-cloud-names-hv1"></a>dns-zone-cloud-names-hv1 | host [hv1](../hosts/hv1.md) | service [cloud-names](../services.md#service-cloud-names) | allow | tcp/53 udp/53 | router [fw](../hosts/fw.md) | dns-zone | The resolver on hv1 asks cloud-names for its zone. |
| <a id="flow-dns-zone-lab-names-hv1"></a>dns-zone-lab-names-hv1 | host [hv1](../hosts/hv1.md) | service [lab-names](../services.md#service-lab-names) | allow | tcp/53 udp/53 | router [fw](../hosts/fw.md) | dns-zone | The resolver on hv1 asks lab-names for its zone. |
<!-- flows/egress.md -->
# Flows: Internet egress

A routed segment with `egress: allow` to the internet.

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
| <a id="flow-egress-admin"></a>egress-admin | segment [admin](../network/admin.md) | internet | allow | any | router [fw](../hosts/fw.md) | egress | admin reaches the internet; its egress is allow. |
| <a id="flow-egress-office"></a>egress-office | segment [office](../network/office.md) | internet | allow | any | router [fw](../hosts/fw.md) | egress | office reaches the internet; its egress is allow. |
| <a id="flow-egress-remote"></a>egress-remote | segment [remote](../network/remote.md) | internet | allow | any | router [fw](../hosts/fw.md) | egress | remote reaches the internet; its egress is allow. |
<!-- flows/forward-internet.md -->
# Flows: Port forwards open to the internet

Each entry of a forward's `from` that holds `any` or a foreign row, all of that list, to the service it publishes.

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
| <a id="flow-forward-cloud-license-any"></a>forward-cloud-license-any | group any | service [cloud-license](../services.md#service-cloud-license) | allow | tcp/5053 tcp/5054 | router [fw](../hosts/fw.md) | forward-internet | The forward of cloud-license admits any. |
<!-- flows/gateway-echo.md -->
# Flows: Pings to the gateway

A routed segment's clients pinging their appliance gateway.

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
| <a id="flow-ping-admin-fw"></a>ping-admin-fw | segment [admin](../network/admin.md) | segment [admin](../network/admin.md) | allow | icmp echo-request icmpv6 echo-request | router [fw](../hosts/fw.md) | gateway-echo | Clients on admin ping their gateway. |
| <a id="flow-ping-office-fw"></a>ping-office-fw | segment [office](../network/office.md) | segment [office](../network/office.md) | allow | icmp echo-request icmpv6 echo-request | router [fw](../hosts/fw.md) | gateway-echo | Clients on office ping their gateway. |
| <a id="flow-ping-guest-fw"></a>ping-guest-fw | segment [guest](../network/guest.md) | segment [guest](../network/guest.md) | allow | icmp echo-request icmpv6 echo-request | router [fw](../hosts/fw.md) | gateway-echo | Clients on guest ping their gateway. |
| <a id="flow-ping-remote-fw"></a>ping-remote-fw | segment [remote](../network/remote.md) | segment [remote](../network/remote.md) | allow | icmp echo-request icmpv6 echo-request | router [fw](../hosts/fw.md) | gateway-echo | Clients on remote ping their gateway. |
| <a id="flow-ping-roam-fw"></a>ping-roam-fw | segment [roam](../network/roam.md) | segment [roam](../network/roam.md) | allow | icmp echo-request icmpv6 echo-request | router [fw](../hosts/fw.md) | gateway-echo | Clients on roam ping their gateway. |
<!-- flows/general.md -->
# Flows: Declared flows

Flows the site declares without a category.

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  external_foreign_overlay_peers_108059["overlay-peers<br/>foreign"]
  group_admin_sources_3812d0["admin-sources<br/>source group"]
  group_clients["clients<br/>source group"]
  group_roamers["roamers<br/>source group"]
  segment_admin["admin<br/>198.51.100.0/26"]
  service_resolver["resolver<br/>dns on hv1"]
  service_smbfiles["smbfiles<br/>smb on store"]
  service_spoke_metrics_238b81["spoke-metrics<br/>http-app on probe"]
  service_sshd["sshd<br/>ssh on 6 hosts"]
  service_time["time<br/>ntp on hv1"]
  external_foreign_overlay_peers_108059 -->|"mesh-resolve: tcp/53 udp/53"| service_resolver
  external_foreign_overlay_peers_108059 -->|"mesh-ssh: tcp/22"| service_sshd
  group_admin_sources_3812d0 -->|"admin-ssh: any"| segment_admin
  group_admin_sources_3812d0 -->|"admin-metrics: tcp/9100"| service_spoke_metrics_238b81
  group_clients -->|"clients-resolve: tcp/53 udp/53"| service_resolver
  group_clients -->|"clients-metrics: tcp/9100"| service_spoke_metrics_238b81
  group_clients -->|"clients-time: udp/123"| service_time
  group_roamers -->|"roam-resolve: tcp/53 udp/53"| service_resolver
  group_roamers -->|"roam-files: tcp/445"| service_smbfiles
  classDef external fill:#fdf2f8,stroke:#db2777,stroke-dasharray:4 2
  classDef group fill:#fefce8,stroke:#ca8a04
  classDef segment fill:#eef6ff,stroke:#3b82f6
  classDef service fill:#ecfdf5,stroke:#059669
  class external_foreign_overlay_peers_108059 external
  class group_admin_sources_3812d0,group_clients,group_roamers group
  class segment_admin segment
  class service_resolver,service_smbfiles,service_spoke_metrics_238b81,service_sshd,service_time service
```

| Flow | From | To | Action | Ports | At |
|---|---|---|---|---|---|
| <a id="flow-clients-resolve"></a>clients-resolve | group [clients](index.md#group-clients) | service [resolver](../services.md#service-resolver) | allow | tcp/53 udp/53 | router [fw](../hosts/fw.md) |
| <a id="flow-clients-time"></a>clients-time | group [clients](index.md#group-clients) | service [time](../services.md#service-time) | allow | udp/123 | router [fw](../hosts/fw.md) |
| <a id="flow-roam-resolve"></a>roam-resolve | group [roamers](index.md#group-roamers) | service [resolver](../services.md#service-resolver) | allow | tcp/53 udp/53 | router [fw](../hosts/fw.md) |
| <a id="flow-roam-files"></a>roam-files | group [roamers](index.md#group-roamers) | service [smbfiles](../services.md#service-smbfiles) | allow | tcp/445 | router [fw](../hosts/fw.md); host [store](../hosts/store.md) |
| <a id="flow-admin-ssh"></a>admin-ssh | group [admin-sources](index.md#group-admin-sources) | segment [admin](../network/admin.md) | allow | any | host [quorum](../hosts/quorum.md) |
| <a id="flow-clients-metrics"></a>clients-metrics | group [clients](index.md#group-clients) | service [spoke-metrics](../services.md#service-spoke-metrics) | allow | tcp/9100 | router [fw](../hosts/fw.md) |
| <a id="flow-admin-metrics"></a>admin-metrics | group [admin-sources](index.md#group-admin-sources) | service [spoke-metrics](../services.md#service-spoke-metrics) | allow | tcp/9100 | router [fw](../hosts/fw.md) |
| <a id="flow-mesh-ssh"></a>mesh-ssh | foreign overlay-peers | service [sshd](../services.md#service-sshd) | allow | tcp/22 | router [fw](../hosts/fw.md); host [quorum](../hosts/quorum.md) |
| <a id="flow-mesh-resolve"></a>mesh-resolve | foreign overlay-peers | service [resolver](../services.md#service-resolver) | allow | tcp/53 udp/53 | router [fw](../hosts/fw.md) |
<!-- flows/implicit.md -->
# Flows: implicit

Every flow the model derives, with its kind (site.yml `policy`), what it follows from, the
mode of its kind and its state: applied, covered by a declared flow, off (policy.yml
`implicit_off`), or not applied (its kind in check or manual). A declared allow that holds
an implicit one takes its place; a declared deny is matched before any implicit allow.

| Flow | Kind | From | To | Ports | Follows from | Mode | State |
|---|---|---|---|---|---|---|---|
| [dhcp-admin-fw](dhcp.md#flow-dhcp-admin-fw) | dhcp | segment [admin](../network/admin.md) | service [dhcp](../services.md#service-dhcp) | udp/67 | Clients on admin reach their dhcp provider. | auto | applied |
| [pxe-admin-hv1](index.md#flow-pxe-admin-hv1) | pxe | segment [admin](../network/admin.md) | service [netboot](../services.md#service-netboot) | tcp/8080 udp/4011 udp/50000-50100 udp/67 udp/69 | Clients on admin reach their pxe provider. | auto | covered by [admin-ssh](general.md#flow-admin-ssh) |
| [dns-admin-hv1](index.md#flow-dns-admin-hv1) | dns | segment [admin](../network/admin.md) | service [resolver](../services.md#service-resolver) | tcp/53 udp/53 | Clients on admin reach their dns provider. | auto | covered by [admin-ssh](general.md#flow-admin-ssh) |
| [ntp-admin-hv1](index.md#flow-ntp-admin-hv1) | ntp | segment [admin](../network/admin.md) | service [time](../services.md#service-time) | udp/123 | Clients on admin reach their ntp provider. | auto | covered by [admin-ssh](general.md#flow-admin-ssh) |
| [dhcp-office-fw](dhcp.md#flow-dhcp-office-fw) | dhcp | segment [office](../network/office.md) | service [dhcp](../services.md#service-dhcp) | udp/67 | Clients on office reach their dhcp provider. | auto | applied |
| [dhcp-guest-fw](dhcp.md#flow-dhcp-guest-fw) | dhcp | segment [guest](../network/guest.md) | service [dhcp](../services.md#service-dhcp) | udp/67 | Clients on guest reach their dhcp provider. | auto | applied |
| [ping-admin-fw](gateway-echo.md#flow-ping-admin-fw) | gateway-echo | segment [admin](../network/admin.md) | segment [admin](../network/admin.md) | icmp echo-request icmpv6 echo-request | Clients on admin ping their gateway. | auto | applied |
| [ping-office-fw](gateway-echo.md#flow-ping-office-fw) | gateway-echo | segment [office](../network/office.md) | segment [office](../network/office.md) | icmp echo-request icmpv6 echo-request | Clients on office ping their gateway. | auto | applied |
| [ping-guest-fw](gateway-echo.md#flow-ping-guest-fw) | gateway-echo | segment [guest](../network/guest.md) | segment [guest](../network/guest.md) | icmp echo-request icmpv6 echo-request | Clients on guest ping their gateway. | auto | applied |
| [ping-remote-fw](gateway-echo.md#flow-ping-remote-fw) | gateway-echo | segment [remote](../network/remote.md) | segment [remote](../network/remote.md) | icmp echo-request icmpv6 echo-request | Clients on remote ping their gateway. | auto | applied |
| [ping-roam-fw](gateway-echo.md#flow-ping-roam-fw) | gateway-echo | segment [roam](../network/roam.md) | segment [roam](../network/roam.md) | icmp echo-request icmpv6 echo-request | Clients on roam ping their gateway. | auto | applied |
| [dns-zone-cloud-names-hv1](dns-zone.md#flow-dns-zone-cloud-names-hv1) | dns-zone | host [hv1](../hosts/hv1.md) | service [cloud-names](../services.md#service-cloud-names) | tcp/53 udp/53 | The resolver on hv1 asks cloud-names for its zone. | auto | applied |
| [dns-zone-lab-names-hv1](dns-zone.md#flow-dns-zone-lab-names-hv1) | dns-zone | host [hv1](../hosts/hv1.md) | service [lab-names](../services.md#service-lab-names) | tcp/53 udp/53 | The resolver on hv1 asks lab-names for its zone. | auto | applied |
| [ca-signer-remote](ca.md#flow-ca-signer-remote) | ca | segment [remote](../network/remote.md) | service [signer](../services.md#service-signer) | tcp/443 | remote reaches the signer signer. | auto | applied |
| [ca-signer-roam](ca.md#flow-ca-signer-roam) | ca | segment [roam](../network/roam.md) | service [signer](../services.md#service-signer) | tcp/443 | roam reaches the signer signer. | auto | applied |
| [ca-signer-desk1](ca.md#flow-ca-signer-desk1) | ca | host [desk1](../hosts/desk1.md) | service [signer](../services.md#service-signer) | tcp/443 | desk1 reaches the signer signer. | auto | applied |
| [ca-signer-store](ca.md#flow-ca-signer-store) | ca | host [store](../hosts/store.md) | service [signer](../services.md#service-signer) | tcp/443 | store reaches the signer signer. | auto | applied |
| [share-family](share.md#flow-share-family) | share | segment [office](../network/office.md) | service [smbfiles](../services.md#service-smbfiles) | tcp/445 | The clients of family mount from store. | auto | applied |
| [share-family-nfs](share.md#flow-share-family-nfs) | share | segment [office](../network/office.md) | service [nfsfiles](../services.md#service-nfsfiles) | tcp/2049 | The clients of family-nfs, scratch mount from store. | auto | applied |
| [syslog-logs-managed](syslog.md#flow-syslog-logs-managed) | syslog | class managed | service [logs](../services.md#service-logs) | tcp/514 | The managed hosts deliver their logs to logs. | auto | applied |
| [license-cloud-license-jump](license.md#flow-license-cloud-license-jump) | license | host [jump](../hosts/jump.md) | service [cloud-license](../services.md#service-cloud-license) | tcp/5053 tcp/5054 | The DCV seats of jump check out from cloud-license. | auto | applied |
| [forward-cloud-license-any](forward-internet.md#flow-forward-cloud-license-any) | forward-internet | group any | service [cloud-license](../services.md#service-cloud-license) | tcp/5053 tcp/5054 | The forward of cloud-license admits any. | auto | applied |
| [listener-ike](listener.md#flow-listener-ike) | listener | group any | service [ike](../services.md#service-ike) | esp udp/4500 udp/500 | The internet reaches ike. | auto | applied |
| [cluster-pair-hv2-hv1](index.md#flow-cluster-pair-hv2-hv1) | cluster | address [hv2](../hosts/hv2.md)/[admin](../network/admin.md) | segment [admin](../network/admin.md) | udp/5405-5412 tcp/22 tcp/8006 | hv2 reaches hv1 as a member of cluster pair. | auto | covered by [admin-ssh](general.md#flow-admin-ssh) |
| [cluster-pair-hv1-hv2](index.md#flow-cluster-pair-hv1-hv2) | cluster | address [hv1](../hosts/hv1.md)/[admin](../network/admin.md) | segment [admin](../network/admin.md) | udp/5405-5412 tcp/22 tcp/8006 | hv1 reaches hv2 as a member of cluster pair. | auto | covered by [admin-ssh](general.md#flow-admin-ssh) |
| [cluster-pair-hv1-quorum](index.md#flow-cluster-pair-hv1-quorum) | cluster | address [hv1](../hosts/hv1.md)/[admin](../network/admin.md) | service [quorum](../services.md#service-quorum) | tcp/5403 | hv1 votes through the quorum device of cluster pair. | auto | covered by [admin-ssh](general.md#flow-admin-ssh) |
| [cluster-pair-hv2-quorum](index.md#flow-cluster-pair-hv2-quorum) | cluster | address [hv2](../hosts/hv2.md)/[admin](../network/admin.md) | service [quorum](../services.md#service-quorum) | tcp/5403 | hv2 votes through the quorum device of cluster pair. | auto | covered by [admin-ssh](general.md#flow-admin-ssh) |
| [pve-management-hv1-admin](index.md#flow-pve-management-hv1-admin) | pve-management | segment [admin](../network/admin.md) | segment [admin](../network/admin.md) | tcp/3128 tcp/5900-5999 tcp/60000-60050 | Proxmox admits admin to its own ports on hv1. | auto | covered by [admin-ssh](general.md#flow-admin-ssh) |
| [pve-management-hv2-admin](index.md#flow-pve-management-hv2-admin) | pve-management | segment [admin](../network/admin.md) | segment [admin](../network/admin.md) | tcp/3128 tcp/5900-5999 tcp/60000-60050 | Proxmox admits admin to its own ports on hv2. | auto | covered by [admin-ssh](general.md#flow-admin-ssh) |
| [egress-admin](egress.md#flow-egress-admin) | egress | segment [admin](../network/admin.md) | internet | any | admin reaches the internet; its egress is allow. | auto | applied |
| [egress-office](egress.md#flow-egress-office) | egress | segment [office](../network/office.md) | internet | any | office reaches the internet; its egress is allow. | auto | applied |
| [egress-remote](egress.md#flow-egress-remote) | egress | segment [remote](../network/remote.md) | internet | any | remote reaches the internet; its egress is allow. | auto | applied |

## Held by declared rows

A declared allow that holds implicit flows takes their place by rule, a wide row too. Without
the row, the implicit flows alone would admit less (or more) at these places
(the site re-derived without the row).

| Row | Holds | Without it, less at | Without it, more at |
|---|---|---|---|
| [admin-ssh](general.md#flow-admin-ssh) | 9 entries, listed below the table | host [hv1](../hosts/hv1.md), host [hv2](../hosts/hv2.md), host [quorum](../hosts/quorum.md) | - |

- [admin-ssh](general.md#flow-admin-ssh), Holds: [pxe-admin-hv1](index.md#flow-pxe-admin-hv1) (pxe), [dns-admin-hv1](index.md#flow-dns-admin-hv1) (dns), [ntp-admin-hv1](index.md#flow-ntp-admin-hv1) (ntp), [cluster-pair-hv2-hv1](index.md#flow-cluster-pair-hv2-hv1) (cluster), [cluster-pair-hv1-hv2](index.md#flow-cluster-pair-hv1-hv2) (cluster), [cluster-pair-hv1-quorum](index.md#flow-cluster-pair-hv1-quorum) (cluster), [cluster-pair-hv2-quorum](index.md#flow-cluster-pair-hv2-quorum) (cluster), [pve-management-hv1-admin](index.md#flow-pve-management-hv1-admin) (pve-management), [pve-management-hv2-admin](index.md#flow-pve-management-hv2-admin) (pve-management)

## Admits the internet

Implicit flows whose source is every address.

| Flow | Kind | To | Ports | State |
|---|---|---|---|---|
| [forward-cloud-license-any](forward-internet.md#flow-forward-cloud-license-any) | forward-internet | service [cloud-license](../services.md#service-cloud-license) | tcp/5053 tcp/5054 | applied |
| [listener-ike](listener.md#flow-listener-ike) | listener | service [ike](../services.md#service-ike) | esp udp/4500 udp/500 | applied |
<!-- flows/index.md -->
# Flows

A category is what a flow follows from: a kind the model derives for a mechanism, or the
category a site gives its own flows. Each page below draws its flows and lists them.

A flow's ends read as their kind and name: a segment, host, service, class or source group of
this site; `internet`, every address outside the site's prefixes; `foreign <name>`, a set of
prefixes outside the site that `policy.yml` names, another site's network for instance.

- [Certificate authority](ca.md) (4 flows): VPN segments' people and hosts with a host certificate to the online signer.
- [DHCP](dhcp.md) (3 flows): A segment's DHCP clients to the provider that leases on it.
- [DNS zones](dns-zone.md) (2 flows): Every resolver host to each DNS zone's server.
- [Internet egress](egress.md) (3 flows): A routed segment with `egress: allow` to the internet.
- [Port forwards open to the internet](forward-internet.md) (1 flow): Each entry of a forward's `from` that holds `any` or a foreign row, all of that list, to the service it publishes.
- [Pings to the gateway](gateway-echo.md) (5 flows): A routed segment's clients pinging their appliance gateway.
- [Declared flows](general.md) (9 flows): Flows the site declares without a category.
- [Licence service](license.md) (1 flow): A DCV seat's providers to the license service it names.
- [VPN listeners](listener.md) (1 flow): The internet to an appliance's IKEv2 or WireGuard listener.
- [File shares](share.md) (2 flows): A share's clients to the service that exports it.
- [Log shipping](syslog.md) (1 flow): The hosts that run the syslog client to the sink they deliver to.

## Every rendered flow

"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

| Flow | Category | From | To | Action | Ports | Order | At |
|---|---|---|---|---|---|---|---|
| [ca-signer-remote](ca.md#flow-ca-signer-remote) | [Certificate authority](ca.md) | segment [remote](../network/remote.md) | service [signer](../services.md#service-signer) | allow | tcp/443 | normal | router [fw](../hosts/fw.md) |
| [ca-signer-roam](ca.md#flow-ca-signer-roam) | [Certificate authority](ca.md) | segment [roam](../network/roam.md) | service [signer](../services.md#service-signer) | allow | tcp/443 | normal | router [fw](../hosts/fw.md) |
| [ca-signer-desk1](ca.md#flow-ca-signer-desk1) | [Certificate authority](ca.md) | host [desk1](../hosts/desk1.md) | service [signer](../services.md#service-signer) | allow | tcp/443 | normal | router [fw](../hosts/fw.md) |
| [ca-signer-store](ca.md#flow-ca-signer-store) | [Certificate authority](ca.md) | host [store](../hosts/store.md) | service [signer](../services.md#service-signer) | allow | tcp/443 | normal | router [fw](../hosts/fw.md) |
| [dhcp-admin-fw](dhcp.md#flow-dhcp-admin-fw) | [DHCP](dhcp.md) | segment [admin](../network/admin.md) | service [dhcp](../services.md#service-dhcp) | allow | udp/67 | normal | router [fw](../hosts/fw.md) |
| [dhcp-office-fw](dhcp.md#flow-dhcp-office-fw) | [DHCP](dhcp.md) | segment [office](../network/office.md) | service [dhcp](../services.md#service-dhcp) | allow | udp/67 | normal | router [fw](../hosts/fw.md) |
| [dhcp-guest-fw](dhcp.md#flow-dhcp-guest-fw) | [DHCP](dhcp.md) | segment [guest](../network/guest.md) | service [dhcp](../services.md#service-dhcp) | allow | udp/67 | normal | router [fw](../hosts/fw.md) |
| [dns-zone-cloud-names-hv1](dns-zone.md#flow-dns-zone-cloud-names-hv1) | [DNS zones](dns-zone.md) | host [hv1](../hosts/hv1.md) | service [cloud-names](../services.md#service-cloud-names) | allow | tcp/53 udp/53 | normal | router [fw](../hosts/fw.md) |
| [dns-zone-lab-names-hv1](dns-zone.md#flow-dns-zone-lab-names-hv1) | [DNS zones](dns-zone.md) | host [hv1](../hosts/hv1.md) | service [lab-names](../services.md#service-lab-names) | allow | tcp/53 udp/53 | normal | router [fw](../hosts/fw.md) |
| [egress-admin](egress.md#flow-egress-admin) | [Internet egress](egress.md) | segment [admin](../network/admin.md) | internet | allow | any | normal | router [fw](../hosts/fw.md) |
| [egress-office](egress.md#flow-egress-office) | [Internet egress](egress.md) | segment [office](../network/office.md) | internet | allow | any | normal | router [fw](../hosts/fw.md) |
| [egress-remote](egress.md#flow-egress-remote) | [Internet egress](egress.md) | segment [remote](../network/remote.md) | internet | allow | any | normal | router [fw](../hosts/fw.md) |
| [forward-cloud-license-any](forward-internet.md#flow-forward-cloud-license-any) | [Port forwards open to the internet](forward-internet.md) | group any | service [cloud-license](../services.md#service-cloud-license) | allow | tcp/5053 tcp/5054 | normal | router [fw](../hosts/fw.md) |
| [ping-admin-fw](gateway-echo.md#flow-ping-admin-fw) | [Pings to the gateway](gateway-echo.md) | segment [admin](../network/admin.md) | segment [admin](../network/admin.md) | allow | icmp echo-request icmpv6 echo-request | normal | router [fw](../hosts/fw.md) |
| [ping-office-fw](gateway-echo.md#flow-ping-office-fw) | [Pings to the gateway](gateway-echo.md) | segment [office](../network/office.md) | segment [office](../network/office.md) | allow | icmp echo-request icmpv6 echo-request | normal | router [fw](../hosts/fw.md) |
| [ping-guest-fw](gateway-echo.md#flow-ping-guest-fw) | [Pings to the gateway](gateway-echo.md) | segment [guest](../network/guest.md) | segment [guest](../network/guest.md) | allow | icmp echo-request icmpv6 echo-request | normal | router [fw](../hosts/fw.md) |
| [ping-remote-fw](gateway-echo.md#flow-ping-remote-fw) | [Pings to the gateway](gateway-echo.md) | segment [remote](../network/remote.md) | segment [remote](../network/remote.md) | allow | icmp echo-request icmpv6 echo-request | normal | router [fw](../hosts/fw.md) |
| [ping-roam-fw](gateway-echo.md#flow-ping-roam-fw) | [Pings to the gateway](gateway-echo.md) | segment [roam](../network/roam.md) | segment [roam](../network/roam.md) | allow | icmp echo-request icmpv6 echo-request | normal | router [fw](../hosts/fw.md) |
| [clients-resolve](general.md#flow-clients-resolve) | [Declared flows](general.md) | group [clients](#group-clients) | service [resolver](../services.md#service-resolver) | allow | tcp/53 udp/53 | normal | router [fw](../hosts/fw.md) |
| [clients-time](general.md#flow-clients-time) | [Declared flows](general.md) | group [clients](#group-clients) | service [time](../services.md#service-time) | allow | udp/123 | normal | router [fw](../hosts/fw.md) |
| [roam-resolve](general.md#flow-roam-resolve) | [Declared flows](general.md) | group [roamers](#group-roamers) | service [resolver](../services.md#service-resolver) | allow | tcp/53 udp/53 | normal | router [fw](../hosts/fw.md) |
| [roam-files](general.md#flow-roam-files) | [Declared flows](general.md) | group [roamers](#group-roamers) | service [smbfiles](../services.md#service-smbfiles) | allow | tcp/445 | normal | router [fw](../hosts/fw.md); host [store](../hosts/store.md) |
| [admin-ssh](general.md#flow-admin-ssh) | [Declared flows](general.md) | group [admin-sources](#group-admin-sources) | segment [admin](../network/admin.md) | allow | any | normal | host [quorum](../hosts/quorum.md) |
| [clients-metrics](general.md#flow-clients-metrics) | [Declared flows](general.md) | group [clients](#group-clients) | service [spoke-metrics](../services.md#service-spoke-metrics) | allow | tcp/9100 | normal | router [fw](../hosts/fw.md) |
| [admin-metrics](general.md#flow-admin-metrics) | [Declared flows](general.md) | group [admin-sources](#group-admin-sources) | service [spoke-metrics](../services.md#service-spoke-metrics) | allow | tcp/9100 | normal | router [fw](../hosts/fw.md) |
| [mesh-ssh](general.md#flow-mesh-ssh) | [Declared flows](general.md) | foreign overlay-peers | service [sshd](../services.md#service-sshd) | allow | tcp/22 | normal | router [fw](../hosts/fw.md); host [quorum](../hosts/quorum.md) |
| [mesh-resolve](general.md#flow-mesh-resolve) | [Declared flows](general.md) | foreign overlay-peers | service [resolver](../services.md#service-resolver) | allow | tcp/53 udp/53 | normal | router [fw](../hosts/fw.md) |
| [license-cloud-license-jump](license.md#flow-license-cloud-license-jump) | [Licence service](license.md) | host [jump](../hosts/jump.md) | service [cloud-license](../services.md#service-cloud-license) | allow | tcp/5053 tcp/5054 | normal | router [fw](../hosts/fw.md) |
| [listener-ike](listener.md#flow-listener-ike) | [VPN listeners](listener.md) | group any | service [ike](../services.md#service-ike) | allow | esp udp/4500 udp/500 | normal | router [fw](../hosts/fw.md) |
| [share-family](share.md#flow-share-family) | [File shares](share.md) | segment [office](../network/office.md) | service [smbfiles](../services.md#service-smbfiles) | allow | tcp/445 | normal | host [store](../hosts/store.md) |
| [share-family-nfs](share.md#flow-share-family-nfs) | [File shares](share.md) | segment [office](../network/office.md) | service [nfsfiles](../services.md#service-nfsfiles) | allow | tcp/2049 | normal | host [store](../hosts/store.md) |
| [syslog-logs-managed](syslog.md#flow-syslog-logs-managed) | [Log shipping](syslog.md) | class managed | service [logs](../services.md#service-logs) | allow | tcp/514 | normal | router [fw](../hosts/fw.md) |

## Covered, rendered nowhere

| Flow | From | To | Ports | Derived |
|---|---|---|---|---|
| <a id="flow-pxe-admin-hv1"></a>pxe-admin-hv1 | segment [admin](../network/admin.md) | service [netboot](../services.md#service-netboot) | tcp/8080 udp/4011 udp/50000-50100 udp/67 udp/69 | pxe |
| <a id="flow-dns-admin-hv1"></a>dns-admin-hv1 | segment [admin](../network/admin.md) | service [resolver](../services.md#service-resolver) | tcp/53 udp/53 | dns |
| <a id="flow-ntp-admin-hv1"></a>ntp-admin-hv1 | segment [admin](../network/admin.md) | service [time](../services.md#service-time) | udp/123 | ntp |
| <a id="flow-cluster-pair-hv2-hv1"></a>cluster-pair-hv2-hv1 | address [hv2](../hosts/hv2.md)/[admin](../network/admin.md) | segment [admin](../network/admin.md) | udp/5405-5412 tcp/22 tcp/8006 | cluster |
| <a id="flow-cluster-pair-hv1-hv2"></a>cluster-pair-hv1-hv2 | address [hv1](../hosts/hv1.md)/[admin](../network/admin.md) | segment [admin](../network/admin.md) | udp/5405-5412 tcp/22 tcp/8006 | cluster |
| <a id="flow-cluster-pair-hv1-quorum"></a>cluster-pair-hv1-quorum | address [hv1](../hosts/hv1.md)/[admin](../network/admin.md) | service [quorum](../services.md#service-quorum) | tcp/5403 | cluster |
| <a id="flow-cluster-pair-hv2-quorum"></a>cluster-pair-hv2-quorum | address [hv2](../hosts/hv2.md)/[admin](../network/admin.md) | service [quorum](../services.md#service-quorum) | tcp/5403 | cluster |
| <a id="flow-pve-management-hv1-admin"></a>pve-management-hv1-admin | segment [admin](../network/admin.md) | segment [admin](../network/admin.md) | tcp/3128 tcp/5900-5999 tcp/60000-60050 | pve-management |
| <a id="flow-pve-management-hv2-admin"></a>pve-management-hv2-admin | segment [admin](../network/admin.md) | segment [admin](../network/admin.md) | tcp/3128 tcp/5900-5999 tcp/60000-60050 | pve-management |

## Source groups

The names a flow's `from` gives a set of segments, hosts and other groups by (`policy.yml`
`groups`).

| Group | Segments |
|---|---|
| <a id="group-admin-sources"></a>admin-sources | [admin](../network/admin.md) |
| <a id="group-clients"></a>clients | [office](../network/office.md), [guest](../network/guest.md) |
| <a id="group-roamers"></a>roamers | [roam](../network/roam.md) |
<!-- flows/license.md -->
# Flows: Licence service

A DCV seat's providers to the license service it names.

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
| <a id="flow-license-cloud-license-jump"></a>license-cloud-license-jump | host [jump](../hosts/jump.md) | service [cloud-license](../services.md#service-cloud-license) | allow | tcp/5053 tcp/5054 | router [fw](../hosts/fw.md) | license | The DCV seats of jump check out from cloud-license. |
<!-- flows/listener.md -->
# Flows: VPN listeners

The internet to an appliance's IKEv2 or WireGuard listener.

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
| <a id="flow-listener-ike"></a>listener-ike | group any | service [ike](../services.md#service-ike) | allow | esp udp/4500 udp/500 | router [fw](../hosts/fw.md) | listener | The internet reaches ike. |
<!-- flows/share.md -->
# Flows: File shares

A share's clients to the service that exports it.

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
| <a id="flow-share-family"></a>share-family | segment [office](../network/office.md) | service [smbfiles](../services.md#service-smbfiles) | allow | tcp/445 | host [store](../hosts/store.md) | share | The clients of family mount from store. |
| <a id="flow-share-family-nfs"></a>share-family-nfs | segment [office](../network/office.md) | service [nfsfiles](../services.md#service-nfsfiles) | allow | tcp/2049 | host [store](../hosts/store.md) | share | The clients of family-nfs, scratch mount from store. |
<!-- flows/syslog.md -->
# Flows: Log shipping

The hosts that run the syslog client to the sink they deliver to.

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
| <a id="flow-syslog-logs-managed"></a>syslog-logs-managed | class managed | service [logs](../services.md#service-logs) | allow | tcp/514 | router [fw](../hosts/fw.md) | syslog | The managed hosts deliver their logs to logs. |
