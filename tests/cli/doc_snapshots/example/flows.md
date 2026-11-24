<!-- flows/command-account.md -->
# Flows: command-account

Every flow of this category as the model renders it; a dotted edge with a cross is a block.

```mermaid
flowchart LR
  host_acme1["acme1<br/>host"]
  host_spoke1["spoke1<br/>host"]
  segment_admin["admin<br/>192.0.2.0/26"]
  service_sshd["sshd<br/>ssh on anchor1, desk1, dir1, hv1, jump, spoke1, store"]
  host_acme1 -->|"command-cert-push-spoke1-acme1: tcp/22"| service_sshd
  host_spoke1 -->|"command-anchor-sync-anchor1-spoke1: tcp/22"| service_sshd
  segment_admin -->|"command-diag-agent-anchor1: tcp/22"| service_sshd
  segment_admin -->|"command-diag-agent-desk1: tcp/22"| service_sshd
  segment_admin -->|"command-diag-agent-dir1: tcp/22"| service_sshd
  segment_admin -->|"command-diag-agent-hv1: tcp/22"| service_sshd
  segment_admin -->|"command-diag-agent-spoke1: tcp/22"| service_sshd
  segment_admin -->|"command-diag-agent-store: tcp/22"| service_sshd
  classDef host fill:#f5f5f4,stroke:#57534e
  classDef segment fill:#eef6ff,stroke:#3b82f6
  classDef service fill:#ecfdf5,stroke:#059669
  class host_acme1,host_spoke1 host
  class segment_admin segment
  class service_sshd service
```

| Flow | From | To | Action | Ports | At | Derived | Why |
|---|---|---|---|---|---|---|---|
| command-cert-push-spoke1-acme1 | host acme1 | service sshd | allow | tcp/22 | router, host | command-account | Callers of cert-push reach spoke1. |
| command-anchor-sync-anchor1-spoke1 | host spoke1 | service sshd | allow | tcp/22 | router, host | command-account | Callers of anchor-sync reach anchor1. |
| command-diag-agent-anchor1 | segment admin | service sshd | allow | tcp/22 | router, host | command-account | Callers of diag-agent reach anchor1. |
| command-diag-agent-desk1 | segment admin | service sshd | allow | tcp/22 | router, host | command-account | Callers of diag-agent reach desk1. |
| command-diag-agent-dir1 | segment admin | service sshd | allow | tcp/22 | router, host | command-account | Callers of diag-agent reach dir1. |
| command-diag-agent-hv1 | segment admin | service sshd | allow | tcp/22 | router, host | command-account | Callers of diag-agent reach hv1. |
| command-diag-agent-spoke1 | segment admin | service sshd | allow | tcp/22 | router, host | command-account | Callers of diag-agent reach spoke1. |
| command-diag-agent-store | segment admin | service sshd | allow | tcp/22 | router, host | command-account | Callers of diag-agent reach store. |
<!-- flows/dhcp.md -->
# Flows: dhcp

Every flow of this category as the model renders it; a dotted edge with a cross is a block.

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
| dhcp-admin-fw | segment admin | service dhcp | allow | udp/67 | router, host | dhcp | Clients on admin reach their dhcp provider. |
| dhcp-office-fw | segment office | service dhcp | allow | udp/67 | router, host | dhcp | Clients on office reach their dhcp provider. |
| dhcp-guest-fw | segment guest | service dhcp | allow | udp/67 | router, host | dhcp | Clients on guest reach their dhcp provider. |
<!-- flows/directory.md -->
# Flows: directory

Every flow of this category as the model renders it; a dotted edge with a cross is a block.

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
| directory-directory-directory-client | class directory-client | service directory | allow | tcp/443 tcp/464 tcp/636 tcp/88 udp/88 | router, host | directory | The realm members of directory-client reach the directory directory. |
<!-- flows/dns.md -->
# Flows: dns

