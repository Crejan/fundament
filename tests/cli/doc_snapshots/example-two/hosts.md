<!-- hosts/core.md -->
# core

| | |
|---|---|
| Kind | appliance |
| Classes | - |
| OS | - |
<!-- hosts/desk1.md -->
# desk1

| | |
|---|---|
| Kind | machine |
| Classes | family-desk (implies directory-client, managed, workstation) |
| OS | debian-12 |
| Hardware | generic-desktop: Sample Works SW-D3 |
| Provides | sshd |
| Firewall | [rule set](../firewall/desk1.md) |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| lan0 | ethernet | 02:00:00:00:03:01 |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| office | lan0 | 198.51.100.84/26 | 2001:db8:1:20::84/64 | desk1 |

## Names

| Name | Address |
|---|---|
| desk1.office.example.net | 198.51.100.84 |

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
| fundament.workstation.realtime_limits | os |
| fundament.workstation.rt_tools | os |
| fundament.network.network_interfaces | os |
| example.site.journal | os |
| fundament.linux.sshd | access |
| fundament.linux.admin_keys | access |
| fundament.linux.local_accounts | identity |
| fundament.linux.host_tls | identity |
| fundament.storage.nfs_tls | storage |
| fundament.storage.nfs_client | storage |
| fundament.linux.app_updates | service |
| fundament.workstation.developer | service |
| fundament.workstation.user_proxy | service |
| fundament.network.workstation_network | service |
| fundament.network.ptp | service |
| fundament.network.lldp | observe |
| fundament.observability.syslog_client | observe |
| fundament.observability.smart_exporter | observe |
| fundament.observability.diag | observe |
| fundament.linux.unattended_updates | harden |
| fundament.linux.ufw_base | harden |
| fundament.linux.ssh_server | harden |
| fundament.linux.ssh_host_cert | harden |
| fundament.linux.auditd | harden |

## Flows

- Out: ca-signer-desk1

## Mounts

| Share | Server | Export | Path | Sec |
|---|---|---|---|---|
| scratch | store.office.example.net | /srv/scratch | /scratch | sys |
| family-nfs | store.office.example.net | /srv/family | /srv/family | sys |
<!-- hosts/fw.md -->
# fw

| | |
|---|---|
| Kind | appliance |
| Classes | firewall |
| OS | - |
| Provides | dhcp, ike, portal-login |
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
| lan1 | ethernet | 02:00:00:00:00:03 |  |  |
| lan2 | ethernet | 02:00:00:00:00:04 |  |  |
| lagg0 | bond |  |  | lan1, lan2 |
| ipsec0 | ipsec |  | enc0 |  |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| admin | vlan10 | 198.51.100.1/26 | 2001:db8:1:10::1/64 | fw |
| office | vlan20 | 198.51.100.65/26 | 2001:db8:1:20::65/64 | fw |
| guest | vlan30 | 198.51.100.129/26 |  | fw |
| remote | wg0 | 192.0.2.65/26 |  | fw |
| roam | ipsec0 | 192.0.2.129/27 |  | fw |
| uplink | wan0 | 192.0.2.194/28 |  | fw |

## Names

| Name | Address | Public |
|---|---|---|
| fw.admin.example.net | 198.51.100.1 |  |
| fw.guest.example.net | 198.51.100.129 |  |
| fw.office.example.net | 198.51.100.65 |  |
| gw.example.net | 198.51.100.1 |  |
| vpn.example.net | 192.0.2.194 | yes |

## Roles, in run order

No converge runs them; [operations](../operations.md) names the play that does.

| Role | Phase |
|---|---|
| fundament.network.opnsense_converge | service |

## Flows

- In: admin-ssh, dhcp-admin-fw, dhcp-guest-fw, dhcp-office-fw, listener-ike, ping-admin-fw, ping-guest-fw, ping-office-fw, ping-remote-fw, ping-roam-fw
<!-- hosts/hv1.md -->
# hv1

| | |
|---|---|
| Kind | machine |
| Classes | hypervisor (implies managed) |
| OS | debian-12 |
| Hardware | generic-server: Sample Works SW-R7, 131072 MiB |
| Guests | [store](store.md), [jump](jump.md), [quorum](quorum.md) |
| Provides | logs, mesh, netboot, resolver, sshd, time |
| Firewall | [rule set](../firewall/hv1.md), not enforced: no role writes this host's firewall |

