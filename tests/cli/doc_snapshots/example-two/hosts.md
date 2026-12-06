<!-- hosts/core.md -->
# core

| | |
|---|---|
| Kind | appliance |
| Classes | - |
| OS | - |
| Commands | not converged: its policy comes from its own play, which [operations](../operations.md) names |
<!-- hosts/desk1.md -->
# desk1

| | |
|---|---|
| Kind | machine |
| Classes | [family-desk](../site-catalogue.md#class-family-desk) (implies directory-client, managed, workstation) |
| OS | debian-12 (the site's default, `default_os` of `site.yml`) |
| Hardware | [generic-desktop](../site-catalogue.md#hardware-generic-desktop): Sample Works SW-D3 |
| Provides | [sshd](../services.md#service-sshd) |
| Who logs in | members of [family](../people.md#identity-family), [team](../people.md#identity-team), by the access entries of its classes ([people](../people.md)) |
| Commands | `fundament converge --site <site-dir> --limit desk1`; `fundament ssh --site <site-dir> desk1` |
| SMART warnings | leave this host by smartd's mail only, if the host can send it: no metrics server of the site scrapes the host's SMART metrics, so smartd stays on |
| Firewall | [rule set](../firewall/desk1.md) |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| lan0 | ethernet | 02:00:00:00:03:01 |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| [office](../network/office.md) | lan0 | 198.51.100.84/26 | 2001:db8:1:20::84/64 | desk1 |

## Names

| Name | Address |
|---|---|
| desk1.office.example.net | 198.51.100.84 |

## Roles, in converge order

| Role | Phase |
|---|---|
| [fundament.linux.base](../reference/roles/linux/base.md) | os |
| [fundament.linux.host_kit](../reference/roles/linux/host_kit.md) | os |
| [fundament.linux.boot](../reference/roles/linux/boot.md) | os |
| [fundament.linux.udev_rules](../reference/roles/linux/udev_rules.md) | os |
| [fundament.linux.group_limits](../reference/roles/linux/group_limits.md) | os |
| [fundament.linux.performance](../reference/roles/linux/performance.md) | os |
| [fundament.linux.dkms_signing](../reference/roles/linux/dkms_signing.md) | os |
| [fundament.workstation.realtime_limits](../reference/roles/workstation/realtime_limits.md) | os |
| [fundament.workstation.rt_tools](../reference/roles/workstation/rt_tools.md) | os |
| [fundament.network.network_interfaces](../reference/roles/network/network_interfaces.md) | os |
| [example.site.journal](../site-catalogue.md#role-example-site-journal) | os |
| [fundament.linux.sshd](../reference/roles/linux/sshd.md) | access |
| [fundament.linux.admin_keys](../reference/roles/linux/admin_keys.md) | access |
| [fundament.linux.local_accounts](../reference/roles/linux/local_accounts.md) | identity |
| [fundament.linux.host_tls](../reference/roles/linux/host_tls.md) | identity |
| [fundament.storage.nfs_tls](../reference/roles/storage/nfs_tls.md) | storage |
| [fundament.storage.nfs_client](../reference/roles/storage/nfs_client.md) | storage |
| [fundament.linux.app_updates](../reference/roles/linux/app_updates.md) | service |
| [fundament.workstation.developer](../reference/roles/workstation/developer.md) | service |
| [fundament.workstation.user_proxy](../reference/roles/workstation/user_proxy.md) | service |
| [fundament.network.workstation_network](../reference/roles/network/workstation_network.md) | service |
| [fundament.network.ptp](../reference/roles/network/ptp.md) | service |
| [fundament.network.lldp](../reference/roles/network/lldp.md) | observe |
| [fundament.observability.syslog_client](../reference/roles/observability/syslog_client.md) | observe |
| [fundament.observability.smart_exporter](../reference/roles/observability/smart_exporter.md) | observe |
| [fundament.observability.diag](../reference/roles/observability/diag.md) | observe |
| [fundament.linux.unattended_updates](../reference/roles/linux/unattended_updates.md) | harden |
| [fundament.linux.ufw_base](../reference/roles/linux/ufw_base.md) | harden |
| [fundament.linux.ssh_server](../reference/roles/linux/ssh_server.md) | harden |
| [fundament.linux.ssh_host_cert](../reference/roles/linux/ssh_host_cert.md) | harden |
| [fundament.linux.auditd](../reference/roles/linux/auditd.md) | harden |

## Flows

- Out: [ca-signer-desk1](../flows/ca.md#flow-ca-signer-desk1)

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
| Provides | [dhcp](../services.md#service-dhcp), [ike](../services.md#service-ike), [portal-login](../services.md#service-portal-login) |
| Commands | not converged: its policy comes from its own play, which [operations](../operations.md) names |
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
| [admin](../network/admin.md) | vlan10 | 198.51.100.1/26 | 2001:db8:1:10::1/64 | fw |
| [office](../network/office.md) | vlan20 | 198.51.100.65/26 | 2001:db8:1:20::65/64 | fw |
| [guest](../network/guest.md) | vlan30 | 198.51.100.129/26 |  | fw |
| [remote](../network/remote.md) | wg0 | 192.0.2.65/26 |  | fw |
| [roam](../network/roam.md) | ipsec0 | 192.0.2.129/27 |  | fw |
| [uplink](../network/uplink.md) | wan0 | 192.0.2.194/28 |  | fw |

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
| [fundament.network.opnsense_converge](../reference/roles/network/opnsense_converge.md) | service |

## Flows

- In: [admin-ssh](../flows/general.md#flow-admin-ssh), [dhcp-admin-fw](../flows/dhcp.md#flow-dhcp-admin-fw), [dhcp-guest-fw](../flows/dhcp.md#flow-dhcp-guest-fw), [dhcp-office-fw](../flows/dhcp.md#flow-dhcp-office-fw), [listener-ike](../flows/listener.md#flow-listener-ike), [ping-admin-fw](../flows/gateway-echo.md#flow-ping-admin-fw), [ping-guest-fw](../flows/gateway-echo.md#flow-ping-guest-fw), [ping-office-fw](../flows/gateway-echo.md#flow-ping-office-fw), [ping-remote-fw](../flows/gateway-echo.md#flow-ping-remote-fw), [ping-roam-fw](../flows/gateway-echo.md#flow-ping-roam-fw)
<!-- hosts/hv1.md -->
# hv1

| | |
|---|---|
| Kind | machine |
| Classes | hypervisor (implies managed) |
| OS | debian-12 |
| Hardware | [generic-server](../site-catalogue.md#hardware-generic-server): Sample Works SW-R7, 131072 MiB |
| Guests | [store](store.md), [jump](jump.md), [quorum](quorum.md) |
| Provides | [logs](../services.md#service-logs), [mesh](../services.md#service-mesh), [netboot](../services.md#service-netboot), [resolver](../services.md#service-resolver), [sshd](../services.md#service-sshd), [time](../services.md#service-time) |
| Who logs in | members of [team](../people.md#identity-team), by the access entries of its classes ([people](../people.md)) |
| Commands | `fundament converge --site <site-dir> --limit hv1`; `fundament ssh --site <site-dir> hv1` |
| SMART warnings | leave this host by smartd's mail only, if the host can send it: no metrics server of the site scrapes the host's SMART metrics, so smartd stays on |
| Firewall | [rule set](../firewall/hv1.md), not enforced: the firewall is off |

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
| [admin](../network/admin.md) | vmbr0 | 198.51.100.10/26 | 2001:db8:1:10::10/64 | hv1 |
| [admin](../network/admin.md) | bmc | 198.51.100.11/26 | 2001:db8:1:10::11/64 | hv1-bmc |
| [office](../network/office.md) | vmbr2 | 198.51.100.69/26 | 2001:db8:1:20::69/64 | hv1 |
| [backend](../network/backend.md) | vmbr1 | 192.0.2.1/26 |  | hv1 |

## Names

| Name | Address |
|---|---|
| hv1-bmc.admin.example.net | 198.51.100.11 |
| hv1.admin.example.net | 198.51.100.10 |
| hv1.office.example.net | 198.51.100.69 |

## Roles, in converge order

| Role | Phase |
|---|---|
| [fundament.linux.base](../reference/roles/linux/base.md) | os |
| [fundament.linux.host_kit](../reference/roles/linux/host_kit.md) | os |
| [fundament.linux.boot](../reference/roles/linux/boot.md) | os |
| [fundament.linux.udev_rules](../reference/roles/linux/udev_rules.md) | os |
| [fundament.virt.proxmox](../reference/roles/virt/proxmox.md) | os |
| [fundament.linux.sshd](../reference/roles/linux/sshd.md) | access |
| [fundament.linux.ssh_host_key](../reference/roles/linux/ssh_host_key.md) | access |
| [fundament.linux.admin_keys](../reference/roles/linux/admin_keys.md) | access |
| [fundament.linux.local_accounts](../reference/roles/linux/local_accounts.md) | identity |
| [fundament.storage.zfs_pool](../reference/roles/storage/zfs_pool.md) | storage |
| [fundament.storage.backup](../reference/roles/storage/backup.md) | storage |
| [fundament.virt.proxmox_cluster](../reference/roles/virt/proxmox_cluster.md) | storage |
| [fundament.virt.container_state_datasets](../reference/roles/virt/container_state_datasets.md) | storage |
| [fundament.network.mesh_peer](../reference/roles/network/mesh_peer.md) | service |
| [fundament.network.unbound_stub_zones](../reference/roles/network/unbound_stub_zones.md) | service |
| [fundament.enroll.pxe_server](../reference/roles/enroll/pxe_server.md) | service |
| [fundament.storage.nfs_scratch](../reference/roles/storage/nfs_scratch.md) | service |
| [fundament.virt.lxc_container](../reference/roles/virt/lxc_container.md) | service |
| [fundament.virt.proxmox_backup_job](../reference/roles/virt/proxmox_backup_job.md) | service |
| [fundament.observability.log_aggregator](../reference/roles/observability/log_aggregator.md) | service |
| [fundament.network.lldp](../reference/roles/network/lldp.md) | observe |
| [fundament.observability.smart_exporter](../reference/roles/observability/smart_exporter.md) | observe |
| [fundament.observability.diag](../reference/roles/observability/diag.md) | observe |
| [fundament.linux.unattended_updates](../reference/roles/linux/unattended_updates.md) | harden |
| [fundament.linux.ssh_host_cert](../reference/roles/linux/ssh_host_cert.md) | harden |
| [fundament.linux.fail2ban](../reference/roles/linux/fail2ban.md) | harden |
| [fundament.linux.auditd](../reference/roles/linux/auditd.md) | harden |
| [fundament.virt.proxmox_firewall](../reference/roles/virt/proxmox_firewall.md) | harden |

## Flows

- In: [admin-ssh](../flows/general.md#flow-admin-ssh), [clients-resolve](../flows/general.md#flow-clients-resolve), [clients-time](../flows/general.md#flow-clients-time), [mesh-resolve](../flows/general.md#flow-mesh-resolve), [mesh-ssh](../flows/general.md#flow-mesh-ssh), [roam-resolve](../flows/general.md#flow-roam-resolve), [syslog-logs-managed](../flows/syslog.md#flow-syslog-logs-managed)
- Out: [dns-zone-cloud-names-hv1](../flows/dns-zone.md#flow-dns-zone-cloud-names-hv1), [dns-zone-lab-names-hv1](../flows/dns-zone.md#flow-dns-zone-lab-names-hv1)

## Backups

| Entry | Saves | Target | Schedule |
|---|---|---|---|
| family | ZFS datasets tank/family | restic repository far | daily |

## Datasets

On this host's pools; [storage](../storage.md) lists every pool and dataset.

| Dataset | Kept |
|---|---|
| tank/family | snapshots kept: 24 hourly, 30 daily, 3 monthly; backed up daily to an off-site repository |
| tank/scratch | no snapshots and no backup |
<!-- hosts/hv2.md -->
# hv2

| | |
|---|---|
| Kind | machine |
| Classes | hypervisor (implies managed) |
| OS | debian-12 |
| Hardware | [generic-server](../site-catalogue.md#hardware-generic-server): Sample Works SW-R7, 131072 MiB |
| Roaming uplink | wired, wireless |
| Provides | [cloud-names](../services.md#service-cloud-names), [lab-names](../services.md#service-lab-names), [signer](../services.md#service-signer), [sshd](../services.md#service-sshd) |
| Who logs in | members of [team](../people.md#identity-team), by the access entries of its classes ([people](../people.md)) |
| Commands | `fundament converge --site <site-dir> --limit hv2`; `fundament ssh --site <site-dir> hv2` |
| SMART warnings | leave this host by smartd's mail only, if the host can send it: no metrics server of the site scrapes the host's SMART metrics, so smartd stays on |
| Firewall | [rule set](../firewall/hv2.md), not enforced: the firewall is off |

## Interfaces

| Interface | Type | MAC | On |
|---|---|---|---|
| lan0 | ethernet | 02:00:00:00:08:01 | vmbr0 |
| vmbr0 | bridge |  |  |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| [admin](../network/admin.md) | vmbr0 | 198.51.100.12/26 | 2001:db8:1:10::12/64 | hv2 |

## Names

| Name | Address |
|---|---|
| hv2.admin.example.net | 198.51.100.12 |

## Roles, in converge order

| Role | Phase |
|---|---|
| [fundament.linux.base](../reference/roles/linux/base.md) | os |
| [fundament.linux.host_kit](../reference/roles/linux/host_kit.md) | os |
| [fundament.linux.boot](../reference/roles/linux/boot.md) | os |
| [fundament.linux.udev_rules](../reference/roles/linux/udev_rules.md) | os |
| [fundament.network.interface_pinning](../reference/roles/network/interface_pinning.md) | os |
| [fundament.virt.proxmox](../reference/roles/virt/proxmox.md) | os |
| [fundament.network.roaming_uplink](../reference/roles/network/roaming_uplink.md) | os |
| [fundament.linux.sshd](../reference/roles/linux/sshd.md) | access |
| [fundament.linux.ssh_host_key](../reference/roles/linux/ssh_host_key.md) | access |
| [fundament.linux.admin_keys](../reference/roles/linux/admin_keys.md) | access |
| [fundament.linux.local_accounts](../reference/roles/linux/local_accounts.md) | identity |
| [fundament.virt.proxmox_cluster](../reference/roles/virt/proxmox_cluster.md) | storage |
| [fundament.virt.container_state_datasets](../reference/roles/virt/container_state_datasets.md) | storage |
| [fundament.network.dns_zone](../reference/roles/network/dns_zone.md) | service |
| [fundament.identity.step_ca](../reference/roles/identity/step_ca.md) | service |
| [fundament.linux.monitored_job](../reference/roles/linux/monitored_job.md) | observe |
| [fundament.network.lldp](../reference/roles/network/lldp.md) | observe |
| [fundament.observability.syslog_client](../reference/roles/observability/syslog_client.md) | observe |
| [fundament.observability.smart_exporter](../reference/roles/observability/smart_exporter.md) | observe |
| [fundament.observability.diag](../reference/roles/observability/diag.md) | observe |
| [fundament.linux.unattended_updates](../reference/roles/linux/unattended_updates.md) | harden |
| [fundament.linux.ssh_host_cert](../reference/roles/linux/ssh_host_cert.md) | harden |
| [fundament.linux.fail2ban](../reference/roles/linux/fail2ban.md) | harden |
| [fundament.linux.auditd](../reference/roles/linux/auditd.md) | harden |
| [fundament.virt.proxmox_firewall](../reference/roles/virt/proxmox_firewall.md) | harden |

## Flows

- In: [admin-ssh](../flows/general.md#flow-admin-ssh), [ca-signer-desk1](../flows/ca.md#flow-ca-signer-desk1), [ca-signer-remote](../flows/ca.md#flow-ca-signer-remote), [ca-signer-roam](../flows/ca.md#flow-ca-signer-roam), [ca-signer-store](../flows/ca.md#flow-ca-signer-store), [dns-zone-cloud-names-hv1](../flows/dns-zone.md#flow-dns-zone-cloud-names-hv1), [dns-zone-lab-names-hv1](../flows/dns-zone.md#flow-dns-zone-lab-names-hv1), [mesh-ssh](../flows/general.md#flow-mesh-ssh)

## Datasets

On this host's pools; [storage](../storage.md) lists every pool and dataset.

| Dataset | Kept |
|---|---|
| tank-hv2/vms | no snapshots and no backup |
<!-- hosts/index.md -->
# Hosts

| Host | Kind | Classes | On | Addresses |
|---|---|---|---|---|
| [core](core.md) | appliance |  |  |  |
| [desk1](desk1.md) | machine | [family-desk](../site-catalogue.md#class-family-desk) |  | 198.51.100.84 |
| [fw](fw.md) | appliance | firewall |  | 198.51.100.1, 198.51.100.65, 198.51.100.129, 192.0.2.65, 192.0.2.129, 192.0.2.194 |
| [hv1](hv1.md) | machine | hypervisor |  | 198.51.100.10, 198.51.100.11, 198.51.100.69, 192.0.2.1 |
| [hv2](hv2.md) | machine | hypervisor |  | 198.51.100.12 |
| [jump](jump.md) | container | bastion | [hv1](hv1.md) | 198.51.100.67, 192.0.2.3 |
| [lab1](lab1.md) | machine |  |  | 198.51.100.94, 198.51.100.158 |
| [probe](probe.md) | machine |  |  | 192.0.2.74, 192.0.2.161 |
| [quorum](quorum.md) | container | managed | [hv1](hv1.md) | 198.51.100.50 |
| [rlm](rlm.md) | device |  |  | 192.0.2.170 |
| [store](store.md) | container | file-server | [hv1](hv1.md) | 198.51.100.66, 192.0.2.2 |
| [ups1](ups1.md) | device |  |  | 198.51.100.40 |
<!-- hosts/jump.md -->
# jump

| | |
|---|---|
| Kind | container |
| Classes | bastion (implies directory-client, managed) |
| OS | debian-12 |
| Placement | on [hv1](hv1.md), id 202; disk 4 GiB, memory 512 MiB, 1 vcpu |
| Provides | [jump-seat](../services.md#service-jump-seat), [sshd](../services.md#service-sshd) |
| Who logs in | members of [team](../people.md#identity-team), by the access entries of its classes ([people](../people.md)) |
| Commands | `fundament converge --site <site-dir> --limit jump`; `fundament ssh --site <site-dir> jump` |
| Firewall | [rule set](../firewall/jump.md) |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| net0 | ethernet | 02:00:00:00:02:02 |
| net1 | ethernet |  |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| [office](../network/office.md) | net0 | 198.51.100.67/26 | 2001:db8:1:20::a/64 | jump |
| [backend](../network/backend.md) | net1 | 192.0.2.3/26 |  | jump |

## Names

| Name | Address |
|---|---|
| jump.example.net | 198.51.100.67 |
| jump.office.example.net | 198.51.100.67 |

## Roles, in converge order

| Role | Phase |
|---|---|
| [fundament.linux.base](../reference/roles/linux/base.md) | os |
| [fundament.linux.host_kit](../reference/roles/linux/host_kit.md) | os |
| [fundament.linux.udev_rules](../reference/roles/linux/udev_rules.md) | os |
| [fundament.linux.sshd](../reference/roles/linux/sshd.md) | access |
| [fundament.linux.admin_keys](../reference/roles/linux/admin_keys.md) | access |
| [fundament.linux.local_accounts](../reference/roles/linux/local_accounts.md) | identity |
| [fundament.observability.syslog_client](../reference/roles/observability/syslog_client.md) | observe |
| [fundament.observability.diag](../reference/roles/observability/diag.md) | observe |
| [fundament.linux.unattended_updates](../reference/roles/linux/unattended_updates.md) | harden |
| [fundament.linux.ssh_server](../reference/roles/linux/ssh_server.md) | harden |
| [fundament.linux.ssh_host_cert](../reference/roles/linux/ssh_host_cert.md) | harden |

## Flows

- Out: [license-cloud-license-jump](../flows/license.md#flow-license-cloud-license-jump)
<!-- hosts/lab1.md -->
# lab1

| | |
|---|---|
| Kind | machine |
| Classes | - |
| OS | - |
| Commands | not converged here: a play reaches it as its own user; `fundament ssh --site <site-dir> lab1` |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| lan0 | ethernet | 02:00:00:00:06:01 |
| lan1 | ethernet | 02:00:00:00:06:02 |
| eno9 | ethernet |  |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| [office](../network/office.md) | lan0 | 198.51.100.94/26 | 2001:db8:1:20::94/64 | lab1 |
| [guest](../network/guest.md) | lan1 | 198.51.100.158/26 |  | lab1 |
|  | eno9 | dhcp |  |  |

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
| Hardware | [generic-server](../site-catalogue.md#hardware-generic-server): Sample Works SW-R7, 131072 MiB |
| Provides | [spoke-metrics](../services.md#service-spoke-metrics) |
| Commands | not converged here: a device, or a host without the `managed` class |

## Interfaces

| Interface | Type | MAC | Description |
|---|---|---|---|
| eth0 | ethernet | 02:00:00:00:09:01 |  |
| wg0 | wireguard |  |  |
| br0 | bridge |  | the licence server's bridge |

## Addresses

| Segment | Interface | IPv4 | Label |
|---|---|---|---|
| [remote](../network/remote.md) | wg0 | 192.0.2.74/26 | probe |
| [spoke-net](../network/spoke-net.md) | br0 | 192.0.2.161/28 | probe |
<!-- hosts/quorum.md -->
# quorum

| | |
|---|---|
| Kind | container |
| Classes | managed |
| OS | debian-12 (the site's default, `default_os` of `site.yml`) |
| Placement | on [hv1](hv1.md), id 250; disk 2 GiB, memory 256 MiB, 1 vcpu; storage local |
| Provides | [quorum](../services.md#service-quorum), [sshd](../services.md#service-sshd) |
| Who logs in | members of [team](../people.md#identity-team), by the access entries of its classes ([people](../people.md)) |
| Commands | `fundament converge --site <site-dir> --limit quorum`; `fundament ssh --site <site-dir> quorum` |
| Firewall | [rule set](../firewall/quorum.md) |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| net0 | ethernet | 02:00:00:00:08:02 |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| [admin](../network/admin.md) | net0 | 198.51.100.50/26 | 2001:db8:1:10::50/64 | quorum |

## Names

| Name | Address |
|---|---|
| quorum.admin.example.net | 198.51.100.50 |

## Roles, in converge order

| Role | Phase |
|---|---|
| [fundament.linux.base](../reference/roles/linux/base.md) | os |
| [fundament.linux.host_kit](../reference/roles/linux/host_kit.md) | os |
| [fundament.linux.udev_rules](../reference/roles/linux/udev_rules.md) | os |
| [fundament.linux.sshd](../reference/roles/linux/sshd.md) | access |
| [fundament.linux.ssh_host_key](../reference/roles/linux/ssh_host_key.md) | access |
| [fundament.linux.admin_keys](../reference/roles/linux/admin_keys.md) | access |
| [fundament.linux.local_accounts](../reference/roles/linux/local_accounts.md) | identity |
| [fundament.virt.qnetd](../reference/roles/virt/qnetd.md) | service |
| [fundament.observability.syslog_client](../reference/roles/observability/syslog_client.md) | observe |
| [fundament.observability.diag](../reference/roles/observability/diag.md) | observe |
| [fundament.linux.unattended_updates](../reference/roles/linux/unattended_updates.md) | harden |
| [fundament.linux.ssh_server](../reference/roles/linux/ssh_server.md) | harden |
| [fundament.linux.ssh_host_cert](../reference/roles/linux/ssh_host_cert.md) | harden |
| [fundament.linux.fail2ban](../reference/roles/linux/fail2ban.md) | harden |

## Flows

- In: [admin-ssh](../flows/general.md#flow-admin-ssh), [mesh-ssh](../flows/general.md#flow-mesh-ssh)
<!-- hosts/rlm.md -->
# rlm

| | |
|---|---|
| Kind | device |
| Classes | - |
| OS | - |
| Provides | [cloud-license](../services.md#service-cloud-license) |
| Commands | not converged here: a device, or a host without the `managed` class |

## Addresses

| Segment | IPv4 | Label |
|---|---|---|
| [spoke-net](../network/spoke-net.md) | 192.0.2.170/28 | rlm |
<!-- hosts/store.md -->
# store

| | |
|---|---|
| Kind | container |
| Classes | file-server (implies directory-client, managed) |
| OS | debian-12 |
| Placement | on [hv1](hv1.md), id 201; disk 8 GiB, memory 2048 MiB, 2 vcpus |
| Provides | [chat](../services.md#service-chat), [nfsfiles](../services.md#service-nfsfiles), [smbfiles](../services.md#service-smbfiles), [sshd](../services.md#service-sshd) |
| Who logs in | members of [team](../people.md#identity-team), by the access entries of its classes ([people](../people.md)) |
| Commands | `fundament converge --site <site-dir> --limit store`; `fundament ssh --site <site-dir> store` |
| Firewall | [rule set](../firewall/store.md) |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| net0 | ethernet | 02:00:00:00:02:01 |
| net1 | ethernet |  |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| [office](../network/office.md) | net0 | 198.51.100.66/26 | 2001:db8:1:20::66/64 | store |
| [backend](../network/backend.md) | net1 | 192.0.2.2/26 |  | store |

## Names

| Name | Address |
|---|---|
| files.example.net | 198.51.100.66 |
| store.example.net | 198.51.100.66 |
| store.office.example.net | 198.51.100.66 |

## Roles, in converge order

| Role | Phase |
|---|---|
| [fundament.linux.base](../reference/roles/linux/base.md) | os |
| [fundament.linux.host_kit](../reference/roles/linux/host_kit.md) | os |
| [fundament.linux.udev_rules](../reference/roles/linux/udev_rules.md) | os |
| [fundament.linux.sshd](../reference/roles/linux/sshd.md) | access |
| [fundament.linux.admin_keys](../reference/roles/linux/admin_keys.md) | access |
| [fundament.linux.local_accounts](../reference/roles/linux/local_accounts.md) | identity |
| [fundament.linux.host_tls](../reference/roles/linux/host_tls.md) | identity |
| [fundament.storage.nfs_tls](../reference/roles/storage/nfs_tls.md) | storage |
| [fundament.storage.nfs_server](../reference/roles/storage/nfs_server.md) | storage |
| [fundament.storage.nfs_scratch](../reference/roles/storage/nfs_scratch.md) | service |
| [fundament.observability.syslog_client](../reference/roles/observability/syslog_client.md) | observe |
| [fundament.observability.diag](../reference/roles/observability/diag.md) | observe |
| [fundament.linux.unattended_updates](../reference/roles/linux/unattended_updates.md) | harden |
| [fundament.linux.ssh_server](../reference/roles/linux/ssh_server.md) | harden |
| [fundament.linux.ssh_host_cert](../reference/roles/linux/ssh_host_cert.md) | harden |

## Flows

- In: [roam-files](../flows/general.md#flow-roam-files), [share-family](../flows/share.md#flow-share-family), [share-family-nfs](../flows/share.md#flow-share-family-nfs)
- Out: [ca-signer-store](../flows/ca.md#flow-ca-signer-store)

## Exports

Served by this host; [storage](../storage.md) lists every share.

| Share | Protocol | Export | Admits | Mounted at | Kept |
|---|---|---|---|---|---|
| family | smb | /srv/family | segment [office](../network/office.md) |  | snapshots kept: 24 hourly, 30 daily, 3 monthly; backed up daily to an off-site repository |
| family-nfs | nfs | /srv/family | segment [office](../network/office.md) | /srv/family | snapshots kept: 24 hourly, 30 daily, 3 monthly; backed up daily to an off-site repository |
| scratch | nfs | /srv/scratch | segment [office](../network/office.md) | /scratch | no snapshots and no backup |
<!-- hosts/ups1.md -->
# ups1

| | |
|---|---|
| Kind | device |
| Classes | - |
| OS | - |
| Commands | not converged here: a device, or a host without the `managed` class |

## Addresses

| Segment | IPv4 | IPv6 | Label |
|---|---|---|---|
| [admin](../network/admin.md) | 198.51.100.40/26 | 2001:db8:1:10::40/64 | ups1 |

## Names

| Name | Address |
|---|---|
| ups1.admin.example.net | 198.51.100.40 |