Every flow of this category as the model renders it; a dotted edge with a cross is a block.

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
| dns-office-fw | segment office | service resolver | allow | tcp/53 udp/53 | router, host | dns | Clients on office reach their dns provider. |
| dns-guest-fw | segment guest | service resolver | allow | tcp/53 udp/53 | router, host | dns | Clients on guest reach their dns provider. |
<!-- flows/egress.md -->
# Flows: egress

Every flow of this category as the model renders it; a dotted edge with a cross is a block.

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
| admin-updates | segment admin | internet | allow | any | router, host |  | The management segment fetches updates; its default is deny. |
| egress-office | segment office | internet | allow | any | router, host | egress | office reaches the internet; its egress is allow. |
| egress-guest | segment guest | internet | allow | any | router, host | egress | guest reaches the internet; its egress is allow. |
<!-- flows/field.md -->
# Flows: field

Every flow of this category as the model renders it; a dotted edge with a cross is a block.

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
| fieldbus | host hv1 | interface desk1/fb0 | allow | any | router, host |
<!-- flows/gateway-echo.md -->
# Flows: gateway-echo

Every flow of this category as the model renders it; a dotted edge with a cross is a block.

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
| ping-admin-fw | segment admin | segment admin | allow | icmp echo-request icmpv6 echo-request | router, host | gateway-echo | Clients on admin ping their gateway. |
| ping-office-fw | segment office | segment office | allow | icmp echo-request icmpv6 echo-request | router, host | gateway-echo | Clients on office ping their gateway. |
| ping-guest-fw | segment guest | segment guest | allow | icmp echo-request icmpv6 echo-request | router, host | gateway-echo | Clients on guest ping their gateway. |
| ping-remote-fw | segment remote | segment remote | allow | icmp echo-request icmpv6 echo-request | router, host | gateway-echo | Clients on remote ping their gateway. |
<!-- flows/general.md -->
# Flows: general

Every flow of this category as the model renders it; a dotted edge with a cross is a block.

## From foreign partner

```mermaid
flowchart LR
  external_foreign_partner_4d9353["partner<br/>foreign"]
  service_pages["pages<br/>static-site on spoke1"]
  external_foreign_partner_4d9353 -->|"partner-pages: tcp/8080"| service_pages
  classDef external fill:#fdf2f8,stroke:#db2777,stroke-dasharray:4 2
  classDef service fill:#ecfdf5,stroke:#059669
  class external_foreign_partner_4d9353 external
  class service_pages service
```

## From group admin-sources

```mermaid
flowchart LR
  group_admin_sources_3812d0["admin-sources<br/>source group"]
  segment_admin["admin<br/>192.0.2.0/26"]
  service_bastion["bastion<br/>ssh-bastion on jump"]
  group_admin_sources_3812d0 -->|"admin-ssh: any"| segment_admin
  group_admin_sources_3812d0 -->|"admin-bastion: icmp icmpv6 tcp/22"| service_bastion
  classDef group fill:#fefce8,stroke:#ca8a04
  classDef segment fill:#eef6ff,stroke:#3b82f6
  classDef service fill:#ecfdf5,stroke:#059669
  class group_admin_sources_3812d0 group
  class segment_admin segment
  class service_bastion service
```

## From group any

```mermaid
flowchart LR
  group_any["any<br/>source group"]
  service_proxy["proxy<br/>reverse-proxy on jump"]
  service_wg_listen_369ee4["wg-listen<br/>wireguard on fw"]
  group_any -->|"explicit-forward-proxy-any: tcp/443"| service_proxy
  group_any -->|"wg-in: udp/51820"| service_wg_listen_369ee4
  classDef group fill:#fefce8,stroke:#ca8a04
  classDef service fill:#ecfdf5,stroke:#059669
  class group_any group
  class service_proxy,service_wg_listen_369ee4 service
```

## From group operators

