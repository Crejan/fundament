<!-- flows/command-account.md -->
# Flows: Command accounts

A command account's callers to the account's host on ssh.

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  host_acme1["acme1<br/>host"]
  host_spoke1["spoke1<br/>host"]
  host_store["store<br/>host"]
  segment_admin["admin<br/>192.0.2.0/26"]
  service_bastion["bastion<br/>ssh-bastion on jump"]
  service_sshd["sshd<br/>ssh on 7 hosts"]
  host_acme1 -->|"command-cert-push-spoke1-acme1: tcp/22"| service_sshd
  host_spoke1 -->|"command-anchor-sync-anchor1-spoke1: tcp/22"| service_sshd
  host_store -->|"command-inventory-pull-jump-store: tcp/22"| service_bastion
  host_store -->|"command-inventory-pull-anchor1-store: tcp/22"| service_sshd
  host_store -->|"command-inventory-pull-desk1-store: tcp/22"| service_sshd
  host_store -->|"command-inventory-pull-dir1-store: tcp/22"| service_sshd
  host_store -->|"command-inventory-pull-hv1-store: tcp/22"| service_sshd
  host_store -->|"command-inventory-pull-spoke1-store: tcp/22"| service_sshd
  host_store -->|"command-inventory-pull-store-store: tcp/22"| service_sshd
  segment_admin -->|"command-diag-agent-anchor1: tcp/22"| service_sshd
  segment_admin -->|"command-diag-agent-desk1: tcp/22"| service_sshd
  segment_admin -->|"command-diag-agent-dir1: tcp/22"| service_sshd
  segment_admin -->|"command-diag-agent-hv1: tcp/22"| service_sshd
  segment_admin -->|"command-diag-agent-spoke1: tcp/22"| service_sshd
  segment_admin -->|"command-diag-agent-store: tcp/22"| service_sshd
  classDef host fill:#f5f5f4,stroke:#57534e
  classDef segment fill:#eef6ff,stroke:#3b82f6
  classDef service fill:#ecfdf5,stroke:#059669
  class host_acme1,host_spoke1,host_store host
  class segment_admin segment
  class service_bastion,service_sshd service
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| <a id="flow-command-cert-push-spoke1-acme1"></a>command-cert-push-spoke1-acme1 | host [acme1](../hosts/acme1.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | router [fw](../hosts/fw.md); host [spoke1](../hosts/spoke1.md) | command-account | Callers of cert-push reach spoke1. |
| <a id="flow-command-anchor-sync-anchor1-spoke1"></a>command-anchor-sync-anchor1-spoke1 | host [spoke1](../hosts/spoke1.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | router [fw](../hosts/fw.md); host [anchor1](../hosts/anchor1.md) | command-account | Callers of anchor-sync reach anchor1. |
| <a id="flow-command-diag-agent-anchor1"></a>command-diag-agent-anchor1 | segment [admin](../network/admin.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | host [anchor1](../hosts/anchor1.md) | command-account | Callers of diag-agent reach anchor1. |
| <a id="flow-command-diag-agent-desk1"></a>command-diag-agent-desk1 | segment [admin](../network/admin.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | router [fw](../hosts/fw.md); host [desk1](../hosts/desk1.md) | command-account | Callers of diag-agent reach desk1. |
| <a id="flow-command-diag-agent-dir1"></a>command-diag-agent-dir1 | segment [admin](../network/admin.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | router [fw](../hosts/fw.md); host [dir1](../hosts/dir1.md) | command-account | Callers of diag-agent reach dir1. |
| <a id="flow-command-diag-agent-hv1"></a>command-diag-agent-hv1 | segment [admin](../network/admin.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | router [fw](../hosts/fw.md) | command-account | Callers of diag-agent reach hv1. |
| <a id="flow-command-diag-agent-spoke1"></a>command-diag-agent-spoke1 | segment [admin](../network/admin.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | router [fw](../hosts/fw.md); host [spoke1](../hosts/spoke1.md) | command-account | Callers of diag-agent reach spoke1. |
| <a id="flow-command-diag-agent-store"></a>command-diag-agent-store | segment [admin](../network/admin.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | router [fw](../hosts/fw.md); host [store](../hosts/store.md) | command-account | Callers of diag-agent reach store. |
| <a id="flow-command-inventory-pull-anchor1-store"></a>command-inventory-pull-anchor1-store | host [store](../hosts/store.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | router [fw](../hosts/fw.md); host [anchor1](../hosts/anchor1.md) | command-account | Callers of inventory-pull reach anchor1. |
| <a id="flow-command-inventory-pull-desk1-store"></a>command-inventory-pull-desk1-store | host [store](../hosts/store.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | host [desk1](../hosts/desk1.md) | command-account | Callers of inventory-pull reach desk1. |
| <a id="flow-command-inventory-pull-dir1-store"></a>command-inventory-pull-dir1-store | host [store](../hosts/store.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | host [dir1](../hosts/dir1.md) | command-account | Callers of inventory-pull reach dir1. |
| <a id="flow-command-inventory-pull-hv1-store"></a>command-inventory-pull-hv1-store | host [store](../hosts/store.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | router [fw](../hosts/fw.md) | command-account | Callers of inventory-pull reach hv1. |
| <a id="flow-command-inventory-pull-jump-store"></a>command-inventory-pull-jump-store | host [store](../hosts/store.md) | service [bastion](../services.md#service-bastion) | allow | tcp/22 | host [jump](../hosts/jump.md) | command-account | Callers of inventory-pull reach jump. |
| <a id="flow-command-inventory-pull-spoke1-store"></a>command-inventory-pull-spoke1-store | host [store](../hosts/store.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | router [fw](../hosts/fw.md); host [spoke1](../hosts/spoke1.md) | command-account | Callers of inventory-pull reach spoke1. |
| <a id="flow-command-inventory-pull-store-store"></a>command-inventory-pull-store-store | host [store](../hosts/store.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | host [store](../hosts/store.md) | command-account | Callers of inventory-pull reach store. |
<!-- flows/dhcp.md -->
# Flows: DHCP

A segment's DHCP clients to the provider that leases on it.

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  segment_admin["admin<br/>192.0.2.0/26"]
  segment_guest["guest<br/>192.0.2.128/26"]
  segment_office["office<br/>192.0.2.64/26"]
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
<!-- flows/directory.md -->
# Flows: Directory clients

The realm's members to each directory service's client endpoints.

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  external_class_directory_client_56d16f["directory-client<br/>class"]
  service_directory["directory<br/>identity on dir1"]
  external_class_directory_client_56d16f -->|"directory-directory-directory-client: tcp/443 tcp/464 tcp/636 tcp/88 udp/88"| service_directory
  classDef external fill:#fdf2f8,stroke:#db2777,stroke-dasharray:4 2
  classDef service fill:#ecfdf5,stroke:#059669
  class external_class_directory_client_56d16f external
  class service_directory service
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| <a id="flow-directory-directory-directory-client"></a>directory-directory-directory-client | class directory-client | service [directory](../services.md#service-directory) | allow | tcp/443 tcp/464 tcp/636 tcp/88 udp/88 | host [dir1](../hosts/dir1.md) | directory | The realm members of directory-client reach the directory directory. |
<!-- flows/dns.md -->
# Flows: Name resolution

A segment's hosts to the resolver serving on it.

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  segment_guest["guest<br/>192.0.2.128/26"]
  segment_office["office<br/>192.0.2.64/26"]
  service_resolver["resolver<br/>dns on fw"]
  segment_guest -->|"dns-guest-fw: tcp/53 udp/53"| service_resolver
  segment_office -->|"dns-office-fw: tcp/53 udp/53"| service_resolver
  classDef segment fill:#eef6ff,stroke:#3b82f6
  classDef service fill:#ecfdf5,stroke:#059669
  class segment_guest,segment_office segment
  class service_resolver service
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| <a id="flow-dns-office-fw"></a>dns-office-fw | segment [office](../network/office.md) | service [resolver](../services.md#service-resolver) | allow | tcp/53 udp/53 | router [fw](../hosts/fw.md) | dns | Clients on office reach their dns provider. |
| <a id="flow-dns-guest-fw"></a>dns-guest-fw | segment [guest](../network/guest.md) | service [resolver](../services.md#service-resolver) | allow | tcp/53 udp/53 | router [fw](../hosts/fw.md) | dns | Clients on guest reach their dns provider. |
<!-- flows/egress.md -->
# Flows: Internet egress

A routed segment with `egress: allow` to the internet.

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  external_internet_internet_05b2e5["internet<br/>internet"]
  segment_admin["admin<br/>192.0.2.0/26"]
  segment_guest["guest<br/>192.0.2.128/26"]
  segment_office["office<br/>192.0.2.64/26"]
  segment_admin -->|"admin-updates: any"| external_internet_internet_05b2e5
  segment_guest -->|"egress-guest: any"| external_internet_internet_05b2e5
  segment_office -->|"egress-office: any"| external_internet_internet_05b2e5
  classDef external fill:#fdf2f8,stroke:#db2777,stroke-dasharray:4 2
  classDef segment fill:#eef6ff,stroke:#3b82f6
  class external_internet_internet_05b2e5 external
  class segment_admin,segment_guest,segment_office segment
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| <a id="flow-admin-updates"></a>admin-updates | segment [admin](../network/admin.md) | internet | allow | any | router [fw](../hosts/fw.md) |  | The management segment fetches updates; its default is deny. |
| <a id="flow-egress-office"></a>egress-office | segment [office](../network/office.md) | internet | allow | any | router [fw](../hosts/fw.md) | egress | office reaches the internet; its egress is allow. |
| <a id="flow-egress-guest"></a>egress-guest | segment [guest](../network/guest.md) | internet | allow | any | router [fw](../hosts/fw.md) | egress | guest reaches the internet; its egress is allow. |
<!-- flows/field.md -->
# Flows: Field

Flows the site declares in the category field.

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  host_desk1_fb0_f8bca5["desk1/fb0<br/>interface"]
  host_hv1["hv1<br/>host"]
  host_hv1 -->|"fieldbus: any"| host_desk1_fb0_f8bca5
  classDef host fill:#f5f5f4,stroke:#57534e
  class host_desk1_fb0_f8bca5,host_hv1 host
```

| Flow | From | To | Action | Ports | At |
|---|---|---|---|---|---|
| <a id="flow-fieldbus"></a>fieldbus | host [hv1](../hosts/hv1.md) | interface [desk1](../hosts/desk1.md)/fb0 | allow | any | host [desk1](../hosts/desk1.md) |
<!-- flows/forward-internet.md -->
# Flows: Port forwards open to the internet

Each entry of a forward's `from` that holds `any` or a foreign row, all of that list, to the service it publishes.

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  external_foreign_partner_4d9353["partner<br/>foreign"]
  group_any["any<br/>source group"]
  service_pages["pages<br/>static-site on spoke1"]
  service_proxy["proxy<br/>reverse-proxy on jump"]
  external_foreign_partner_4d9353 -->|"forward-pages-partner: tcp/8080"| service_pages
  group_any -->|"forward-proxy-any: tcp/443"| service_proxy
  classDef external fill:#fdf2f8,stroke:#db2777,stroke-dasharray:4 2
  classDef group fill:#fefce8,stroke:#ca8a04
  classDef service fill:#ecfdf5,stroke:#059669
  class external_foreign_partner_4d9353 external
  class group_any group
  class service_pages,service_proxy service
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| <a id="flow-forward-proxy-any"></a>forward-proxy-any | group any | service [proxy](../services.md#service-proxy) | allow | tcp/443 | host [jump](../hosts/jump.md) | forward-internet | The forward of proxy admits any. |
| <a id="flow-forward-pages-partner"></a>forward-pages-partner | foreign partner | service [pages](../services.md#service-pages) | allow | tcp/8080 | host [spoke1](../hosts/spoke1.md) | forward-internet | The forward of pages admits partner. |
<!-- flows/gateway-echo.md -->
# Flows: Pings to the gateway

A routed segment's clients pinging their appliance gateway.

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  segment_admin["admin<br/>192.0.2.0/26"]
  segment_guest["guest<br/>192.0.2.128/26"]
  segment_office["office<br/>192.0.2.64/26"]
  segment_remote["remote<br/>198.51.100.128/26"]
  segment_admin -->|"ping-admin-fw: icmp echo-request icmpv6 echo-request"| segment_admin
  segment_guest -->|"ping-guest-fw: icmp echo-request icmpv6 echo-request"| segment_guest
  segment_office -->|"ping-office-fw: icmp echo-request icmpv6 echo-request"| segment_office
  segment_remote -->|"ping-remote-fw: icmp echo-request icmpv6 echo-request"| segment_remote
  classDef segment fill:#eef6ff,stroke:#3b82f6
  class segment_admin,segment_guest,segment_office,segment_remote segment
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| <a id="flow-ping-admin-fw"></a>ping-admin-fw | segment [admin](../network/admin.md) | segment [admin](../network/admin.md) | allow | icmp echo-request icmpv6 echo-request | router [fw](../hosts/fw.md) | gateway-echo | Clients on admin ping their gateway. |
| <a id="flow-ping-office-fw"></a>ping-office-fw | segment [office](../network/office.md) | segment [office](../network/office.md) | allow | icmp echo-request icmpv6 echo-request | router [fw](../hosts/fw.md) | gateway-echo | Clients on office ping their gateway. |
| <a id="flow-ping-guest-fw"></a>ping-guest-fw | segment [guest](../network/guest.md) | segment [guest](../network/guest.md) | allow | icmp echo-request icmpv6 echo-request | router [fw](../hosts/fw.md) | gateway-echo | Clients on guest ping their gateway. |
| <a id="flow-ping-remote-fw"></a>ping-remote-fw | segment [remote](../network/remote.md) | segment [remote](../network/remote.md) | allow | icmp echo-request icmpv6 echo-request | router [fw](../hosts/fw.md) | gateway-echo | Clients on remote ping their gateway. |
<!-- flows/general.md -->
# Flows: Declared flows

Flows the site declares without a category.

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  external_foreign_partner_4d9353["partner<br/>foreign"]
  external_fqdn_mirror_example_org_9ee039["mirror.example.org<br/>fqdn"]
  external_fqdn_tracker_example_net_83e0d2["tracker.example.net<br/>fqdn"]
  external_multicast_224_0_0_251_f58849["224.0.0.251<br/>multicast"]
  group_admin_sources_3812d0["admin-sources<br/>source group"]
  group_operators["operators<br/>source group"]
  group_staff["staff<br/>source group"]
  group_visitors["visitors<br/>source group"]
  segment_admin["admin<br/>192.0.2.0/26"]
  segment_guest["guest<br/>192.0.2.128/26"]
  segment_nodes["nodes<br/>198.51.100.64/27"]
  segment_office["office<br/>192.0.2.64/26"]
  service_bastion["bastion<br/>ssh-bastion on jump"]
  service_files["files<br/>nfs on store"]
  service_logs["logs<br/>syslog on store"]
  service_node_metrics_02d67b["node-metrics<br/>node-exporter on 7 hosts"]
  service_time["time<br/>ntp on fw"]
  service_wiki["wiki<br/>wiki on jump"]
  group_admin_sources_3812d0 -->|"admin-ssh: any"| segment_admin
  group_admin_sources_3812d0 -->|"admin-bastion: icmp icmpv6 tcp/22"| service_bastion
  group_operators -->|"manage: any"| segment_admin
  group_operators -->|"operators-office: any"| segment_office
  group_operators -->|"scrape: tcp/9100"| service_node_metrics_02d67b
  group_staff -->|"staff-to-files: tcp/2049"| service_files
  group_staff -->|"ping-wiki: icmp echo-request tcp/8443"| service_wiki
  group_visitors -.-x|"DENY visitors-not-partner: any"| external_foreign_partner_4d9353
  group_visitors -.-x|"DENY visitors-not-tracker: any"| external_fqdn_tracker_example_net_83e0d2
  group_visitors -.-x|"DENY visitors-not-admin: any"| segment_admin
  group_visitors -->|"visitors-demo: tcp/8443"| segment_office
  group_visitors -->|"visitors-to-bastion: icmp icmpv6 tcp/22"| service_bastion
  group_visitors -->|"visitors-time: udp/123"| service_time
  segment_guest -->|"portal-wiki: icmp echo-request tcp/8443"| service_wiki
  segment_nodes -->|"nodes-to-wiki: icmp echo-request tcp/8443"| service_wiki
  segment_office -->|"office-mirror: tcp/443"| external_fqdn_mirror_example_org_9ee039
  segment_office -->|"mdns-office: udp/5353"| external_multicast_224_0_0_251_f58849
  segment_office -->|"office-logs: tcp/514 tcp/6514"| service_logs
  classDef external fill:#fdf2f8,stroke:#db2777,stroke-dasharray:4 2
  classDef group fill:#fefce8,stroke:#ca8a04
  classDef segment fill:#eef6ff,stroke:#3b82f6
  classDef service fill:#ecfdf5,stroke:#059669
  class external_foreign_partner_4d9353,external_fqdn_mirror_example_org_9ee039,external_fqdn_tracker_example_net_83e0d2,external_multicast_224_0_0_251_f58849 external
  class group_admin_sources_3812d0,group_operators,group_staff,group_visitors group
  class segment_admin,segment_guest,segment_nodes,segment_office segment
  class service_bastion,service_files,service_logs,service_node_metrics_02d67b,service_time,service_wiki service
```

| Flow | From | To | Action | Ports | At | Why | Note |
|---|---|---|---|---|---|---|---|
| <a id="flow-manage"></a>manage | group [operators](index.md#group-operators) | segment [admin](../network/admin.md) | allow | any | router [fw](../hosts/fw.md); host [anchor1](../hosts/anchor1.md) | Operators reach everything on the management segment. | The [management segment](https://example.org/net/admin) is theirs alone. |
| <a id="flow-visitors-to-bastion"></a>visitors-to-bastion | group [visitors](index.md#group-visitors) | service [bastion](../services.md#service-bastion) | allow | icmp icmpv6 tcp/22 | router [fw](../hosts/fw.md); host [jump](../hosts/jump.md) | Guests may only jump through the bastion. |  |
| <a id="flow-staff-to-files"></a>staff-to-files | group [staff](index.md#group-staff) | service [files](../services.md#service-files) | allow | tcp/2049 | router [fw](../hosts/fw.md); host [store](../hosts/store.md) |  |  |
| <a id="flow-scrape"></a>scrape | group [operators](index.md#group-operators) | service [node-metrics](../services.md#service-node-metrics) | allow | tcp/9100 | router [fw](../hosts/fw.md); 6 hosts |  |  |
| <a id="flow-visitors-not-admin"></a>visitors-not-admin | group [visitors](index.md#group-visitors) | segment [admin](../network/admin.md) | deny | any | router [fw](../hosts/fw.md); host [anchor1](../hosts/anchor1.md) | Guests never reach the management segment. |  |
| <a id="flow-ping-wiki"></a>ping-wiki | group [staff](index.md#group-staff) | service [wiki](../services.md#service-wiki) | allow | icmp echo-request tcp/8443 | router [fw](../hosts/fw.md); host [jump](../hosts/jump.md) |  |  |
| <a id="flow-admin-ssh"></a>admin-ssh | group [admin-sources](index.md#group-admin-sources) | segment [admin](../network/admin.md) | allow | any | router [fw](../hosts/fw.md); host [anchor1](../hosts/anchor1.md) | The controller and the admin pool reach the management segment. |  |
| <a id="flow-admin-bastion"></a>admin-bastion | group [admin-sources](index.md#group-admin-sources) | service [bastion](../services.md#service-bastion) | allow | icmp icmpv6 tcp/22 | router [fw](../hosts/fw.md); host [jump](../hosts/jump.md) |  |  |
| <a id="flow-visitors-time"></a>visitors-time | group [visitors](index.md#group-visitors) | service [time](../services.md#service-time) | allow | udp/123 | router [fw](../hosts/fw.md) |  |  |
| <a id="flow-nodes-to-wiki"></a>nodes-to-wiki | segment [nodes](../network/nodes.md) | service [wiki](../services.md#service-wiki) | allow | icmp echo-request tcp/8443 | host [jump](../hosts/jump.md) | Booked nodes reach the one service they consume through the tunnel. |  |
| <a id="flow-visitors-not-partner"></a>visitors-not-partner | group [visitors](index.md#group-visitors) | foreign partner | deny | any | router [fw](../hosts/fw.md) | Guests never reach the partner, IPv6 included though their segment has none. |  |
| <a id="flow-operators-office"></a>operators-office | group [operators](index.md#group-operators) | segment [office](../network/office.md) | allow | any | router [fw](../hosts/fw.md) | The appliance passes operators on; each host's own firewall stays narrow. |  |
| <a id="flow-visitors-demo"></a>visitors-demo | group [visitors](index.md#group-visitors) | segment [office](../network/office.md) | allow | tcp/8443 | router [fw](../hosts/fw.md); host [desk1](../hosts/desk1.md), [dir1](../hosts/dir1.md), [jump](../hosts/jump.md), [store](../hosts/store.md) | Whichever office machine shows the demo. |  |
| <a id="flow-mdns-office"></a>mdns-office | segment [office](../network/office.md) | multicast 224.0.0.251 | allow | udp/5353 | router [fw](../hosts/fw.md) | Office clients browse and announce services on their own segment. |  |
| <a id="flow-visitors-not-tracker"></a>visitors-not-tracker | group [visitors](index.md#group-visitors) | fqdn tracker.example.net | deny | any | router [fw](../hosts/fw.md) | Late, yet ahead of the guests' egress pass it overlaps. |  |
| <a id="flow-office-mirror"></a>office-mirror | segment [office](../network/office.md) | fqdn mirror.example.org | allow | tcp/443 | router [fw](../hosts/fw.md) |  |  |
| <a id="flow-office-logs"></a>office-logs | segment [office](../network/office.md) | service [logs](../services.md#service-logs) | allow | tcp/514 tcp/6514 | router [fw](../hosts/fw.md); host [store](../hosts/store.md) | Office hosts ship their logs, through the forward on hv1 too. |  |
| <a id="flow-portal-wiki"></a>portal-wiki | portal [guest](../network/guest.md) | service [wiki](../services.md#service-wiki) | allow | icmp echo-request tcp/8443 | router [fw](../hosts/fw.md) | Guests the portal signed in reach the wiki; the rest of the segment does not. |  |
<!-- flows/idp-federation.md -->
# Flows: Identity provider to directory

The IdP to the directory it federates, on ldaps.

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  host_store["store<br/>host"]
  service_directory["directory<br/>identity on dir1"]
  host_store -->|"idp-federation: tcp/636"| service_directory
  classDef host fill:#f5f5f4,stroke:#57534e
  classDef service fill:#ecfdf5,stroke:#059669
  class host_store host
  class service_directory service
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| <a id="flow-idp-federation"></a>idp-federation | host [store](../hosts/store.md) | service [directory](../services.md#service-directory) | allow | tcp/636 | host [dir1](../hosts/dir1.md) | idp-federation | The IdP reads the directory it federates. |
<!-- flows/implicit.md -->
# Flows: implicit

Every flow the model derives, with its kind (site.yml `policy`), what it follows from, the
mode of its kind and its state: applied, covered by a declared flow, off (policy.yml
`implicit_off`), or not applied (its kind in check or manual). A declared allow that holds
an implicit one takes its place; a declared deny is matched before any implicit allow.

| Flow | Kind | From | To | Ports | Follows from | Mode | State |
|---|---|---|---|---|---|---|---|
| [dhcp-admin-fw](dhcp.md#flow-dhcp-admin-fw) | dhcp | segment [admin](../network/admin.md) | service [dhcp](../services.md#service-dhcp) | udp/67 | Clients on admin reach their dhcp provider. | auto | applied |
| [pxe-admin-hv1](index.md#flow-pxe-admin-hv1) | pxe | segment [admin](../network/admin.md) | service [netboot](../services.md#service-netboot) | tcp/8080 udp/4011 udp/50000-50100 udp/67 udp/69 | Clients on admin reach their pxe provider. | auto | covered by [manage](general.md#flow-manage) |
| [dns-admin-fw](index.md#flow-dns-admin-fw) | dns | segment [admin](../network/admin.md) | service [resolver](../services.md#service-resolver) | tcp/53 udp/53 | Clients on admin reach their dns provider. | auto | covered by [manage](general.md#flow-manage) |
| [ntp-admin-fw](index.md#flow-ntp-admin-fw) | ntp | segment [admin](../network/admin.md) | service [time](../services.md#service-time) | udp/123 | Clients on admin reach their ntp provider. | auto | covered by [manage](general.md#flow-manage) |
| [dhcp-office-fw](dhcp.md#flow-dhcp-office-fw) | dhcp | segment [office](../network/office.md) | service [dhcp](../services.md#service-dhcp) | udp/67 | Clients on office reach their dhcp provider. | auto | applied |
| [dns-office-fw](dns.md#flow-dns-office-fw) | dns | segment [office](../network/office.md) | service [resolver](../services.md#service-resolver) | tcp/53 udp/53 | Clients on office reach their dns provider. | auto | applied |
| [ntp-office-fw](ntp.md#flow-ntp-office-fw) | ntp | segment [office](../network/office.md) | service [time](../services.md#service-time) | udp/123 | Clients on office reach their ntp provider. | auto | applied |
| [dhcp-guest-fw](dhcp.md#flow-dhcp-guest-fw) | dhcp | segment [guest](../network/guest.md) | service [dhcp](../services.md#service-dhcp) | udp/67 | Clients on guest reach their dhcp provider. | auto | applied |
| [dns-guest-fw](dns.md#flow-dns-guest-fw) | dns | segment [guest](../network/guest.md) | service [resolver](../services.md#service-resolver) | tcp/53 udp/53 | Clients on guest reach their dns provider. | auto | applied |
| [ping-admin-fw](gateway-echo.md#flow-ping-admin-fw) | gateway-echo | segment [admin](../network/admin.md) | segment [admin](../network/admin.md) | icmp echo-request icmpv6 echo-request | Clients on admin ping their gateway. | auto | applied |
| [ping-office-fw](gateway-echo.md#flow-ping-office-fw) | gateway-echo | segment [office](../network/office.md) | segment [office](../network/office.md) | icmp echo-request icmpv6 echo-request | Clients on office ping their gateway. | auto | applied |
| [ping-guest-fw](gateway-echo.md#flow-ping-guest-fw) | gateway-echo | segment [guest](../network/guest.md) | segment [guest](../network/guest.md) | icmp echo-request icmpv6 echo-request | Clients on guest ping their gateway. | auto | applied |
| [ping-remote-fw](gateway-echo.md#flow-ping-remote-fw) | gateway-echo | segment [remote](../network/remote.md) | segment [remote](../network/remote.md) | icmp echo-request icmpv6 echo-request | Clients on remote ping their gateway. | auto | applied |
| [scrape-store-node-metrics](scrape.md#flow-scrape-store-node-metrics) | scrape | host [store](../hosts/store.md) | service [node-metrics](../services.md#service-node-metrics) | tcp/9100 | The metrics server scrapes node-metrics. | auto | applied |
| [scrape-store-metrics](scrape.md#flow-scrape-store-metrics) | scrape | host [store](../hosts/store.md) | service [metrics](../services.md#service-metrics) | tcp/9090 | The metrics server scrapes metrics. | auto | applied |
| [scrape-store-directory](scrape.md#flow-scrape-store-directory) | scrape | host [store](../hosts/store.md) | service [directory](../services.md#service-directory) | tcp/9105 | The metrics server scrapes directory. | auto | applied |
| [command-cert-push-spoke1-acme1](command-account.md#flow-command-cert-push-spoke1-acme1) | command-account | host [acme1](../hosts/acme1.md) | service [sshd](../services.md#service-sshd) | tcp/22 | Callers of cert-push reach spoke1. | auto | applied |
| [command-anchor-sync-anchor1-spoke1](command-account.md#flow-command-anchor-sync-anchor1-spoke1) | command-account | host [spoke1](../hosts/spoke1.md) | service [sshd](../services.md#service-sshd) | tcp/22 | Callers of anchor-sync reach anchor1. | auto | applied |
| [command-wiki-mirror-jump](index.md#flow-command-wiki-mirror-jump) | command-account | group [operators](index.md#group-operators) | service [bastion](../services.md#service-bastion) | tcp/22 | Callers of wiki-mirror reach jump. | auto | covered by [admin-bastion](general.md#flow-admin-bastion) |
| [command-diag-agent-anchor1](command-account.md#flow-command-diag-agent-anchor1) | command-account | segment [admin](../network/admin.md) | service [sshd](../services.md#service-sshd) | tcp/22 | Callers of diag-agent reach anchor1. | auto | applied |
| [command-diag-agent-desk1](command-account.md#flow-command-diag-agent-desk1) | command-account | segment [admin](../network/admin.md) | service [sshd](../services.md#service-sshd) | tcp/22 | Callers of diag-agent reach desk1. | auto | applied |
| [command-diag-agent-dir1](command-account.md#flow-command-diag-agent-dir1) | command-account | segment [admin](../network/admin.md) | service [sshd](../services.md#service-sshd) | tcp/22 | Callers of diag-agent reach dir1. | auto | applied |
| [command-diag-agent-hv1](command-account.md#flow-command-diag-agent-hv1) | command-account | segment [admin](../network/admin.md) | service [sshd](../services.md#service-sshd) | tcp/22 | Callers of diag-agent reach hv1. | auto | applied |
| [command-diag-agent-jump](index.md#flow-command-diag-agent-jump) | command-account | segment [admin](../network/admin.md) | service [bastion](../services.md#service-bastion) | tcp/22 | Callers of diag-agent reach jump. | auto | covered by [admin-bastion](general.md#flow-admin-bastion) |
| [command-diag-agent-spoke1](command-account.md#flow-command-diag-agent-spoke1) | command-account | segment [admin](../network/admin.md) | service [sshd](../services.md#service-sshd) | tcp/22 | Callers of diag-agent reach spoke1. | auto | applied |
| [command-diag-agent-store](command-account.md#flow-command-diag-agent-store) | command-account | segment [admin](../network/admin.md) | service [sshd](../services.md#service-sshd) | tcp/22 | Callers of diag-agent reach store. | auto | applied |
| [command-inventory-pull-anchor1-store](command-account.md#flow-command-inventory-pull-anchor1-store) | command-account | host [store](../hosts/store.md) | service [sshd](../services.md#service-sshd) | tcp/22 | Callers of inventory-pull reach anchor1. | auto | applied |
| [command-inventory-pull-desk1-store](command-account.md#flow-command-inventory-pull-desk1-store) | command-account | host [store](../hosts/store.md) | service [sshd](../services.md#service-sshd) | tcp/22 | Callers of inventory-pull reach desk1. | auto | applied |
| [command-inventory-pull-dir1-store](command-account.md#flow-command-inventory-pull-dir1-store) | command-account | host [store](../hosts/store.md) | service [sshd](../services.md#service-sshd) | tcp/22 | Callers of inventory-pull reach dir1. | auto | applied |
| [command-inventory-pull-hv1-store](command-account.md#flow-command-inventory-pull-hv1-store) | command-account | host [store](../hosts/store.md) | service [sshd](../services.md#service-sshd) | tcp/22 | Callers of inventory-pull reach hv1. | auto | applied |
| [command-inventory-pull-jump-store](command-account.md#flow-command-inventory-pull-jump-store) | command-account | host [store](../hosts/store.md) | service [bastion](../services.md#service-bastion) | tcp/22 | Callers of inventory-pull reach jump. | auto | applied |
| [command-inventory-pull-spoke1-store](command-account.md#flow-command-inventory-pull-spoke1-store) | command-account | host [store](../hosts/store.md) | service [sshd](../services.md#service-sshd) | tcp/22 | Callers of inventory-pull reach spoke1. | auto | applied |
| [command-inventory-pull-store-store](command-account.md#flow-command-inventory-pull-store-store) | command-account | host [store](../hosts/store.md) | service [sshd](../services.md#service-sshd) | tcp/22 | Callers of inventory-pull reach store. | auto | applied |
| [proxy-proxy-handbook](proxy.md#flow-proxy-proxy-handbook) | proxy | host [jump](../hosts/jump.md) | service [handbook](../services.md#service-handbook) | tcp/8445 | The proxy proxy reaches handbook. | auto | applied |
| [proxy-proxy-login](proxy.md#flow-proxy-proxy-login) | proxy | host [jump](../hosts/jump.md) | service [login](../services.md#service-login) | tcp/8080 | The proxy proxy reaches login. | auto | applied |
| [idp-federation](idp-federation.md#flow-idp-federation) | idp-federation | host [store](../hosts/store.md) | service [directory](../services.md#service-directory) | tcp/636 | The IdP reads the directory it federates. | auto | applied |
| [oidc-handbook](oidc.md#flow-oidc-handbook) | oidc | host [store](../hosts/store.md) | service [proxy](../services.md#service-proxy) | tcp/443 | handbook reaches the IdP's public front. | auto | applied |
| [share-homes](index.md#flow-share-homes) | share | group [staff](index.md#group-staff) | service [files](../services.md#service-files) | tcp/2049 | The clients of homes, user-scratch mount from store. | auto | off (implicit_off) |
| [share-scratch](index.md#flow-share-scratch) | share | segment [office](../network/office.md) | service [files](../services.md#service-files) | tcp/2049 | The clients of scratch mount from store. | auto | covered by [staff-to-files](general.md#flow-staff-to-files) |
| [syslog-logs-managed](syslog.md#flow-syslog-logs-managed) | syslog | class managed | service [logs](../services.md#service-logs) | tcp/6514 | The managed hosts deliver their logs to logs. | auto | applied |
| [directory-directory-directory-client](directory.md#flow-directory-directory-directory-client) | directory | class directory-client | service [directory](../services.md#service-directory) | tcp/443 tcp/464 tcp/636 tcp/88 udp/88 | The realm members of directory-client reach the directory directory. | auto | applied |
| [forward-logs-office](index.md#flow-forward-logs-office) | forward | segment [office](../network/office.md) | service [logs](../services.md#service-logs) | tcp/6514 | The forward of logs admits office. | auto | covered by [office-logs](general.md#flow-office-logs) |
| [forward-proxy-any](forward-internet.md#flow-forward-proxy-any) | forward-internet | group any | service [proxy](../services.md#service-proxy) | tcp/443 | The forward of proxy admits any. | auto | applied |
| [forward-pages-partner](forward-internet.md#flow-forward-pages-partner) | forward-internet | foreign partner | service [pages](../services.md#service-pages) | tcp/8080 | The forward of pages admits partner. | auto | applied |
| [listener-wg-listen](listener.md#flow-listener-wg-listen) | listener | group any | service [wg-listen](../services.md#service-wg-listen) | udp/51820 | The internet reaches wg-listen. | auto | applied |
| [pve-management-hv1-admin-sources](index.md#flow-pve-management-hv1-admin-sources) | pve-management | group [admin-sources](index.md#group-admin-sources) | segment [admin](../network/admin.md) | tcp/3128 tcp/5900-5999 tcp/60000-60050 | Proxmox admits admin-sources to its own ports on hv1. | auto | covered by [manage](general.md#flow-manage) |
| [egress-office](egress.md#flow-egress-office) | egress | segment [office](../network/office.md) | internet | any | office reaches the internet; its egress is allow. | auto | applied |
| [egress-guest](egress.md#flow-egress-guest) | egress | segment [guest](../network/guest.md) | internet | any | guest reaches the internet; its egress is allow. | auto | applied |

## Held by declared rows

A declared allow that holds implicit flows takes their place by rule, a wide row too. Without
the row, the implicit flows alone would admit less (or more) at these places
(the site re-derived without the row).

| Row | Holds | Without it, less at | Without it, more at |
|---|---|---|---|
| [admin-bastion](general.md#flow-admin-bastion) | [command-wiki-mirror-jump](index.md#flow-command-wiki-mirror-jump) (command-account), [command-diag-agent-jump](index.md#flow-command-diag-agent-jump) (command-account) | host [jump](../hosts/jump.md) | - |
| [manage](general.md#flow-manage) | [pxe-admin-hv1](index.md#flow-pxe-admin-hv1) (pxe), [dns-admin-fw](index.md#flow-dns-admin-fw) (dns), [ntp-admin-fw](index.md#flow-ntp-admin-fw) (ntp), [pve-management-hv1-admin-sources](index.md#flow-pve-management-hv1-admin-sources) (pve-management) | - | - |
| [office-logs](general.md#flow-office-logs) | [forward-logs-office](index.md#flow-forward-logs-office) (forward) | host [store](../hosts/store.md) | - |
| [staff-to-files](general.md#flow-staff-to-files) | [share-scratch](index.md#flow-share-scratch) (share) | host [store](../hosts/store.md) | - |

## Admits the internet

Implicit flows whose source is every address.

| Flow | Kind | To | Ports | State |
|---|---|---|---|---|
| [forward-proxy-any](forward-internet.md#flow-forward-proxy-any) | forward-internet | service [proxy](../services.md#service-proxy) | tcp/443 | applied |
| [listener-wg-listen](listener.md#flow-listener-wg-listen) | listener | service [wg-listen](../services.md#service-wg-listen) | udp/51820 | applied |
<!-- flows/index.md -->
# Flows

A category is what a flow follows from: a kind the model derives for a mechanism, or the
category a site gives its own flows. Each page below draws its flows and lists them.

A flow's ends read as their kind and name: a segment, host, service, class or source group of
this site; `internet`, every address outside the site's prefixes; `foreign <name>`, a set of
prefixes outside the site that `policy.yml` names, another site's network for instance.

- [Command accounts](command-account.md) (15 flows): A command account's callers to the account's host on ssh.
- [DHCP](dhcp.md) (3 flows): A segment's DHCP clients to the provider that leases on it.
- [Directory clients](directory.md) (1 flow): The realm's members to each directory service's client endpoints.
- [Name resolution](dns.md) (2 flows): A segment's hosts to the resolver serving on it.
- [Internet egress](egress.md) (3 flows): A routed segment with `egress: allow` to the internet.
- [Field](field.md) (1 flow): Flows the site declares in the category field.
- [Port forwards open to the internet](forward-internet.md) (2 flows): Each entry of a forward's `from` that holds `any` or a foreign row, all of that list, to the service it publishes.
- [Pings to the gateway](gateway-echo.md) (4 flows): A routed segment's clients pinging their appliance gateway.
- [Declared flows](general.md) (18 flows): Flows the site declares without a category.
- [Identity provider to directory](idp-federation.md) (1 flow): The IdP to the directory it federates, on ldaps.
- [VPN listeners](listener.md) (1 flow): The internet to an appliance's IKEv2 or WireGuard listener.
- [Time service](ntp.md) (1 flow): A segment's hosts to the time server serving on it.
- [Sign-in clients](oidc.md) (1 flow): Every confidential OIDC client and gate to the IdP's public front.
- [Reverse proxy upstreams](proxy.md) (2 flows): A proxy to the upstream hosts of every service it publishes.
- [Metrics scraping](scrape.md) (3 flows): The metrics server to every service it scrapes.
- [Log shipping](syslog.md) (1 flow): The hosts that run the syslog client to the sink they deliver to.

## Every rendered flow

"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

| Flow | Category | From | To | Action | Ports | Order | At |
|---|---|---|---|---|---|---|---|
| [command-cert-push-spoke1-acme1](command-account.md#flow-command-cert-push-spoke1-acme1) | [Command accounts](command-account.md) | host [acme1](../hosts/acme1.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | normal | router [fw](../hosts/fw.md); host [spoke1](../hosts/spoke1.md) |
| [command-anchor-sync-anchor1-spoke1](command-account.md#flow-command-anchor-sync-anchor1-spoke1) | [Command accounts](command-account.md) | host [spoke1](../hosts/spoke1.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | normal | router [fw](../hosts/fw.md); host [anchor1](../hosts/anchor1.md) |
| [command-diag-agent-anchor1](command-account.md#flow-command-diag-agent-anchor1) | [Command accounts](command-account.md) | segment [admin](../network/admin.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | normal | host [anchor1](../hosts/anchor1.md) |
| [command-diag-agent-desk1](command-account.md#flow-command-diag-agent-desk1) | [Command accounts](command-account.md) | segment [admin](../network/admin.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | normal | router [fw](../hosts/fw.md); host [desk1](../hosts/desk1.md) |
| [command-diag-agent-dir1](command-account.md#flow-command-diag-agent-dir1) | [Command accounts](command-account.md) | segment [admin](../network/admin.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | normal | router [fw](../hosts/fw.md); host [dir1](../hosts/dir1.md) |
| [command-diag-agent-hv1](command-account.md#flow-command-diag-agent-hv1) | [Command accounts](command-account.md) | segment [admin](../network/admin.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | normal | router [fw](../hosts/fw.md) |
| [command-diag-agent-spoke1](command-account.md#flow-command-diag-agent-spoke1) | [Command accounts](command-account.md) | segment [admin](../network/admin.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | normal | router [fw](../hosts/fw.md); host [spoke1](../hosts/spoke1.md) |
| [command-diag-agent-store](command-account.md#flow-command-diag-agent-store) | [Command accounts](command-account.md) | segment [admin](../network/admin.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | normal | router [fw](../hosts/fw.md); host [store](../hosts/store.md) |
| [command-inventory-pull-anchor1-store](command-account.md#flow-command-inventory-pull-anchor1-store) | [Command accounts](command-account.md) | host [store](../hosts/store.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | normal | router [fw](../hosts/fw.md); host [anchor1](../hosts/anchor1.md) |
| [command-inventory-pull-desk1-store](command-account.md#flow-command-inventory-pull-desk1-store) | [Command accounts](command-account.md) | host [store](../hosts/store.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | normal | host [desk1](../hosts/desk1.md) |
| [command-inventory-pull-dir1-store](command-account.md#flow-command-inventory-pull-dir1-store) | [Command accounts](command-account.md) | host [store](../hosts/store.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | normal | host [dir1](../hosts/dir1.md) |
| [command-inventory-pull-hv1-store](command-account.md#flow-command-inventory-pull-hv1-store) | [Command accounts](command-account.md) | host [store](../hosts/store.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | normal | router [fw](../hosts/fw.md) |
| [command-inventory-pull-jump-store](command-account.md#flow-command-inventory-pull-jump-store) | [Command accounts](command-account.md) | host [store](../hosts/store.md) | service [bastion](../services.md#service-bastion) | allow | tcp/22 | normal | host [jump](../hosts/jump.md) |
| [command-inventory-pull-spoke1-store](command-account.md#flow-command-inventory-pull-spoke1-store) | [Command accounts](command-account.md) | host [store](../hosts/store.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | normal | router [fw](../hosts/fw.md); host [spoke1](../hosts/spoke1.md) |
| [command-inventory-pull-store-store](command-account.md#flow-command-inventory-pull-store-store) | [Command accounts](command-account.md) | host [store](../hosts/store.md) | service [sshd](../services.md#service-sshd) | allow | tcp/22 | normal | host [store](../hosts/store.md) |
| [dhcp-admin-fw](dhcp.md#flow-dhcp-admin-fw) | [DHCP](dhcp.md) | segment [admin](../network/admin.md) | service [dhcp](../services.md#service-dhcp) | allow | udp/67 | normal | router [fw](../hosts/fw.md) |
| [dhcp-office-fw](dhcp.md#flow-dhcp-office-fw) | [DHCP](dhcp.md) | segment [office](../network/office.md) | service [dhcp](../services.md#service-dhcp) | allow | udp/67 | normal | router [fw](../hosts/fw.md) |
| [dhcp-guest-fw](dhcp.md#flow-dhcp-guest-fw) | [DHCP](dhcp.md) | segment [guest](../network/guest.md) | service [dhcp](../services.md#service-dhcp) | allow | udp/67 | normal | router [fw](../hosts/fw.md) |
| [directory-directory-directory-client](directory.md#flow-directory-directory-directory-client) | [Directory clients](directory.md) | class directory-client | service [directory](../services.md#service-directory) | allow | tcp/443 tcp/464 tcp/636 tcp/88 udp/88 | normal | host [dir1](../hosts/dir1.md) |
| [dns-office-fw](dns.md#flow-dns-office-fw) | [Name resolution](dns.md) | segment [office](../network/office.md) | service [resolver](../services.md#service-resolver) | allow | tcp/53 udp/53 | normal | router [fw](../hosts/fw.md) |
| [dns-guest-fw](dns.md#flow-dns-guest-fw) | [Name resolution](dns.md) | segment [guest](../network/guest.md) | service [resolver](../services.md#service-resolver) | allow | tcp/53 udp/53 | normal | router [fw](../hosts/fw.md) |
| [admin-updates](egress.md#flow-admin-updates) | [Internet egress](egress.md) | segment [admin](../network/admin.md) | internet | allow | any | normal | router [fw](../hosts/fw.md) |
| [egress-office](egress.md#flow-egress-office) | [Internet egress](egress.md) | segment [office](../network/office.md) | internet | allow | any | normal | router [fw](../hosts/fw.md) |
| [egress-guest](egress.md#flow-egress-guest) | [Internet egress](egress.md) | segment [guest](../network/guest.md) | internet | allow | any | normal | router [fw](../hosts/fw.md) |
| [fieldbus](field.md#flow-fieldbus) | [Field](field.md) | host [hv1](../hosts/hv1.md) | interface [desk1](../hosts/desk1.md)/fb0 | allow | any | normal | host [desk1](../hosts/desk1.md) |
| [forward-proxy-any](forward-internet.md#flow-forward-proxy-any) | [Port forwards open to the internet](forward-internet.md) | group any | service [proxy](../services.md#service-proxy) | allow | tcp/443 | normal | host [jump](../hosts/jump.md) |
| [forward-pages-partner](forward-internet.md#flow-forward-pages-partner) | [Port forwards open to the internet](forward-internet.md) | foreign partner | service [pages](../services.md#service-pages) | allow | tcp/8080 | normal | host [spoke1](../hosts/spoke1.md) |
| [ping-admin-fw](gateway-echo.md#flow-ping-admin-fw) | [Pings to the gateway](gateway-echo.md) | segment [admin](../network/admin.md) | segment [admin](../network/admin.md) | allow | icmp echo-request icmpv6 echo-request | normal | router [fw](../hosts/fw.md) |
| [ping-office-fw](gateway-echo.md#flow-ping-office-fw) | [Pings to the gateway](gateway-echo.md) | segment [office](../network/office.md) | segment [office](../network/office.md) | allow | icmp echo-request icmpv6 echo-request | normal | router [fw](../hosts/fw.md) |
| [ping-guest-fw](gateway-echo.md#flow-ping-guest-fw) | [Pings to the gateway](gateway-echo.md) | segment [guest](../network/guest.md) | segment [guest](../network/guest.md) | allow | icmp echo-request icmpv6 echo-request | normal | router [fw](../hosts/fw.md) |
| [ping-remote-fw](gateway-echo.md#flow-ping-remote-fw) | [Pings to the gateway](gateway-echo.md) | segment [remote](../network/remote.md) | segment [remote](../network/remote.md) | allow | icmp echo-request icmpv6 echo-request | normal | router [fw](../hosts/fw.md) |
| [manage](general.md#flow-manage) | [Declared flows](general.md) | group [operators](#group-operators) | segment [admin](../network/admin.md) | allow | any | normal | router [fw](../hosts/fw.md); host [anchor1](../hosts/anchor1.md) |
| [visitors-to-bastion](general.md#flow-visitors-to-bastion) | [Declared flows](general.md) | group [visitors](#group-visitors) | service [bastion](../services.md#service-bastion) | allow | icmp icmpv6 tcp/22 | normal | router [fw](../hosts/fw.md); host [jump](../hosts/jump.md) |
| [staff-to-files](general.md#flow-staff-to-files) | [Declared flows](general.md) | group [staff](#group-staff) | service [files](../services.md#service-files) | allow | tcp/2049 | normal | router [fw](../hosts/fw.md); host [store](../hosts/store.md) |
| [scrape](general.md#flow-scrape) | [Declared flows](general.md) | group [operators](#group-operators) | service [node-metrics](../services.md#service-node-metrics) | allow | tcp/9100 | normal | router [fw](../hosts/fw.md); 6 hosts |
| [visitors-not-admin](general.md#flow-visitors-not-admin) | [Declared flows](general.md) | group [visitors](#group-visitors) | segment [admin](../network/admin.md) | deny | any | early | router [fw](../hosts/fw.md); host [anchor1](../hosts/anchor1.md) |
| [ping-wiki](general.md#flow-ping-wiki) | [Declared flows](general.md) | group [staff](#group-staff) | service [wiki](../services.md#service-wiki) | allow | icmp echo-request tcp/8443 | normal | router [fw](../hosts/fw.md); host [jump](../hosts/jump.md) |
| [admin-ssh](general.md#flow-admin-ssh) | [Declared flows](general.md) | group [admin-sources](#group-admin-sources) | segment [admin](../network/admin.md) | allow | any | normal | router [fw](../hosts/fw.md); host [anchor1](../hosts/anchor1.md) |
| [admin-bastion](general.md#flow-admin-bastion) | [Declared flows](general.md) | group [admin-sources](#group-admin-sources) | service [bastion](../services.md#service-bastion) | allow | icmp icmpv6 tcp/22 | normal | router [fw](../hosts/fw.md); host [jump](../hosts/jump.md) |
| [visitors-time](general.md#flow-visitors-time) | [Declared flows](general.md) | group [visitors](#group-visitors) | service [time](../services.md#service-time) | allow | udp/123 | normal | router [fw](../hosts/fw.md) |
| [nodes-to-wiki](general.md#flow-nodes-to-wiki) | [Declared flows](general.md) | segment [nodes](../network/nodes.md) | service [wiki](../services.md#service-wiki) | allow | icmp echo-request tcp/8443 | normal | host [jump](../hosts/jump.md) |
| [visitors-not-partner](general.md#flow-visitors-not-partner) | [Declared flows](general.md) | group [visitors](#group-visitors) | foreign partner | deny | any | early | router [fw](../hosts/fw.md) |
| [operators-office](general.md#flow-operators-office) | [Declared flows](general.md) | group [operators](#group-operators) | segment [office](../network/office.md) | allow | any | normal | router [fw](../hosts/fw.md) |
| [visitors-demo](general.md#flow-visitors-demo) | [Declared flows](general.md) | group [visitors](#group-visitors) | segment [office](../network/office.md) | allow | tcp/8443 | normal | router [fw](../hosts/fw.md); host [desk1](../hosts/desk1.md), [dir1](../hosts/dir1.md), [jump](../hosts/jump.md), [store](../hosts/store.md) |
| [mdns-office](general.md#flow-mdns-office) | [Declared flows](general.md) | segment [office](../network/office.md) | multicast 224.0.0.251 | allow | udp/5353 | normal | router [fw](../hosts/fw.md) |
| [visitors-not-tracker](general.md#flow-visitors-not-tracker) | [Declared flows](general.md) | group [visitors](#group-visitors) | fqdn tracker.example.net | deny | any | late | router [fw](../hosts/fw.md) |
| [office-mirror](general.md#flow-office-mirror) | [Declared flows](general.md) | segment [office](../network/office.md) | fqdn mirror.example.org | allow | tcp/443 | normal | router [fw](../hosts/fw.md) |
| [office-logs](general.md#flow-office-logs) | [Declared flows](general.md) | segment [office](../network/office.md) | service [logs](../services.md#service-logs) | allow | tcp/514 tcp/6514 | normal | router [fw](../hosts/fw.md); host [store](../hosts/store.md) |
| [portal-wiki](general.md#flow-portal-wiki) | [Declared flows](general.md) | portal [guest](../network/guest.md) | service [wiki](../services.md#service-wiki) | allow | icmp echo-request tcp/8443 | normal | router [fw](../hosts/fw.md) |
| [idp-federation](idp-federation.md#flow-idp-federation) | [Identity provider to directory](idp-federation.md) | host [store](../hosts/store.md) | service [directory](../services.md#service-directory) | allow | tcp/636 | normal | host [dir1](../hosts/dir1.md) |
| [listener-wg-listen](listener.md#flow-listener-wg-listen) | [VPN listeners](listener.md) | group any | service [wg-listen](../services.md#service-wg-listen) | allow | udp/51820 | normal | router [fw](../hosts/fw.md) |
| [ntp-office-fw](ntp.md#flow-ntp-office-fw) | [Time service](ntp.md) | segment [office](../network/office.md) | service [time](../services.md#service-time) | allow | udp/123 | normal | router [fw](../hosts/fw.md) |
| [oidc-handbook](oidc.md#flow-oidc-handbook) | [Sign-in clients](oidc.md) | host [store](../hosts/store.md) | service [proxy](../services.md#service-proxy) | allow | tcp/443 | normal | host [jump](../hosts/jump.md) |
| [proxy-proxy-handbook](proxy.md#flow-proxy-proxy-handbook) | [Reverse proxy upstreams](proxy.md) | host [jump](../hosts/jump.md) | service [handbook](../services.md#service-handbook) | allow | tcp/8445 | normal | host [store](../hosts/store.md) |
| [proxy-proxy-login](proxy.md#flow-proxy-proxy-login) | [Reverse proxy upstreams](proxy.md) | host [jump](../hosts/jump.md) | service [login](../services.md#service-login) | allow | tcp/8080 | normal | host [store](../hosts/store.md) |
| [scrape-store-node-metrics](scrape.md#flow-scrape-store-node-metrics) | [Metrics scraping](scrape.md) | host [store](../hosts/store.md) | service [node-metrics](../services.md#service-node-metrics) | allow | tcp/9100 | normal | router [fw](../hosts/fw.md); 6 hosts |
| [scrape-store-metrics](scrape.md#flow-scrape-store-metrics) | [Metrics scraping](scrape.md) | host [store](../hosts/store.md) | service [metrics](../services.md#service-metrics) | allow | tcp/9090 | normal | host [store](../hosts/store.md) |
| [scrape-store-directory](scrape.md#flow-scrape-store-directory) | [Metrics scraping](scrape.md) | host [store](../hosts/store.md) | service [directory](../services.md#service-directory) | allow | tcp/9105 | normal | host [dir1](../hosts/dir1.md) |
| [syslog-logs-managed](syslog.md#flow-syslog-logs-managed) | [Log shipping](syslog.md) | class managed | service [logs](../services.md#service-logs) | allow | tcp/6514 | normal | router [fw](../hosts/fw.md); host [store](../hosts/store.md) |

## Covered, rendered nowhere

| Flow | From | To | Ports | Derived |
|---|---|---|---|---|
| <a id="flow-pxe-admin-hv1"></a>pxe-admin-hv1 | segment [admin](../network/admin.md) | service [netboot](../services.md#service-netboot) | tcp/8080 udp/4011 udp/50000-50100 udp/67 udp/69 | pxe |
| <a id="flow-dns-admin-fw"></a>dns-admin-fw | segment [admin](../network/admin.md) | service [resolver](../services.md#service-resolver) | tcp/53 udp/53 | dns |
| <a id="flow-ntp-admin-fw"></a>ntp-admin-fw | segment [admin](../network/admin.md) | service [time](../services.md#service-time) | udp/123 | ntp |
| <a id="flow-command-wiki-mirror-jump"></a>command-wiki-mirror-jump | group [operators](#group-operators) | service [bastion](../services.md#service-bastion) | tcp/22 | command-account |
| <a id="flow-command-diag-agent-jump"></a>command-diag-agent-jump | segment [admin](../network/admin.md) | service [bastion](../services.md#service-bastion) | tcp/22 | command-account |
| <a id="flow-share-homes"></a>share-homes | group [staff](#group-staff) | service [files](../services.md#service-files) | tcp/2049 | share |
| <a id="flow-share-scratch"></a>share-scratch | segment [office](../network/office.md) | service [files](../services.md#service-files) | tcp/2049 | share |
| <a id="flow-forward-logs-office"></a>forward-logs-office | segment [office](../network/office.md) | service [logs](../services.md#service-logs) | tcp/6514 | forward |
| <a id="flow-pve-management-hv1-admin-sources"></a>pve-management-hv1-admin-sources | group [admin-sources](#group-admin-sources) | segment [admin](../network/admin.md) | tcp/3128 tcp/5900-5999 tcp/60000-60050 | pve-management |

## Source groups

The names a flow's `from` gives a set of segments, hosts and other groups by (`policy.yml`
`groups`).

| Group | Segments | Groups | Note |
|---|---|---|---|
| <a id="group-admin-sources"></a>admin-sources | [admin](../network/admin.md), [remote](../network/remote.md) |  |  |
| <a id="group-operators"></a>operators | [admin](../network/admin.md), [remote](../network/remote.md) |  |  |
| <a id="group-ssh-forwarding-closed"></a>ssh-forwarding-closed | [remote](../network/remote.md) |  |  |
| <a id="group-ssh-forwarding-open"></a>ssh-forwarding-open | [admin](../network/admin.md) |  |  |
| <a id="group-staff"></a>staff | [office](../network/office.md) | [operators](#group-operators) |  |
| <a id="group-visitors"></a>visitors | [guest](../network/guest.md) |  | The clients on the guest segment. |
<!-- flows/listener.md -->
# Flows: VPN listeners

The internet to an appliance's IKEv2 or WireGuard listener.

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  group_any["any<br/>source group"]
  service_wg_listen_369ee4["wg-listen<br/>wireguard on fw"]
  group_any -->|"listener-wg-listen: udp/51820"| service_wg_listen_369ee4
  classDef group fill:#fefce8,stroke:#ca8a04
  classDef service fill:#ecfdf5,stroke:#059669
  class group_any group
  class service_wg_listen_369ee4 service
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| <a id="flow-listener-wg-listen"></a>listener-wg-listen | group any | service [wg-listen](../services.md#service-wg-listen) | allow | udp/51820 | router [fw](../hosts/fw.md) | listener | The internet reaches wg-listen. |
<!-- flows/ntp.md -->
# Flows: Time service

A segment's hosts to the time server serving on it.

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  segment_office["office<br/>192.0.2.64/26"]
  service_time["time<br/>ntp on fw"]
  segment_office -->|"ntp-office-fw: udp/123"| service_time
  classDef segment fill:#eef6ff,stroke:#3b82f6
  classDef service fill:#ecfdf5,stroke:#059669
  class segment_office segment
  class service_time service
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| <a id="flow-ntp-office-fw"></a>ntp-office-fw | segment [office](../network/office.md) | service [time](../services.md#service-time) | allow | udp/123 | router [fw](../hosts/fw.md) | ntp | Clients on office reach their ntp provider. |
<!-- flows/oidc.md -->
# Flows: Sign-in clients

Every confidential OIDC client and gate to the IdP's public front.

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  host_store["store<br/>host"]
  service_proxy["proxy<br/>reverse-proxy on jump"]
  host_store -->|"oidc-handbook: tcp/443"| service_proxy
  classDef host fill:#f5f5f4,stroke:#57534e
  classDef service fill:#ecfdf5,stroke:#059669
  class host_store host
  class service_proxy service
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| <a id="flow-oidc-handbook"></a>oidc-handbook | host [store](../hosts/store.md) | service [proxy](../services.md#service-proxy) | allow | tcp/443 | host [jump](../hosts/jump.md) | oidc | handbook reaches the IdP's public front. |
<!-- flows/proxy.md -->
# Flows: Reverse proxy upstreams

A proxy to the upstream hosts of every service it publishes.

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  host_jump["jump<br/>host"]
  service_handbook["handbook<br/>static-site on store"]
  service_login["login<br/>idp on store"]
  host_jump -->|"proxy-proxy-handbook: tcp/8445"| service_handbook
  host_jump -->|"proxy-proxy-login: tcp/8080"| service_login
  classDef host fill:#f5f5f4,stroke:#57534e
  classDef service fill:#ecfdf5,stroke:#059669
  class host_jump host
  class service_handbook,service_login service
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| <a id="flow-proxy-proxy-handbook"></a>proxy-proxy-handbook | host [jump](../hosts/jump.md) | service [handbook](../services.md#service-handbook) | allow | tcp/8445 | host [store](../hosts/store.md) | proxy | The proxy proxy reaches handbook. |
| <a id="flow-proxy-proxy-login"></a>proxy-proxy-login | host [jump](../hosts/jump.md) | service [login](../services.md#service-login) | allow | tcp/8080 | host [store](../hosts/store.md) | proxy | The proxy proxy reaches login. |
<!-- flows/scrape.md -->
# Flows: Metrics scraping

The metrics server to every service it scrapes.

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  host_store["store<br/>host"]
  service_directory["directory<br/>identity on dir1"]
  service_metrics["metrics<br/>prometheus on store"]
  service_node_metrics_02d67b["node-metrics<br/>node-exporter on 7 hosts"]
  host_store -->|"scrape-store-directory: tcp/9105"| service_directory
  host_store -->|"scrape-store-metrics: tcp/9090"| service_metrics
  host_store -->|"scrape-store-node-metrics: tcp/9100"| service_node_metrics_02d67b
  classDef host fill:#f5f5f4,stroke:#57534e
  classDef service fill:#ecfdf5,stroke:#059669
  class host_store host
  class service_directory,service_metrics,service_node_metrics_02d67b service
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| <a id="flow-scrape-store-node-metrics"></a>scrape-store-node-metrics | host [store](../hosts/store.md) | service [node-metrics](../services.md#service-node-metrics) | allow | tcp/9100 | router [fw](../hosts/fw.md); 6 hosts | scrape | The metrics server scrapes node-metrics. |
| <a id="flow-scrape-store-metrics"></a>scrape-store-metrics | host [store](../hosts/store.md) | service [metrics](../services.md#service-metrics) | allow | tcp/9090 | host [store](../hosts/store.md) | scrape | The metrics server scrapes metrics. |
| <a id="flow-scrape-store-directory"></a>scrape-store-directory | host [store](../hosts/store.md) | service [directory](../services.md#service-directory) | allow | tcp/9105 | host [dir1](../hosts/dir1.md) | scrape | The metrics server scrapes directory. |
<!-- flows/syslog.md -->
# Flows: Log shipping

The hosts that run the syslog client to the sink they deliver to.

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  external_class_managed_b3b65d["managed<br/>class"]
  service_logs["logs<br/>syslog on store"]
  external_class_managed_b3b65d -->|"syslog-logs-managed: tcp/6514"| service_logs
  classDef external fill:#fdf2f8,stroke:#db2777,stroke-dasharray:4 2
  classDef service fill:#ecfdf5,stroke:#059669
  class external_class_managed_b3b65d external
  class service_logs service
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| <a id="flow-syslog-logs-managed"></a>syslog-logs-managed | class managed | service [logs](../services.md#service-logs) | allow | tcp/6514 | router [fw](../hosts/fw.md); host [store](../hosts/store.md) | syslog | The managed hosts deliver their logs to logs. |
