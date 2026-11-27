<!-- hosts/acme1.md -->
# acme1

| | |
|---|---|
| Kind | container |
| Classes | - |
| OS | - |
| Placement | on [hv1](hv1.md), id 204; disk 2, memory 256, vcpus 1; storage guests |
| Provides | issuer |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| net0 | ethernet | 02:00:00:00:02:05 |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| admin | net0 | 192.0.2.42/26 | 2001:db8:0:10::42/64 | acme1 |

## Names

| Name | Address |
|---|---|
| acme1.admin.example.org | 192.0.2.42 |
| acme1.intra.example | 192.0.2.42 |

## Flows

- Out: command-cert-push-spoke1-acme1
<!-- hosts/anchor1.md -->
# anchor1

| | |
|---|---|
| Kind | machine |
| Classes | managed |
| OS | debian-12 |
| Provides | anchor, node-metrics, sshd |
| Firewall | [rule set](../firewall/anchor1.md) |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| eth0 | ethernet | 02:00:00:00:0a:01 |
| wgn | wireguard |  |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| admin | eth0 | 192.0.2.20/26 | 2001:db8:0:10::20/64 | anchor1 |
| nodes | wgn | 198.51.100.65/27 |  | anchor1 |

## Names

| Name | Address |
|---|---|
| anchor1.admin.example.org | 192.0.2.20 |
| anchor1.intra.example | 192.0.2.20 |

## Roles, in converge order

| Role | Phase |
|---|---|
| fundament.linux.base | os |
| fundament.linux.host_kit | os |
| fundament.linux.boot | os |
| fundament.linux.udev_rules | os |
| fundament.linux.sshd | access |
| fundament.linux.admin_keys | access |
| fundament.cloud.node_anchor | service |
| fundament.network.lldp | observe |
| fundament.observability.syslog_client | observe |
| fundament.observability.node_exporter | observe |
| fundament.observability.smart_exporter | observe |
| fundament.observability.diag | observe |
| fundament.linux.unattended_updates | harden |
| fundament.linux.ufw_base | harden |
| fundament.linux.ssh_server | harden |
| fundament.linux.fail2ban | harden |
| fundament.linux.auditd | harden |

## Flows

- In: admin-ssh, command-anchor-sync-anchor1-spoke1, command-diag-agent-anchor1, manage, scrape, scrape-store-node-metrics, visitors-not-admin
<!-- hosts/desk1.md -->
# desk1

| | |
|---|---|
| Kind | machine |
| Classes | laptop (implies directory-client, managed, workstation) |
| OS | debian-12 |
| Hardware | generic-desktop: Example Systems ED-200, 16384 MiB |
| Provides | node-metrics, sshd |
| Firewall | [rule set](../firewall/desk1.md) |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| lan0 | ethernet | 02:00:00:00:03:01 |
| wl0 | wireless |  |
| fb0 | ethernet | 02:00:00:00:03:02 |
| cam0 | ethernet | 02:00:00:00:03:04 |
| tp0 | ethernet | 02:00:00:00:03:03 |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| office | lan0 | 192.0.2.84/26 | 2001:db8:0:20::84/64 | desk1 |

## Names

| Name | Address | Retired |
|---|---|---|
| desk1.intra.example | 192.0.2.84 |  |
| desk1.office.example.org | 192.0.2.84 |  |
| old-desk.example.org | 192.0.2.84 | yes |

## Roles, in converge order