## Interfaces

| Interface | Type | MAC | On | Description |
|---|---|---|---|---|
| eth0 | ethernet | 02:00:00:00:01:01 |  |  |
| eth1 | ethernet | 02:00:00:00:01:03 |  |  |
| lan0 | bond | 02:00:00:00:01:01 | vmbr0 |  |
| bmc | ethernet | 02:00:00:00:01:02 |  |  |
| vmbr0 | bridge |  |  |  |
| vmbr1 | bridge |  |  |  |
| vlan20 | vlan |  | vmbr0 |  |
| vmbr2 | bridge |  |  | guest bridge on the office segment |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| admin | vmbr0 | 198.51.100.10/26 | 2001:db8:1:10::10/64 | hv1 |
| admin | bmc | 198.51.100.11/26 | 2001:db8:1:10::11/64 | hv1-bmc |
| office | vmbr2 | 198.51.100.69/26 | 2001:db8:1:20::69/64 | hv1 |
| backend | vmbr1 | 192.0.2.1/26 |  | hv1 |

## Names

| Name | Address |
|---|---|
| hv1-bmc.admin.example.net | 198.51.100.11 |
| hv1.admin.example.net | 198.51.100.10 |
| hv1.office.example.net | 198.51.100.69 |

## Roles, in converge order

| Role | Phase |
|---|---|
| fundament.linux.base | os |
| fundament.linux.host_kit | os |
| fundament.linux.boot | os |
| fundament.linux.udev_rules | os |
| fundament.virt.proxmox | os |
| fundament.linux.sshd | access |
| fundament.linux.ssh_host_key | access |
| fundament.linux.admin_keys | access |
| fundament.linux.local_accounts | identity |
| fundament.storage.zfs_pool | storage |
| fundament.storage.backup | storage |
| fundament.virt.proxmox_cluster | storage |
| fundament.virt.container_state_datasets | storage |
| fundament.network.mesh_peer | service |
| fundament.network.unbound_stub_zones | service |
| fundament.enroll.pxe_server | service |
| fundament.storage.nfs_scratch | service |
| fundament.virt.lxc_container | service |
| fundament.virt.proxmox_backup_job | service |
| fundament.observability.log_aggregator | service |
| fundament.network.lldp | observe |
| fundament.observability.smart_exporter | observe |
| fundament.observability.diag | observe |
| fundament.linux.unattended_updates | harden |
| fundament.linux.ssh_host_cert | harden |
| fundament.linux.auditd | harden |

## Flows

- In: admin-ssh, clients-resolve, clients-time, roam-resolve, syslog-logs-managed
- Out: dns-zone-cloud-names-hv1, dns-zone-lab-names-hv1

## Backups

| Entry | Target | Schedule |
|---|---|---|
| family | restic far | daily |
<!-- hosts/hv2.md -->
# hv2

| | |
|---|---|
| Kind | machine |
| Classes | hypervisor (implies managed) |
| OS | debian-12 |
| Hardware | generic-server: Sample Works SW-R7, 131072 MiB |
| Provides | cloud-names, lab-names, signer, sshd |
| Firewall | [rule set](../firewall/hv2.md), not enforced: no role writes this host's firewall |

## Interfaces

| Interface | Type | MAC | On |
|---|---|---|---|
| lan0 | ethernet | 02:00:00:00:08:01 | vmbr0 |
| vmbr0 | bridge |  |  |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| admin | vmbr0 | 198.51.100.12/26 | 2001:db8:1:10::12/64 | hv2 |

## Names

| Name | Address |
|---|---|
| hv2.admin.example.net | 198.51.100.12 |

## Roles, in converge order