```mermaid
flowchart LR
  group_operators["operators<br/>source group"]
  segment_admin["admin<br/>192.0.2.0/26"]
  segment_office["office<br/>192.0.2.64/26"]
  service_node_metrics_02d67b["node-metrics<br/>node-exporter on anchor1, desk1, dir1, hv1, jump, spoke1, store"]
  group_operators -->|"manage: any"| segment_admin
  group_operators -->|"operators-office: any"| segment_office
  group_operators -->|"scrape: tcp/9100"| service_node_metrics_02d67b
  classDef group fill:#fefce8,stroke:#ca8a04
  classDef segment fill:#eef6ff,stroke:#3b82f6
  classDef service fill:#ecfdf5,stroke:#059669
  class group_operators group
  class segment_admin,segment_office segment
  class service_node_metrics_02d67b service
```

## From group staff

```mermaid
flowchart LR
  group_staff["staff<br/>source group"]
  service_files["files<br/>nfs on store"]
  service_wiki["wiki<br/>wiki on jump"]
  group_staff -->|"staff-to-files: tcp/2049"| service_files
  group_staff -->|"ping-wiki: icmp echo-request tcp/8443"| service_wiki
  classDef group fill:#fefce8,stroke:#ca8a04
  classDef service fill:#ecfdf5,stroke:#059669
  class group_staff group
  class service_files,service_wiki service
```

## From group visitors

```mermaid
flowchart LR
  external_foreign_partner_4d9353["partner<br/>foreign"]
  external_fqdn_tracker_example_net_83e0d2["tracker.example.net<br/>fqdn"]
  group_visitors["visitors<br/>source group"]
  segment_admin["admin<br/>192.0.2.0/26"]
  segment_office["office<br/>192.0.2.64/26"]
  service_bastion["bastion<br/>ssh-bastion on jump"]
  service_time["time<br/>ntp on fw"]
  group_visitors -.-x|"DENY visitors-not-partner: any"| external_foreign_partner_4d9353
  group_visitors -.-x|"DENY visitors-not-tracker: any"| external_fqdn_tracker_example_net_83e0d2
  group_visitors -.-x|"DENY visitors-not-admin: any"| segment_admin
  group_visitors -->|"visitors-demo: tcp/8443"| segment_office
  group_visitors -->|"visitors-to-bastion: icmp icmpv6 tcp/22"| service_bastion
  group_visitors -->|"visitors-time: udp/123"| service_time
  classDef external fill:#fdf2f8,stroke:#db2777,stroke-dasharray:4 2
  classDef group fill:#fefce8,stroke:#ca8a04
  classDef segment fill:#eef6ff,stroke:#3b82f6
  classDef service fill:#ecfdf5,stroke:#059669
  class external_foreign_partner_4d9353,external_fqdn_tracker_example_net_83e0d2 external
  class group_visitors group
  class segment_admin,segment_office segment
  class service_bastion,service_time service
```

## From portal guest

```mermaid
flowchart LR
  segment_guest["guest<br/>192.0.2.128/26"]
  service_wiki["wiki<br/>wiki on jump"]
  segment_guest -->|"portal-wiki: icmp echo-request tcp/8443"| service_wiki
  classDef segment fill:#eef6ff,stroke:#3b82f6
  classDef service fill:#ecfdf5,stroke:#059669
  class segment_guest segment
  class service_wiki service
```

## From segment nodes

```mermaid
flowchart LR
  segment_nodes["nodes<br/>198.51.100.64/27"]
  service_wiki["wiki<br/>wiki on jump"]
  segment_nodes -->|"nodes-to-wiki: icmp echo-request tcp/8443"| service_wiki
  classDef segment fill:#eef6ff,stroke:#3b82f6
  classDef service fill:#ecfdf5,stroke:#059669
  class segment_nodes segment
  class service_wiki service
```

## From segment office