| Role | Phase |
|---|---|
| fundament.linux.base | os |
| fundament.linux.host_kit | os |
| fundament.linux.boot | os |
| fundament.linux.udev_rules | os |
| fundament.linux.group_limits | os |
| fundament.linux.performance | os |
| fundament.linux.dkms_signing | os |
| fundament.linux.dkms_module | os |
| fundament.workstation.realtime_limits | os |
| fundament.workstation.rt_tools | os |
| fundament.network.network_interfaces | os |
| example.site.journal | os |
| example.site.gpu_driver | os |
| example.site.nic_module | os |
| fundament.linux.sshd | access |
| fundament.linux.admin_keys | access |
| fundament.linux.identity_client | identity |
| fundament.linux.login_gate | identity |
| example.site.dir_client | identity |
| fundament.storage.nfs_client | storage |
| fundament.linux.user_scratch | storage |
| fundament.linux.ticket_sync | service |
| fundament.linux.app_updates | service |
| fundament.workstation.developer | service |
| fundament.workstation.user_proxy | service |
| fundament.network.workstation_network | service |
| fundament.network.ptp | service |
| fundament.network.lldp | observe |
| fundament.observability.syslog_client | observe |
| fundament.observability.node_exporter | observe |
| fundament.observability.smart_exporter | observe |
| fundament.observability.diag | observe |
| fundament.linux.unattended_updates | harden |
| fundament.linux.ufw_base | harden |
| fundament.linux.ssh_server | harden |
| fundament.linux.fail2ban | harden |
| fundament.linux.auditd | harden |
| fundament.linux.disk_encryption | harden |

## Flows

- In: command-diag-agent-desk1, fieldbus, scrape, scrape-store-node-metrics, visitors-demo

## Mounts

| Share | Server | Export | Path | Sec |
|---|---|---|---|---|
| homes | store.example.org | /srv/homes | /home | krb5p |
| user-scratch | store.example.org | /srv/user-scratch | /scratch | krb5p |
<!-- hosts/dir1.md -->
# dir1

| | |
|---|---|
| Kind | container |
| Classes | directory-server (implies managed) |
| OS | rhel-9 |
| Placement | on [hv1](hv1.md), id 203; disk 16, memory 4096, vcpus 2; storage guests |
| Provides | directory, node-metrics, sshd |
| Firewall | [rule set](../firewall/dir1.md) |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| net0 | ethernet | 02:00:00:00:02:04 |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| office | net0 | 192.0.2.68/26 | 2001:db8:0:20::68/64 | dir1 |

## Names

| Name | Address |
|---|---|
| dir1.intra.example | 192.0.2.68 |
| dir1.office.example.org | 192.0.2.68 |
| ipa-ca.example.org | 192.0.2.68 |
| ipa-ca.intra.example | 192.0.2.68 |

## Roles, in converge order

| Role | Phase |
|---|---|
| fundament.linux.base | os |
| fundament.linux.host_kit | os |
| fundament.linux.udev_rules | os |
| fundament.linux.sshd | access |
| fundament.linux.admin_keys | access |
| fundament.identity.freeipa_server | identity |
| fundament.identity.ipa_group_pubkeys | identity |
| fundament.identity.ipa_cert | identity |
| fundament.linux.monitored_job | observe |
| fundament.identity.ipa_access_exporter | observe |
| fundament.observability.syslog_client | observe |
| fundament.observability.node_exporter | observe |
| fundament.observability.diag | observe |
| fundament.linux.unattended_updates | harden |
| fundament.linux.ssh_server | harden |
| fundament.linux.fail2ban | harden |

## Flows

- In: command-diag-agent-dir1, directory-directory-directory-client, idp-federation, scrape, scrape-store-directory, scrape-store-node-metrics, visitors-demo
<!-- hosts/fw.md -->
# fw

| | |
|---|---|
| Kind | appliance, disposable |
| Classes | firewall |
| OS | - |
| Provides | dhcp, resolver, time, wg-listen |
| Firewall | [rule set](../firewall/fw.md) |

## Interfaces

| Interface | Type | MAC | Key | On |
|---|---|---|---|---|
| lan0 | ethernet | 02:00:00:00:00:01 | lan |  |
| wan0 | ethernet | 02:00:00:00:00:02 | wan |  |
| vlan10 | vlan |  | opt1 | lan0 |
| vlan20 | vlan |  | opt2 | lan0 |
| vlan30 | vlan |  | opt3 | lan0 |
| wg0 | wireguard |  | opt4 |  |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| admin | vlan10 | 192.0.2.1/26 | 2001:db8:0:10::1/64 | fw |
| office | vlan20 | 192.0.2.65/26 | 2001:db8:0:20::65/64 | fw |
| guest | vlan30 | 192.0.2.129/26 |  | fw |
| remote | wg0 | 198.51.100.129/26 | 2001:db8:0:40::129/64 | fw |
| uplink | wan0 | 198.51.100.194/28 |  | fw |