| Role | Phase |
|---|---|
| fundament.linux.base | os |
| fundament.linux.host_kit | os |
| fundament.linux.boot | os |
| fundament.linux.udev_rules | os |
| fundament.network.interface_pinning | os |
| fundament.virt.proxmox | os |
| fundament.linux.sshd | access |
| fundament.linux.ssh_host_key | access |
| fundament.linux.admin_keys | access |
| fundament.linux.local_accounts | identity |
| fundament.virt.proxmox_cluster | storage |
| fundament.virt.container_state_datasets | storage |
| fundament.network.dns_zone | service |
| fundament.identity.step_ca | service |
| fundament.linux.monitored_job | observe |
| fundament.network.lldp | observe |
| fundament.observability.syslog_client | observe |
| fundament.observability.smart_exporter | observe |
| fundament.observability.diag | observe |
| fundament.linux.unattended_updates | harden |
| fundament.linux.ssh_host_cert | harden |
| fundament.linux.auditd | harden |

## Flows

- In: admin-ssh, ca-signer-desk1, ca-signer-remote, ca-signer-roam, ca-signer-store, dns-zone-cloud-names-hv1, dns-zone-lab-names-hv1
<!-- hosts/index.md -->
# Hosts

| Host | Kind | Classes | On | Addresses |
|---|---|---|---|---|
| [core](core.md) | appliance |  |  |  |
| [desk1](desk1.md) | machine | family-desk |  | 198.51.100.84 |
| [fw](fw.md) | appliance | firewall |  | 198.51.100.1, 198.51.100.65, 198.51.100.129, 192.0.2.65, 192.0.2.129, 192.0.2.194 |
| [hv1](hv1.md) | machine | hypervisor |  | 198.51.100.10, 198.51.100.11, 198.51.100.69, 192.0.2.1 |
| [hv2](hv2.md) | machine | hypervisor |  | 198.51.100.12 |
| [jump](jump.md) | container | bastion | hv1 | 198.51.100.67, 192.0.2.3 |
| [lab1](lab1.md) | machine |  |  | 198.51.100.94, 198.51.100.158 |
| [probe](probe.md) | machine |  |  | 192.0.2.74, 192.0.2.161 |
| [quorum](quorum.md) | container | managed | hv1 | 198.51.100.50 |
| [rlm](rlm.md) | device |  |  | 192.0.2.170 |
| [store](store.md) | container | file-server | hv1 | 198.51.100.66, 192.0.2.2 |
| [ups1](ups1.md) | device |  |  | 198.51.100.40 |
<!-- hosts/jump.md -->
# jump

| | |
|---|---|
| Kind | container |
| Classes | bastion (implies directory-client, managed) |
| OS | debian-12 |
| Placement | on [hv1](hv1.md), id 202; disk 4, memory 512, vcpus 1 |
| Provides | jump-seat, sshd |
| Firewall | [rule set](../firewall/jump.md) |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| net0 | ethernet | 02:00:00:00:02:02 |
| net1 | ethernet |  |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| office | net0 | 198.51.100.67/26 | 2001:db8:1:20::a/64 | jump |
| backend | net1 | 192.0.2.3/26 |  | jump |

## Names

| Name | Address |
|---|---|
| jump.example.net | 198.51.100.67 |
| jump.office.example.net | 198.51.100.67 |

## Roles, in converge order

| Role | Phase |
|---|---|
| fundament.linux.base | os |
| fundament.linux.host_kit | os |
| fundament.linux.udev_rules | os |
| fundament.linux.sshd | access |
| fundament.linux.admin_keys | access |
| fundament.linux.local_accounts | identity |
| fundament.observability.syslog_client | observe |
| fundament.observability.diag | observe |
| fundament.linux.unattended_updates | harden |
| fundament.linux.ssh_server | harden |
| fundament.linux.ssh_host_cert | harden |

## Flows

- Out: license-cloud-license-jump
<!-- hosts/lab1.md -->
# lab1

| | |
|---|---|
| Kind | machine |
| Classes | - |
| OS | - |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| lan0 | ethernet | 02:00:00:00:06:01 |
| lan1 | ethernet | 02:00:00:00:06:02 |
| eno9 | ethernet |  |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| office | lan0 | 198.51.100.94/26 | 2001:db8:1:20::94/64 | lab1 |
| guest | lan1 | 198.51.100.158/26 |  | lab1 |

## Names

| Name | Address |
|---|---|
| lab1.guest.example.net | 198.51.100.158 |
| lab1.office.example.net | 198.51.100.94 |
<!-- hosts/probe.md -->
# probe