```mermaid
flowchart LR
  external_fqdn_mirror_example_org_9ee039["mirror.example.org<br/>fqdn"]
  external_multicast_224_0_0_251_f58849["224.0.0.251<br/>multicast"]
  segment_office["office<br/>192.0.2.64/26"]
  service_logs["logs<br/>syslog on store"]
  segment_office -->|"office-mirror: tcp/443"| external_fqdn_mirror_example_org_9ee039
  segment_office -->|"mdns-office: udp/5353"| external_multicast_224_0_0_251_f58849
  segment_office -->|"office-logs: tcp/514 tcp/6514"| service_logs
  classDef external fill:#fdf2f8,stroke:#db2777,stroke-dasharray:4 2
  classDef segment fill:#eef6ff,stroke:#3b82f6
  classDef service fill:#ecfdf5,stroke:#059669
  class external_fqdn_mirror_example_org_9ee039,external_multicast_224_0_0_251_f58849 external
  class segment_office segment
  class service_logs service
```

## Every flow

| Flow | From | To | Action | Ports | At | Why |
|---|---|---|---|---|---|---|
| manage | group operators | segment admin | allow | any | router, host | Operators reach everything on the management segment. |
| visitors-to-bastion | group visitors | service bastion | allow | icmp icmpv6 tcp/22 | router, host | Guests may only jump through the bastion. |
| staff-to-files | group staff | service files | allow | tcp/2049 | router, host |  |
| scrape | group operators | service node-metrics | allow | tcp/9100 | router, host |  |
| visitors-not-admin | group visitors | segment admin | deny | any | router, host | Guests never reach the management segment. |
| ping-wiki | group staff | service wiki | allow | icmp echo-request tcp/8443 | router, host |  |
| admin-ssh | group admin-sources | segment admin | allow | any | router, host | The controller and the admin pool reach the management segment. |
| admin-bastion | group admin-sources | service bastion | allow | icmp icmpv6 tcp/22 | router, host |  |
| visitors-time | group visitors | service time | allow | udp/123 | router, host |  |
| nodes-to-wiki | segment nodes | service wiki | allow | icmp echo-request tcp/8443 | router, host | Booked nodes reach the one service they consume through the tunnel. |
| visitors-not-partner | group visitors | foreign partner | deny | any | router, host | Guests never reach the partner, IPv6 included though their segment has none. |
| operators-office | group operators | segment office | allow | any | router | The appliance passes operators on; each host's own firewall stays narrow. |
| visitors-demo | group visitors | segment office | allow | tcp/8443 | router, host | Whichever office machine shows the demo. |
| mdns-office | segment office | multicast 224.0.0.251 | allow | udp/5353 | router, host | Office clients browse and announce services on their own segment. |
| visitors-not-tracker | group visitors | fqdn tracker.example.net | deny | any | router, host | Late, yet ahead of the guests' egress pass it overlaps. |
| office-mirror | segment office | fqdn mirror.example.org | allow | tcp/443 | router, host |  |
| wg-in | group any | service wg-listen | allow | udp/51820 | router, host | Peers dial the appliance's WireGuard listener on the uplink. |
| office-logs | segment office | service logs | allow | tcp/514 tcp/6514 | router, host | Office hosts ship their logs, through the forward on hv1 too. |
| partner-pages | foreign partner | service pages | allow | tcp/8080 | host | The provider admits the partner; the appliance's forward passes it there. |
| explicit-forward-proxy-any | group any | service proxy | allow | tcp/443 | host | The forward of proxy admits any. |
| portal-wiki | portal guest | service wiki | allow | icmp echo-request tcp/8443 | router | Guests the portal signed in reach the wiki; the rest of the segment does not. |
<!-- flows/idp-federation.md -->
# Flows: idp-federation

Every flow of this category as the model renders it; a dotted edge with a cross is a block.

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
| idp-federation | host store | service directory | allow | tcp/636 | router, host | idp-federation | The IdP reads the directory it federates. |
<!-- flows/implicit.md -->
# Flows: implicit

Every flow the model derives, with its kind (site.yml `policy`), what it follows from, the
mode of its kind and its state: applied, covered by a declared flow, off (policy.yml
`implicit_off`), or not applied (its kind in check or manual). A declared allow that holds
an implicit one takes its place; a declared deny is matched before any implicit allow.