## Names

| Name | Address | Public |
|---|---|---|
| fw.admin.example.org | 192.0.2.1 |  |
| fw.guest.example.org | 192.0.2.129 |  |
| fw.intra.example | 192.0.2.1 |  |
| fw.office.example.org | 192.0.2.65 |  |
| gw.example.org | 192.0.2.1 |  |
| gw.intra.example | 192.0.2.1 |  |
| vpn.example.org | 198.51.100.194 | yes |
| vpn.intra.example | 198.51.100.194 |  |

## Roles, in run order

No converge runs them; [operations](../operations.md) names the play that does.

| Role | Phase |
|---|---|
| fundament.network.opnsense_converge | service |
| fundament.network.opnsense_captive_portal | service |

## Flows

- In: admin-ssh, dhcp-admin-fw, dhcp-guest-fw, dhcp-office-fw, dns-guest-fw, dns-office-fw, listener-wg-listen, manage, ntp-office-fw, ping-admin-fw, ping-guest-fw, ping-office-fw, ping-remote-fw, visitors-demo, visitors-not-admin, visitors-time
<!-- hosts/hv1.md -->
# hv1

| | |
|---|---|
| Kind | machine |
| Classes | hypervisor, rack-server (implies managed) |
| OS | debian-12 |
| Hardware | generic-server: Example Systems ES-1100, example-cpu16, 65536 MiB |
| Guests | [store](store.md), [jump](jump.md), [dir1](dir1.md), [acme1](acme1.md), [vm1](vm1.md) |
| Provides | netboot, node-metrics, sshd |
| Firewall | [rule set](../firewall/hv1.md), not enforced: no role writes this host's firewall |

## Interfaces

| Interface | Type | MAC | On | Description |
|---|---|---|---|---|
| lan0 | ethernet | 02:00:00:00:01:01 | vmbr0 |  |
| bmc | ethernet | 02:00:00:00:01:02 |  |  |
| vmbr0 | bridge |  |  | guest bridge on the admin segment |
| vmbr1 | bridge |  |  | host-only backend bridge |
| vlan20 | vlan |  | vmbr0 |  |
| vmbr2 | bridge |  |  | guest bridge on the office segment |
| vlan30 | vlan |  | vmbr0 |  |
| vmbr3 | bridge |  |  |  |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| admin | vmbr0 | 192.0.2.10/26 | 2001:db8:0:10::10/64 | hv1 |
| admin | bmc | 192.0.2.11/26 | 2001:db8:0:10::11/64 | hv1-bmc |
| office | vmbr2 | 192.0.2.69/26 | 2001:db8:0:20::69/64 | hv1 |
| backend | vmbr1 | 198.51.100.1/26 |  | hv1 |

## Names

| Name | Address |
|---|---|
| hv1-bmc.admin.example.org | 192.0.2.11 |
| hv1-bmc.intra.example | 192.0.2.11 |
| hv1.admin.example.org | 192.0.2.10 |
| hv1.intra.example | 192.0.2.10 |
| hv1.office.example.org | 192.0.2.69 |

## Roles, in converge order