| | |
|---|---|
| Kind | machine |
| Classes | - |
| OS | debian-12 |
| Hardware | generic-server: Sample Works SW-R7, 131072 MiB |
| Provides | spoke-metrics |

## Interfaces

| Interface | Type | MAC | Description |
|---|---|---|---|
| eth0 | ethernet | 02:00:00:00:09:01 |  |
| wg0 | wireguard |  |  |
| br0 | bridge |  | the licence server's bridge |

## Addresses

| Segment | Interface | IPv4 | Label |
|---|---|---|---|
| remote | wg0 | 192.0.2.74/26 | probe |
| spoke-net | br0 | 192.0.2.161/28 | probe |
<!-- hosts/quorum.md -->
# quorum

| | |
|---|---|
| Kind | container |
| Classes | managed |
| OS | debian-12 |
| Placement | on [hv1](hv1.md), id 250; disk 2, memory 256, vcpus 1; storage local |
| Provides | quorum, sshd |
| Firewall | [rule set](../firewall/quorum.md) |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| net0 | ethernet | 02:00:00:00:08:02 |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| admin | net0 | 198.51.100.50/26 | 2001:db8:1:10::50/64 | quorum |

## Names

| Name | Address |
|---|---|
| quorum.admin.example.net | 198.51.100.50 |

## Roles, in converge order

| Role | Phase |
|---|---|
| fundament.linux.base | os |
| fundament.linux.host_kit | os |
| fundament.linux.udev_rules | os |
| fundament.linux.sshd | access |
| fundament.linux.ssh_host_key | access |
| fundament.linux.admin_keys | access |
| fundament.linux.local_accounts | identity |
| fundament.virt.qnetd | service |
| fundament.observability.syslog_client | observe |
| fundament.observability.diag | observe |
| fundament.linux.unattended_updates | harden |
| fundament.linux.ssh_server | harden |
| fundament.linux.ssh_host_cert | harden |

## Flows

- In: admin-ssh
<!-- hosts/rlm.md -->
# rlm

| | |
|---|---|
| Kind | device |
| Classes | - |
| OS | - |
| Provides | cloud-license |

## Addresses

| Segment | IPv4 | Label |
|---|---|---|
| spoke-net | 192.0.2.170/28 | rlm |
<!-- hosts/store.md -->
# store

| | |
|---|---|
| Kind | container |
| Classes | file-server (implies directory-client, managed) |
| OS | debian-12 |
| Placement | on [hv1](hv1.md), id 201; disk 8, memory 2048, vcpus 2 |
| Provides | chat, nfsfiles, smbfiles, sshd |
| Firewall | [rule set](../firewall/store.md) |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| net0 | ethernet | 02:00:00:00:02:01 |
| net1 | ethernet |  |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| office | net0 | 198.51.100.66/26 | 2001:db8:1:20::66/64 | store |
| backend | net1 | 192.0.2.2/26 |  | store |

## Names

| Name | Address |
|---|---|
| files.example.net | 198.51.100.66 |
| store.example.net | 198.51.100.66 |
| store.office.example.net | 198.51.100.66 |

## Roles, in converge order

| Role | Phase |
|---|---|
| fundament.linux.base | os |
| fundament.linux.host_kit | os |
| fundament.linux.udev_rules | os |
| fundament.linux.sshd | access |
| fundament.linux.admin_keys | access |
| fundament.linux.local_accounts | identity |
| fundament.linux.host_tls | identity |
| fundament.storage.nfs_tls | storage |
| fundament.storage.nfs_server | storage |
| fundament.storage.nfs_scratch | service |
| fundament.observability.syslog_client | observe |
| fundament.observability.diag | observe |
| fundament.linux.unattended_updates | harden |
| fundament.linux.ssh_server | harden |
| fundament.linux.ssh_host_cert | harden |

## Flows

- In: roam-files, share-family, share-family-nfs
- Out: ca-signer-store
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
| admin | 198.51.100.40/26 | 2001:db8:1:10::40/64 | ups1 |

## Names

| Name | Address |
|---|---|
| ups1.admin.example.net | 198.51.100.40 |