| Flow | Kind | From | To | Ports | Follows from | Mode | State |
|---|---|---|---|---|---|---|---|
| dhcp-admin-fw | dhcp | segment admin | service dhcp | udp/67 | Clients on admin reach their dhcp provider. | auto | applied |
| pxe-admin-hv1 | pxe | segment admin | service netboot | tcp/8080 udp/4011 udp/50000-50100 udp/67 udp/69 | Clients on admin reach their pxe provider. | auto | covered by manage |
| dns-admin-fw | dns | segment admin | service resolver | tcp/53 udp/53 | Clients on admin reach their dns provider. | auto | covered by manage |
| ntp-admin-fw | ntp | segment admin | service time | udp/123 | Clients on admin reach their ntp provider. | auto | covered by manage |
| dhcp-office-fw | dhcp | segment office | service dhcp | udp/67 | Clients on office reach their dhcp provider. | auto | applied |
| dns-office-fw | dns | segment office | service resolver | tcp/53 udp/53 | Clients on office reach their dns provider. | auto | applied |
| ntp-office-fw | ntp | segment office | service time | udp/123 | Clients on office reach their ntp provider. | auto | applied |
| dhcp-guest-fw | dhcp | segment guest | service dhcp | udp/67 | Clients on guest reach their dhcp provider. | auto | applied |
| dns-guest-fw | dns | segment guest | service resolver | tcp/53 udp/53 | Clients on guest reach their dns provider. | auto | applied |
| ping-admin-fw | gateway-echo | segment admin | segment admin | icmp echo-request icmpv6 echo-request | Clients on admin ping their gateway. | auto | applied |
| ping-office-fw | gateway-echo | segment office | segment office | icmp echo-request icmpv6 echo-request | Clients on office ping their gateway. | auto | applied |
| ping-guest-fw | gateway-echo | segment guest | segment guest | icmp echo-request icmpv6 echo-request | Clients on guest ping their gateway. | auto | applied |
| ping-remote-fw | gateway-echo | segment remote | segment remote | icmp echo-request icmpv6 echo-request | Clients on remote ping their gateway. | auto | applied |
| scrape-store-node-metrics | scrape | host store | service node-metrics | tcp/9100 | The metrics server scrapes node-metrics. | auto | applied |
| scrape-store-metrics | scrape | host store | service metrics | tcp/9090 | The metrics server scrapes metrics. | auto | applied |
| scrape-store-directory | scrape | host store | service directory | tcp/9105 | The metrics server scrapes directory. | auto | applied |
| command-cert-push-spoke1-acme1 | command-account | host acme1 | service sshd | tcp/22 | Callers of cert-push reach spoke1. | auto | applied |
| command-anchor-sync-anchor1-spoke1 | command-account | host spoke1 | service sshd | tcp/22 | Callers of anchor-sync reach anchor1. | auto | applied |
| command-wiki-mirror-jump | command-account | group operators | service bastion | tcp/22 | Callers of wiki-mirror reach jump. | auto | covered by admin-bastion |
| command-diag-agent-anchor1 | command-account | segment admin | service sshd | tcp/22 | Callers of diag-agent reach anchor1. | auto | applied |
| command-diag-agent-desk1 | command-account | segment admin | service sshd | tcp/22 | Callers of diag-agent reach desk1. | auto | applied |
| command-diag-agent-dir1 | command-account | segment admin | service sshd | tcp/22 | Callers of diag-agent reach dir1. | auto | applied |
| command-diag-agent-hv1 | command-account | segment admin | service sshd | tcp/22 | Callers of diag-agent reach hv1. | auto | applied |
| command-diag-agent-jump | command-account | segment admin | service bastion | tcp/22 | Callers of diag-agent reach jump. | auto | covered by admin-bastion |
| command-diag-agent-spoke1 | command-account | segment admin | service sshd | tcp/22 | Callers of diag-agent reach spoke1. | auto | applied |
| command-diag-agent-store | command-account | segment admin | service sshd | tcp/22 | Callers of diag-agent reach store. | auto | applied |
| proxy-proxy-handbook | proxy | host jump | service handbook | tcp/8445 | The proxy proxy reaches handbook. | auto | applied |
| proxy-proxy-login | proxy | host jump | service login | tcp/8080 | The proxy proxy reaches login. | auto | applied |
| idp-federation | idp-federation | host store | service directory | tcp/636 | The IdP reads the directory it federates. | auto | applied |
| oidc-handbook | oidc | host store | service proxy | tcp/443 | handbook reaches the IdP's public front. | auto | applied |
| share-homes | share | group staff | service files | tcp/2049 | The clients of homes, user-scratch mount from store. | auto | off (implicit_off) |
| share-scratch | share | segment office | service files | tcp/2049 | The clients of scratch mount from store. | auto | covered by staff-to-files |
| syslog-logs-managed | syslog | class managed | service logs | tcp/6514 | The managed hosts deliver their logs to logs. | auto | applied |
| directory-directory-directory-client | directory | class directory-client | service directory | tcp/443 tcp/464 tcp/636 tcp/88 udp/88 | The realm members of directory-client reach the directory directory. | auto | applied |
| forward-logs-office | forward | segment office | service logs | tcp/6514 | The forward of logs admits office. | auto | covered by office-logs |
| forward-proxy-any | forward-internet | group any | service proxy | tcp/443 | The forward of proxy admits any. | check | covered by explicit-forward-proxy-any |
| forward-pages-partner | forward-internet | foreign partner | service pages | tcp/8080 | The forward of pages admits partner. | check | covered by partner-pages |
| listener-wg-listen | listener | group any | service wg-listen | udp/51820 | The internet reaches wg-listen. | check | covered by wg-in |
| egress-office | egress | segment office | internet | any | office reaches the internet; its egress is allow. | auto | applied |
| egress-guest | egress | segment guest | internet | any | guest reaches the internet; its egress is allow. | auto | applied |