| Role | Phase |
|---|---|
| fundament.linux.base | os |
| fundament.linux.host_kit | os |
| fundament.linux.boot | os |
| fundament.linux.udev_rules | os |
| fundament.network.interface_pinning | os |
| fundament.virt.proxmox | os |
| example.site.realtime | os |
| fundament.linux.sshd | access |
| fundament.linux.admin_keys | access |
| fundament.storage.zfs_pool | storage |
| fundament.storage.nfs_client | storage |
| fundament.storage.backup | storage |
| fundament.virt.container_state_datasets | storage |
| example.site.vault_agent | storage |
| example.site.site_psu | storage |
| fundament.edge.acme_run_timer | service |
| fundament.enroll.pxe_server | service |
| fundament.storage.nfs_scratch | service |
| fundament.virt.lxc_container | service |
| fundament.virt.proxmox_vm | service |
| fundament.virt.proxmox_backup_job | service |
| fundament.linux.monitored_job | observe |
| fundament.network.lldp | observe |
| fundament.observability.syslog_client | observe |
| fundament.observability.node_exporter | observe |
| fundament.observability.smart_exporter | observe |
| fundament.observability.psu_exporter | observe |
| fundament.observability.diag | observe |
| example.site.site_diag | observe |
| fundament.linux.unattended_updates | harden |
| fundament.linux.fail2ban | harden |
| fundament.linux.auditd | harden |

## Flows

- In: admin-ssh, command-diag-agent-hv1, manage, scrape, scrape-store-node-metrics, visitors-demo, visitors-not-admin
- Out: fieldbus

## Mounts

| Share | Server | Export | Path | Sec |
|---|---|---|---|---|
| scratch | store.office.example.org | /srv/scratch | /scratch | sys |

## Backups

| Entry | Target | Schedule |
|---|---|---|
| homes | restic offsite | daily |
| replica | zpool_class rotation | hourly |
<!-- hosts/index.md -->
# Hosts

| Host | Kind | Classes | On | Addresses |
|---|---|---|---|---|
| [acme1](acme1.md) | container |  | hv1 | 192.0.2.42 |
| [anchor1](anchor1.md) | machine | managed |  | 192.0.2.20, 198.51.100.65 |
| [desk1](desk1.md) | machine | laptop |  | 192.0.2.84 |
| [dir1](dir1.md) | container | directory-server | hv1 | 192.0.2.68 |
| [fw](fw.md) | appliance | firewall |  | 192.0.2.1, 192.0.2.65, 192.0.2.129, 198.51.100.129, 198.51.100.194 |
| [hv1](hv1.md) | machine | hypervisor, rack-server |  | 192.0.2.10, 192.0.2.11, 192.0.2.69, 198.51.100.1 |
| [jump](jump.md) | container | bastion | hv1 | 192.0.2.67, 198.51.100.3 |
| [old1](old1.md) (parked) | machine | workstation |  |  |
| [robot1](robot1.md) | machine |  |  | 198.51.100.10 |
| [spoke1](spoke1.md) | cloud_vm | edge-node |  | 198.51.100.138, 198.51.100.66 |
| [store](store.md) | container | file-server, idp-server | hv1 | 192.0.2.66, 198.51.100.2 |
| [sw1](sw1.md) | device |  |  |  |
| [ups1](ups1.md) | device |  |  | 192.0.2.40 |
| [vm1](vm1.md) | vm |  | hv1 | 192.0.2.94, 192.0.2.158 |
<!-- hosts/jump.md -->
# jump

| | |
|---|---|
| Kind | container |
| Classes | bastion (implies directory-client, managed) |
| OS | debian-12 |
| Placement | on [hv1](hv1.md), id 202; disk 4, memory 512, vcpus 1; storage guests |
| Provides | bastion, node-metrics, proxy, seats, sshd, wiki |
| Firewall | [rule set](../firewall/jump.md) |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| net0 | ethernet | 02:00:00:00:02:02 |
| net1 | ethernet |  |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| office | net0 | 192.0.2.67/26 | 2001:db8:0:20::a/64 | jump |
| backend | net1 | 198.51.100.3/26 |  | jump |

## Names

