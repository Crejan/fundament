<!-- hosts/acme1.md -->
# acme1

| | |
|---|---|
| Kind | container |
| Classes | - |
| OS | - |
| Placement | on [hv1](hv1.md), id 204; disk 2 GiB, memory 256 MiB, 1 vcpu; storage guests |
| Provides | [issuer](../services.md#service-issuer) |
| Commands | not converged here: a device, or a host without the `managed` class |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| net0 | ethernet | 02:00:00:00:02:05 |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| [admin](../network/admin.md) | net0 | 192.0.2.42/26 | 2001:db8:0:10::42/64 | acme1 |

## Names

| Name | Address |
|---|---|
| acme1.admin.example.org | 192.0.2.42 |
| acme1.intra.example | 192.0.2.42 |

## Flows

- Out: [command-cert-push-spoke1-acme1](../flows/command-account.md#flow-command-cert-push-spoke1-acme1)
<!-- hosts/anchor1.md -->
# anchor1

| | |
|---|---|
| Kind | machine |
| Classes | managed |
| OS | debian-12 |
| Provides | [anchor](../services.md#service-anchor), [node-metrics](../services.md#service-node-metrics), [sshd](../services.md#service-sshd) |
| Who logs in | members of [admins](../people.md#identity-admins), by the access entries of its classes ([people](../people.md)) |
| Commands | `fundament converge --site <site-dir> --limit anchor1`; `fundament ssh --site <site-dir> anchor1` |
| Vulnerabilities | scanned daily on [store](store.md), which lists every finding in `/var/lib/fundament-vuln-scan/findings/anchor1.tsv` there; a fix only Ubuntu Pro carries (`esm`) and no fix at all (`none`) raise no alert, and are listed only there and counted in `fundament_vuln_open{target="anchor1"}` |
| SMART warnings | leave this host by smartd's mail only, if the host can send it: a Prometheus server of the site reads the host's disk health, but the `smart` pack's alerts reach no receiver (the site needs an alerting service that is not parked, and a chat stream or a digest mail with its relay and a person), so smartd stays on |
| Firewall | [rule set](../firewall/anchor1.md) |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| eth0 | ethernet | 02:00:00:00:0a:01 |
| wgn | wireguard |  |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| [admin](../network/admin.md) | eth0 | 192.0.2.20/26 | 2001:db8:0:10::20/64 | anchor1 |
| [nodes](../network/nodes.md) | wgn | 198.51.100.65/27 |  | anchor1 |

## Names

| Name | Address |
|---|---|
| anchor1.admin.example.org | 192.0.2.20 |
| anchor1.intra.example | 192.0.2.20 |

## Roles, in converge order

| Role | Phase |
|---|---|
| [fundament.linux.base](../reference/roles/linux/base.md) | os |
| [fundament.linux.host_kit](../reference/roles/linux/host_kit.md) | os |
| [fundament.linux.boot](../reference/roles/linux/boot.md) | os |
| [fundament.network.wireguard](../reference/roles/network/wireguard.md) | os |
| [fundament.linux.udev_rules](../reference/roles/linux/udev_rules.md) | os |
| [fundament.linux.sshd](../reference/roles/linux/sshd.md) | access |
| [fundament.linux.admin_keys](../reference/roles/linux/admin_keys.md) | access |
| [fundament.cloud.node_anchor](../reference/roles/cloud/node_anchor.md) | service |
| [fundament.network.lldp](../reference/roles/network/lldp.md) | observe |
| [fundament.observability.package_inventory](../reference/roles/observability/package_inventory.md) | observe |
| [fundament.observability.pull_source](../reference/roles/observability/pull_source.md) | observe |
| [fundament.observability.syslog_client](../reference/roles/observability/syslog_client.md) | observe |
| [fundament.observability.node_exporter](../reference/roles/observability/node_exporter.md) | observe |
| [fundament.observability.smart_exporter](../reference/roles/observability/smart_exporter.md) | observe |
| [fundament.observability.diag](../reference/roles/observability/diag.md) | observe |
| [fundament.linux.unattended_updates](../reference/roles/linux/unattended_updates.md) | harden |
| [fundament.linux.ufw_base](../reference/roles/linux/ufw_base.md) | harden |
| [fundament.linux.ssh_server](../reference/roles/linux/ssh_server.md) | harden |
| [fundament.linux.ssh_host_cert](../reference/roles/linux/ssh_host_cert.md) | harden |
| [fundament.linux.fail2ban](../reference/roles/linux/fail2ban.md) | harden |
| [fundament.linux.auditd](../reference/roles/linux/auditd.md) | harden |

## Flows

- In: [admin-ssh](../flows/general.md#flow-admin-ssh), [command-anchor-sync-anchor1-spoke1](../flows/command-account.md#flow-command-anchor-sync-anchor1-spoke1), [command-diag-agent-anchor1](../flows/command-account.md#flow-command-diag-agent-anchor1), [command-inventory-pull-anchor1-store](../flows/command-account.md#flow-command-inventory-pull-anchor1-store), [manage](../flows/general.md#flow-manage), [scrape](../flows/general.md#flow-scrape), [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics), [visitors-not-admin](../flows/general.md#flow-visitors-not-admin)
<!-- hosts/desk1.md -->
# desk1

| | |
|---|---|
| Kind | machine |
| Classes | [laptop](../site-catalogue.md#class-laptop) (implies directory-client, managed, workstation) |
| OS | debian-12 |
| Hardware | [generic-desktop](../site-catalogue.md#hardware-generic-desktop): Example Systems ED-200, 16384 MiB |
| Provides | [node-metrics](../services.md#service-node-metrics), [sshd](../services.md#service-sshd) |
| Who logs in | members of [admins](../people.md#identity-admins), [team](../people.md#identity-team), by the access entries of its classes ([people](../people.md)) |
| Commands | `fundament converge --site <site-dir> --limit desk1`; `fundament ssh --site <site-dir> desk1` |
| Vulnerabilities | scanned daily on [store](store.md), which lists every finding in `/var/lib/fundament-vuln-scan/findings/desk1.tsv` there; a fix only Ubuntu Pro carries (`esm`) and no fix at all (`none`) raise no alert, and are listed only there and counted in `fundament_vuln_open{target="desk1"}` |
| SMART warnings | leave this host by smartd's mail only, if the host can send it: a Prometheus server of the site reads the host's disk health, but the `smart` pack's alerts reach no receiver (the site needs an alerting service that is not parked, and a chat stream or a digest mail with its relay and a person), so smartd stays on |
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
| [office](../network/office.md) | lan0 | 192.0.2.84/26 | 2001:db8:0:20::84/64 | desk1 |

## Names

| Name | Address | Retired |
|---|---|---|
| desk1.intra.example | 192.0.2.84 |  |
| desk1.office.example.org | 192.0.2.84 |  |
| old-desk.example.org | 192.0.2.84 | yes |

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
| [fundament.linux.dkms_module](../reference/roles/linux/dkms_module.md) | os |
| [fundament.workstation.realtime_limits](../reference/roles/workstation/realtime_limits.md) | os |
| [fundament.workstation.rt_tools](../reference/roles/workstation/rt_tools.md) | os |
| [fundament.network.network_interfaces](../reference/roles/network/network_interfaces.md) | os |
| [example.site.journal](../site-catalogue.md#role-example-site-journal) | os |
| [example.site.gpu_driver](../site-catalogue.md#role-example-site-gpu-driver) | os |
| [example.site.nic_module](../site-catalogue.md#role-example-site-nic-module) | os |
| [fundament.linux.sshd](../reference/roles/linux/sshd.md) | access |
| [fundament.linux.admin_keys](../reference/roles/linux/admin_keys.md) | access |
| [fundament.linux.identity_client](../reference/roles/linux/identity_client.md) | identity |
| [fundament.linux.login_gate](../reference/roles/linux/login_gate.md) | identity |
| [example.site.dir_client](../site-catalogue.md#role-example-site-dir-client) | identity |
| [fundament.storage.nfs_client](../reference/roles/storage/nfs_client.md) | storage |
| [fundament.linux.user_scratch](../reference/roles/linux/user_scratch.md) | storage |
| [fundament.linux.ticket_sync](../reference/roles/linux/ticket_sync.md) | service |
| [fundament.linux.app_updates](../reference/roles/linux/app_updates.md) | service |
| [fundament.workstation.developer](../reference/roles/workstation/developer.md) | service |
| [fundament.workstation.user_proxy](../reference/roles/workstation/user_proxy.md) | service |
| [fundament.network.workstation_network](../reference/roles/network/workstation_network.md) | service |
| [fundament.network.ptp](../reference/roles/network/ptp.md) | service |
| [fundament.network.lldp](../reference/roles/network/lldp.md) | observe |
| [fundament.observability.package_inventory](../reference/roles/observability/package_inventory.md) | observe |
| [fundament.observability.pull_source](../reference/roles/observability/pull_source.md) | observe |
| [fundament.observability.syslog_client](../reference/roles/observability/syslog_client.md) | observe |
| [fundament.observability.node_exporter](../reference/roles/observability/node_exporter.md) | observe |
| [fundament.observability.smart_exporter](../reference/roles/observability/smart_exporter.md) | observe |
| [fundament.observability.diag](../reference/roles/observability/diag.md) | observe |
| [fundament.linux.unattended_updates](../reference/roles/linux/unattended_updates.md) | harden |
| [fundament.linux.ufw_base](../reference/roles/linux/ufw_base.md) | harden |
| [fundament.linux.ssh_server](../reference/roles/linux/ssh_server.md) | harden |
| [fundament.linux.ssh_host_cert](../reference/roles/linux/ssh_host_cert.md) | harden |
| [fundament.linux.fail2ban](../reference/roles/linux/fail2ban.md) | harden |
| [fundament.linux.auditd](../reference/roles/linux/auditd.md) | harden |
| [fundament.linux.disk_encryption](../reference/roles/linux/disk_encryption.md) | harden |

## Flows

- In: [command-diag-agent-desk1](../flows/command-account.md#flow-command-diag-agent-desk1), [command-inventory-pull-desk1-store](../flows/command-account.md#flow-command-inventory-pull-desk1-store), [fieldbus](../flows/field.md#flow-fieldbus), [scrape](../flows/general.md#flow-scrape), [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics), [visitors-demo](../flows/general.md#flow-visitors-demo)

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
| Placement | on [hv1](hv1.md), id 203; disk 16 GiB, memory 4096 MiB, 2 vcpus; storage guests |
| Provides | [directory](../services.md#service-directory), [node-metrics](../services.md#service-node-metrics), [sshd](../services.md#service-sshd) |
| Who logs in | members of [admins](../people.md#identity-admins), by the access entries of its classes ([people](../people.md)) |
| Commands | `fundament converge --site <site-dir> --limit dir1`; `fundament ssh --site <site-dir> dir1` |
| Vulnerabilities | scanned daily on [store](store.md), which lists every finding in `/var/lib/fundament-vuln-scan/findings/dir1.tsv` there; a fix only Ubuntu Pro carries (`esm`) and no fix at all (`none`) raise no alert, and are listed only there and counted in `fundament_vuln_open{target="dir1"}` |
| Firewall | [rule set](../firewall/dir1.md) |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| net0 | ethernet | 02:00:00:00:02:04 |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| [office](../network/office.md) | net0 | 192.0.2.68/26 | 2001:db8:0:20::68/64 | dir1 |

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
| [fundament.linux.base](../reference/roles/linux/base.md) | os |
| [fundament.linux.host_kit](../reference/roles/linux/host_kit.md) | os |
| [fundament.linux.udev_rules](../reference/roles/linux/udev_rules.md) | os |
| [fundament.linux.sshd](../reference/roles/linux/sshd.md) | access |
| [fundament.linux.admin_keys](../reference/roles/linux/admin_keys.md) | access |
| [fundament.identity.freeipa_server](../reference/roles/identity/freeipa_server.md) | identity |
| [fundament.identity.ipa_group_pubkeys](../reference/roles/identity/ipa_group_pubkeys.md) | identity |
| [fundament.identity.ipa_cert](../reference/roles/identity/ipa_cert.md) | identity |
| [fundament.linux.monitored_job](../reference/roles/linux/monitored_job.md) | observe |
| [fundament.identity.ipa_access_exporter](../reference/roles/identity/ipa_access_exporter.md) | observe |
| [fundament.observability.package_inventory](../reference/roles/observability/package_inventory.md) | observe |
| [fundament.observability.pull_source](../reference/roles/observability/pull_source.md) | observe |
| [fundament.observability.syslog_client](../reference/roles/observability/syslog_client.md) | observe |
| [fundament.observability.node_exporter](../reference/roles/observability/node_exporter.md) | observe |
| [fundament.observability.diag](../reference/roles/observability/diag.md) | observe |
| [fundament.linux.unattended_updates](../reference/roles/linux/unattended_updates.md) | harden |
| [fundament.linux.ssh_server](../reference/roles/linux/ssh_server.md) | harden |
| [fundament.linux.ssh_host_cert](../reference/roles/linux/ssh_host_cert.md) | harden |
| [fundament.linux.fail2ban](../reference/roles/linux/fail2ban.md) | harden |

## Flows

- In: [command-diag-agent-dir1](../flows/command-account.md#flow-command-diag-agent-dir1), [command-inventory-pull-dir1-store](../flows/command-account.md#flow-command-inventory-pull-dir1-store), [directory-directory-directory-client](../flows/directory.md#flow-directory-directory-directory-client), [idp-federation](../flows/idp-federation.md#flow-idp-federation), [scrape](../flows/general.md#flow-scrape), [scrape-store-directory](../flows/scrape.md#flow-scrape-store-directory), [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics), [visitors-demo](../flows/general.md#flow-visitors-demo)
<!-- hosts/fw.md -->
# fw

| | |
|---|---|
| Kind | appliance, disposable |
| Classes | firewall |
| OS | - |
| Provides | [dhcp](../services.md#service-dhcp), [resolver](../services.md#service-resolver), [time](../services.md#service-time), [wg-listen](../services.md#service-wg-listen) |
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

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| [admin](../network/admin.md) | vlan10 | 192.0.2.1/26 | 2001:db8:0:10::1/64 | fw |
| [office](../network/office.md) | vlan20 | 192.0.2.65/26 | 2001:db8:0:20::65/64 | fw |
| [guest](../network/guest.md) | vlan30 | 192.0.2.129/26 |  | fw |
| [remote](../network/remote.md) | wg0 | 198.51.100.129/26 | 2001:db8:0:40::129/64 | fw |
| [uplink](../network/uplink.md) | wan0 | 198.51.100.194/28 |  | fw |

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
| [fundament.network.opnsense_converge](../reference/roles/network/opnsense_converge.md) | service |
| [fundament.network.opnsense_captive_portal](../reference/roles/network/opnsense_captive_portal.md) | service |

## Flows

- In: [admin-ssh](../flows/general.md#flow-admin-ssh), [dhcp-admin-fw](../flows/dhcp.md#flow-dhcp-admin-fw), [dhcp-guest-fw](../flows/dhcp.md#flow-dhcp-guest-fw), [dhcp-office-fw](../flows/dhcp.md#flow-dhcp-office-fw), [dns-guest-fw](../flows/dns.md#flow-dns-guest-fw), [dns-office-fw](../flows/dns.md#flow-dns-office-fw), [listener-wg-listen](../flows/listener.md#flow-listener-wg-listen), [manage](../flows/general.md#flow-manage), [ntp-office-fw](../flows/ntp.md#flow-ntp-office-fw), [ping-admin-fw](../flows/gateway-echo.md#flow-ping-admin-fw), [ping-guest-fw](../flows/gateway-echo.md#flow-ping-guest-fw), [ping-office-fw](../flows/gateway-echo.md#flow-ping-office-fw), [ping-remote-fw](../flows/gateway-echo.md#flow-ping-remote-fw), [visitors-demo](../flows/general.md#flow-visitors-demo), [visitors-not-admin](../flows/general.md#flow-visitors-not-admin), [visitors-time](../flows/general.md#flow-visitors-time)
<!-- hosts/hv1.md -->
# hv1

The one hypervisor; its guests stop with it.

| | |
|---|---|
| Kind | machine |
| Classes | hypervisor, [rack-server](../site-catalogue.md#class-rack-server) (implies managed) |
| OS | debian-12 |
| Hardware | [generic-server](../site-catalogue.md#hardware-generic-server): Example Systems ES-1100, example-cpu16, 65536 MiB |
| Guests | [store](store.md), [jump](jump.md), [dir1](dir1.md), [acme1](acme1.md), [vm1](vm1.md) |
| Provides | [netboot](../services.md#service-netboot), [node-metrics](../services.md#service-node-metrics), [sshd](../services.md#service-sshd) |
| Who logs in | members of [admins](../people.md#identity-admins), by the access entries of its classes ([people](../people.md)) |
| Commands | `fundament converge --site <site-dir> --limit hv1`; `fundament ssh --site <site-dir> hv1` |
| Vulnerabilities | scanned daily on [store](store.md), which lists every finding in `/var/lib/fundament-vuln-scan/findings/hv1.tsv` there; a fix only Ubuntu Pro carries (`esm`) and no fix at all (`none`) raise no alert, and are listed only there and counted in `fundament_vuln_open{target="hv1"}` |
| SMART warnings | leave this host by smartd's mail only, if the host can send it: a Prometheus server of the site reads the host's disk health, but the `smart` pack's alerts reach no receiver (the site needs an alerting service that is not parked, and a chat stream or a digest mail with its relay and a person), so smartd stays on |
| Firewall | [rule set](../firewall/hv1.md), not enforced: the firewall is off |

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
| [admin](../network/admin.md) | vmbr0 | 192.0.2.10/26 | 2001:db8:0:10::10/64 | hv1 |
| [admin](../network/admin.md) | bmc | 192.0.2.11/26 | 2001:db8:0:10::11/64 | hv1-bmc |
| [office](../network/office.md) | vmbr2 | 192.0.2.69/26 | 2001:db8:0:20::69/64 | hv1 |
| [backend](../network/backend.md) | vmbr1 | 198.51.100.1/26 |  | hv1 |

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
| [fundament.linux.base](../reference/roles/linux/base.md) | os |
| [fundament.linux.host_kit](../reference/roles/linux/host_kit.md) | os |
| [fundament.linux.boot](../reference/roles/linux/boot.md) | os |
| [fundament.linux.udev_rules](../reference/roles/linux/udev_rules.md) | os |
| [fundament.network.interface_pinning](../reference/roles/network/interface_pinning.md) | os |
| [fundament.virt.proxmox](../reference/roles/virt/proxmox.md) | os |
| [example.site.realtime](../site-catalogue.md#role-example-site-realtime) | os |
| [fundament.linux.sshd](../reference/roles/linux/sshd.md) | access |
| [fundament.linux.admin_keys](../reference/roles/linux/admin_keys.md) | access |
| [fundament.storage.zfs_pool](../reference/roles/storage/zfs_pool.md) | storage |
| [fundament.storage.nfs_client](../reference/roles/storage/nfs_client.md) | storage |
| [fundament.storage.backup](../reference/roles/storage/backup.md) | storage |
| [fundament.virt.container_state_datasets](../reference/roles/virt/container_state_datasets.md) | storage |
| [example.site.vault_agent](../site-catalogue.md#role-example-site-vault-agent) | storage |
| [example.site.site_psu](../site-catalogue.md#role-example-site-site-psu) | storage |
| [fundament.edge.acme_run_timer](../reference/roles/edge/acme_run_timer.md) | service |
| [fundament.enroll.pxe_server](../reference/roles/enroll/pxe_server.md) | service |
| [fundament.storage.nfs_scratch](../reference/roles/storage/nfs_scratch.md) | service |
| [fundament.storage.homes](../reference/roles/storage/homes.md) | service |
| [fundament.virt.lxc_container](../reference/roles/virt/lxc_container.md) | service |
| [fundament.virt.proxmox_vm](../reference/roles/virt/proxmox_vm.md) | service |
| [fundament.virt.proxmox_backup_job](../reference/roles/virt/proxmox_backup_job.md) | service |
| [fundament.linux.monitored_job](../reference/roles/linux/monitored_job.md) | observe |
| [fundament.network.lldp](../reference/roles/network/lldp.md) | observe |
| [fundament.observability.package_inventory](../reference/roles/observability/package_inventory.md) | observe |
| [fundament.observability.pull_source](../reference/roles/observability/pull_source.md) | observe |
| [fundament.observability.syslog_client](../reference/roles/observability/syslog_client.md) | observe |
| [fundament.observability.node_exporter](../reference/roles/observability/node_exporter.md) | observe |
| [fundament.observability.smart_exporter](../reference/roles/observability/smart_exporter.md) | observe |
| [fundament.observability.psu_exporter](../reference/roles/observability/psu_exporter.md) | observe |
| [fundament.observability.diag](../reference/roles/observability/diag.md) | observe |
| [example.site.site_diag](../site-catalogue.md#role-example-site-site-diag) | observe |
| [fundament.linux.unattended_updates](../reference/roles/linux/unattended_updates.md) | harden |
| [fundament.linux.ssh_host_cert](../reference/roles/linux/ssh_host_cert.md) | harden |
| [fundament.linux.fail2ban](../reference/roles/linux/fail2ban.md) | harden |
| [fundament.linux.auditd](../reference/roles/linux/auditd.md) | harden |
| [fundament.virt.proxmox_firewall](../reference/roles/virt/proxmox_firewall.md) | harden |

## Flows

- In: [admin-ssh](../flows/general.md#flow-admin-ssh), [command-diag-agent-hv1](../flows/command-account.md#flow-command-diag-agent-hv1), [command-inventory-pull-hv1-store](../flows/command-account.md#flow-command-inventory-pull-hv1-store), [manage](../flows/general.md#flow-manage), [scrape](../flows/general.md#flow-scrape), [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics), [visitors-demo](../flows/general.md#flow-visitors-demo), [visitors-not-admin](../flows/general.md#flow-visitors-not-admin)
- Out: [fieldbus](../flows/field.md#flow-fieldbus)

## Mounts

| Share | Server | Export | Path | Sec |
|---|---|---|---|---|
| scratch | store.office.example.org | /srv/scratch | /scratch | sys |

## Backups

| Entry | Saves | Target | Schedule |
|---|---|---|---|
| homes | ZFS datasets tank/homes | restic repository offsite | daily |
| replica | ZFS datasets tank | pool class rotation | hourly |

## Datasets

On this host's pools; [storage](../storage.md) lists every pool and dataset.

| Dataset | Quota | Kept |
|---|---|---|
| nas/scratch |  | no snapshots and no backup |
| tank/certs |  | snapshots kept: 24 hourly, 30 daily, 3 monthly; backed up hourly to rotating backup disks |
| tank/guests |  | snapshots kept: 24 hourly, 30 daily, 3 monthly; backed up hourly to rotating backup disks |
| tank/homes | 200G | snapshots kept: 48 hourly, 14 daily; backed up daily to an off-site repository; backed up hourly to rotating backup disks |
| tank/received |  | snapshots kept: 24 hourly, 30 daily, 3 monthly; backed up hourly to rotating backup disks |
| vault/vms |  | no snapshots and no backup |
<!-- hosts/index.md -->
# Hosts

| Host | Kind | Classes | On | Addresses |
|---|---|---|---|---|
| [acme1](acme1.md) | container |  | [hv1](hv1.md) | 192.0.2.42 |
| [anchor1](anchor1.md) | machine | managed |  | 192.0.2.20, 198.51.100.65 |
| [desk1](desk1.md) | machine | [laptop](../site-catalogue.md#class-laptop) |  | 192.0.2.84 |
| [dir1](dir1.md) | container | directory-server | [hv1](hv1.md) | 192.0.2.68 |
| [fw](fw.md) | appliance | firewall |  | 192.0.2.1, 192.0.2.65, 192.0.2.129, 198.51.100.129, 198.51.100.194 |
| [hv1](hv1.md) | machine | hypervisor, [rack-server](../site-catalogue.md#class-rack-server) |  | 192.0.2.10, 192.0.2.11, 192.0.2.69, 198.51.100.1 |
| [jump](jump.md) | container | bastion | [hv1](hv1.md) | 192.0.2.67, 198.51.100.3 |
| [old1](old1.md) (parked) | machine | workstation |  |  |
| [robot1](robot1.md) | machine |  |  | 198.51.100.10 |
| [spoke1](spoke1.md) | cloud_vm | [edge-node](../site-catalogue.md#class-edge-node) |  | 198.51.100.138, 198.51.100.66 |
| [store](store.md) | container | file-server, idp-server | [hv1](hv1.md) | 192.0.2.66, 198.51.100.2 |
| [sw1](sw1.md) | device |  |  |  |
| [ups1](ups1.md) | device |  |  | 192.0.2.40 |
| [vm1](vm1.md) | vm |  | [hv1](hv1.md) | 192.0.2.94, 192.0.2.158 |

## Retired names

Machines that left the model; their names are never handed out again.

| Name | Where it went |
|---|---|
| altair | returned to the vendor |
<!-- hosts/jump.md -->
# jump

| | |
|---|---|
| Kind | container |
| Classes | bastion (implies directory-client, managed) |
| OS | debian-12 |
| Placement | on [hv1](hv1.md), id 202; disk 4 GiB, memory 512 MiB, 1 vcpu; storage guests |
| Provides | [bastion](../services.md#service-bastion), [node-metrics](../services.md#service-node-metrics), [proxy](../services.md#service-proxy), [seats](../services.md#service-seats), [sshd](../services.md#service-sshd), [wiki](../services.md#service-wiki) |
| Who logs in | members of [admins](../people.md#identity-admins), [team](../people.md#identity-team), by the access entries of its classes ([people](../people.md)) |
| Commands | `fundament converge --site <site-dir> --limit jump`; `fundament ssh --site <site-dir> jump` |
| Vulnerabilities | scanned daily on [store](store.md), which lists every finding in `/var/lib/fundament-vuln-scan/findings/jump.tsv` there; a fix only Ubuntu Pro carries (`esm`) and no fix at all (`none`) raise no alert, and are listed only there and counted in `fundament_vuln_open{target="jump"}` |
| Firewall | [rule set](../firewall/jump.md) |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| net0 | ethernet | 02:00:00:00:02:02 |
| net1 | ethernet |  |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| [office](../network/office.md) | net0 | 192.0.2.67/26 | 2001:db8:0:20::a/64 | jump |
| [backend](../network/backend.md) | net1 | 198.51.100.3/26 |  | jump |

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
| [fundament.linux.base](../reference/roles/linux/base.md) | os |
| [fundament.linux.host_kit](../reference/roles/linux/host_kit.md) | os |
| [fundament.linux.udev_rules](../reference/roles/linux/udev_rules.md) | os |
| [fundament.linux.sshd](../reference/roles/linux/sshd.md) | access |
| [fundament.linux.admin_keys](../reference/roles/linux/admin_keys.md) | access |
| [fundament.linux.identity_client](../reference/roles/linux/identity_client.md) | identity |
| [fundament.linux.login_gate](../reference/roles/linux/login_gate.md) | identity |
| [fundament.storage.backup](../reference/roles/storage/backup.md) | storage |
| [fundament.edge.acme_cert](../reference/roles/edge/acme_cert.md) | service |
| [fundament.edge.nginx_reverse_proxy](../reference/roles/edge/nginx_reverse_proxy.md) | service |
| [fundament.workstation.seat_manager](../reference/roles/workstation/seat_manager.md) | service |
| [fundament.linux.ticket_sync](../reference/roles/linux/ticket_sync.md) | service |
| [fundament.observability.package_inventory](../reference/roles/observability/package_inventory.md) | observe |
| [fundament.observability.pull_source](../reference/roles/observability/pull_source.md) | observe |
| [fundament.observability.syslog_client](../reference/roles/observability/syslog_client.md) | observe |
| [fundament.observability.node_exporter](../reference/roles/observability/node_exporter.md) | observe |
| [fundament.observability.diag](../reference/roles/observability/diag.md) | observe |
| [fundament.linux.unattended_updates](../reference/roles/linux/unattended_updates.md) | harden |
| [fundament.linux.ssh_server](../reference/roles/linux/ssh_server.md) | harden |
| [fundament.linux.ssh_host_cert](../reference/roles/linux/ssh_host_cert.md) | harden |
| [fundament.linux.fail2ban](../reference/roles/linux/fail2ban.md) | harden |

## Flows

- In: [admin-bastion](../flows/general.md#flow-admin-bastion), [command-inventory-pull-jump-store](../flows/command-account.md#flow-command-inventory-pull-jump-store), [forward-proxy-any](../flows/forward-internet.md#flow-forward-proxy-any), [nodes-to-wiki](../flows/general.md#flow-nodes-to-wiki), [oidc-handbook](../flows/oidc.md#flow-oidc-handbook), [ping-wiki](../flows/general.md#flow-ping-wiki), [scrape](../flows/general.md#flow-scrape), [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics), [visitors-demo](../flows/general.md#flow-visitors-demo), [visitors-to-bastion](../flows/general.md#flow-visitors-to-bastion)
- Out: [proxy-proxy-handbook](../flows/proxy.md#flow-proxy-proxy-handbook), [proxy-proxy-login](../flows/proxy.md#flow-proxy-proxy-login)

## Backups

| Entry | Saves | Target | Schedule |
|---|---|---|---|
| wiki-state | service [wiki](../services.md#service-wiki) | restic repository offsite | daily |
<!-- hosts/old1.md -->
# old1

| | |
|---|---|
| Kind | machine (parked) |
| Classes | workstation (implies directory-client, managed) |
| OS | debian-12 |
| Commands | parked: kept in the model, never converged or logged in to by the product |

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
| Commands | not converged here: a play reaches it as its own user; `fundament ssh --site <site-dir> robot1` |

## Addresses

| Segment | IPv4 | Label |
|---|---|---|
| [backend](../network/backend.md) | 198.51.100.10/26 | robot1 |
<!-- hosts/spoke1.md -->
# spoke1

| | |
|---|---|
| Kind | cloud_vm |
| Classes | [edge-node](../site-catalogue.md#class-edge-node) (implies managed) |
| OS | debian-12 |
| Cloud | cloudy, small-2, eu-1 |
| Provides | [booking](../services.md#service-booking), [node-metrics](../services.md#service-node-metrics), [pages](../services.md#service-pages), [sshd](../services.md#service-sshd) |
| Who logs in | members of [admins](../people.md#identity-admins), by the access entries of its classes ([people](../people.md)) |
| Commands | `fundament converge --site <site-dir> --limit spoke1`; `fundament ssh --site <site-dir> spoke1` |
| Vulnerabilities | scanned daily on [store](store.md), which lists every finding in `/var/lib/fundament-vuln-scan/findings/spoke1.tsv` there; a fix only Ubuntu Pro carries (`esm`) and no fix at all (`none`) raise no alert, and are listed only there and counted in `fundament_vuln_open{target="spoke1"}` |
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
| [remote](../network/remote.md) | wg0 | 198.51.100.138/26 | 2001:db8:0:40::138/64 | spoke1 |
| [nodes](../network/nodes.md) | wgb | 198.51.100.66/27 |  | spoke1 |
|  | eth0 | provider-assigned, not known to the site |  |  |

## Names

| Name | Address |
|---|---|
| pages.example.org | 198.51.100.138 |
| pages.intra.example | 198.51.100.138 |

## Roles, in converge order

| Role | Phase |
|---|---|
| [fundament.linux.base](../reference/roles/linux/base.md) | os |
| [fundament.linux.host_kit](../reference/roles/linux/host_kit.md) | os |
| [fundament.linux.boot](../reference/roles/linux/boot.md) | os |
| [fundament.network.wireguard](../reference/roles/network/wireguard.md) | os |
| [fundament.linux.udev_rules](../reference/roles/linux/udev_rules.md) | os |
| [fundament.linux.sshd](../reference/roles/linux/sshd.md) | access |
| [fundament.linux.admin_keys](../reference/roles/linux/admin_keys.md) | access |
| [fundament.cloud.booking](../reference/roles/cloud/booking.md) | service |
| [example.site.edge_agent](../site-catalogue.md#role-example-site-edge-agent) | service |
| [fundament.observability.package_inventory](../reference/roles/observability/package_inventory.md) | observe |
| [fundament.observability.pull_source](../reference/roles/observability/pull_source.md) | observe |
| [fundament.observability.syslog_client](../reference/roles/observability/syslog_client.md) | observe |
| [fundament.observability.node_exporter](../reference/roles/observability/node_exporter.md) | observe |
| [fundament.observability.diag](../reference/roles/observability/diag.md) | observe |
| [fundament.linux.unattended_updates](../reference/roles/linux/unattended_updates.md) | harden |
| [fundament.linux.ufw_base](../reference/roles/linux/ufw_base.md) | harden |
| [fundament.linux.ssh_server](../reference/roles/linux/ssh_server.md) | harden |
| [fundament.linux.ssh_host_cert](../reference/roles/linux/ssh_host_cert.md) | harden |
| [fundament.linux.fail2ban](../reference/roles/linux/fail2ban.md) | harden |
| [fundament.linux.auditd](../reference/roles/linux/auditd.md) | harden |

## Flows

- In: [command-cert-push-spoke1-acme1](../flows/command-account.md#flow-command-cert-push-spoke1-acme1), [command-diag-agent-spoke1](../flows/command-account.md#flow-command-diag-agent-spoke1), [command-inventory-pull-spoke1-store](../flows/command-account.md#flow-command-inventory-pull-spoke1-store), [forward-pages-partner](../flows/forward-internet.md#flow-forward-pages-partner), [scrape](../flows/general.md#flow-scrape), [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics)
- Out: [command-anchor-sync-anchor1-spoke1](../flows/command-account.md#flow-command-anchor-sync-anchor1-spoke1)
<!-- hosts/store.md -->
# store

| | |
|---|---|
| Kind | container |
| Classes | file-server, idp-server (implies directory-client, managed) |
| OS | debian-12 |
| Placement | on [hv1](hv1.md), id 201; disk 8 GiB, memory 2048 MiB, start order 1, up 30 s, swap 512 MiB, 2 vcpus; storage guests; image debian-ct |
| Provides | [files](../services.md#service-files), [handbook](../services.md#service-handbook), [login](../services.md#service-login), [logs](../services.md#service-logs), [metrics](../services.md#service-metrics), [node-metrics](../services.md#service-node-metrics), [sshd](../services.md#service-sshd) |
| Who logs in | members of [admins](../people.md#identity-admins), by the access entries of its classes ([people](../people.md)) |
| Commands | `fundament converge --site <site-dir> --limit store`; `fundament ssh --site <site-dir> store` |
| Vulnerabilities | scanned daily on store, which lists every finding in `/var/lib/fundament-vuln-scan/findings/store.tsv` there; a fix only Ubuntu Pro carries (`esm`) and no fix at all (`none`) raise no alert, and are listed only there and counted in `fundament_vuln_open{target="store"}` |
| Firewall | [rule set](../firewall/store.md) |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| net0 | ethernet | 02:00:00:00:02:01 |
| net1 | ethernet |  |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| [office](../network/office.md) | net0 | 192.0.2.66/26 | 2001:db8:0:20::66/64 | store |
| [backend](../network/backend.md) | net1 | 198.51.100.2/26 |  | store |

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
| [fundament.linux.base](../reference/roles/linux/base.md) | os |
| [fundament.linux.host_kit](../reference/roles/linux/host_kit.md) | os |
| [fundament.linux.udev_rules](../reference/roles/linux/udev_rules.md) | os |
| [fundament.linux.sshd](../reference/roles/linux/sshd.md) | access |
| [fundament.linux.admin_keys](../reference/roles/linux/admin_keys.md) | access |
| [fundament.linux.identity_client](../reference/roles/linux/identity_client.md) | identity |
| [fundament.linux.login_gate](../reference/roles/linux/login_gate.md) | identity |
| [fundament.storage.nfs_server](../reference/roles/storage/nfs_server.md) | storage |
| [fundament.edge.docs_portal](../reference/roles/edge/docs_portal.md) | service |
| [fundament.linux.ticket_sync](../reference/roles/linux/ticket_sync.md) | service |
| [fundament.storage.nfs_scratch](../reference/roles/storage/nfs_scratch.md) | service |
| [fundament.storage.homes](../reference/roles/storage/homes.md) | service |
| [fundament.identity.keycloak](../reference/roles/identity/keycloak.md) | service |
| [fundament.observability.prometheus](../reference/roles/observability/prometheus.md) | service |
| [fundament.observability.vuln_scan](../reference/roles/observability/vuln_scan.md) | service |
| [fundament.observability.log_aggregator](../reference/roles/observability/log_aggregator.md) | service |
| [fundament.observability.package_inventory](../reference/roles/observability/package_inventory.md) | observe |
| [fundament.observability.pull_source](../reference/roles/observability/pull_source.md) | observe |
| [fundament.observability.node_exporter](../reference/roles/observability/node_exporter.md) | observe |
| [fundament.observability.diag](../reference/roles/observability/diag.md) | observe |
| [fundament.linux.unattended_updates](../reference/roles/linux/unattended_updates.md) | harden |
| [fundament.linux.ssh_server](../reference/roles/linux/ssh_server.md) | harden |
| [fundament.linux.ssh_host_cert](../reference/roles/linux/ssh_host_cert.md) | harden |
| [fundament.linux.fail2ban](../reference/roles/linux/fail2ban.md) | harden |

## Flows

- In: [command-diag-agent-store](../flows/command-account.md#flow-command-diag-agent-store), [command-inventory-pull-store-store](../flows/command-account.md#flow-command-inventory-pull-store-store), [office-logs](../flows/general.md#flow-office-logs), [proxy-proxy-handbook](../flows/proxy.md#flow-proxy-proxy-handbook), [proxy-proxy-login](../flows/proxy.md#flow-proxy-proxy-login), [scrape](../flows/general.md#flow-scrape), [scrape-store-metrics](../flows/scrape.md#flow-scrape-store-metrics), [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics), [staff-to-files](../flows/general.md#flow-staff-to-files), [syslog-logs-managed](../flows/syslog.md#flow-syslog-logs-managed), [visitors-demo](../flows/general.md#flow-visitors-demo)
- Out: [command-inventory-pull-anchor1-store](../flows/command-account.md#flow-command-inventory-pull-anchor1-store), [command-inventory-pull-desk1-store](../flows/command-account.md#flow-command-inventory-pull-desk1-store), [command-inventory-pull-dir1-store](../flows/command-account.md#flow-command-inventory-pull-dir1-store), [command-inventory-pull-hv1-store](../flows/command-account.md#flow-command-inventory-pull-hv1-store), [command-inventory-pull-jump-store](../flows/command-account.md#flow-command-inventory-pull-jump-store), [command-inventory-pull-spoke1-store](../flows/command-account.md#flow-command-inventory-pull-spoke1-store), [command-inventory-pull-store-store](../flows/command-account.md#flow-command-inventory-pull-store-store), [idp-federation](../flows/idp-federation.md#flow-idp-federation), [oidc-handbook](../flows/oidc.md#flow-oidc-handbook), [scrape-store-directory](../flows/scrape.md#flow-scrape-store-directory), [scrape-store-metrics](../flows/scrape.md#flow-scrape-store-metrics), [scrape-store-node-metrics](../flows/scrape.md#flow-scrape-store-node-metrics)

## Exports

Served by this host; [storage](../storage.md) lists every share.

| Share | Protocol | Export | Admits | Mounted at | Kept |
|---|---|---|---|---|---|
| homes | nfs | /srv/homes | group [staff](../flows/index.md#group-staff) | /home | snapshots kept: 48 hourly, 14 daily; backed up daily to an off-site repository; backed up hourly to rotating backup disks |
| scratch | nfs | /srv/scratch | segment [office](../network/office.md) | /scratch |  |
| user-scratch | nfs | /srv/user-scratch | group [staff](../flows/index.md#group-staff) | /scratch | no snapshots and no backup |
<!-- hosts/sw1.md -->
# sw1

| | |
|---|---|
| Kind | device |
| Classes | - |
| OS | - |
| Commands | not converged here: a device, or a host without the `managed` class |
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
| [admin](../network/admin.md) | 192.0.2.40/26 | 2001:db8:0:10::40/64 | ups1 |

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
| Placement | on [hv1](hv1.md), id 301; disk 64 GiB, memory 8192 MiB, onboot False, 4 vcpus; storage secure; image debian-cloud |
| Commands | not converged here: a device, or a host without the `managed` class |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| net0 | ethernet | 02:00:00:00:07:01 |
| net1 | ethernet | 02:00:00:00:07:02 |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| [office](../network/office.md) | net0 | 192.0.2.94/26 | 2001:db8:0:20::94/64 | vm1 |
| [guest](../network/guest.md) | net1 | 192.0.2.158/26 |  | vm1 |

## Names

| Name | Address |
|---|---|
| vm1.guest.example.org | 192.0.2.158 |
| vm1.intra.example | 192.0.2.94 |
| vm1.office.example.org | 192.0.2.94 |