## Admits the internet

Implicit flows whose source is every address.

| Flow | Kind | To | Ports | State |
|---|---|---|---|---|
| forward-proxy-any | forward-internet | service proxy | tcp/443 | covered by explicit-forward-proxy-any |
| listener-wg-listen | listener | service wg-listen | udp/51820 | covered by wg-in |
<!-- flows/index.md -->
# Flows

- [command-account](command-account.md): 8
- [dhcp](dhcp.md): 3
- [directory](directory.md): 1
- [dns](dns.md): 2
- [egress](egress.md): 3
- [field](field.md): 1
- [gateway-echo](gateway-echo.md): 4
- [general](general.md): 21
- [idp-federation](idp-federation.md): 1
- [ntp](ntp.md): 1
- [oidc](oidc.md): 1
- [proxy](proxy.md): 2
- [scrape](scrape.md): 3
- [syslog](syslog.md): 1

## Every rendered flow

| Flow | Category | From | To | Action | Ports | Order | At |
|---|---|---|---|---|---|---|---|
| command-cert-push-spoke1-acme1 | command-account | host acme1 | service sshd | allow | tcp/22 | normal | router, host |
| command-anchor-sync-anchor1-spoke1 | command-account | host spoke1 | service sshd | allow | tcp/22 | normal | router, host |
| command-diag-agent-anchor1 | command-account | segment admin | service sshd | allow | tcp/22 | normal | router, host |
| command-diag-agent-desk1 | command-account | segment admin | service sshd | allow | tcp/22 | normal | router, host |
| command-diag-agent-dir1 | command-account | segment admin | service sshd | allow | tcp/22 | normal | router, host |
| command-diag-agent-hv1 | command-account | segment admin | service sshd | allow | tcp/22 | normal | router, host |
| command-diag-agent-spoke1 | command-account | segment admin | service sshd | allow | tcp/22 | normal | router, host |
| command-diag-agent-store | command-account | segment admin | service sshd | allow | tcp/22 | normal | router, host |
| dhcp-admin-fw | dhcp | segment admin | service dhcp | allow | udp/67 | normal | router, host |
| dhcp-office-fw | dhcp | segment office | service dhcp | allow | udp/67 | normal | router, host |
| dhcp-guest-fw | dhcp | segment guest | service dhcp | allow | udp/67 | normal | router, host |
| directory-directory-directory-client | directory | class directory-client | service directory | allow | tcp/443 tcp/464 tcp/636 tcp/88 udp/88 | normal | router, host |
| dns-office-fw | dns | segment office | service resolver | allow | tcp/53 udp/53 | normal | router, host |
| dns-guest-fw | dns | segment guest | service resolver | allow | tcp/53 udp/53 | normal | router, host |
| admin-updates | egress | segment admin | internet | allow | any | normal | router, host |
| egress-office | egress | segment office | internet | allow | any | normal | router, host |
| egress-guest | egress | segment guest | internet | allow | any | normal | router, host |
| fieldbus | field | host hv1 | interface desk1/fb0 | allow | any | normal | router, host |
| ping-admin-fw | gateway-echo | segment admin | segment admin | allow | icmp echo-request icmpv6 echo-request | normal | router, host |
| ping-office-fw | gateway-echo | segment office | segment office | allow | icmp echo-request icmpv6 echo-request | normal | router, host |
| ping-guest-fw | gateway-echo | segment guest | segment guest | allow | icmp echo-request icmpv6 echo-request | normal | router, host |
| ping-remote-fw | gateway-echo | segment remote | segment remote | allow | icmp echo-request icmpv6 echo-request | normal | router, host |
| manage | general | group operators | segment admin | allow | any | normal | router, host |
| visitors-to-bastion | general | group visitors | service bastion | allow | icmp icmpv6 tcp/22 | normal | router, host |
| staff-to-files | general | group staff | service files | allow | tcp/2049 | normal | router, host |
| scrape | general | group operators | service node-metrics | allow | tcp/9100 | normal | router, host |
| visitors-not-admin | general | group visitors | segment admin | deny | any | early | router, host |
| ping-wiki | general | group staff | service wiki | allow | icmp echo-request tcp/8443 | normal | router, host |
| admin-ssh | general | group admin-sources | segment admin | allow | any | normal | router, host |
| admin-bastion | general | group admin-sources | service bastion | allow | icmp icmpv6 tcp/22 | normal | router, host |
| visitors-time | general | group visitors | service time | allow | udp/123 | normal | router, host |
| nodes-to-wiki | general | segment nodes | service wiki | allow | icmp echo-request tcp/8443 | normal | router, host |
| visitors-not-partner | general | group visitors | foreign partner | deny | any | early | router, host |
| operators-office | general | group operators | segment office | allow | any | normal | router |
| visitors-demo | general | group visitors | segment office | allow | tcp/8443 | normal | router, host |
| mdns-office | general | segment office | multicast 224.0.0.251 | allow | udp/5353 | normal | router, host |
| visitors-not-tracker | general | group visitors | fqdn tracker.example.net | deny | any | late | router, host |
| office-mirror | general | segment office | fqdn mirror.example.org | allow | tcp/443 | normal | router, host |
| wg-in | general | group any | service wg-listen | allow | udp/51820 | normal | router, host |
| office-logs | general | segment office | service logs | allow | tcp/514 tcp/6514 | normal | router, host |
| partner-pages | general | foreign partner | service pages | allow | tcp/8080 | normal | host |
| explicit-forward-proxy-any | general | group any | service proxy | allow | tcp/443 | normal | host |
| portal-wiki | general | portal guest | service wiki | allow | icmp echo-request tcp/8443 | normal | router |
| idp-federation | idp-federation | host store | service directory | allow | tcp/636 | normal | router, host |
| ntp-office-fw | ntp | segment office | service time | allow | udp/123 | normal | router, host |
| oidc-handbook | oidc | host store | service proxy | allow | tcp/443 | normal | router, host |
| proxy-proxy-handbook | proxy | host jump | service handbook | allow | tcp/8445 | normal | router, host |
| proxy-proxy-login | proxy | host jump | service login | allow | tcp/8080 | normal | router, host |
| scrape-store-node-metrics | scrape | host store | service node-metrics | allow | tcp/9100 | normal | router, host |
| scrape-store-metrics | scrape | host store | service metrics | allow | tcp/9090 | normal | router, host |
| scrape-store-directory | scrape | host store | service directory | allow | tcp/9105 | normal | router, host |
| syslog-logs-managed | syslog | class managed | service logs | allow | tcp/6514 | normal | router, host |