| Name | Address |
|---|---|
| docs.example.org | 192.0.2.67 |
| docs.intra.example | 192.0.2.67 |
| handbook.example.org | 192.0.2.67 |
| handbook.intra.example | 192.0.2.67 |
| id.example.org | 192.0.2.67 |
| id.intra.example | 192.0.2.67 |
| jump.example.org | 192.0.2.67 |
| jump.intra.example | 192.0.2.67 |
| jump.office.example.org | 192.0.2.67 |
| old-wiki.example.org | 192.0.2.67 |
| old-wiki.intra.example | 192.0.2.67 |
| seats.example.org | 192.0.2.67 |
| seats.intra.example | 192.0.2.67 |
| wiki.example.org | 192.0.2.67 |
| wiki.intra.example | 192.0.2.67 |

## Roles, in converge order

| Role | Phase |
|---|---|
| fundament.linux.base | os |
| fundament.linux.host_kit | os |
| fundament.linux.udev_rules | os |
| fundament.linux.sshd | access |
| fundament.linux.admin_keys | access |
| fundament.linux.identity_client | identity |
| fundament.linux.login_gate | identity |
| fundament.storage.backup | storage |
| fundament.edge.acme_cert | service |
| fundament.edge.nginx_reverse_proxy | service |
| fundament.workstation.seat_manager | service |
| fundament.linux.ticket_sync | service |
| fundament.observability.syslog_client | observe |
| fundament.observability.node_exporter | observe |
| fundament.observability.diag | observe |
| fundament.linux.unattended_updates | harden |
| fundament.linux.ssh_server | harden |
| fundament.linux.fail2ban | harden |

## Flows

- In: admin-bastion, forward-proxy-any, nodes-to-wiki, oidc-handbook, ping-wiki, scrape, scrape-store-node-metrics, visitors-demo, visitors-to-bastion
- Out: proxy-proxy-handbook, proxy-proxy-login

## Backups

| Entry | Target | Schedule |
|---|---|---|
| wiki-state | restic offsite | daily |
<!-- hosts/old1.md -->
# old1

| | |
|---|---|
| Kind | machine (parked) |
| Classes | workstation (implies directory-client, managed) |
| OS | debian-12 |

## Mounts

| Share | Server | Export | Path | Sec |
|---|---|---|---|---|
| homes | store.example.org | /srv/homes | /home | krb5p |
| user-scratch | store.example.org | /srv/user-scratch | /scratch | krb5p |
<!-- hosts/robot1.md -->
# robot1

| | |
|---|---|
| Kind | machine |
| Classes | - |
| OS | - |

## Addresses

| Segment | IPv4 | Label |
|---|---|---|
| backend | 198.51.100.10/26 | robot1 |
<!-- hosts/spoke1.md -->
# spoke1

| | |
|---|---|
| Kind | cloud_vm |
| Classes | edge-node (implies managed) |
| OS | debian-12 |
| Cloud | cloudy, small-2, eu-1 |
| Provides | booking, node-metrics, pages, sshd |
| Firewall | [rule set](../firewall/spoke1.md) |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| eth0 | ethernet | 02:00:00:00:05:01 |
| wg0 | wireguard |  |
| wgb | wireguard |  |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| remote | wg0 | 198.51.100.138/26 | 2001:db8:0:40::138/64 | spoke1 |
| nodes | wgb | 198.51.100.66/27 |  | spoke1 |

## Names

| Name | Address |
|---|---|
| pages.example.org | 198.51.100.138 |
| pages.intra.example | 198.51.100.138 |

## Roles, in converge order

| Role | Phase |
|---|---|
| fundament.linux.base | os |
| fundament.linux.host_kit | os |
| fundament.linux.boot | os |
| fundament.linux.udev_rules | os |
| fundament.linux.sshd | access |
| fundament.linux.admin_keys | access |
| fundament.cloud.booking | service |
| example.site.edge_agent | service |
| fundament.observability.syslog_client | observe |
| fundament.observability.node_exporter | observe |
| fundament.observability.diag | observe |
| fundament.linux.unattended_updates | harden |
| fundament.linux.ufw_base | harden |
| fundament.linux.ssh_server | harden |
| fundament.linux.fail2ban | harden |
| fundament.linux.auditd | harden |

