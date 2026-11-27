<!-- hosts/desk1.md -->
# desk1

| | |
|---|---|
| Kind | machine |
| Classes | camera-host, workstation (implies directory-client, managed) |
| OS | debian-12 |
| Hardware | generic-desktop: Sample Works SW-D3 |
| Provides | sshd |
| Firewall | [rule set](../firewall/desk1.md) |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| lan0 | ethernet | 02:00:00:00:07:01 |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| office | lan0 | 192.0.2.20/26 | 2001:db8:3:10::20/64 | desk1 |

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
| fundament.linux.sshd | access |
| fundament.linux.admin_keys | access |
| fundament.linux.ldap_client | identity |
| fundament.linux.host_tls | identity |
| fundament.storage.nfs_tls | storage |
| fundament.storage.nfs_client | storage |
| fundament.linux.app_updates | service |
| fundament.workstation.developer | service |
| fundament.workstation.user_proxy | service |
| fundament.workstation.gige_camera | service |
| fundament.network.workstation_network | service |
| fundament.network.ptp | service |
| fundament.network.lldp | observe |
| fundament.observability.smart_exporter | observe |
| fundament.observability.diag | observe |
| fundament.linux.unattended_updates | harden |
| fundament.linux.ufw_base | harden |
| fundament.linux.ssh_server | harden |
| fundament.linux.ssh_host_cert | harden |
| fundament.linux.auditd | harden |

## Flows

- In: admin-ssh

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
| Hardware | generic-desktop: Sample Works SW-D3 |
| Provides | chat, dashboards, handbook, nfsfiles, sshd |
| Firewall | [rule set](../firewall/docs.md) |

## Interfaces

| Interface | Type | MAC |
|---|---|---|
| lan0 | ethernet | 02:00:00:00:07:02 |

## Addresses

| Segment | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| office | lan0 | 192.0.2.10/26 | 2001:db8:3:10::10/64 | docs |

## Names

| Name | Address |
|---|---|
| chat.example.org | 192.0.2.10 |
| dash.example.org | 192.0.2.10 |
| handbook.example.org | 192.0.2.10 |

## Roles, in converge order

| Role | Phase |
|---|---|
| fundament.linux.base | os |
| fundament.linux.host_kit | os |
| fundament.linux.boot | os |
| fundament.linux.udev_rules | os |
| fundament.linux.sshd | access |
| fundament.linux.admin_keys | access |
| fundament.linux.ldap_client | identity |
| fundament.linux.host_tls | identity |
| fundament.storage.nfs_tls | storage |
| fundament.storage.nfs_server | storage |
| fundament.edge.docs_portal | service |
| fundament.edge.zulip | service |
| fundament.storage.nfs_scratch | service |
| fundament.observability.grafana | service |
| fundament.network.lldp | observe |
| fundament.observability.smart_exporter | observe |
| fundament.observability.diag | observe |
| fundament.linux.unattended_updates | harden |
| fundament.linux.ufw_base | harden |
| fundament.linux.ssh_server | harden |
| fundament.linux.ssh_host_cert | harden |
| fundament.linux.auditd | harden |

## Flows

- In: admin-ssh
<!-- hosts/index.md -->
# Hosts

| Host | Kind | Classes | On | Addresses |
|---|---|---|---|---|
| [desk1](desk1.md) | machine | camera-host, workstation |  | 192.0.2.20 |
| [docs](docs.md) | machine | managed |  | 192.0.2.10 |