## Covered, rendered nowhere

| Flow | From | To | Ports | Derived |
|---|---|---|---|---|
| pxe-admin-hv1 | segment admin | service netboot | tcp/8080 udp/4011 udp/50000-50100 udp/67 udp/69 | pxe |
| dns-admin-fw | segment admin | service resolver | tcp/53 udp/53 | dns |
| ntp-admin-fw | segment admin | service time | udp/123 | ntp |
| command-wiki-mirror-jump | group operators | service bastion | tcp/22 | command-account |
| command-diag-agent-jump | segment admin | service bastion | tcp/22 | command-account |
| share-homes | group staff | service files | tcp/2049 | share |
| share-scratch | segment office | service files | tcp/2049 | share |
| forward-logs-office | segment office | service logs | tcp/6514 | forward |
| forward-proxy-any | group any | service proxy | tcp/443 | forward-internet |
| forward-pages-partner | foreign partner | service pages | tcp/8080 | forward-internet |
| listener-wg-listen | group any | service wg-listen | udp/51820 | listener |
<!-- flows/ntp.md -->
# Flows: ntp

Every flow of this category as the model renders it; a dotted edge with a cross is a block.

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
| ntp-office-fw | segment office | service time | allow | udp/123 | router, host | ntp | Clients on office reach their ntp provider. |
<!-- flows/oidc.md -->
# Flows: oidc