## Flows

- In: command-cert-push-spoke1-acme1, command-diag-agent-spoke1, forward-pages-partner, scrape, scrape-store-node-metrics
- Out: command-anchor-sync-anchor1-spoke1
<!-- hosts/store.md -->
# store

| | |
|---|---|
| Kind | container |
| Classes | file-server, idp-server (implies directory-client, managed) |
| OS | debian-12 |
| Placement | on [hv1](hv1.md), id 201; disk 8, memory 2048, startup {'order': 1, 'up': 30, 'down': None}, swap 512, vcpus 2; storage guests; image debian-ct |
| Provides | files, handbook, login, logs, metrics, node-metrics, sshd |
| Firewall | [rule set](../firewall/store.md) |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| net0 | ethernet | 02:00:00:00:02:01 |
| net1 | ethernet |  |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| office | net0 | 192.0.2.66/26 | 2001:db8:0:20::66/64 | store |
| backend | net1 | 198.51.100.2/26 |  | store |

## Names

| Name | Address |
|---|---|
| files.example.org | 192.0.2.66 |
| files.intra.example | 192.0.2.66 |
| store.example.org | 192.0.2.66 |
| store.intra.example | 192.0.2.66 |
| store.office.example.org | 192.0.2.66 |

## Roles, in converge order

| Role | Phase |
|---|---|
| fundament.linux.base | os |
| fundament.linux.host_kit | os |
| fundament.linux.udev_rules | os |
| fundament.linux.sshd | access |
| fundament.linux.admin_keys | access |
| fundament.linux.identity_client | identity |
| fundament.linux.login_gate | identity |
| fundament.storage.nfs_server | storage |
| fundament.edge.docs_portal | service |
| fundament.linux.ticket_sync | service |
| fundament.storage.nfs_scratch | service |
| fundament.identity.keycloak | service |
| fundament.observability.prometheus | service |
| fundament.observability.log_aggregator | service |
| fundament.observability.node_exporter | observe |
| fundament.observability.diag | observe |
| fundament.linux.unattended_updates | harden |
| fundament.linux.ssh_server | harden |
| fundament.linux.fail2ban | harden |

## Flows

- In: command-diag-agent-store, office-logs, proxy-proxy-handbook, proxy-proxy-login, scrape, scrape-store-metrics, scrape-store-node-metrics, staff-to-files, syslog-logs-managed, visitors-demo
- Out: idp-federation, oidc-handbook, scrape-store-directory, scrape-store-metrics, scrape-store-node-metrics
<!-- hosts/sw1.md -->
# sw1

| | |
|---|---|
| Kind | device |
| Classes | - |
| OS | - |
<!-- hosts/ups1.md -->
# ups1

| | |
|---|---|
| Kind | device |
| Classes | - |
| OS | - |

## Addresses

| Segment | IPv4 | IPv6 | Label |
|---|---|---|---|
| admin | 192.0.2.40/26 | 2001:db8:0:10::40/64 | ups1 |

## Names

| Name | Address |
|---|---|
| ups1.admin.example.org | 192.0.2.40 |
| ups1.intra.example | 192.0.2.40 |
<!-- hosts/vm1.md -->
# vm1

| | |
|---|---|
| Kind | vm |
| Classes | - |
| OS | - |
| Placement | on [hv1](hv1.md), id 301; disk 64, memory 8192, onboot False, vcpus 4; storage secure; image debian-cloud |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| net0 | ethernet | 02:00:00:00:07:01 |
| net1 | ethernet | 02:00:00:00:07:02 |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| office | net0 | 192.0.2.94/26 | 2001:db8:0:20::94/64 | vm1 |
| guest | net1 | 192.0.2.158/26 |  | vm1 |

## Names

| Name | Address |
|---|---|
| vm1.guest.example.org | 192.0.2.158 |
| vm1.intra.example | 192.0.2.94 |
| vm1.office.example.org | 192.0.2.94 |
