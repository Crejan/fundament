<!-- hosts/desk1.md -->
# desk1

| | |
|---|---|
| Kind | machine |
| Classes | camera-host, workstation (implies directory-client, managed) |
| OS | debian-12 |
| Hardware | [generic-desktop](../site-catalogue.md#hardware-generic-desktop): Sample Works SW-D3 |
| Provides | [sshd](../services.md#service-sshd) |
| Who logs in | members of [admins-it](../people.md#identity-admins-it), [engineers](../people.md#identity-engineers), by the access entries of its classes ([people](../people.md)) |
| Commands | `fundament converge --site <site-dir> --limit desk1`; `fundament ssh --site <site-dir> desk1` |
| SMART warnings | leave this host by smartd's mail only, if the host can send it: no metrics server of the site scrapes the host's SMART metrics, so smartd stays on |
| Firewall | [rule set](../firewall/desk1.md) |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| lan0 | ethernet | 02:00:00:00:07:01 |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| [office](../network/office.md) | lan0 | 192.0.2.20/26 | 2001:db8:3:10::20/64 | desk1 |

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
| [fundament.linux.sshd](../reference/roles/linux/sshd.md) | access |
| [fundament.linux.admin_keys](../reference/roles/linux/admin_keys.md) | access |
| [fundament.linux.ldap_client](../reference/roles/linux/ldap_client.md) | identity |
| [fundament.linux.host_tls](../reference/roles/linux/host_tls.md) | identity |
| [fundament.storage.nfs_tls](../reference/roles/storage/nfs_tls.md) | storage |
| [fundament.storage.nfs_client](../reference/roles/storage/nfs_client.md) | storage |
| [fundament.linux.app_updates](../reference/roles/linux/app_updates.md) | service |
| [fundament.workstation.developer](../reference/roles/workstation/developer.md) | service |
| [fundament.workstation.user_proxy](../reference/roles/workstation/user_proxy.md) | service |
| [fundament.workstation.gige_camera](../reference/roles/workstation/gige_camera.md) | service |
| [fundament.network.workstation_network](../reference/roles/network/workstation_network.md) | service |
| [fundament.network.ptp](../reference/roles/network/ptp.md) | service |
| [fundament.network.lldp](../reference/roles/network/lldp.md) | observe |
| [fundament.observability.smart_exporter](../reference/roles/observability/smart_exporter.md) | observe |
| [fundament.observability.diag](../reference/roles/observability/diag.md) | observe |
| [fundament.linux.unattended_updates](../reference/roles/linux/unattended_updates.md) | harden |
| [fundament.linux.ufw_base](../reference/roles/linux/ufw_base.md) | harden |
| [fundament.linux.ssh_server](../reference/roles/linux/ssh_server.md) | harden |
| [fundament.linux.ssh_host_cert](../reference/roles/linux/ssh_host_cert.md) | harden |
| [fundament.linux.auditd](../reference/roles/linux/auditd.md) | harden |

## Flows

- In: [admin-ssh](../flows/general.md#flow-admin-ssh)

## Mounts

| Share | Server | Export | Path | Sec |
|---|---|---|---|---|
| scratch | 192.0.2.10 | /data/scratch | /scratch | sys |
| shared-nfs | 192.0.2.10 | /data/shared | /srv/shared | sys |
<!-- hosts/docs.md -->
# docs

| | |
|---|---|
| Kind | machine |
| Classes | managed |
| OS | debian-12 |
| Hardware | [generic-desktop](../site-catalogue.md#hardware-generic-desktop): Sample Works SW-D3 |
| Provides | [chat](../services.md#service-chat), [dashboards](../services.md#service-dashboards), [handbook](../services.md#service-handbook), [nfsfiles](../services.md#service-nfsfiles), [sshd](../services.md#service-sshd) |
| Who logs in | members of [admins-it](../people.md#identity-admins-it), by the access entries of its classes ([people](../people.md)) |
| Commands | `fundament converge --site <site-dir> --limit docs`; `fundament ssh --site <site-dir> docs` |
| SMART warnings | leave this host by smartd's mail only, if the host can send it: no metrics server of the site scrapes the host's SMART metrics, so smartd stays on |
| Firewall | [rule set](../firewall/docs.md) |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| lan0 | ethernet | 02:00:00:00:07:02 |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| [office](../network/office.md) | lan0 | 192.0.2.10/26 | 2001:db8:3:10::10/64 | docs |

## Names

| Name | Address |
|---|---|
| chat.example.org | 192.0.2.10 |
| dash.example.org | 192.0.2.10 |
| handbook.example.org | 192.0.2.10 |

## Roles, in converge order

| Role | Phase |
|---|---|
| [fundament.linux.base](../reference/roles/linux/base.md) | os |
| [fundament.linux.host_kit](../reference/roles/linux/host_kit.md) | os |
| [fundament.linux.boot](../reference/roles/linux/boot.md) | os |
| [fundament.linux.udev_rules](../reference/roles/linux/udev_rules.md) | os |
| [fundament.linux.sshd](../reference/roles/linux/sshd.md) | access |
| [fundament.linux.admin_keys](../reference/roles/linux/admin_keys.md) | access |
| [fundament.linux.ldap_client](../reference/roles/linux/ldap_client.md) | identity |
| [fundament.linux.host_tls](../reference/roles/linux/host_tls.md) | identity |
| [fundament.storage.nfs_tls](../reference/roles/storage/nfs_tls.md) | storage |
| [fundament.storage.nfs_server](../reference/roles/storage/nfs_server.md) | storage |
| [fundament.edge.docs_portal](../reference/roles/edge/docs_portal.md) | service |
| [fundament.edge.zulip](../reference/roles/edge/zulip.md) | service |
| [fundament.storage.nfs_scratch](../reference/roles/storage/nfs_scratch.md) | service |
| [fundament.observability.grafana](../reference/roles/observability/grafana.md) | service |
| [fundament.network.lldp](../reference/roles/network/lldp.md) | observe |
| [fundament.observability.smart_exporter](../reference/roles/observability/smart_exporter.md) | observe |
| [fundament.observability.diag](../reference/roles/observability/diag.md) | observe |
| [fundament.linux.unattended_updates](../reference/roles/linux/unattended_updates.md) | harden |
| [fundament.linux.ufw_base](../reference/roles/linux/ufw_base.md) | harden |
| [fundament.linux.ssh_server](../reference/roles/linux/ssh_server.md) | harden |
| [fundament.linux.ssh_host_cert](../reference/roles/linux/ssh_host_cert.md) | harden |
| [fundament.linux.auditd](../reference/roles/linux/auditd.md) | harden |

## Flows

- In: [admin-ssh](../flows/general.md#flow-admin-ssh)

## Exports

Served by this host; [storage](../storage.md) lists every share.

| Share | Protocol | Export | Admits | Mounted at | Kept |
|---|---|---|---|---|---|
| scratch | nfs | /data/scratch | segment [office](../network/office.md) | /scratch | no snapshots and no backup |
| shared-nfs | nfs | /data/shared | segment [office](../network/office.md) | /srv/shared | no snapshots and no backup |

## Datasets

On this host's pools; [storage](../storage.md) lists every pool and dataset.

| Dataset | Kept |
|---|---|
| data/scratch | no snapshots and no backup |
| data/shared | no snapshots and no backup |
<!-- hosts/index.md -->
# Hosts

| Host | Kind | Classes | On | Addresses |
|---|---|---|---|---|
| [desk1](desk1.md) | machine | camera-host, workstation |  | 192.0.2.20 |
| [docs](docs.md) | machine | managed |  | 192.0.2.10 |