Every flow of this category as the model renders it; a dotted edge with a cross is a block.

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
| oidc-handbook | host store | service proxy | allow | tcp/443 | router, host | oidc | handbook reaches the IdP's public front. |
<!-- flows/proxy.md -->
# Flows: proxy

Every flow of this category as the model renders it; a dotted edge with a cross is a block.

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
| proxy-proxy-handbook | host jump | service handbook | allow | tcp/8445 | router, host | proxy | The proxy proxy reaches handbook. |
| proxy-proxy-login | host jump | service login | allow | tcp/8080 | router, host | proxy | The proxy proxy reaches login. |
<!-- flows/scrape.md -->
# Flows: scrape

Every flow of this category as the model renders it; a dotted edge with a cross is a block.

```mermaid
flowchart LR
  host_store["store<br/>host"]
  service_directory["directory<br/>identity on dir1"]
  service_metrics["metrics<br/>prometheus on store"]
  service_node_metrics_02d67b["node-metrics<br/>node-exporter on anchor1, desk1, dir1, hv1, jump, spoke1, store"]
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
| scrape-store-node-metrics | host store | service node-metrics | allow | tcp/9100 | router, host | scrape | The metrics server scrapes node-metrics. |
| scrape-store-metrics | host store | service metrics | allow | tcp/9090 | router, host | scrape | The metrics server scrapes metrics. |
| scrape-store-directory | host store | service directory | allow | tcp/9105 | router, host | scrape | The metrics server scrapes directory. |
<!-- flows/syslog.md -->
# Flows: syslog

Every flow of this category as the model renders it; a dotted edge with a cross is a block.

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
| syslog-logs-managed | class managed | service logs | allow | tcp/6514 | router, host | syslog | The managed hosts deliver their logs to logs. |
